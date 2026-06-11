"""Unit-Tests fuer loop_guard.LoopGuard — rein lokal, keine API-Calls."""

import unittest

from loop_guard import LoopGuard, OK, WARN, ABORT


class TestSignature(unittest.TestCase):
    def test_arg_order_irrelevant(self):
        s1 = LoopGuard.signature("read", {"a": 1, "b": 2})
        s2 = LoopGuard.signature("read", {"b": 2, "a": 1})
        self.assertEqual(s1, s2)

    def test_different_tool_different_sig(self):
        self.assertNotEqual(
            LoopGuard.signature("read", {"f": "x"}),
            LoopGuard.signature("write", {"f": "x"}),
        )

    def test_different_args_different_sig(self):
        self.assertNotEqual(
            LoopGuard.signature("read", {"f": "x"}),
            LoopGuard.signature("read", {"f": "y"}),
        )

    def test_non_serializable_args_no_crash(self):
        class Weird:
            pass

        sig = LoopGuard.signature("t", {"obj": Weird()})
        self.assertTrue(isinstance(sig, str) and len(sig) == 40)

    def test_none_args(self):
        self.assertEqual(
            LoopGuard.signature("ls", None), LoopGuard.signature("ls", {})
        )


class TestObserveCall(unittest.TestCase):
    def setUp(self):
        self.g = LoopGuard()

    def test_distinct_calls_ok(self):
        for i in range(5):
            action, msg = self.g.observe_call("read", {"f": "file{}".format(i)}, "r")
            self.assertEqual(action, OK)
            self.assertEqual(msg, "")

    def test_second_identical_consecutive_warns(self):
        self.g.observe_call("ls", {"d": "."}, "same")
        action, msg = self.g.observe_call("ls", {"d": "."}, "same")
        self.assertEqual(action, WARN)
        self.assertIn("LOOP-GUARD", msg)
        self.assertIn("ls", msg)
        self.assertIn("same", msg)  # Ergebnis-Snippet in der Direktive

    def test_third_identical_in_window_aborts(self):
        self.g.observe_call("ls", {"d": "."}, "same")
        self.g.observe_call("ls", {"d": "."}, "same")
        action, msg = self.g.observe_call("ls", {"d": "."}, "same")
        self.assertEqual(action, ABORT)
        self.assertIn("Schleife", msg)
        self.assertIsNotNone(self.g.abort_reason)

    def test_third_identical_non_consecutive_in_window_aborts(self):
        # Muster A X A X A innerhalb von 5 Calls -> Abbruch
        self.g.observe_call("a", {}, "1")
        self.g.observe_call("x", {}, "2")
        self.g.observe_call("a", {}, "1")
        self.g.observe_call("x", {}, "2")
        action, _ = self.g.observe_call("a", {}, "1")
        self.assertEqual(action, ABORT)

    def test_two_identical_in_window_no_abort(self):
        self.g.observe_call("a", {}, "1")
        self.g.observe_call("b", {}, "2")
        action, _ = self.g.observe_call("a", {}, "1")
        # nicht in Folge -> kein WARN, nur 2 im Fenster -> kein ABORT
        self.assertEqual(action, OK)

    def test_repeats_outside_window_forgotten(self):
        # 2x identisch, dann 5 andere Calls -> Fenster (maxlen=5) verdraengt die alten
        self.g.observe_call("a", {}, "1")
        self.g.observe_call("a", {}, "1")  # WARN
        for i in range(5):
            self.g.observe_call("other{}".format(i), {}, "r")
        action, _ = self.g.observe_call("a", {}, "1")
        self.assertEqual(action, OK)

    def test_warn_then_changed_approach_ok(self):
        self.g.observe_call("read", {"f": "x"}, "v")
        action, _ = self.g.observe_call("read", {"f": "x"}, "v")
        self.assertEqual(action, WARN)
        action, _ = self.g.observe_call("read", {"f": "y"}, "w")
        self.assertEqual(action, OK)

    def test_abort_message_contains_summary(self):
        self.g.observe_call("ls", {}, "s")
        self.g.observe_call("ls", {}, "s")
        _, msg = self.g.observe_call("ls", {}, "s")
        self.assertIn("Loop-Guard:", msg)
        self.assertIn("3 Tool-Calls", msg)

    def test_result_snippet_truncated(self):
        long_result = "x" * 5000
        self.g.observe_call("t", {}, long_result)
        _, msg = self.g.observe_call("t", {}, long_result)
        self.assertLess(len(msg), 1000)


class TestObserveText(unittest.TestCase):
    def setUp(self):
        self.g = LoopGuard()

    def test_two_identical_texts_nudge(self):
        self.assertIsNone(self.g.observe_text("Ich pruefe die Datei."))
        nudge = self.g.observe_text("Ich pruefe die Datei.")
        self.assertIsNotNone(nudge)
        self.assertIn("LOOP-GUARD", nudge)

    def test_different_texts_no_nudge(self):
        self.assertIsNone(self.g.observe_text("a"))
        self.assertIsNone(self.g.observe_text("b"))

    def test_empty_text_ignored(self):
        self.assertIsNone(self.g.observe_text(""))
        self.assertIsNone(self.g.observe_text(None))
        self.assertIsNone(self.g.observe_text("   "))

    def test_whitespace_normalized(self):
        self.assertIsNone(self.g.observe_text("hallo "))
        self.assertIsNotNone(self.g.observe_text("  hallo"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
