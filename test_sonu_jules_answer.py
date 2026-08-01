import unittest
from unittest import mock

import sonu_jules_answer as sja


class SonuJulesAnswerTests(unittest.TestCase):
    def test_accepts_supported_low_complexity_answer(self):
        candidate = sja.Candidate(
            "answer", 0.93, "low",
            "Use the existing parser and add one focused regression test.",
            "bounded",
        )
        with (
            mock.patch.object(sja, "_provider_order", return_value=("ollama",)),
            mock.patch.object(sja, "_call_provider", return_value=candidate),
        ):
            answer, provider = sja.answer_jules("Choose the parser for this small fix.")
        self.assertEqual(provider, "ollama")
        self.assertIn("regression test", answer)

    def test_rejects_high_complexity_answer(self):
        candidate = sja.Candidate(
            "answer", 0.99, "high",
            "Rewrite the entire architecture.",
            "large scope",
        )
        with (
            mock.patch.object(sja, "_provider_order", return_value=("openrouter",)),
            mock.patch.object(sja, "_call_provider", return_value=candidate),
        ):
            answer, reason = sja.answer_jules("Choose an architecture.")
        self.assertIsNone(answer)
        self.assertIn("high-complexity", reason)

    def test_risky_question_always_escalates(self):
        candidate = sja.Candidate(
            "answer", 0.99, "low",
            "Publish directly with the token.",
            "simple",
        )
        with (
            mock.patch.object(sja, "_provider_order", return_value=("groq",)),
            mock.patch.object(sja, "_call_provider", return_value=candidate),
        ):
            answer, reason = sja.answer_jules(
                "Which production API token should Jules use to deploy?"
            )
        self.assertIsNone(answer)
        self.assertIn("risk-sensitive", reason)

    def test_provider_failure_falls_through(self):
        candidate = sja.Candidate(
            "answer", 0.91, "medium",
            "Keep the public signature and change only the internal branch.",
            "supported",
        )

        def provider_result(name, _prompt):
            if name == "openrouter":
                raise RuntimeError("quota")
            return candidate

        with (
            mock.patch.object(
                sja, "_provider_order", return_value=("openrouter", "groq")
            ),
            mock.patch.object(sja, "_call_provider", side_effect=provider_result),
        ):
            answer, provider = sja.answer_jules("Pick the minimal implementation.")
        self.assertEqual(provider, "groq")
        self.assertIn("public signature", answer)


if __name__ == "__main__":
    unittest.main()
