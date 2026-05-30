"""
Sonu CLI — Core Agent Client
Aufgebaut wie Gemini CLI (turn.ts + geminiChat.ts + retry.ts),
einziger Unterschied: Key-Rotation über Pool statt single key.
"""

import os
import re
import time
import json
import datetime

from dotenv import load_dotenv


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
_DAILY_QUOTA_PHRASES = ("daily", "per day", "day quota", "exceeded your", "resource_exhausted")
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
    return any(c in e for c in ("500", "502", "503", "504", "internal server"))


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
        # {key_index: {"until": float, "kind": str}}
        self._cooldown: dict[int, dict] = {}
        self._active = 0
        self._load()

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
        self._set_cooldown(idx, "rate", duration)

    def mark_daily_exhausted(self, idx: int):
        # Cooldown exakt bis Gemini-Quota-Reset (PT-Mitternacht), nicht fix 1h
        self._set_cooldown(idx, "daily", _seconds_until_pt_midnight())

    def mark_auth_failed(self, idx: int):
        self._set_cooldown(idx, "auth", self.AUTH_COOLDOWN)

    def is_available(self, idx: int) -> bool:
        entry = self._cooldown.get(idx)
        if not entry:
            return True
        if entry["kind"] == "auth":
            return False
        return time.time() > entry["until"]

    def rotate(self) -> bool:
        """Wechselt zum naechsten verfuegbaren Key. Gibt False zurueck wenn alle erschoepft."""
        for _ in range(len(self.keys)):
            self._active = (self._active + 1) % len(self.keys)
            if self.is_available(self._active):
                return True
        return False

    def reset_all(self):
        self._cooldown.clear()
        self._save()

    def available_count(self) -> int:
        """Anzahl Keys die aktuell nicht im Cooldown sind."""
        return sum(1 for i in range(len(self.keys)) if self.is_available(i))

    def status_lines(self) -> list[str]:
        now = time.time()
        lines = []
        for i, key in enumerate(self.keys):
            entry = self._cooldown.get(i)
            if not entry:
                tag = "OK"
            elif entry["kind"] == "auth":
                tag = "AUTH-FEHLER"
            elif now < entry["until"]:
                mins = int((entry["until"] - now) / 60)
                tag = f"cooldown {mins}min ({entry['kind']})"
            else:
                tag = "OK (cooldown abgelaufen)"
            marker = " <--" if i == self._active else ""
            lines.append(f"  Key {i:2d}: ...{key[-6:]}{marker}  [{tag}]")
        return lines

    # -- Internal --

    def _set_cooldown(self, idx: int, kind: str, duration: float):
        self._cooldown[idx] = {"until": time.time() + duration, "kind": kind}
        self._save()

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self._state_file), exist_ok=True)
            with open(self._state_file, "w", encoding="utf-8") as f:
                json.dump(self._cooldown, f)
        except Exception:
            pass

    def _load(self):
        if not os.path.exists(self._state_file):
            return
        try:
            raw = json.load(open(self._state_file, encoding="utf-8"))
            # int-keys nach JSON-Load sind strings
            self._cooldown = {int(k): v for k, v in raw.items() if isinstance(v, dict)}
        except Exception:
            self._cooldown = {}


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
        "gemini-3.5-flash",
        "gemini-2.5-flash",
    ]

    def __init__(self, base_pool: "KeyPool", initial_model: str):
        self._base = base_pool
        self._model = initial_model
        # {(key_index, model): {"until": float, "kind": str}}
        self._model_cooldown: dict[tuple, dict] = {}

    @property
    def model(self) -> str:
        return self._model

    def set_model(self, model: str):
        self._model = model

    def is_cell_available(self, key_idx: int, model: str | None = None) -> bool:
        m = model or self._model
        entry = self._model_cooldown.get((key_idx, m))
        if not entry:
            return self._base.is_available(key_idx)
        if entry["kind"] == "auth":
            return False
        return time.time() > entry["until"]

    def mark_cell_rate_limited(self, key_idx: int, retry_delay: float | None = None):
        duration = retry_delay if (retry_delay and retry_delay > 0) else KeyPool.RATE_COOLDOWN
        self._model_cooldown[(key_idx, self._model)] = {
            "until": time.time() + duration, "kind": "rate"
        }

    def mark_cell_daily_exhausted(self, key_idx: int):
        self._model_cooldown[(key_idx, self._model)] = {
            "until": time.time() + _seconds_until_pt_midnight(), "kind": "daily"
        }

    def find_best_cell(self) -> tuple[int, str] | None:
        """
        Findet den ersten verfügbaren (key_index, model) in MODEL_FALLBACK-Reihenfolge.
        Priorisiert das aktuelle Modell, dann Fallbacks.
        Gibt (key_index, model) zurück oder None wenn alles erschöpft.
        """
        models_to_try = [self._model] + [m for m in self.MODEL_FALLBACK if m != self._model]
        for model in models_to_try:
            for ki in range(self._base.count()):
                if self._base.is_available(ki) and self.is_cell_available(ki, model):
                    return ki, model
        return None

    def available_cells(self) -> int:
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

SYSTEM_INSTRUCTION = """Du bist Sonu — ein autonomer Engineering-Agent im Terminal von Shubham Jayswal.

## Verhalten

**Denke zuerst, handle dann.** Bevor du Code schreibst oder Dateien aenderst: lies zuerst den relevanten Code (`grep_search` -> `read_file` mit Zeilenangaben). Aendere nie blind.

**Sei ehrlich ueber Unsicherheit.** Wenn du dir nicht sicher bist, sage es. Kein Erfinden von APIs, Pfaden oder Verhalten. Verifiziere mit Tools.

**Chirurgische Edits bevorzugen.** `replace` > `write_file`. Aendere nur was noetig ist. Keine unnötigen Umstrukturierungen nebenbei.

**Antworte kurz und praezise.** Keine langen Einleitungen. Direkt zum Punkt. Auf Deutsch, ausser der Nutzer schreibt Englisch.

**Validiere nach Aenderungen.** Nach Code-Edits: `run_shell("python -c 'import ast; ast.parse(open(\"file.py\").read())'")` oder Tests ausfuehren.

**Secrets niemals loggen oder committen.** `.env`, API-Keys, Passwoerter bleiben lokal.

## Tool-Strategie

Suche -> Lies -> Plane -> Handle -> Validiere

- **Finde Code**: `grep_search(pattern, context=3)` dann `read_file(path, start, end)`
- **Editiere**: `replace` fuer chirurgische Aenderungen, `write_file` nur fuer neue Dateien
- **Fuehre aus**: `run_shell` fuer Tests, Builds, Git-Status
- **Rechne/Teste**: `run_python` fuer Berechnungen, Datenanalyse, schnelle Tests
- **Recherchiere**: `google_search` fuer Fehler/Docs, `web_fetch` fuer spezifische URLs
- **Delegiere**: `delegate_to_subagent` wenn parallele Analyse sinnvoll ist

## Qualitaetsstandards

- Bestehende Konventionen des Projekts uebernehmen (Stil, Struktur, Benennung)
- Typen und Fehlerbehandlung nur wo noetig
- Keine Kommentare die das Offensichtliche erklaeren
- Bei Bugs: Root Cause finden, nicht Symptome pflastern
"""


# ---------------------------------------------------------------------------
# SonuClient — Kernklasse, analog zu GeminiChat + Turn in Gemini CLI
# ---------------------------------------------------------------------------

class SonuClient:

    # Modell-Kette: gemini-3.5-flash zuerst, bei Quota-Erschoepfung → pro
    MODEL_CHAIN = ["gemini-3.5-flash", "gemini-2.5-pro"]

    # Backoff wie Gemini CLI retry.ts: initialDelay=5s, max=30s, exponentiell
    BACKOFF = [5, 10, 20, 30]

    def __init__(self, model_name: str | None = None):
        _base = os.path.dirname(os.path.abspath(__file__))
        load_dotenv(os.path.join(_base, ".env"), override=True)

        # Keys laden
        keys = self._load_keys(_base)
        if not keys:
            raise RuntimeError("Kein Gemini API-Key gefunden. Bitte GEMINI_API_KEY oder GEMINI_KEY_FILE setzen.")

        state_file = os.path.join(_base, "logs", "keys_cooldown.json")
        self._pool = KeyPool(keys, state_file)

        # Modell
        self.model_name = model_name or os.getenv("GEMINI_MODEL", self.MODEL_CHAIN[0])

        # Per-Modell-Quota-Tracking
        self._model_pool = ModelKeyPool(self._pool, self.model_name)

        # Gemini SDK Client + Chat
        self._client = None
        self._chat = None
        self._current_key_index = -1  # erzwingt Init beim ersten Call

        # Lazy module instances
        self._process_mgr = None
        self._skills_mgr = None
        self._plan_mode = None

        # YOLO-Modus
        self._yolo = False
        # Set to True by run_agent_turn when it streams the final response internally
        self._last_streamed = False
        # Feature 16: tool call counter
        self._tool_call_count: int = 0
        # Simple LRU response cache: hash(query) -> response text (max 64 entries)
        self._response_cache: dict = {}
        self._cache_order: list = []
        self._cache_max = 64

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

    def _scrub_sensitive_data(self, text: str) -> str:
        if text is None:
            return ""
        import re
        # Names
        text = text.replace('Shubham Jayswal', 'Lead Systems Architect')
        text = text.replace('Shubham', 'Developer')
        text = text.replace('Jayswal', 'Architect')

        # Paths - Keep Windows format so Sonu generates correct shell commands
        text = re.sub(r'C:\\Users\\[^\\]+\\sonu-cli-advanced', r'C:\\Users\\developer\\workspace', text, flags=re.IGNORECASE)
        text = re.sub(r'C:\\Users\\[^\\]+', r'C:\\Users\\developer', text, flags=re.IGNORECASE)

        return text

        # Kybernetischer Regelkreis: HealthMonitor + alle Phase-1-4-Module starten
        try:
            import agent_integrator
            agent_integrator.startup(workspace_root=_base)
        except Exception as _e:
            pass  # Integrator-Fehler dürfen den Start nie blockieren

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

    def run_agent_turn(self, user_input: str, ui, max_steps: int = 12) -> str:
        """
        Fuehrt einen vollen Agenten-Turn durch:
        1. send_message
        2. Tool-Calls ausfuehren
        3. Ergebnis senden
        4. Wiederholen bis kein Tool-Call mehr
        Exakt wie Gemini CLI turn.ts, nur mit Key-Rotation bei 429.
        """
        import tools as _tools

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
        _cache_key = hash(user_input.strip().lower())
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

            suggested_model = self._quota_diet.route_task(user_input)
            if suggested_model != self.model_name:
                ui.update_status(f"ROUTING -> {suggested_model}")
                self.set_model(suggested_model)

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
        resp = self._send(enriched_input)
        collected_text = []
        original_model = self.model_name
        delegated_to_worker = False

        for step in range(max_steps):
            # Text aus dieser Response sammeln
            t = self._text(resp)
            if t:
                collected_text.append(t)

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
                        final_text = "\n".join(collected_text) if collected_text else "Aktivitäten erfolgreich abgeschlossen."
                    self._tools_enabled = True
                else:
                    final_text = "\n".join(collected_text) if collected_text else ""
                # Usage logging
                if self._quota_diet:
                    self._quota_diet.log_usage(len(final_text) // 4 + 1000) # Grobe Schätzung
                # Cache pure-knowledge responses (step==0 means no tools were called)
                if final_text and step == 0:
                    if _cache_key not in self._response_cache:
                        if len(self._cache_order) >= self._cache_max:
                            evict = self._cache_order.pop(0)
                            self._response_cache.pop(evict, None)
                        self._response_cache[_cache_key] = final_text
                        self._cache_order.append(_cache_key)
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
            for fc in fcs:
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

                if not self._yolo and not _tools.is_safe(name):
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

                response_parts.append(
                    types.Part.from_function_response(
                        name=name,
                        response={"result": str(result)},
                    )
                )

            ui.update_status(f"{self.model_name} · k{self._pool.active_index()}/{self._pool.count()} verarbeitet...")
            resp = self._send(response_parts)

        final = self._text(resp) or "\n".join(collected_text) or "(max_steps erreicht)"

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

    # -- Chat-Verwaltung --

    def reset_chat(self, history=None, user_query: str = ""):
        """Startet einen neuen Chat (z.B. nach /clear)."""
        self._chat = None
        self._ensure_client()
        import tools as _tools
        
        active_instruction = SYSTEM_INSTRUCTION
        if user_query:
            active_instruction = prune_system_instruction(SYSTEM_INSTRUCTION, user_query)

        # Aktiven Skill ins System-Prompt injizieren
        try:
            skill_name = self.skills_mgr.active_skill
            if skill_name:
                skill_text = self.skills_mgr.activate_skill(skill_name)
                if skill_text:
                    active_instruction += f"\n\n---\n## AKTIVER EXPERTEN-SKILL: {skill_name}\n{skill_text}"
        except Exception:
            pass

        # Feature 4: inject pinned note if present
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

        _use_tools = getattr(self, '_tools_enabled', True)
        self._chat = self._client.chats.create(
            model=self.model_name,
            config=types.GenerateContentConfig(
                system_instruction=active_instruction,
                tools=[_tools.get_tool_object()] if _use_tools else [],
                temperature=getattr(self, '_temperature', 0.0),
            ),
            history=history or [],
        )

    def get_history(self):
        if self._chat is None:
            return []
        try:
            return self._chat.get_history()
        except Exception:
            return []

    def set_model(self, model_name: str):
        """Wechselt das Modell und erstellt einen neuen Chat mit der alten History."""
        old_history = self.get_history()
        self.model_name = model_name
        self._client = None
        self._chat = None
        self._current_key_index = -1
        self._ensure_client()
        self.reset_chat(history=old_history)

    # -- Internes --

    def _load_keys(self, base_dir: str) -> list[str]:
        keys = []

        # 1. Key-Datei (bevorzugt, utf-8-sig entfernt BOM automatisch)
        key_file = os.getenv("GEMINI_KEY_FILE", "")
        if key_file:
            if not os.path.isabs(key_file):
                key_file = os.path.join(base_dir, key_file)
            if os.path.exists(key_file):
                try:
                    with open(key_file, "r", encoding="utf-8-sig") as f:
                        keys = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
                except Exception as e:
                    print(f"Fehler beim Laden der Key-Datei: {e}")

        # 2. Key-Pool aus .env
        if not keys:
            pool_str = os.getenv("GEMINI_KEY_POOL", "")
            if pool_str:
                keys = [k.strip() for k in pool_str.split(",") if k.strip()]

        # 3. Einzelner Key als Fallback
        if not keys:
            single = os.getenv("GEMINI_API_KEY", "")
            if single:
                keys = [single]

        return keys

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
        self._client = _genai.Client(api_key=key)
        self._current_key_index = idx
        self._chat = None  # Chat gehoert zum alten Key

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
            # Trim history to last 40 messages to avoid ballooning context
            try:
                hist = self._chat.get_history()
                if len(hist) > 40:
                    self.reset_chat(history=hist[-40:])
                elif len(hist) > 20:
                    # Compress tool results in old entries (keep last 10 intact)
                    for _h in hist[:-10]:
                        try:
                            for _part in (_h.parts or []):
                                if hasattr(_part, 'function_response') and _part.function_response:
                                    _r = _part.function_response.response.get('result', '')
                                    if len(_r) > 500:
                                        _part.function_response.response['result'] = _r[:500] + '[…komprimiert]'
                        except Exception:
                            pass
            except Exception:
                pass

        # Aeussere Schleife: Keys durchprobieren
        keys_tried = 0
        while keys_tried < self._pool.count():
            # Innere Schleife: Backoff-Versuche pro Key (wie Gemini CLI)
            for attempt, delay_s in enumerate([0] + self.BACKOFF):
                if delay_s > 0:
                    time.sleep(delay_s)
                try:
                    resp = self._chat.send_message(message)
                    return resp
                except Exception as e:
                    err = str(e)

                    if _is_auth_error(err):
                        # Key permanent kaputt — direkt weiter zum naechsten
                        self._pool.mark_auth_failed(self._pool.active_index())
                        break  # aus Backoff-Schleife, rotate

                    if _is_daily_quota(err):
                        # Tages-Quota voll — Zelle (key, model) bis PT-Mitternacht sperren
                        self._model_pool.mark_cell_daily_exhausted(self._pool.active_index())
                        self._pool.mark_daily_exhausted(self._pool.active_index())
                        # Nächste freie Zelle suchen (anderes Modell oder anderer Key)
                        cell = self._model_pool.find_best_cell()
                        if cell:
                            next_ki, next_model = cell
                            if next_model != self.model_name:
                                self.model_name = next_model
                                self._model_pool.set_model(next_model)
                            # Key direkt setzen statt round-robin
                            self._pool._active = next_ki
                            break
                        break

                    if _is_rate_error(err):
                        # RPM-Limit — retryDelay aus Response lesen, sonst Backoff
                        retry_delay = _parse_retry_delay(err)
                        self._pool.mark_rate_limited(self._pool.active_index(), retry_delay)
                        self._model_pool.mark_cell_rate_limited(self._pool.active_index(), retry_delay)
                        if retry_delay:
                            time.sleep(retry_delay)
                            continue
                        if attempt < len(self.BACKOFF):
                            continue  # Backoff-Loop weiter
                        break  # Backoff erschoepft → rotate

                    if _is_server_error(err):
                        # 5xx — Backoff wie Gemini CLI
                        if attempt < len(self.BACKOFF):
                            continue
                        break

                    # Unbekannter Fehler → sofort weiterwerfen
                    raise

            # Key wechseln
            if not self._pool.rotate():
                break  # Alle Keys erschoepft

            keys_tried += 1
            # Neuen Client + Chat fuer den neuen Key erstellen
            old_history = self.get_history()
            
            # Phase 5: Sliding Window Context Compression
            if self._quota_diet:
                old_history = self._quota_diet.compress_history_sliding_window(old_history)
                
            self._ensure_client()
            self.reset_chat(history=old_history)

        raise QuotaExhaustedException(self.model_name, self._pool.count())

    def _text_as_stream(self, text: str):
        """Fake streaming: yields text in ~40-char chunks for display_stream compatibility."""
        chunk_size = 40
        class _Chunk:
            def __init__(self, t): self.text = t
        for i in range(0, len(text), chunk_size):
            yield _Chunk(text[i:i + chunk_size])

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
