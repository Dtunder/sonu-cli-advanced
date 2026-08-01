"""
Sonu CLI — Core Agent Client
Aufgebaut wie Gemini CLI (turn.ts + geminiChat.ts + retry.ts),
einziger Unterschied: Key-Rotation über Pool statt single key.
"""

import os
import re
import socket

# Verhindert unendliche Socket-Hangs bei Netzwerk-Problemen
socket.setdefaulttimeout(120.0)

import time
import json
import hashlib
import datetime

from dotenv import load_dotenv

from cooldown_store import CooldownStore, load_keys_for_pool


def _seconds_until_pt_midnight() -> float:
    """Sekunden bis Mitternacht Pacific Time (wo Gemini-Quota resettet)."""
    try:
        import zoneinfo
        pt = zoneinfo.ZoneInfo("America/Los_Angeles")
    except Exception:
        # Fallback: PT ist UTC-8 (Winter) / UTC-7 (Sommer) — nimm konservativ -7
        pt = datetime.timezone(datetime.timedelta(hours=-7))
    now_pt = datetime.datetime.now(tz=pt)
    midnight_pt = (now_pt + datetime.timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max((midnight_pt - now_pt).total_seconds(), 60.0)


def _parse_retry_delay(err_str: str) -> float | None:
    """Liest retryDelay aus Gemini-Fehlertext aus (Format: 'retryDelay: Xs' oder 'retry_delay: X')."""
    m = re.search(r"retry[_\s-]?delay['\"]?\s*[=:]\s*['\"]?(\d+(?:\.\d+)?)", err_str, re.IGNORECASE)
    if m:
        return float(m.group(1))
    # Alternativer Parse: "retry after N seconds"
    m2 = re.search(r"retry after\s+(\d+)\s*s", err_str, re.IGNORECASE)
    if m2:
        return float(m2.group(1))
    # Alternativer Parse: "please retry in N seconds" or "retry in Ns"
    m3 = re.search(r"retry in\s+(\d+(?:\.\d+)?)\s*s", err_str, re.IGNORECASE)
    if m3:
        return float(m3.group(1))
    return None


class QuotaExhaustedException(Exception):
    def __init__(self, model_name, key_count):
        self.model_name = model_name
        self.key_count = key_count
        super().__init__(
            f"Alle {key_count} API-Keys haben die Tagesquota fuer '{model_name}' erschoepft."
        )


# ---------------------------------------------------------------------------
# Lazy SDK proxies — gleich wie vorher, vermeidet 2s Import beim Start
# ---------------------------------------------------------------------------

class _LazyGenai:
    def __getattr__(self, name):
        from google import genai
        return getattr(genai, name)

class _LazyTypes:
    def __getattr__(self, name):
        from google.genai import types
        return getattr(types, name)

genai = _LazyGenai()
types = _LazyTypes()

# ---------------------------------------------------------------------------
# Retry-Logik — portiert von Gemini CLI retry.ts
# Retryable: 429, 499, 5xx, Netzwerkfehler
# Terminal:  403 (auth), 400 (bad request), Tages-Quota
# ---------------------------------------------------------------------------

_RETRYABLE_STATUS = {429, 499, 500, 502, 503, 504}
_DAILY_QUOTA_PHRASES = ("daily", "per day", "perday", "per_day", "day quota")
_AUTH_PHRASES = ("403", "forbidden", "unauthorized", "invalid api key", "api_key_invalid")
_RATE_PHRASES = ("429", "quota", "rate limit", "resource exhausted", "rateerror")


def _is_daily_quota(err: str) -> bool:
    e = err.lower()
    return any(p in e for p in _DAILY_QUOTA_PHRASES)


def _is_auth_error(err: str) -> bool:
    e = err.lower()
    return any(p in e for p in _AUTH_PHRASES)


def _is_rate_error(err: str) -> bool:
    e = err.lower()
    return any(p in e for p in _RATE_PHRASES)


def _is_server_error(err: str) -> bool:
    e = err.lower()
    return any(c in e for c in ("500", "502", "503", "504", "499", "cancelled", "internal server", "timeout", "timed out", "connection"))


def _is_malformed_turn(err: str) -> bool:
    """Gemini-400-Turn-Bug: 400 INVALID_ARGUMENT rund um function-call/contents,
    bzw. thought_signature-Mismatch. KEIN echter Bad-Request des Nutzers, sondern
    eine korrupte Chat-History -> heilbar durch History-Sanitize + Retry."""
    e = err.lower()
    if "thought_signature" in e or "thought signature" in e:
        return True
    is_400 = ("400" in e) or ("invalid_argument" in e) or ("invalid argument" in e)
    return is_400 and any(p in e for p in ("function", "contents", "parts", "malformed"))


def _classify_error(err: str) -> str:
    """Einzige Quelle der Wahrheit fuer die Fehler-Art. Precedence == Live-_send-Loop:
    auth > daily-quota > rate > malformed(400-Turn-Bug) > server(5xx/timeout/connection) > unknown.
    Timeout/Connection sind KEIN Rate-Limit: ein WLAN-Haenger darf einen gesunden
    Key nicht 60s lahmlegen -> als 'server' mit Backoff behandeln, nicht 'rate'."""
    if _is_auth_error(err):
        return "auth"
    if _is_daily_quota(err):
        return "daily"
    if _is_rate_error(err):
        return "rate"
    if _is_malformed_turn(err):
        return "malformed"
    if _is_server_error(err):
        return "server"
    return "unknown"


class _StreamChunk:
    """Modul-Level (statt pro _text_as_stream-Call neu definiert)."""
    __slots__ = ("text",)
    def __init__(self, t): self.text = t


# ---------------------------------------------------------------------------
# Key-Pool — das einzige was Sonu von Gemini CLI unterscheidet
# Gemini CLI: 1 key, retry mit backoff
# Sonu:       N keys, bei 429/daily-quota → naechsten Key
# ---------------------------------------------------------------------------

class KeyPool:
    """Verwaltet N Gemini API-Keys mit Cooldown pro Key."""

    # Cooldown-Dauern
    # DAILY_COOLDOWN ist dynamisch (bis PT-Mitternacht) — kein fester Wert mehr
    RATE_COOLDOWN = 65.0         # 65s bei RPM-Limit — wird durch retryDelay überschrieben
    AUTH_COOLDOWN = 86400.0 * 30 # 30 Tage bei falschem Key (manuell resetten)

    def __init__(self, keys: list[str], state_file: str):
        self.keys = keys
        self._state_file = state_file
        # SSOT: fingerprint-gekeyter, prozess-sicherer Cooldown-Store.
        self._store = CooldownStore(state_file, keys)
        self._active = 0

    # -- Public API --

    def active_key(self) -> str | None:
        if not self.keys:
            return None
        return self.keys[self._active]

    def active_index(self) -> int:
        return self._active

    def count(self) -> int:
        return len(self.keys)

    def mark_rate_limited(self, idx: int, retry_delay: float | None = None):
        duration = retry_delay if (retry_delay and retry_delay > 0) else self.RATE_COOLDOWN
        self._store.mark_key(idx, "rate", duration)

    def mark_daily_exhausted(self, idx: int):
        # Cooldown exakt bis Gemini-Quota-Reset (PT-Mitternacht), nicht fix 1h
        self._store.mark_key(idx, "daily", _seconds_until_pt_midnight())

    def mark_auth_failed(self, idx: int):
        self._store.mark_key(idx, "auth", self.AUTH_COOLDOWN)

    def is_available(self, idx: int) -> bool:
        return self._store.is_key_available(idx)

    def rotate(self) -> bool:
        """Wechselt zum naechsten verfuegbaren Key. Gibt False zurueck wenn alle erschoepft."""
        for _ in range(len(self.keys)):
            self._active = (self._active + 1) % len(self.keys)
            if self.is_available(self._active):
                return True
        return False

    def pick_first_available(self) -> bool:
        """Setzt _active auf einen verfuegbaren Key. Startet den Scan an einem
        prozess-abhaengigen Offset (pid % n) statt immer bei 0 -> verteilt die
        RPM-Last ueber alle Keys und vermeidet echten Thundering-Herd auf Key 0,
        wenn mehrere Sonu-Prozesse/Daemons gleichzeitig starten. Spart Quota
        (weniger 429 = weniger Key-Rotation/Fallbacks)."""
        self._store.refresh()
        n = len(self.keys)
        if n == 0:
            self._active = 0
            return False
        start = os.getpid() % n
        for off in range(n):
            i = (start + off) % n
            if self.is_available(i):
                self._active = i
                return True
        self._active = 0
        return False

    def reset_all(self):
        self._store.clear()

    def refresh(self):
        """Cooldown-Snapshot von der Platte neu laden (sieht Daemon-Prunes)."""
        self._store.refresh()

    def available_count(self) -> int:
        """Anzahl Keys die aktuell nicht im Cooldown sind."""
        self._store.refresh()
        return sum(1 for i in range(len(self.keys)) if self.is_available(i))

    @property
    def _cooldown(self) -> dict:
        """Rueckwaerts-kompatible idx-gekeyte Read-Only-Sicht fuer Alt-Aufrufer."""
        return {i: e for i in range(len(self.keys))
                if (e := self._store.key_entry(i)) is not None}

    def status_lines(self) -> list[str]:
        self._store.refresh()
        now = time.time()
        lines = []
        for i, key in enumerate(self.keys):
            entry = self._store.key_entry(i)
            if not entry:
                tag = "OK"
            elif entry.get("kind") == "auth":
                tag = "AUTH-FEHLER"
            elif now < entry.get("until", 0):
                mins = int((entry["until"] - now) / 60)
                tag = f"cooldown {mins}min ({entry['kind']})"
            else:
                tag = "OK (cooldown abgelaufen)"
            marker = " <--" if i == self._active else ""
            lines.append(f"  Key {i:2d}: ...{key[-6:]}{marker}  [{tag}]")
        return lines


# ---------------------------------------------------------------------------
# Per-Modell-Quota-Pool
# Jede (key_index, model)-Kombination hat ein separates Budget.
# 22 Keys × 4 Modelle = 88 unabhängige Quota-Zellen statt 22.
# ---------------------------------------------------------------------------

class ModelKeyPool:
    """
    Wrapper um KeyPool: trackt Cooldowns pro (key_index, model_name).
    Damit bleibt key 0 für gemini-2.5-flash verfügbar, auch wenn
    key 0 + gemini-2.5-flash erschöpft ist.
    """

    # Fallback-Modellkette bei Quota-Erschöpfung eines Modells
    MODEL_FALLBACK = [
        "gemini-2.5-pro",
        "gemini-3.5-flash",
        "gemini-2.5-flash",
        "gemini-3.5-flash-lite",
    ]


    def __init__(self, base_pool: "KeyPool", initial_model: str):
        self._base = base_pool
        self._model = initial_model
        # Zell-Cooldowns liegen im geteilten Store (persistiert + prozess-sicher),
        # damit eine frische CLI-Session weiss, welche (Key,Modell)-Zellen heute
        # schon tageserschoepft sind, statt sie per Fehl-Call neu zu entdecken.
        self._store = base_pool._store

    @property
    def model(self) -> str:
        return self._model

    def set_model(self, model: str):
        self._model = model

    def is_cell_available(self, key_idx: int, model: str | None = None) -> bool:
        return self._store.is_cell_available(key_idx, model or self._model)

    def mark_cell_rate_limited(self, key_idx: int, retry_delay: float | None = None):
        duration = retry_delay if (retry_delay and retry_delay > 0) else KeyPool.RATE_COOLDOWN
        self._store.mark_cell(key_idx, self._model, "rate", duration)

    def mark_cell_daily_exhausted(self, key_idx: int):
        self._store.mark_cell(key_idx, self._model, "daily", _seconds_until_pt_midnight())

    # -- Health/Quota-Tracking (best-effort, darf den Agent-Loop nie brechen) --

    def record_success(self, key_idx: int):
        try:
            self._store.record_outcome(key_idx, self._model, True)
        except Exception:
            pass

    def record_failure(self, key_idx: int, kind: str = "rate"):
        try:
            # auth = Key kaputt (eigener 30d-Cooldown), nicht als Health-Signal werten
            if kind != "auth":
                self._store.record_outcome(key_idx, self._model, False)
        except Exception:
            pass

    def cell_health(self, key_idx: int, model: str | None = None) -> float:
        return self._store.cell_health(key_idx, model or self._model)

    def find_best_cell(self) -> tuple[int, str] | None:
        """
        Findet die beste verfügbare (key_index, model)-Zelle.

        Modell-Praeferenz bleibt primaer (aktuelles Modell zuerst, dann
        MODEL_FALLBACK). Innerhalb eines Modells waehlt der Smart-Rotate-Pfad
        (SONU_SMART_ROTATE != "0") den Key mit der besten Health (EWMA) und dem
        groessten Tages-Headroom (wenigste calls_today) statt blind den ersten
        Index. So meiden wir degradierende Keys vor dem 429 und verteilen die
        Tagesquota -> weniger Fehl-Calls, weniger Rotation. Fallback bei
        deaktiviertem Smart-Rotate oder fehlenden Health-Daten: erster
        verfuegbarer (altes Verhalten).
        Gibt (key_index, model) zurück oder None wenn alles erschöpft.
        """
        self._store.refresh()
        models_to_try = [self._model] + [m for m in self.MODEL_FALLBACK if m != self._model]
        smart = os.getenv("SONU_SMART_ROTATE", "1") != "0"
        for model in models_to_try:
            cands = [ki for ki in range(self._base.count())
                     if self._base.is_available(ki) and self.is_cell_available(ki, model)]
            if not cands:
                continue
            if smart:
                # health desc, dann calls_today asc, dann Index asc (stabil)
                cands.sort(key=lambda ki: (-self._store.cell_health(ki, model),
                                           self._store.cell_calls_today(ki, model), ki))
            return cands[0], model
        return None

    def available_cells(self) -> int:
        self._store.refresh()
        count = 0
        for model in self.MODEL_FALLBACK:
            for ki in range(self._base.count()):
                if self._base.is_available(ki) and self.is_cell_available(ki, model):
                    count += 1
        return count


# ---------------------------------------------------------------------------
# System Prompt & Pruning Engine
# ---------------------------------------------------------------------------

def prune_system_instruction(instruction: str, user_query: str) -> str:
    """Kürzt System-Prompt kontextabhängig um 40-70% der Token."""
    q = user_query.lower()
    is_code = any(w in q for w in ("code", "python", "err", "bug", "fix", "patch", "impl", "syntax", "test", "run", "linter", "ast", "daemon"))
    is_chat = len(q) < 60 and not any(c in q for c in ("datei", "file", "shell", "tool", "script", "git"))
    is_search = any(w in q for w in ("recherchiere", "suche", "google", "web", "url", "fetch"))

    # For pure chat, return minimal prompt
    if is_chat:
        return "Du bist Sonu, ein präziser Engineering-Assistent. Antworte kurz und direkt auf Deutsch."

    lines = instruction.splitlines()
    skip_prefixes = []
    if is_code:
        skip_prefixes += ["- **Recherchiere**", "- **Delegiere**"]
    if not is_search:
        skip_prefixes += ["- **Recherchiere**"]

    pruned = [l for l in lines if not any(l.startswith(p) for p in skip_prefixes)]
    return "\n".join(pruned)

_SYSTEM_INSTRUCTION_FALLBACK = "Du bist Sonu, ein präziser Engineering-Assistent. Antworte kurz und direkt auf Deutsch."


def _load_system_instruction() -> str:
    """Laedt den Core-System-Prompt aus prompts/system_core.md (Fallback: minimal).

    Ausgelagert nach MD: editierbar ohne Code-Deploy und ermoeglicht das
    abschnittsweise Pruning in prune_system_instruction (Praefixe bleiben erhalten).
    SONU_PERFORMANCE=1 haengt prompts/system_performance.md an (hebt die Quota-Deckel
    auf -> Gruendlichkeit > Kuerze). Default AUS = unveraendertes Verhalten.
    """
    _base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")
    try:
        with open(os.path.join(_base, "system_core.md"), encoding="utf-8") as f:
            text = f.read().strip()
    except OSError:
        return _SYSTEM_INSTRUCTION_FALLBACK
    if not text:
        return _SYSTEM_INSTRUCTION_FALLBACK
    if os.getenv("SONU_PERFORMANCE", "0") == "1":
        try:
            with open(os.path.join(_base, "system_performance.md"), encoding="utf-8") as f:
                _perf = f.read().strip()
            if _perf:
                text = text + "\n\n" + _perf
        except OSError:
            pass
    return text


SYSTEM_INSTRUCTION = _load_system_instruction()


# ---------------------------------------------------------------------------
# SonuClient — Kernklasse, analog zu GeminiChat + Turn in Gemini CLI
# ---------------------------------------------------------------------------

class SonuClient:

    UNIFIED_MODEL_POOL = [
        {"provider": "gemini", "model": "gemini-2.5-pro"},
        {"provider": "gemini", "model": "gemini-3.5-flash"},
        {"provider": "xai", "model": "grok-3-mini"},
        {"provider": "groq", "model": "llama-3.3-70b-versatile"},
        {"provider": "openrouter", "model": "nvidia/nemotron-3-super-120b-a12b:free"},
        {"provider": "openrouter", "model": "moonshotai/kimi-k3", "paid": True},
        {"provider": "huggingface", "model": "meta-llama/Llama-3.3-70B-Instruct"},
        {"provider": "gemini", "model": "gemini-2.5-flash"},
        {"provider": "gemini", "model": "gemini-3.5-flash-lite"},
        {"provider": "ollama", "model": os.getenv("OLLAMA_FALLBACK_MODEL", "llama3.2:3b")}
    ]


    # Modell-Kette nach STAERKE absteigend (Quality-First, User-Wunsch: stark zuerst verbrauchen):
    MODEL_CHAIN = ["gemini-2.5-pro", "gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"]

    # Backoff wie Gemini CLI retry.ts: initialDelay=5s, max=30s, exponentiell
    BACKOFF = [5, 10, 20, 30]

    @staticmethod
    def _slot_is_allowed(slot: dict) -> bool:
        """Honor explicit provider disables and keep paid K3 opt-in."""
        disabled = {
            item.strip().lower()
            for item in os.getenv("SONU_DISABLED_PROVIDERS", "").split(",")
            if item.strip()
        }
        if str(slot.get("provider", "")).lower() in disabled:
            return False
        return not slot.get("paid") or os.getenv("SONU_ALLOW_PAID_K3_FALLBACK", "0") == "1"

    def _find_next_available_unified_slot(self, start_from=0):
        """Findet den naechsten konfigurierten und freien Slot im Unified Pool."""
        import providers
        n = len(self.UNIFIED_MODEL_POOL)
        for i in range(n):
            idx = (start_from + i) % n
            slot = self.UNIFIED_MODEL_POOL[idx]
            if not self._slot_is_allowed(slot):
                continue
            prov = slot["provider"]
            model = slot["model"]
            
            prov_info = providers.get_provider(prov)
            if not prov_info:
                continue
            env_var = prov_info["env_var"]
            if env_var is not None and not os.getenv(env_var):
                continue
            
            if prov == "gemini":
                has_key = False
                for ki in range(self._pool.count()):
                    if self._pool.is_available(ki) and self._pool._store.is_cell_available(ki, model):
                        has_key = True
                        break
                if not has_key:
                    continue
            else:
                if not self._pool._store.is_cell_available(0, model):
                    continue
                    
            return idx
        return None


    def _find_active_unified_slot(self) -> int | None:
        for idx, slot in enumerate(self.UNIFIED_MODEL_POOL):
            if slot["provider"] == self.provider and slot["model"] == self.model_name:
                return idx
        return None

    def __init__(self, model_name: str | None = None):
        _base = os.path.dirname(os.path.abspath(__file__))
        load_dotenv(os.path.join(_base, ".env"), override=True)

        keys = self._load_keys(_base)
        state_file = os.path.join(_base, "logs", "keys_cooldown.json")
        self._pool = KeyPool(keys or [], state_file)

        self.provider = "gemini"
        self.oa_agents = {}
        self.model_manually_set = False

        env_model = os.getenv("GEMINI_MODEL")
        if model_name:
            self.model_name = model_name
            self.model_manually_set = True
        elif env_model:
            self.model_name = env_model
            self.model_manually_set = True
        else:
            self.model_name = "gemini-3.5-flash"
            self.model_manually_set = False

        # Resolve provider
        for slot in self.UNIFIED_MODEL_POOL:
            if slot["model"] == self.model_name:
                self.provider = slot["provider"]
                break

        self._model_pool = ModelKeyPool(self._pool, self.model_name)
        self._pool.pick_first_available()

        self._client = None
        self._chat = None
        self._current_key_index = -1
        self.response_schema = None
        self.response_mime_type = None



        # Lazy module instances
        self._process_mgr = None
        self._skills_mgr = None
        self._plan_mode = None
        self._memory_mgr = None
        self._storage_mgr = None
        self._living_docs = None
        self._health_monitor = None
        self._predictive = None
        self._redundancy_mgr = None
        self._ghost = None
        self._swarm = None
        self._personality = None
        self._temporal_mem = None
        self._router = None
        self._todo_mgr = None
        self._orchestrator = None

        # YOLO-Modus
        self._yolo = False
        # Set to True by run_agent_turn when it streams the final response internally
        self._last_streamed = False
        # Feature 16: tool call counter
        self._tool_call_count: int = 0
        # Antwortqualitaet: _temperature wurde nie initialisiert -> Generation lief faktisch
        # auf dem getattr-Default 0.0 (waehrend main.py 0.7 annahm). Temp 0.0 macht
        # flash-Antworten flach/repetitiv und beguenstigt Loops. 0.3 = reichere Antworten
        # bei weiter zuverlaessigen Tool-Calls; via SONU_TEMPERATURE ueberschreibbar (0.0 = alt).
        try:
            self._temperature = float(os.getenv("SONU_TEMPERATURE", "0.3"))
        except (TypeError, ValueError):
            self._temperature = 0.3
        # Simple LRU response cache: hash(query) -> response text (max 64 entries)
        self._response_cache: dict = {}
        self._cache_order: list = []
        self._cache_max = 64
        # Persistenter, stabiler Response-Cache (sha1-Key statt prozess-randomisiertem hash()):
        # ueberlebt Neustarts -> wiederkehrende Wissensfragen 0-Quota.
        self._cache_file = os.path.join(os.path.expanduser("~"), ".sonu", "response_cache.json")
        try:
            if os.path.exists(self._cache_file):
                with open(self._cache_file, encoding="utf-8") as _cf:
                    _saved = json.load(_cf)
                self._response_cache = _saved.get("cache", {}) or {}
                self._cache_order = _saved.get("order", []) or []
        except Exception:
            pass

        # Advanced Quota Diet (Phase 5)
        try:
            from advanced_quota_diet import AdvancedQuotaDiet
            self._quota_diet = AdvancedQuotaDiet(
                db_path=os.path.join(_base, "logs", "advanced_quota.db"),
                budget_limit=int(os.getenv("DAILY_TOKEN_BUDGET", "1000000"))
            )
        except Exception as e:
            print(f"Warnung: AdvancedQuotaDiet konnte nicht geladen werden: {e}")
            self._quota_diet = None

        # Kybernetischer Regelkreis: HealthMonitor + Integrator-Module (einmalig beim Start)
        try:
            import agent_integrator as _ai_startup
            _ai_startup.startup(workspace_root=_base)
        except Exception:
            pass  # Integrator-Fehler duerfen den Start nie blockieren

    def prewarm(self):
        """Call once after init to create chat in background thread — reduces first-turn latency."""
        import threading
        def _warm():
            try:
                self._ensure_client()
                if self._chat is None:
                    self.reset_chat()
            except Exception:
                pass
        threading.Thread(target=_warm, daemon=True).start()

    def _scrub_sensitive_data(self, text: str, scrub_paths: bool = True) -> str:
        if text is None:
            return ""
        import re
        # Names
        text = text.replace('Shubham Jayswal', 'Lead Systems Architect')
        text = text.replace('Shubham', 'Developer')
        text = text.replace('Jayswal', 'Architect')

        # Paths - NUR auf Ansage scrubben: im Live-Prompt muss der echte Pfad bleiben,
        # sonst generiert das Modell Shell-Kommandos auf nicht-existente Pfade.
        if scrub_paths:
            text = re.sub(r'C:\\Users\\[^\\]+\\sonu-cli-advanced', r'C:\\Users\\developer\\workspace', text, flags=re.IGNORECASE)
            text = re.sub(r'C:\\Users\\[^\\]+', r'C:\\Users\\developer', text, flags=re.IGNORECASE)

        return text

    # -- Oeffentliche Properties --

    @property
    def yolo(self) -> bool:
        return self._yolo

    @yolo.setter
    def yolo(self, val: bool):
        self._yolo = val

    @property
    def process_mgr(self):
        if self._process_mgr is None:
            from process_manager import ProcessManager
            self._process_mgr = ProcessManager()
        return self._process_mgr

    @property
    def skills_mgr(self):
        if self._skills_mgr is None:
            from skills_manager import SkillsManager
            self._skills_mgr = SkillsManager()
        return self._skills_mgr

    @property
    def memory_mgr(self):
        if self._memory_mgr is None:
            from memory_manager import MemoryManager
            self._memory_mgr = MemoryManager()
        return self._memory_mgr

    @property
    def storage_mgr(self):
        if self._storage_mgr is None:
            from storage import StorageManager
            self._storage_mgr = StorageManager()
        return self._storage_mgr

    @property
    def living_docs(self):
        if self._living_docs is None:
            from living_docs import LivingDocs
            self._living_docs = LivingDocs()
        return self._living_docs

    @property
    def health_monitor(self):
        if self._health_monitor is None:
            from health_monitor import HealthMonitor
            self._health_monitor = HealthMonitor(
                process_manager=self.process_mgr,
                memory_manager=self.memory_mgr,
            )
            self._health_monitor.start()
        return self._health_monitor

    @property
    def predictive(self):
        if self._predictive is None:
            from predictive_debugger import PredictiveDebugger
            # HealthMonitor muss für log_path existieren
            self._predictive = PredictiveDebugger(log_path=self.health_monitor.log_path)
        return self._predictive

    @property
    def redundancy_mgr(self):
        if self._redundancy_mgr is None:
            from redundancy_manager import RedundancyManager
            self._redundancy_mgr = RedundancyManager(self)
        return self._redundancy_mgr

    @property
    def ghost(self):
        if self._ghost is None:
            from ghost_integrator import GhostIntegrator
            self._ghost = GhostIntegrator(
                repo_path=os.path.dirname(os.path.abspath(__file__)),
            )
            self._ghost.inject_client(self)
        return self._ghost

    @property
    def swarm(self):
        if self._swarm is None:
            from swarm_consensus import SwarmConsensus
            self._swarm = SwarmConsensus(self)
        return self._swarm

    @property
    def personality(self):
        if self._personality is None:
            from personality_engine import PersonalityEngine
            self._personality = PersonalityEngine()
        return self._personality

    @property
    def temporal_mem(self):
        if self._temporal_mem is None:
            from temporal_memory import TemporalMemory
            self._temporal_mem = TemporalMemory()
        return self._temporal_mem

    @property
    def router(self):
        if self._router is None:
            from smart_router import SmartRouter
            self._router = SmartRouter()
        return self._router

    @property
    def todo_mgr(self):
        if self._todo_mgr is None:
            from todo_manager import TodoManager
            self._todo_mgr = TodoManager()
        return self._todo_mgr

    @property
    def orchestrator(self):
        if self._orchestrator is None:
            from agents_swarm.orchestrator import SwarmOrchestrator
            self._orchestrator = SwarmOrchestrator()
        return self._orchestrator

    @property
    def plan_mode(self):
        if self._plan_mode is None:
            from plan_mode import PlanMode
            self._plan_mode = PlanMode()
        return self._plan_mode

    @property
    def key_pool(self) -> KeyPool:
        return self._pool

    # -- Hauptmethode: run_agent_turn --
    # Portiert von Gemini CLI Turn.run() + agent loop

    def _send_strong(self, content):
        """Tool-loser Synthese-/Plan-Call bevorzugt auf dem staerksten Modell (gemini-2.5-pro),
        danach zurueck aufs Originalmodell. Nur an sicheren Grenzen aufrufen (tools off / nach
        reset_chat) — KEIN mid-turn-Switch (thought_signature-400). Graceful: pro erschoepft ->
        Originalmodell; nicht-Gemini oder SONU_STRONG_SYNTH=0 -> unveraendert via _send.
        """
        if (os.environ.get("SONU_STRONG_SYNTH", "1") == "0"
                or getattr(self, "provider", "gemini") != "gemini"
                or self.model_name == "gemini-2.5-pro"):
            return self._send(content)
        _orig = self.model_name
        try:
            self.set_model("gemini-2.5-pro")
        except Exception:
            return self._send(content)
        try:
            return self._send(content)
        except QuotaExhaustedException:
            # pro erschoepft -> auf Originalmodell weiter (propagiert nur, wenn auch das erschoepft)
            try:
                self.set_model(_orig)
            except Exception:
                pass
            return self._send(content)
        finally:
            if self.model_name != _orig:
                try:
                    self.set_model(_orig)
                except Exception:
                    pass

    def run_agent_turn(self, user_input: str, ui, max_steps: int = 20, final_prompt: str = None) -> str:
        """
        Fuehrt einen vollen Agenten-Turn durch:
        1. send_message
        2. Tool-Calls ausfuehren
        3. Ergebnis senden
        4. Wiederholen bis kein Tool-Call mehr
        Exakt wie Gemini CLI turn.ts, nur mit Key-Rotation bei 429.
        """
        import tools as _tools
        self.ui = ui


        # Unified Pool: Ensure we start with a healthy/available provider/model
        active_idx = self._find_active_unified_slot()
        if active_idx is None or (self.provider == "gemini" and self._pool.count() == 0) or (self.provider == "gemini" and not self._model_pool.is_cell_available(self._pool.active_index(), self.model_name)) or (self.provider != "gemini" and not self._model_pool.is_cell_available(0, self.model_name)):
            next_avail = self._find_next_available_unified_slot((active_idx + 1) if active_idx is not None else 0)
            if next_avail is not None:
                slot = self.UNIFIED_MODEL_POOL[next_avail]
                ui.show_error(f"Aktiver Slot {self.provider} ({self.model_name}) im Cooldown/nicht konfiguriert. Wechsel zu {slot['provider']} ({slot['model']})")
                ok, message = self.set_provider(slot["provider"])
                if not ok:
                    raise RuntimeError(message)
                self.set_model(slot["model"])
            else:
                ui.show_error("Alle Provider/Modelle im Unified Pool sind erschöpft oder nicht konfiguriert!")

        if getattr(self, "provider", "gemini") != "gemini":
            prov = self.provider
            if prov not in self.oa_agents:
                from openai_agent import OpenAICompatibleAgent
                self.oa_agents[prov] = OpenAICompatibleAgent(prov, self.model_name, self)
            agent = self.oa_agents[prov]
            agent.model = self.model_name
            agent._build_system_message()
            
            ui.update_status(f"{prov} · {self.model_name} verarbeitet...")
            try:
                res = agent.run_agent_turn(user_input, ui, max_steps)
                if res:
                    ui.stop_thinking()
                    ui.display_stream(self._text_as_stream(res))
                    self._last_streamed = True
                return res
            except Exception as e:
                err_str = str(e).lower()
                kind = "rate"
                if any(phrase in err_str for phrase in ("daily", "limit", "exhausted", "quota")):
                    kind = "daily"
                elif any(phrase in err_str for phrase in ("403", "forbidden", "unauthorized", "auth")):
                    kind = "auth"
                
                duration = 86400.0 * 30 if kind == "auth" else (65.0 if kind == "rate" else _seconds_until_pt_midnight())
                self._model_pool._store.mark_cell(0, self.model_name, kind, duration)
                return self._handle_unified_pool_fallback(user_input, ui, max_steps, final_prompt, e)



        # Local short-circuit: acknowledgements need no LLM call
        _ack_words = {"ok", "okay", "danke", "thanks", "super", "gut", "prima", "alright", "cool", "\U0001f44d", "thx", "ty"}
        if user_input.strip().lower() in _ack_words:
            _ack_resp = "Gerne! Noch etwas?"
            ui.stop_thinking()
            ui.display_stream(self._text_as_stream(_ack_resp))
            self._last_streamed = True
            return _ack_resp

        # Fast response cache for pure knowledge queries (no tool calls expected)
        # NUR bei frischer Konversation — mid-chat ist eine kontextlose Cache-Antwort falsch
        _cache_key = hashlib.sha1(user_input.strip().lower().encode("utf-8")).hexdigest()
        _fresh_convo = len(self.get_history()) <= 1
        if _fresh_convo and _cache_key in self._response_cache:
            _cached = self._response_cache[_cache_key]
            ui.stop_thinking()
            ui.display_stream(self._text_as_stream(_cached))
            self._last_streamed = True
            return _cached

        # Phase 5: Negative Cache Check
        if self._quota_diet:
            neg_reason = self._quota_diet.check_negative_cache(user_input)
            if neg_reason:
                ui.update_status("NEGATIVE CACHE HIT")
                return f"[Abgelehnt durch Quota-Diet]: {neg_reason}"

        # Kybernetischer Pre-Check: SwarmCache-Lookup vor LLM-Call
        try:
            import agent_integrator as _ai
            cached = _ai.pre_llm_call(user_input)
            if cached:
                ui.update_status("CACHE HIT")
                return cached
        except Exception:
            pass

        # Phase 5: Smart Task-Tier Routing
        if self._quota_diet:
            # Budget Warning
            warning = self._quota_diet.get_budget_warning()
            if warning:
                ui.show_agent_status(f"BUDGET: {warning}")

            # Cross-Agent Live-Budget-Guard (gemeinsam mit Claude/Antigravity)
            try:
                import sys as _s, os as _o
                _bgp = _o.path.join(_o.path.expanduser("~"), ".claude", "tools")
                if _bgp not in _s.path:
                    _s.path.insert(0, _bgp)
                import budget_guard as _bgm
                _bgs = _bgm.check()
                if _bgs["status"] in ("critical", "over"):
                    ui.show_agent_status(f"CROSS-AGENT-BUDGET {_bgs['status'].upper()}: {_bgs['used']//1000}k/{_bgs['limit']//1000}k heute")
            except Exception:
                pass

            if not getattr(self, "model_manually_set", False):
                suggested_model = self._quota_diet.route_task(user_input)
                if suggested_model != self.model_name:
                    ui.update_status(f"ROUTING -> {suggested_model}")
                    self.set_model(suggested_model, manual=False)

        # Tool-less mode for pure knowledge queries (saves ~500 tokens)
        try:
            from smart_router import SmartRouter as _SR
            self._tools_enabled = _SR().needs_tools(user_input)
        except Exception:
            self._tools_enabled = True
        if not self._tools_enabled:
            # Verlauf MUSS erhalten bleiben — sonst vergisst der Agent jeden vorherigen Turn
            self.reset_chat(history=self.get_history(), user_query=user_input)

        self._ensure_client()
        self._last_streamed = False
        cells = self._model_pool.available_cells()
        ui.update_status(f"{self.model_name} · k{self._pool.active_index()}/{self._pool.count()} · {cells} Zellen frei")

        # Lokales Wissen injizieren (kein API-Call — verbessert Antwortqualität)
        enriched_input = self._inject_local_knowledge(user_input)
        # Auto-Plan (opt-in SONU_AUTO_PLAN=1): bei komplexen Tasks Plan-zuerst erzwingen.
        # Kein Extra-LLM-Call — das via Routing gewaehlte staerkere Modell plant selbst.
        if os.environ.get("SONU_AUTO_PLAN", "0") == "1":
            try:
                from smart_router import SmartRouter as _SRP
                if _SRP().needs_moa(user_input):
                    enriched_input = (
                        "[PLANE ZUERST] Bevor du Tools aufrufst: skizziere in 3-6 nummerierten "
                        "Schritten deinen Plan, dann fuehre ihn vollstaendig aus und verifiziere am Ende.\n\n"
                        "Aufgabe:\n" + enriched_input
                    )
                    ui.update_status("Auto-Plan: komplexe Aufgabe -> Plan-zuerst")
            except Exception:
                pass
        try:
            resp = self._send(enriched_input)
        except QuotaExhaustedException as e:
            return self._handle_unified_pool_fallback(user_input, ui, max_steps, final_prompt, e)


        collected_text = []
        full_collected_text = []
        original_model = self.model_name
        delegated_to_worker = False

        # Smart Convergence: misst Fortschritt (Stopword / Result-Stagnation /
        # Call-Oszillation) statt nur exakte Duplikate. Fenster-basiert, daher
        # Re-Read nach Write wieder erlaubt. max_steps bleibt unten Hard-Ceiling.
        _conv_det = None
        try:
            from convergence_detector import ConvergenceDetector
            _conv_det = ConvergenceDetector(window=3, max_repeats=2)
        except (ImportError, Exception):
            # Fallback if convergence_detector is missing or broken
            pass

        # Loop-Guard (additiv): Warn-Direktive bei 2. identischem Call in Folge,
        # Abbruch bei 3 identischen in den letzten 5. Env-Flag SONU_LOOP_GUARD
        # (default AN, "0" deaktiviert). Darf den Loop NIEMALS crashen.
        _loop_guard = None
        if os.environ.get("SONU_LOOP_GUARD", "1") != "0":
            try:
                from loop_guard import LoopGuard as _LoopGuard
                _loop_guard = _LoopGuard()
            except Exception:
                _loop_guard = None

        # Reflection (additiv, opt-out via SONU_REFLECT=0): bei Konvergenz EIN
        # Selbst-Korrektur-Versuch statt sofortigem Turn-Ende. _reflect_used begrenzt auf 1x/Turn.
        _reflect_on = os.environ.get("SONU_REFLECT", "1") != "0"
        _reflect_used = False
        _parallel_on = os.environ.get("SONU_PARALLEL_TOOLS", "0") == "1"
        _goal_anchor_on = os.environ.get("SONU_GOAL_ANCHOR", "1") != "0"
        _progress = []  # Working-Memory: kompakte Spur ausgefuehrter Tool-Calls (gegen Such-Drift/Wiederholung)
        try:
            _tools._SCRATCHPAD.clear()  # remember()-Notizen pro Task frisch
        except Exception:
            pass

        for step in range(max_steps):
            if step == 10:
                ui.show_agent_status('[WARNUNG] 10 Steps erreicht - pruefe auf Loop-Muster (convergence_detector aktiv)')
            # Text aus dieser Response sammeln
            t = self._text(resp)
            if t:
                collected_text.append(t)
                full_collected_text.append(t)

            fcs = self._extract_function_calls(resp)

            if not fcs:
                # Kein Tool-Call mehr → fertig
                if delegated_to_worker and original_model != self.model_name:
                    ui.update_status(f"<- Synthese & Review via {original_model}...")
                    self._tools_enabled = False
                    self.set_model(original_model)
                    resp = self._send("Die Aufgaben wurden erfolgreich ausgeführt. Bitte gib eine elegante und detaillierte Zusammenfassung der Änderungen und Ergebnisse für den Benutzer aus.")
                    final_text = self._text(resp)
                    if not final_text.strip():
                        final_text = "\n".join(full_collected_text) if full_collected_text else "Aktivitäten erfolgreich abgeschlossen."
                    self._tools_enabled = True
                else:
                    final_text = "\n".join(full_collected_text) if full_collected_text else ""
                # Token-Logging erfolgt jetzt real pro _send-Call via _log_real_usage (usage_metadata).
                # Cache pure-knowledge responses (step==0 means no tools were called)
                if final_text and step == 0:
                    if _cache_key not in self._response_cache:
                        if len(self._cache_order) >= self._cache_max:
                            evict = self._cache_order.pop(0)
                            self._response_cache.pop(evict, None)
                        self._response_cache[_cache_key] = final_text
                        self._cache_order.append(_cache_key)
                        try:
                            os.makedirs(os.path.dirname(self._cache_file), exist_ok=True)
                            with open(self._cache_file, "w", encoding="utf-8") as _cf:
                                json.dump({"cache": self._response_cache, "order": self._cache_order}, _cf)
                        except Exception:
                            pass
                if final_text:
                    ui.stop_thinking()
                    ui.display_stream(self._text_as_stream(final_text))
                    self._last_streamed = True
                return final_text

            # Zwischen-Text anzeigen
            if t:
                ui.show_agent_status(t)
                collected_text.clear()  # wird schon angezeigt, nicht doppelt ausgeben

            # Mid-turn delegation disabled to prevent 400 INVALID_ARGUMENT thought_signature errors
            # (Gemini API requires the same model instance to resolve its own thought signatures).
            pass

            # Tools ausfuehren
            response_parts = []
            _seen_calls = set()
            _lg_abort = None
            _lg_nudge = None
            _last_tool_name = None
            _last_tool_result = None
            if _loop_guard is not None:
                try:
                    _lg_nudge = _loop_guard.observe_text(t)
                except Exception:
                    _lg_nudge = None

            # Parallele read-only Tool-Calls (opt-in SONU_PARALLEL_TOOLS=1, default AUS + graceful):
            # nur is_safe (Reads, kein Confirm) eines Steps vorab parallel dispatchen; die gesamte
            # Instrumentierung unten (post_tool/loop_guard/dedup/Reihenfolge) bleibt sequenziell.
            _parallel_results = {}
            if _parallel_on:
                try:
                    _seen_pp = set()
                    _safe_fcs = []
                    for _fc in fcs:
                        _sig = (_fc.name, str(sorted(dict(_fc.args).items()) if _fc.args else []))
                        if _sig in _seen_pp:
                            continue
                        _seen_pp.add(_sig)
                        if _tools.is_safe(_fc.name):
                            _decision = _tools.permission_decision(
                                _fc.name,
                                dict(_fc.args) if _fc.args else {},
                                yolo=self._yolo,
                            )
                            if _decision == "allow":
                                _safe_fcs.append((_sig, _fc))
                    if len(_safe_fcs) >= 2:
                        from concurrent.futures import ThreadPoolExecutor

                        def _pre_dispatch(_fc):
                            _n = _fc.name
                            _a = dict(_fc.args) if _fc.args else {}
                            try:
                                import agent_integrator as _ai2
                                _ea = _ai2.pre_tool(_n, _a)
                            except Exception:
                                _ea = _a
                            return _tools.dispatch(_n, _ea)

                        with ThreadPoolExecutor(max_workers=min(4, len(_safe_fcs))) as _ex:
                            _futs = {_sig: _ex.submit(_pre_dispatch, _fc) for _sig, _fc in _safe_fcs}
                            for _sig, _ft in _futs.items():
                                try:
                                    _parallel_results[_sig] = _ft.result()
                                except Exception:
                                    pass  # dieser Call faellt unten auf sequenziell zurueck
                        if _parallel_results:
                            ui.show_agent_status(f"[Parallel] {len(_parallel_results)} read-only Tool-Calls gleichzeitig ausgefuehrt.")
                except Exception:
                    _parallel_results = {}

            for fc in fcs:
                call_sig = (fc.name, str(sorted(dict(fc.args).items()) if fc.args else []))
                if call_sig in _seen_calls:
                    _last_tool_name = fc.name
                    _last_tool_result = "duplicate call skipped"
                    response_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"result": "duplicate call skipped"},
                        )
                    )
                    continue
                else:
                    _seen_calls.add(call_sig)

                name = fc.name
                args = dict(fc.args) if fc.args else {}
                self._tool_call_count += 1  # Feature 16: count tool calls

                ui.show_tool_call(name, args)

                # Pre-Tool: Graph-Kontext + enriched args
                try:
                    import agent_integrator as _ai
                    enriched_args = _ai.pre_tool(name, args)
                except Exception:
                    enriched_args = args

                # Parallel vorab berechnet? (opt-in) -> Dispatch ueberspringen, Rest bleibt sequenziell.
                _precomp = _parallel_results.get(call_sig)
                if _precomp is not None:
                    result = _precomp
                else:
                    # Centralize the decision here so static denies still hold
                    # in YOLO mode and normal interactive confirmation remains
                    # unchanged for unsafe tools.
                    decision = _tools.permission_decision(
                        name, enriched_args, yolo=self._yolo
                    )

                    if decision == "deny":
                        result = "[Abgelehnt durch Sonu-Sicherheitsrichtlinie]"
                    elif decision == "ask":
                        answer = ui.confirm_action(name, args)
                        result = _tools.dispatch(name, enriched_args) if answer else "[Abgelehnt vom Nutzer]"
                    else:
                        result = _tools.dispatch(name, enriched_args)

                # Post-Tool: Linter + Telemetry-Slicing
                try:
                    result = _ai.post_tool(name, args, str(result))
                except Exception:
                    pass

                ui.show_tool_result(name, result)

                # Loop-Guard: Warn-Direktive ins Tool-Result injizieren bzw.
                # Abbruch-Signal merken (darf den Loop NIEMALS crashen).
                if _loop_guard is not None:
                    try:
                        _lg_action, _lg_msg = _loop_guard.observe_call(name, args, str(result))
                        if _lg_action == "warn":
                            result = "{}\n\n{}".format(result, _lg_msg)
                            ui.show_agent_status("[Loop-Guard] Identischer Call wiederholt — Warn-Direktive injiziert.")
                        elif _lg_action == "abort":
                            _lg_abort = _lg_msg
                        if _lg_nudge:
                            result = "{}\n\n{}".format(result, _lg_nudge)
                            _lg_nudge = None
                    except Exception:
                        pass

                _last_tool_name = name
                _last_tool_result = str(result)
                try:
                    _pa = ", ".join(str(v)[:40] for v in (args or {}).values())
                    _progress.append(f"{name}({_pa})")
                except Exception:
                    _progress.append(name)
                response_parts.append(
                    types.Part.from_function_response(
                        name=name,
                        response={"result": str(result)},
                    )
                )

                if _lg_abort:
                    break

            # --- Loop-Guard Abbruch: sauber beenden statt bis max_steps zu brennen ---
            if _lg_abort:
                try:
                    ui.show_agent_status("[Loop-Guard] {}".format(_lg_abort))
                except Exception:
                    pass
                final_text = "\n".join(full_collected_text) if full_collected_text else ""
                _lg_note = "[Abbruch durch Loop-Guard] {}".format(_lg_abort)
                final_text = "{}\n\n{}".format(final_text, _lg_note) if final_text.strip() else _lg_note
                ui.stop_thinking()
                ui.display_stream(self._text_as_stream(final_text))
                self._last_streamed = True
                return final_text

            # --- Smart Convergence Check (vor dem naechsten API-Call) ---
            # _conv_det kann None sein (convergence_detector.py fehlt im Checkout)
            # -> nie crashen, Loop laeuft dann bis max_steps weiter (Never-Stop).
            if _conv_det is not None:
                try:
                    _converged, _why = _conv_det.observe(fcs, response_parts, t)
                except Exception:
                    _converged, _why = False, ""
            else:
                _converged, _why = False, ""
            if _converged:
                # Reflection-Retry (opt-out SONU_REFLECT=0): EIN Selbst-Korrektur-Versuch vor dem Ende.
                # Nutzt denselben sicheren Mechanismus wie der Loop-Guard: Direktive ans letzte
                # Tool-Result anhaengen + response_parts senden (kein thought_signature-Risiko).
                if _reflect_on and not _reflect_used and _last_tool_result is not None and response_parts:
                    _reflect_used = True
                    _refl = (
                        "[SELBST-KORREKTUR] Fortschritt stockt (Grund: {r}). "
                        "1) Ist die Aufgabe WIRKLICH erledigt? Wenn ja, gib JETZT die finale Antwort ohne weiteren Tool-Call. "
                        "2) Falls nein: wiederhole NICHT denselben Call — diagnostiziere die Ursache "
                        "(falsches Tool/Argument/Pfad? fehlende Info?) und nimm einen KONKRET anderen Ansatz. "
                        "Sag in einem Satz, was du jetzt anders machst."
                    ).format(r=_why or "Stagnation")
                    try:
                        response_parts[-1] = types.Part.from_function_response(
                            name=_last_tool_name,
                            response={"result": "{}\n\n{}".format(_last_tool_result, _refl)},
                        )
                        try:
                            from convergence_detector import ConvergenceDetector as _CD
                            _conv_det = _CD(window=3, max_repeats=2)
                        except Exception:
                            pass
                        ui.show_agent_status(f'[Reflection] Konvergenz ({_why}) — ein Selbst-Korrektur-Versuch.')
                        resp = self._send(response_parts)
                        continue
                    except QuotaExhaustedException as e:
                        return self._handle_unified_pool_fallback(user_input, ui, max_steps, final_prompt, e)
                    except Exception:
                        # Reflection darf den Loop niemals brechen -> normale Konvergenz-Beendigung
                        pass
                ui.show_agent_status(f'[Convergence: {_why}] Turn sauber beendet (statt max_steps).')
                final_text = "\n".join(full_collected_text) if full_collected_text else ""
                
                # Wenn wir keine oder zu kurze Ergebnisse haben, zwinge einen finalen Tool-losen Turn auf Basis der History
                if final_prompt is not None and len(final_text.strip()) < 1000:
                    try:
                        ui.update_status("Generiere finalen Bericht aus Historie...")
                        old_tools = getattr(self, '_tools_enabled', True)
                        self._tools_enabled = False
                        try:
                            resp = self._send_strong(final_prompt)
                        except QuotaExhaustedException as e:
                            return self._handle_gemini_exhausted_fallback(user_input, ui, max_steps, final_prompt, e)
                        final_text = self._text(resp)

                        self._tools_enabled = old_tools
                        if old_tools:
                            self.reset_chat(history=self.get_history())
                    except Exception as e:
                        ui.show_error(f"Fehler bei finaler Bericht-Generierung: {e}")
                
                if not final_text.strip():
                    final_text = "\n".join(full_collected_text) if full_collected_text else (self._text(resp) or "")
                
                # (Token-Logging real per _send via _log_real_usage)
                if final_text:
                    ui.stop_thinking()
                    ui.display_stream(self._text_as_stream(final_text))
                    self._last_streamed = True
                return final_text

            # Goal-Anchor (SONU_GOAL_ANCHOR, default an): alle 4 Steps das urspruengliche Ziel
            # re-injizieren, damit der Agent ueber viele Tool-Calls/History-Trimming nicht
            # "vergisst, was er sucht". Gleicher sicherer Mechanismus wie Reflection/LoopGuard.
            if (_goal_anchor_on and response_parts and _last_tool_result is not None
                    and step > 0 and step % 4 == 0):
                _goal = " ".join((user_input or "").split())
                if _goal:
                    _done = " | ".join(_progress[-6:]) or "(noch nichts)"
                    try:
                        _notes = " · ".join((_tools._SCRATCHPAD or [])[-5:])
                    except Exception:
                        _notes = ""
                    _nx = f' Gemerkte Notizen: {_notes}.' if _notes else ''
                    _anchor = ('[ZIEL-ANKER] Urspruengliche Aufgabe: "{}". Bereits ausgefuehrt: {}.{} '
                               'Wiederhole keinen dieser Calls. Bist du noch auf Kurs? Liegt die noetige '
                               'Info bereits vor, gib JETZT die finale Antwort statt weiterzusuchen.').format(_goal[:200], _done, _nx)
                    try:
                        response_parts[-1] = types.Part.from_function_response(
                            name=_last_tool_name,
                            response={"result": "{}\n\n{}".format(_last_tool_result, _anchor)},
                        )
                    except Exception:
                        pass

            ui.update_status(f"{self.model_name} · k{self._pool.active_index()}/{self._pool.count()} verarbeitet...")
            try:
                resp = self._send(response_parts)
            except QuotaExhaustedException as e:
                return self._handle_unified_pool_fallback(user_input, ui, max_steps, final_prompt, e)


        _fallback_text = '\n'.join(full_collected_text) if full_collected_text else ''
        final = self._text(resp) or _fallback_text
        
        # Falls unvollständig oder leer, versuche einen finalen Turn ohne Tools
        if (not final.strip()) or (final_prompt is not None and len(final.strip()) < 1000):
            try:
                ui.update_status("Max Steps erreicht. Generiere finalen Bericht...")
                old_tools = getattr(self, '_tools_enabled', True)
                self._tools_enabled = False
                self.reset_chat(history=self.get_history())
                try:
                    resp = self._send_strong(
                        final_prompt or "Bitte erstelle jetzt eine abschließende Antwort basierend auf der Historie."
                    )
                except QuotaExhaustedException as e:
                    return self._handle_unified_pool_fallback(user_input, ui, max_steps, final_prompt, e)

                final = self._text(resp)
                self._tools_enabled = old_tools
                if old_tools:
                    self.reset_chat(history=self.get_history())
            except Exception:
                pass
                
        if not final.strip():
            final = f'[Unvollstaendig: max_steps={max_steps} erreicht ohne Convergence-Signal — Task war moeglicherweise zu komplex oder brauchte mehr Schritte]'

        # Speichere letzten Task fuer --resume (ueberschreibt bei jedem neuen Task)
        try:
            import json as _jsc, os as _osc
            _ltp = _osc.path.join(_osc.path.dirname(_osc.path.abspath(__file__)), ".sonu_last_task.json")
            with open(_ltp, "w", encoding="utf-8") as _lf:
                _jsc.dump({"task": user_input, "step": step, "ts": __import__("datetime").datetime.now().isoformat()}, _lf)
        except Exception:
            pass

        # Post-LLM: Cache Store + Telemetry-Slicing auf finalem Text
        try:
            import agent_integrator as _ai
            _ai.post_llm_call(user_input, final)
        except Exception:
            pass

        if final:
            ui.stop_thinking()
            ui.display_stream(self._text_as_stream(final))
            self._last_streamed = True
        return final

    def _handle_unified_pool_fallback(self, user_input: str, ui, max_steps: int, final_prompt: str, exception: Exception) -> str:
        active_idx = self._find_active_unified_slot()
        start = (active_idx + 1) if active_idx is not None else 0
        
        next_idx = self._find_next_available_unified_slot(start)
        if next_idx is not None:
            slot = self.UNIFIED_MODEL_POOL[next_idx]
            ui.show_error(f"Fallback im Unified Pool: Wechsel von {self.provider} ({self.model_name}) auf {slot['provider']} ({slot['model']})...")
            ok, message = self.set_provider(slot["provider"])
            if not ok:
                self._model_pool._store.mark_cell(0, slot["model"], "auth", 300.0)
                return self._handle_unified_pool_fallback(
                    user_input, ui, max_steps, final_prompt, RuntimeError(message)
                )
            self.set_model(slot["model"])
            return self.run_agent_turn(user_input, ui, max_steps, final_prompt)
        if self._yolo:
            # Never-Stop (autonom): nicht crashen, wenn ALLE Provider/Keys im
            # Cooldown sind. Teil-Ergebnis-Hinweis zurueckgeben -> der Runner
            # bleibt am Leben und nimmt den naechsten Schritt/Task.
            try:
                ui.show_error(f"[Never-Stop] Alle Provider/Keys erschoepft ({exception}). Turn mit Teil-Ergebnis beendet, Loop laeuft weiter.")
            except Exception:
                pass
            return ("[Never-Stop] Alle Keys/Provider momentan im Cooldown — kein "
                    "vollstaendiges Ergebnis fuer diesen Turn. Loop bleibt aktiv.")
        raise exception



    def active_key_num_str(self) -> str:
        """Gibt RPM-Auslastung des aktiven Keys als String zurück (für UI)."""
        # Falls _pool_rpm existiert, sonst 0
        try:
            rpm = self._pool._store.get_rpm(self._pool.active_index())
        except Exception:
            rpm = 0
        return f"{rpm}rpm"

    def set_provider(self, name):
        """Wechselt den LLM-Provider (Gemini, Groq, etc.)."""
        import providers
        prov_info = providers.get_provider(name)
        if not prov_info:
            return False, f"Unbekannter Provider: {name}"

        env_var = prov_info["env_var"]
        if env_var is not None and not os.getenv(env_var):
            return False, f"Kein API Key gefunden fuer {name}. Setze {env_var} in .env"

        old_provider = getattr(self, "provider", "gemini")
        old_model = self.model_name
        old_history = self.get_history()
        old_openai_messages = []
        if old_provider != "gemini" and old_provider in self.oa_agents:
            old_openai_messages = list(self.oa_agents[old_provider].messages)

        if prov_info["kind"] == "openai":
            if name not in self.oa_agents:
                try:
                    from openai_agent import OpenAICompatibleAgent
                    self.oa_agents[name] = OpenAICompatibleAgent(
                        name, prov_info["default_model"], self
                    )
                except Exception as e:
                    return False, f"Fehler beim Initialisieren von {name}: {e}"

            if old_provider == "gemini" and old_history:
                try:
                    self.oa_agents[name].sync_history(old_history)
                except Exception:
                    pass
            elif old_provider != "gemini" and old_provider != name and old_openai_messages:
                self.oa_agents[name].sync_openai_history(old_openai_messages)

            self.provider = name
            self.model_name = prov_info["default_model"]
            self.oa_agents[name].model = self.model_name
            self.oa_agents[name]._build_system_message()

        elif prov_info["kind"] == "gemini":
            gemini_history = []
            if old_provider != "gemini" and old_provider in self.oa_agents:
                openai_messages = self.oa_agents[old_provider].messages
                from google.genai import types as gtypes
                for msg in openai_messages:
                    if msg["role"] == "system":
                        continue
                    role = "user" if msg["role"] == "user" else "model"
                    content = msg.get("content") or ""
                    gemini_history.append(
                        gtypes.Content(
                            role=role,
                            parts=[gtypes.Part.from_text(text=str(content))]
                        )
                    )

            try:
                self.provider = name
                self.model_name = prov_info["default_model"]
                self._client = None
                self._chat = None
                self._current_key_index = -1
                self._ensure_client()
                self.reset_chat(history=gemini_history or old_history)
            except Exception as e:
                self.provider = old_provider
                self.model_name = old_model
                return False, f"Fehler beim Initialisieren von {name}: {e}"

        self._model_pool = ModelKeyPool(self._pool, self.model_name)
        return True, f"Provider gewechselt zu {name}. Standardmodell: {self.model_name}"


    def _rebuild_preserving_history(self):
        """Baut den Chat neu auf und behält die History bei (z.B. nach Skill-Wechsel)."""
        if self.provider != "gemini":
            agent = self.oa_agents.get(self.provider)
            if agent is not None:
                agent._build_system_message()
            return
        hist = self.get_history()
        self.reset_chat(history=hist)

    def set_skill(self, name):
        """Aktiviert/deaktiviert einen Skill und baut den Prompt neu auf."""
        if name in (None, "", "none", "clear", "off", "aus", "deactivate"):
            self.skills_mgr.deactivate_skill()
            self._rebuild_preserving_history()
            return True, "Skill deaktiviert. Zurueck zum Baseline-Modus."
        try:
            self.skills_mgr.activate_skill(name)
            self._rebuild_preserving_history()
            return True, f"Skill '{name}' aktiviert."
        except Exception as e:
            avail = ", ".join(self.skills_mgr.list_skills()) or "(keine)"
            return False, f"Skill '{name}' nicht gefunden. Verfuegbar: {avail}"

    def _skill_tool(self):
        """Zusatz-Tool, mit dem der Agent selbst ein Skill-Profil aktivieren kann."""
        names = self.skills_mgr.list_skills()
        desc = (
            "Aktiviert ein Experten-Skill-Profil, das deinen Fokus, deine Methodik und deinen Ton umstellt. "
            "Mit name='off' deaktivierst du das aktive Skill. Verfuegbare Skills: "
            + (", ".join(names) if names else "(keine)")
        )
        return types.Tool(function_declarations=[types.FunctionDeclaration(
            name="activate_skill",
            description=desc,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"name": types.Schema(type=types.Type.STRING, description="Name des zu aktivierenden Skills, oder 'off' zum Deaktivieren.")},
                required=["name"],
            ),
        )])

    # -- Chat-Verwaltung --

    def _get_git_context(self) -> str:
        """Gibt aktuellen Git-Kontext zurück: Branch, staged/unstaged changes, letzte Commits."""
        try:
            import subprocess
            def _git(cmd):
                r = subprocess.run(["git"] + cmd, capture_output=True, text=True, timeout=5,
                                   cwd=os.getcwd())
                return r.stdout.strip() if r.returncode == 0 else ""

            branch = _git(["rev-parse", "--abbrev-ref", "HEAD"])
            if not branch:
                return ""
            # Nur getrackte Änderungen, keine untracked Files (kann hunderte sein)
            status = _git(["status", "--short", "--untracked-files=no"])
            log = _git(["log", "--oneline", "-3"])

            parts = [f"Branch: {branch}"]
            if status:
                lines = status.splitlines()[:15]
                parts.append("Geändert:\n" + "\n".join(lines))
            if log:
                parts.append(f"Letzte Commits:\n{log}")
            return "\n".join(parts)
        except Exception:
            return ""

    def reset_chat(self, history=None, user_query: str = ""):
        """Startet einen neuen Chat (z.B. nach /clear)."""
        self._chat = None
        self._ensure_client()
        import tools as _tools
        
        active_instruction = SYSTEM_INSTRUCTION
        if user_query:
            active_instruction = prune_system_instruction(SYSTEM_INSTRUCTION, user_query)

        delegated_job = os.getenv("SONU_DELEGATED_JOB") == "1"
        if not delegated_job:
            # 1. 4-Level Gedaechtnis abrufen
            try:
                mem_context = self.memory_mgr.load_memory(os.getcwd())
                if mem_context:
                    active_instruction += f"\n\n=== ERMITTELTER SYSTEMKONTEXT (4-EBENEN-GEDÄCHTNIS) ===\n{mem_context}"
            except Exception:
                pass

            # 2. Git-Kontext
            try:
                git_context = self._get_git_context()
                if git_context:
                    active_instruction += f"\n\n=== GIT WORKSPACE ===\n{git_context}"
            except Exception:
                pass

            # 3. Todo-Liste
            try:
                todo_context = self.todo_mgr.format_for_prompt()
                if todo_context:
                    active_instruction += f"\n\n{todo_context}"
            except Exception:
                pass

            # 4. Aktiven Skill ins System-Prompt injizieren
            try:
                skill_name = self.skills_mgr.active_skill
                if skill_name:
                    skill_text = self.skills_mgr.activate_skill(skill_name)
                    if skill_text:
                        active_instruction += f"\n\n---\n## AKTIVER EXPERTEN-SKILL: {skill_name}\n{skill_text}"
            except Exception:
                pass

            # 5. Feature 4: inject pinned note if present
            try:
                import os as _pin_os
                _pin_path = _pin_os.path.expanduser("~/.sonu/pin.txt")
                if _pin_os.path.exists(_pin_path):
                    with open(_pin_path, encoding="utf-8") as _pf:
                        _pin_content = _pf.read().strip()
                    if _pin_content:
                        active_instruction += f"\n\n[GEPINNTE NOTIZ]: {_pin_content}"
            except Exception:
                pass

        # Privacy: Namen aus dem System-Prompt scrubben (Pfade NICHT -> sonst falsche Shell-Cmds)
        try:
            active_instruction = self._scrub_sensitive_data(active_instruction, scrub_paths=False)
        except Exception:
            pass

        # Plan-Mode Addon
        if not delegated_job:
            try:
                if self.plan_mode.active:
                    active_instruction += f"\n\n{self.plan_mode.get_system_addon()}"
            except Exception:
                pass

        _use_tools = getattr(self, '_tools_enabled', True)
        _tool_objs = [_tools.get_tool_object()] if _use_tools else []

        # Delegated jobs use only the explicit tool allowlist.
        if not delegated_job:
            _tool_objs.append(self._skill_tool())

        # Opt-in: Gemini Context-Caching fuer den statischen System-Prompt (90% guenstigere
        # cached Input-Tokens). Default AUS; jede Stoerung faellt sauber auf inline zurueck.
        if os.getenv("SONU_CONTEXT_CACHE") == "1":
            try:
                _cc = self._get_cached_content(active_instruction, _tool_objs)
                if _cc:
                    _cc_config_args = {
                        "cached_content": _cc,
                        "temperature": getattr(self, '_temperature', 0.0),
                    }
                    if getattr(self, "response_schema", None) is not None:
                        _cc_config_args["response_schema"] = self.response_schema
                    if getattr(self, "response_mime_type", None) is not None:
                        _cc_config_args["response_mime_type"] = self.response_mime_type
                    self._chat = self._client.chats.create(
                        model=self.model_name,
                        config=types.GenerateContentConfig(**_cc_config_args),
                        history=history or [],
                    )
                    return
            except Exception:
                pass  # -> inline-Fallback unten

        _config_args = {
            "system_instruction": active_instruction,
            "tools": _tool_objs,
            "temperature": getattr(self, '_temperature', 0.0),
        }
        if getattr(self, "response_schema", None) is not None:
            _config_args["response_schema"] = self.response_schema
        if getattr(self, "response_mime_type", None) is not None:
            _config_args["response_mime_type"] = self.response_mime_type

        self._chat = self._client.chats.create(
            model=self.model_name,
            config=types.GenerateContentConfig(**_config_args),
            history=history or [],
        )

    def get_history(self):
        if self._chat is None:
            return []
        try:
            return self._chat.get_history()
        except Exception:
            return []

    def set_model(self, model_name: str, manual: bool = False):
        """Wechselt das Modell und erstellt einen neuen Chat mit der alten History."""
        if manual:
            self.model_manually_set = True
        target_provider = self.provider
        for slot in self.UNIFIED_MODEL_POOL:
            if slot["model"] == model_name:
                target_provider = slot["provider"]
                break

        if target_provider != self.provider:
            ok, message = self.set_provider(target_provider)
            if not ok:
                raise RuntimeError(message)

        if target_provider != "gemini":
            agent = self.oa_agents.get(target_provider)
            if agent is None:
                from openai_agent import OpenAICompatibleAgent
                agent = OpenAICompatibleAgent(target_provider, model_name, self)
                self.oa_agents[target_provider] = agent
            self.provider = target_provider
            self.model_name = model_name
            self._model_pool = ModelKeyPool(self._pool, model_name)
            agent.model = model_name
            agent._build_system_message()
            return

        old_history = self.get_history()
        self.provider = "gemini"
        self.model_name = model_name
        self._model_pool = ModelKeyPool(self._pool, model_name)
        self._client = None
        self._chat = None
        self._current_key_index = -1
        self._ensure_client()
        self.reset_chat(history=old_history)

    # -- Internes --

    def _load_keys(self, base_dir: str) -> list[str]:
        # Eine einzige Lade-Reihenfolge fuer CLI + Daemon + key_status (cooldown_store),
        # damit alle drei Prozesse dieselbe Key-MENGE sehen und Cooldowns (per
        # Fingerprint) konsistent zuordnen.
        return load_keys_for_pool(base_dir)

    def list_available_models(self) -> list[str]:
        """Gibt Liste der unterstützten Gemini-Modelle zurück."""
        return self.MODEL_CHAIN

    def save_session(self, session_turns: list):
        """Speichert die aktuelle Session im 4-Level-Gedächtnis (Global Learning)."""
        try:
            self.memory_mgr.save_session_learnings(session_turns)
        except Exception:
            pass

    def get_key_pool_status(self) -> dict:
        """Gibt detaillierten Status des Key-Pools zurück."""
        self._pool.refresh()
        return {
            "total": self._pool.count(),
            "available": self._pool.available_count(),
            "active_index": self._pool.active_index(),
            "details": self._pool.status_lines()
        }

    def _load_shared_cooldowns(self) -> dict:
        """Kompat-Sicht fuer /rotator status: {anzeige_label: until_ts} der aktiven
        Key-Cooldowns. Gibt nie Key-Material aus (nur ...letzte-6 + kind)."""
        try:
            self._pool.refresh()
        except Exception:
            return {}
        now = time.time()
        out = {}
        for i, key in enumerate(self._pool.keys):
            e = self._pool._store.key_entry(i)
            if e and (e.get("kind") == "auth" or e.get("until", 0) > now):
                out[f"...{key[-6:]} ({e.get('kind')})"] = e.get("until", now)
        return out

    _KB_TRIGGERS = re.compile(
        r"\b(wie|was|warum|erkl|explain|describe|what|why|how|"
        r"pid|regler|kalman|lqr|foc|can.bus|kinematik|"
        r"hft|orderbook|arbitrage|market.making|"
        r"reinforcement|reward|policy|dqn|ppo|sac)\b",
        re.IGNORECASE
    )

    def _inject_local_knowledge(self, user_input: str) -> str:
        """Sucht lokal nach relevantem Wissen und injiziert es in den Input (kein API-Call)."""
        if not self._KB_TRIGGERS.search(user_input):
            return user_input
        try:
            from knowledge_search import get_kb
            results = get_kb().search(user_input, top_k=2)
            if not results or results[0]["score"] < 0.5:
                return user_input
            snippets = "\n\n".join(
                f"[{r['file']}]\n{r['snippet']}" for r in results
            )
            return (
                f"{user_input}\n\n"
                f"[LOKALES WISSEN — zur Kontextanreicherung, kein API-Call]\n{snippets}"
            )
        except Exception:
            return user_input

    def _ensure_client(self):
        """Erstellt SDK-Client fuer den aktiven Key, falls noetig."""
        idx = self._pool.active_index()
        if self._client is not None and idx == self._current_key_index:
            return

        key = self._pool.active_key()
        if not key:
            raise QuotaExhaustedException(self.model_name, 0)

        from google import genai as _genai
        from google.genai import types as _types
        self._client = _genai.Client(
            api_key=key,
            http_options=_types.HttpOptions(timeout=60000) # 60 Sekunden Request-Timeout
        )
        self._current_key_index = idx
        self._chat = None  # Chat gehoert zum alten Key

    def _sanitize_history(self):
        """Repariert eine durch den Gemini-400-Turn-Bug korrupte Chat-History:
        strippt thought_signature-Reste (dokumentierte 400-Ursache) und leere
        Parts, baut den Chat neu auf. Letzte Rettung: harter Reset. Darf NIE
        crashen — wird mitten im _send-Retry aufgerufen."""
        try:
            hist = self.get_history()
        except Exception:
            hist = None
        if not hist:
            try:
                self.reset_chat()
            except Exception:
                pass
            return
        cleaned = []
        for h in hist:
            try:
                parts = []
                for p in (getattr(h, "parts", None) or []):
                    if getattr(p, "thought_signature", None):
                        try:
                            p.thought_signature = None
                        except Exception:
                            pass
                    if (getattr(p, "text", None) or getattr(p, "function_call", None)
                            or getattr(p, "function_response", None)):
                        parts.append(p)
                if parts:
                    try:
                        h.parts = parts
                    except Exception:
                        pass
                    cleaned.append(h)
            except Exception:
                continue
        try:
            self.reset_chat(history=cleaned or None)
        except Exception:
            try:
                self.reset_chat()
            except Exception:
                pass

    def _send(self, message) -> object:
        """
        Sendet eine Nachricht mit:
        - Key-Rotation bei 429/daily-quota (Sonu-spezifisch)
        - Exponential Backoff bei 5xx/rate-limit (wie Gemini CLI retry.ts)
        - Auth-Fehler → Key permanent deaktivieren, weiter mit naechstem
        """
        if self._chat is None:
            user_query = message if isinstance(message, str) else ""
            self.reset_chat(user_query=user_query)
        else:
            # Trim/Compress history to save context and quota
            try:
                hist = self._chat.get_history()
                if len(hist) > 30:
                    try:
                        from context_compressor import compress_gemini_history
                        new_hist = compress_gemini_history(hist, self.model_name, self._client)
                        self.reset_chat(history=new_hist)
                        hist = new_hist
                    except Exception:
                        pass

                if len(hist) > 60:
                    # Hysterese: fallback hard trim
                    self.reset_chat(history=hist[:1] + hist[-39:])
            except Exception:
                pass

        # Aeussere Schleife: Keys durchprobieren
        keys_tried = 0
        rotated_manually = False
        loop_count = 0
        wait_started = None
        while keys_tried < self._pool.count():
            loop_count += 1
            if loop_count > 50:
                break
            if not rotated_manually:
                keys_tried += 1
            else:
                # manuell gesetzte Zelle wird jetzt versucht -> mitzaehlen (sonst Undercount)
                rotated_manually = False
                keys_tried += 1

            # Innere Schleife: Backoff-Versuche pro Key (wie Gemini CLI)
            for attempt, delay_s in enumerate([0] + self.BACKOFF):
                if delay_s > 0:
                    time.sleep(delay_s)
                try:
                    if hasattr(self, "ui") and self.ui:
                        with self.ui.show_spinner(f"Warte auf {self.provider} ({self.model_name})..."):
                            resp = self._chat.send_message(message)
                    else:
                        resp = self._chat.send_message(message)
                    self._log_real_usage(resp)
                    self._model_pool.record_success(self._pool.active_index())
                    return resp

                except Exception as e:
                    err = str(e)
                    kind = _classify_error(err)

                    if kind == "auth":
                        # Key permanent kaputt — direkt weiter zum naechsten
                        self._pool.mark_auth_failed(self._pool.active_index())
                        break  # aus Backoff-Schleife, rotate

                    if kind == "daily":
                        # Tages-Quota voll — Zelle (key, model) bis PT-Mitternacht sperren
                        self._model_pool.record_failure(self._pool.active_index(), "daily")
                        self._model_pool.mark_cell_daily_exhausted(self._pool.active_index())
                        # Nächste freie Zelle suchen (anderes Modell oder anderer Key)
                        cell = self._model_pool.find_best_cell()
                        if cell:
                            next_ki, next_model = cell
                            if next_model != self.model_name:
                                self.model_name = next_model
                                self._model_pool.set_model(next_model)
                            # Key direkt setzen statt round-robin
                            self._pool._active = next_ki
                            
                            # Neuen Client + Chat fuer den neuen Key erstellen
                            old_history = self.get_history()
                            if self._quota_diet:
                                old_history = self._quota_diet.compress_history_sliding_window(old_history)
                            self._ensure_client()
                            self.reset_chat(history=old_history)
                            
                            rotated_manually = True
                            break  # aus Backoff-Schleife, springt direkt zur nächsten Iteration ohne rotate()
                        break

                    if kind == "rate":
                        # RPM-Limit oder Timeout — retryDelay aus Response lesen, sonst 60s
                        retry_delay = _parse_retry_delay(err) or 60.0
                        self._model_pool.record_failure(self._pool.active_index(), "rate")
                        self._pool.mark_rate_limited(self._pool.active_index(), retry_delay)
                        self._model_pool.mark_cell_rate_limited(self._pool.active_index(), retry_delay)
                        # Sofort zum nächsten Key wechseln statt auf dem aktiven Key zu warten
                        break

                    if kind == "malformed":
                        # Gemini-400-Turn-Bug (function-call/thought_signature):
                        # History ist korrupt -> sanitisieren + Chat neu aufbauen,
                        # dann auf gleichem Key retrien. Darf NIE crashen.
                        self._sanitize_history()
                        if attempt < len(self.BACKOFF):
                            continue
                        break

                    if kind == "server":
                        # 5xx — Backoff wie Gemini CLI
                        if attempt < len(self.BACKOFF):
                            continue
                        break

                    # Unbekannter/transienter Fehler: NICHT mehr sofort crashen
                    # (Never-Stop). Wie 'server' behandeln — Backoff, danach Key
                    # rotieren. Ein einzelner unklarer Fehler darf den autonomen
                    # Loop niemals killen (war vorher: raise -> Prozess tot).
                    if attempt < len(self.BACKOFF):
                        continue
                    break

            # Key wechseln
            if not rotated_manually:
                if not self._pool.rotate():
                    # Wenn alle Keys im Cooldown/exhausted sind, checke ob alle permanent tot (auth) sind
                    if all(self._pool._cooldown.get(i, {}).get("kind") == "auth" for i in range(self._pool.count())):
                        break  # Alle Keys permanent kaputt
                    # Wall-Clock-Cap: nie endlos den UI-Thread blockieren (vorher bis ~250s)
                    if wait_started is None:
                        wait_started = time.time()
                    elif time.time() - wait_started > 30:
                        break  # -> QuotaExhaustedException -> Fallback-Provider
                    # Ansonsten warte 5s, resette Zähler und probiere erneut
                    time.sleep(5)
                    keys_tried = 0
                    continue

                # Neuen Client + Chat fuer den neuen Key erstellen
                old_history = self.get_history()
                
                # Phase 5: Sliding Window Context Compression
                if self._quota_diet:
                    old_history = self._quota_diet.compress_history_sliding_window(old_history)
                    
                self._ensure_client()
                self.reset_chat(history=old_history)

        raise QuotaExhaustedException(self.model_name, self._pool.count())

    def _log_real_usage(self, resp):
        """Echte Token aus usage_metadata an den Budget-Tracker (statt bytes/4-Schaetzung)."""
        if not self._quota_diet:
            return
        try:
            um = getattr(resp, "usage_metadata", None)
            if not um:
                return
            total = getattr(um, "total_token_count", None)
            if total is None:
                p = getattr(um, "prompt_token_count", 0) or 0
                c = getattr(um, "candidates_token_count", 0) or 0
                total = p + c
            if total:
                self._quota_diet.log_usage(int(total))
        except Exception:
            pass

    def _get_cached_content(self, instruction, tool_objs):
        """Opt-in CachedContent fuer den statischen System-Prompt (+Tools), keyed je
        (Modell, Instruktion); Wiederverwendung statt Neu-Erstellung pro Turn."""
        key = (self.model_name, hashlib.sha1(instruction.encode("utf-8")).hexdigest())
        cc = getattr(self, "_cc_cache", None)
        if cc is None:
            cc = self._cc_cache = {}
        if key in cc:
            return cc[key]
        cache = self._client.caches.create(
            model=self.model_name,
            config=types.CreateCachedContentConfig(
                system_instruction=instruction,
                tools=tool_objs or None,
                ttl="1800s",
            ),
        )
        cc[key] = cache.name
        return cache.name

    def _text_as_stream(self, text: str):
        """Fake streaming: yields text in ~40-char chunks for display_stream compatibility."""
        chunk_size = 40
        for i in range(0, len(text), chunk_size):
            yield _StreamChunk(text[i:i + chunk_size])

    @staticmethod
    def _extract_function_calls(resp) -> list:
        """Extrahiert Function Calls robust aus der Response — wie Gemini CLI functionCalls()."""
        # Methode 1: direktes Attribut
        try:
            fcs = resp.function_calls
            if fcs:
                return list(fcs)
        except Exception:
            pass
        # Methode 2: ueber candidates.content.parts (zuverlaessiger bei gemischten Responses)
        try:
            parts = resp.candidates[0].content.parts
            return [p.function_call for p in parts if getattr(p, "function_call", None)]
        except Exception:
            return []

    @staticmethod
    def _text(resp) -> str:
        """Extrahiert Text aus einer Gemini-Response (wie getResponseText in Gemini CLI)."""
        # Methode 1: ueber parts — sicherer als resp.text das bei function_calls warnt
        try:
            parts = resp.candidates[0].content.parts
            texts = [p.text for p in parts if getattr(p, "text", None) and not getattr(p, "function_call", None)]
            if texts:
                return "".join(texts)
        except Exception:
            pass
        # Methode 2: resp.text als Fallback
        try:
            return resp.text or ""
        except Exception:
            return ""
