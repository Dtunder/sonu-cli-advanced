"""
Convergence Detector fuer den Sonu Agent-Loop.

Problem (gemessen): sonu_client.run_agent_turn brach bisher nur bei EXAKTEN
Duplikat-Tool-Calls ab (permanentes _seen_calls-Set) und lief sonst bis
max_steps=20 in den Fallback '[Unvollstaendig: max_steps erreicht]'.
Schwaechen: (1) permanenter Block verbietet legitimen Re-Read nach Write,
(2) erkennt keine Result-Stagnation, (3) kein explizites Done-Signal.

Loesung = Fortschritt messen statt Calls zaehlen. Das robuste Signal ist das
PAAR (call_signature, result_hash):
  - Stopword:          Modell gibt 'TASK_COMPLETE' aus            -> Halt (zero-cost)
  - no_progress:       gleiches (Call, Ergebnis)-Paar >= max_repeats -> steckt fest
  - result_stagnation: ganzes Fenster identischer Ergebnisse       -> kein Info-Gewinn
Re-Read nach Write liefert ein ANDERES Ergebnis -> anderes Paar -> KEIN Fehlalarm.
max_steps bleibt im Loop als Hard-Ceiling (Kill-Switch).

Schwellen-Tuning: window in {2,3}, max_repeats in {2,3} an echten Tasks.
"""

from collections import deque
import hashlib


class ConvergenceDetector:
    def __init__(self, window: int = 3, max_repeats: int = 2):
        self.window = window
        self.max_repeats = max_repeats
        self.pair_history = deque(maxlen=window * 2)      # (call_sig, result_hash)-Paare
        self.result_hashes = deque(maxlen=window)         # reine Ergebnis-Hashes
        self.history = []                                 # Drift-Log (traceable)

    @staticmethod
    def _hash(results) -> str:
        blob = "||".join(str(r) for r in results)
        return hashlib.md5(blob.encode("utf-8", "ignore")).hexdigest()

    @staticmethod
    def _sig(fcs):
        parts = []
        for fc in fcs:
            name = getattr(fc, "name", str(fc))
            args = getattr(fc, "args", None)
            try:
                args_s = str(sorted(dict(args).items())) if args else ""
            except Exception:
                args_s = str(args)
            parts.append((name, args_s))
        return tuple(sorted(parts))

    def observe(self, fcs, results, text) -> tuple[bool, str]:
        """Returns (converged, reason). Nach den Tool-Results, vor dem naechsten _send aufrufen."""
        # 1) Explizites Done-Signal (kein API-Call noetig)
        if text and "TASK_COMPLETE" in text:
            self.history.append("stopword")
            return True, "stopword"

        rhash = self._hash(results) if results else ""
        sig = self._sig(fcs)

        # 2) no_progress: gleiches (Call, Ergebnis)-Paar wiederholt -> festgefahren.
        #    Re-Read nach Write hat anderes rhash -> anderes Paar -> kein Fehlalarm.
        if sig:
            pair = (sig, rhash)
            self.pair_history.append(pair)
            if self.pair_history.count(pair) >= self.max_repeats:
                self.history.append("no_progress")
                return True, "no_progress"

        # 3) result_stagnation: ganzes Fenster identischer Ergebnisse (auch bei
        #    verschiedenen Calls) -> der Agent gewinnt keine neue Information.
        if results:
            self.result_hashes.append(rhash)
            if len(self.result_hashes) == self.window and len(set(self.result_hashes)) == 1:
                self.history.append("result_stagnation")
                return True, "result_stagnation"

        self.history.append("progress")
        return False, ""


# --- Self-Test (kein pytest noetig): python convergence_detector.py ---
if __name__ == "__main__":
    class _FC:
        def __init__(self, name, args=None):
            self.name = name
            self.args = args or {}

    def case(name, expect_reason, steps):
        d = ConvergenceDetector(window=3, max_repeats=2)
        last = (False, "")
        for fcs, results, text in steps:
            last = d.observe(fcs, results, text)
            if last[0]:
                break
        ok = last[1] == expect_reason
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: got={last!r} expect={expect_reason!r}")
        return ok

    all_ok = True
    # Done-Signal
    all_ok &= case("stopword", "stopword",
                   [([_FC("read")], ["x"], "fertig. TASK_COMPLETE")])
    # Gleicher Call + gleiches Ergebnis 2x -> festgefahren
    all_ok &= case("no_progress", "no_progress",
                   [([_FC("ls")], ["same"], ""),
                    ([_FC("ls")], ["same"], "")])
    # Verschiedene Calls, aber immer dasselbe (leere) Ergebnis -> kein Info-Gewinn
    all_ok &= case("result_stagnation", "result_stagnation",
                   [([_FC("cmd_a")], [""], ""),
                    ([_FC("cmd_b")], [""], ""),
                    ([_FC("cmd_c")], [""], "")])
    # KEIN Fehlalarm: Re-Read nach Write liefert geaendertes Ergebnis
    all_ok &= case("legit_reread_after_write_no_false_halt", "",
                   [([_FC("read", {"f": "x"})], ["v1"], ""),
                    ([_FC("write", {"f": "x"})], ["ok"], ""),
                    ([_FC("read", {"f": "x"})], ["v2"], "")])
    print("\nALL PASS" if all_ok else "\nSOME FAILED")
    raise SystemExit(0 if all_ok else 1)
