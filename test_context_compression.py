import unittest
from unittest.mock import patch
from google.genai import types
from context_compressor import (
    apply_observation_masking_openai,
    apply_observation_masking_gemini,
    prune_text_with_span_protect,
    get_model_limit,
    count_openai_message_tokens,
    compress_openai_messages,
)
from sonu_client import SonuClient

class TestContextCompressionAndOptimizations(unittest.TestCase):

    def test_apply_observation_masking_openai(self):
        # Last 6 messages (3 turns) are kept intact by default
        messages = [
            {"role": "user", "content": "hello"},
            {"role": "tool", "content": "very long output " * 50},  # Older than last 6 messages
            {"role": "assistant", "content": "thinking"},
            {"role": "user", "content": "query 2"},
            {"role": "assistant", "content": "thinking 2"},
            {"role": "user", "content": "query 3"},
            {"role": "assistant", "content": "thinking 3"},
            {"role": "tool", "content": "very long output intact " * 50}  # Within last 6 messages
        ]

        masked = apply_observation_masking_openai(messages, keep_last_turns=3)

        # Older tool message should be masked
        self.assertTrue("[Output Masked" in masked[1]["content"])
        # Recent tool message should remain intact
        self.assertTrue("very long output intact" in masked[7]["content"])

    def test_apply_observation_masking_gemini(self):
        class DummyPart:
            def __init__(self, text=None, function_response=None):
                self.text = text
                self.function_response = function_response

        class DummyFunctionResponse:
            def __init__(self, response):
                self.response = response

        class DummyContent:
            def __init__(self, parts):
                self.parts = parts

        part_old_tool = DummyPart(function_response=DummyFunctionResponse(response={"result": "very long result " * 50}))
        part_recent_tool = DummyPart(function_response=DummyFunctionResponse(response={"result": "very long result " * 50}))

        history = [
            DummyContent(parts=[part_old_tool]),
            DummyContent(parts=[DummyPart(text="assistant response")]),
            DummyContent(parts=[DummyPart(text="user query")]),
            DummyContent(parts=[DummyPart(text="assistant response")]),
            DummyContent(parts=[part_recent_tool])
        ]

        masked = apply_observation_masking_gemini(history, keep_last_turns=2)

        # Older tool part should be masked
        self.assertTrue("[Output Masked" in part_old_tool.function_response.response["result"])
        # Recent tool part should remain intact
        self.assertTrue("very long result" in part_recent_tool.function_response.response["result"])

    def test_prune_text_with_span_protect(self):
        text = (
            "This is a description line that can be pruned.\n"
            "# This is a header, do not prune.\n"
            "{\n"
            '  "key": "value",\n'
            "}\n"
            "Another prunable descriptive line."
        )
        pruned = prune_text_with_span_protect(text, target_ratio=0.5)
        # Structural elements must be preserved
        self.assertIn("# This is a header", pruned)
        self.assertIn('"key": "value"', pruned)
        # Description lines can be pruned
        self.assertNotIn("This is a description line", pruned)

    def test_constrained_decoding_init(self):
        client = SonuClient()
        self.assertIsNone(client.response_schema)
        self.assertIsNone(client.response_mime_type)

    def test_k3_uses_its_long_context_budget(self):
        self.assertEqual(get_model_limit("moonshotai/kimi-k3"), 1_048_576)

    def test_openai_token_count_includes_reasoning_and_tool_arguments(self):
        base = [{"role": "assistant", "content": "ok"}]
        rich = [{
            "role": "assistant",
            "content": "ok",
            "reasoning_content": "reasoning " * 100,
            "tool_calls": [{"function": {"arguments": "payload " * 100}}],
        }]
        self.assertGreater(
            count_openai_message_tokens(rich, "moonshotai/kimi-k3"),
            count_openai_message_tokens(base, "moonshotai/kimi-k3"),
        )

    def test_k3_compaction_is_local_and_retained_message_stays_verbatim(self):
        retained = {
            "role": "assistant",
            "content": "result",
            "reasoning_content": "opaque",
            "provider_specific": {"keep": True},
        }
        messages = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "old request"},
            retained,
            {"role": "user", "content": "new request"},
            {"role": "assistant", "content": "new result"},
        ]
        with patch("context_compressor.count_openai_message_tokens", return_value=400_000), \
             patch("context_compressor.summarize_messages_openai", side_effect=AssertionError("paid call")):
            compacted = compress_openai_messages(messages, "moonshotai/kimi-k3", object())
        assert retained in compacted
        assert compacted[2] is retained


if __name__ == '__main__':
    unittest.main()
