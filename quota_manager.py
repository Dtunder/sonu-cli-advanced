"""
quota_manager.py — Echtes Quota-/Kosten-Tracking für sonu CLI.
Pure stdlib. Persistiert pro Tag. Misst Tokens, schätzt Kosten,
warnt vor Free-Tier-Erschöpfung, prognostiziert Restbudget.

Quota-neutral: rein lokale Buchhaltung, kein API-Call.
"""
import json
import os
import datetime
from pathlib import Path

_STATE_DIR = Path(os.path.expanduser("~")) / ".sonu"
_STATE_FILE = _STATE_DIR / "quota_state.json"

# Preise USD pro 1 Mio Token (input, output) — paid-tier Schätzung zur Kostenanzeige.
# Quelle: Google AI Pricing (Stand grob). Anpassbar.
PRICES = {
    "gemini-3.5-flash":       (0.10,  0.40),
    "gemini-3.5-flash-lite":  (0.07,  0.30),
    "gemini-2.5-pro":         (1.25, 10.00),
    "gemini-2.5-flash":       (0.30,  2.50),
    "gemini-2.0-flash":       (0.10,  0.40),
    "groq":                   (0.00,  0.00),
}

# Free-Tier Tageslimits (Requests pro Tag, Tokens pro Tag) — grobe Defaults, editierbar.
FREE_TIER = {
    "gemini-3.5-flash":       {"rpd": 1500,  "tpd": 1_000_000},
    "gemini-3.5-flash-lite":  {"rpd": 1500,  "tpd": 1_000_000},
    "gemini-2.5-pro":         {"rpd": 100,   "tpd": 1_000_000},
    "gemini-2.5-flash":       {"rpd": 250,   "tpd": 1_000_000},
    "gemini-2.0-flash":       {"rpd": 200,   "tpd": 1_000_000},
}


def _today() -> str:
    return datetime.date.today().isoformat()


class QuotaManager:
    def __init__(self):
        self._state = {"date": _today(), "models": {}, "calls": 0}
        self._load()
        self._reset_if_new_day()

    # --- Persistenz ---
    def _load(self):
        try:
            if _STATE_FILE.exists():
                self._state = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _save(self):
        try:
            _STATE_DIR.mkdir(exist_ok=True)
            _STATE_FILE.write_text(
                json.dumps(self._state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _reset_if_new_day(self):
        if self._state.get("date") != _today():
            self._state = {"date": _today(), "models": {}, "calls": 0}
            self._save()

    def _model_bucket(self, model: str) -> dict:
        m = self._state.setdefault("models", {})
        return m.setdefault(model, {"in": 0, "out": 0, "calls": 0})

    # --- Aufzeichnung (ein API-Call) ---
    def record(self, model: str, prompt_tokens: int = 0, completion_tokens: int = 0):
        self._reset_if_new_day()
        b = self._model_bucket(model or "unknown")
        b["in"] += int(prompt_tokens or 0)
        b["out"] += int(completion_tokens or 0)
        b["calls"] += 1
        self._state["calls"] = self._state.get("calls", 0) + 1
        self._save()

    # --- Kosten ---
    def _cost(self, model: str, b: dict) -> float:
        pin, pout = PRICES.get(model, (0.0, 0.0))
        return b["in"] / 1e6 * pin + b["out"] / 1e6 * pout

    def total_cost(self) -> float:
        return sum(self._cost(m, b) for m, b in self._state.get("models", {}).items())

    # --- Warnung (vor dem Call aufrufbar) ---
    def check_budget(self, model: str) -> str | None:
        self._reset_if_new_day()
        b = self._state.get("models", {}).get(model)
        if not b:
            return None
        tier = FREE_TIER.get(model)
        if not tier:
            return None
        tpd_used = (b["in"] + b["out"]) / tier["tpd"] if tier["tpd"] else 0
        rpd_used = b["calls"] / tier["rpd"] if tier["rpd"] else 0
        worst = max(tpd_used, rpd_used)
        if worst >= 0.95:
            return f"⛔ {model}: {worst*100:.0f}% Free-Tier verbraucht — Modellwechsel empfohlen!"
        if worst >= 0.80:
            return f"⚠️ {model}: {worst*100:.0f}% Free-Tier verbraucht."
        return None

    # --- HUD (für /quota) ---
    def hud(self) -> str:
        self._reset_if_new_day()
        lines = [f"📊 Quota-HUD — {self._state['date']}  (Calls heute: {self._state.get('calls', 0)})"]
        models = self._state.get("models", {})
        if not models:
            lines.append("  (noch keine API-Calls heute)")
            return "\n".join(lines)
        for m, b in sorted(models.items()):
            tier = FREE_TIER.get(m, {})
            tpd = tier.get("tpd", 0)
            rpd = tier.get("rpd", 0)
            tok = b["in"] + b["out"]
            tpd_pct = f"{tok/tpd*100:4.0f}%" if tpd else "  n/a"
            rpd_pct = f"{b['calls']/rpd*100:4.0f}%" if rpd else "  n/a"
            cost = self._cost(m, b)
            bar = self._bar(max(tok / tpd if tpd else 0, b["calls"] / rpd if rpd else 0))
            lines.append(
                f"  {m:<22} {bar} Tok {tpd_pct} | Req {rpd_pct} "
                f"| {tok:>7} tok | {b['calls']:>3} calls | ${cost:.4f}"
            )
        lines.append(f"  {'GESAMT heute':<22} {'':>12} ${self.total_cost():.4f}")
        return "\n".join(lines)

    def _bar(self, frac: float, width: int = 10) -> str:
        frac = max(0.0, min(1.0, frac))
        filled = int(frac * width)
        return "[" + "█" * filled + "·" * (width - filled) + "]"

    def projection(self, model: str) -> str:
        """Grobe Hochrechnung: wie viele Calls noch bis Free-Tier-Limit."""
        b = self._state.get("models", {}).get(model)
        tier = FREE_TIER.get(model)
        if not b or not tier or b["calls"] == 0:
            return "keine Daten"
        avg_tok = (b["in"] + b["out"]) / b["calls"]
        rest_by_rpd = tier["rpd"] - b["calls"]
        rest_by_tpd = int((tier["tpd"] - (b["in"] + b["out"])) / avg_tok) if avg_tok else 0
        rest = max(0, min(rest_by_rpd, rest_by_tpd))
        return f"~{rest} weitere Calls bis Free-Tier-Limit ({model})"


_instance = None


def get_quota_manager() -> QuotaManager:
    global _instance
    if _instance is None:
        _instance = QuotaManager()
    return _instance
