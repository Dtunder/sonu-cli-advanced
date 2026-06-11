"""
Loop-Guard fuer den Sonu Agent-Loop (additiv zu convergence_detector.py).

Problem: run_agent_turn wiederholt identische Tool-Calls bis max_steps.
Der ConvergenceDetector bricht erst ab, wenn (Call, Ergebnis)-Paare stagnieren —
er gibt dem Modell aber NIE die Chance, den Kurs selbst zu korrigieren.

LoopGuard ergaenzt eine gestufte Eskalation auf reiner Call-Signatur-Basis
(tool_name + json.dumps(args, sort_keys=True) -> sha1):

  Stufe 1 (WARN):  2. identischer Call IN FOLGE
                   -> Warn-Direktive, die der Loop als Feedback ins
                      Tool-Result ans Modell injiziert ("aendere den Ansatz").
  Stufe 2 (ABORT): 3 identische Calls innerhalb der letzten 5
                   -> Abbruch-Signal; der Loop beendet den Turn sauber mit
                      Meldung + Zusammenfassung statt bis max_steps zu brennen.
  Bonus (NUDGE):   2 identische (nicht-leere) Modell-Textantworten in Folge
                   -> No-Progress-Nudge ans Modell.

Rein lokal, keine API-Calls, kein State ausserhalb der Instanz.
Integration in sonu_client.run_agent_turn hinter Env-Flag SONU_LOOP_GUARD
(default AN, "0" deaktiviert); jeder Aufruf dort in try/except.
"""

import hashlib
import json
from collections import deque

OK = "ok"
WARN = "warn"
ABORT = "abort"


class LoopGuard:
    def __init__(self, window: int = 5, abort_count: int = 3, result_snippet_len: int = 300):
        self.window = window
        self.abort_count = abort_count
        self.result_snippet_len = result_snippet_len
        self._sigs = deque(maxlen=window)   # sha1-Signaturen der letzten Calls
        self._last_sig = None               # Signatur des unmittelbar vorherigen Calls
        self._last_text = None              # letzte nicht-leere Modell-Textantwort
        self.abort_reason = None
        self.total_calls = 0
        self.warn_count = 0

    # -- Signatur: tool_name + stabil serialisierte Args -> sha1 --

    @staticmethod
    def signature(tool_name, args) -> str:
        try:
            blob = json.dumps(args or {}, sort_keys=True, default=str, ensure_ascii=False)
        except Exception:
            blob = str(args)
        return hashlib.sha1(
            "{}|{}".format(tool_name, blob).encode("utf-8", "ignore")
        ).hexdigest()

    # -- Haupt-API: nach jeder Tool-Ausfuehrung aufrufen --

    def observe_call(self, tool_name, args, result=None):
        """Returns (action, message): action in {"ok", "warn", "abort"}.

        warn:  message ist eine Direktive, die ins Tool-Result ans Modell
               injiziert werden soll.
        abort: message ist eine Abbruch-Meldung inkl. Mini-Zusammenfassung
               fuer den User.
        """
        sig = self.signature(tool_name, args)
        prev = self._last_sig
        self._last_sig = sig
        self._sigs.append(sig)
        self.total_calls += 1

        # Stufe 2: >= abort_count identische Calls im Fenster -> Abbruch
        if sum(1 for s in self._sigs if s == sig) >= self.abort_count:
            self.abort_reason = (
                "{}x identischer Tool-Call '{}' innerhalb der letzten {} Calls "
                "trotz Warnung — der Agent steckt in einer Schleife.".format(
                    self.abort_count, tool_name, self.window
                )
            )
            return ABORT, "{} {}".format(self.abort_reason, self.summary())

        # Stufe 1: 2. identischer Call in Folge -> Warn-Direktive ans Modell
        if sig == prev:
            self.warn_count += 1
            snippet = str(result or "")[: self.result_snippet_len]
            return WARN, (
                "[LOOP-GUARD] Du hast exakt denselben Tool-Call ('{}') gerade "
                "schon ausgefuehrt. Das Ergebnis war erneut: {!r}. Wiederhole "
                "diesen Call NICHT noch einmal — aendere den Ansatz (andere "
                "Argumente, anderes Tool) oder gib jetzt deine finale Antwort."
            ).format(tool_name, snippet)

        return OK, ""

    # -- Optionale No-Progress-Heuristik: identische Modell-Texte in Folge --

    def observe_text(self, text):
        """Returns Nudge-Direktive (str) bei 2 identischen nicht-leeren
        Modell-Textantworten in Folge, sonst None."""
        t = (text or "").strip()
        if not t:
            return None
        if t == self._last_text:
            return (
                "[LOOP-GUARD] Deine letzte Textantwort war identisch zur "
                "vorherigen — du machst keinen Fortschritt. Aendere den Ansatz "
                "oder fasse die bisherigen Ergebnisse als finale Antwort zusammen."
            )
        self._last_text = t
        return None

    def summary(self) -> str:
        return "(Loop-Guard: {} Tool-Calls beobachtet, {} Warnung(en) ausgesprochen.)".format(
            self.total_calls, self.warn_count
        )
