import unittest
from unittest.mock import MagicMock
from google.genai import types

from context_compressor import (
    count_tokens,
    get_model_limit,
    compress_openai_messages,
    summarize_messages_openai,
    compress_gemini_history,
    summarize_messages_gemini
)

class TestContextCompressor(unittest.TestCase):

    def test_count_tokens(self):
        # A simple test string
        text = "This is a simple test string."
        count = count_tokens(text)
        self.assertTrue(count > 0, "Token count should be greater than 0")

    def test_get_model_limit(self):
        self.assertEqual(get_model_limit("gpt-4o"), 128000)
        self.assertEqual(get_model_limit("gemini-1.5-flash"), 1000000)
        self.assertEqual(get_model_limit("claude-3-opus"), 200000)
        self.assertEqual(get_model_limit("unknown-model"), 128000)

    def test_compress_openai_messages_no_compression_needed(self):
        messages = [{"role": "system", "content": "System instruction"}]
        messages += [{"role": "user", "content": "Hello"}]
        messages += [{"role": "assistant", "content": "Hi there!"}]

        # With threshold of 128k * 0.7 = 89600, this should not trigger compression
        mock_agent = MagicMock()
        compressed = compress_openai_messages(messages, "gpt-4o", mock_agent, keep_last_n_turns=10)

        self.assertEqual(len(compressed), 3)
        self.assertEqual(compressed, messages)

    def test_compress_openai_messages_compression_needed(self):
        mock_agent = MagicMock()
        mock_agent.model = "gpt-4o"
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = "Summary of old messages."
        mock_agent.client.chat.completions.create.return_value = mock_response

        # We need to test the logic correctly. The threshold for gpt-4o is 89600.
        messages = [{"role": "system", "content": "System instruction"}]
        for i in range(20):
            messages.append({"role": "user", "content": f"User msg {i} " * 5000})
            messages.append({"role": "assistant", "content": f"Assistant msg {i} " * 5000})

        # History is 40. keep_last_n_turns is 10.
        # to_compress_count = 40 - 10 = 30
        compressed = compress_openai_messages(messages, "gpt-4o", mock_agent, keep_last_n_turns=10)

        # Expected: System + Summary + 10 remaining messages
        # Total resulting list = 1 (System) + 1 (Summary) + 10 = 12 messages.
        self.assertEqual(len(compressed), 12)
        self.assertEqual(compressed[0]["role"], "system")
        self.assertEqual(compressed[1]["role"], "user")
        self.assertTrue("ZUSAMMENFASSUNG ALTER CHATS" in compressed[1]["content"])

    def test_compress_gemini_history_no_compression(self):
        history = [
            types.Content(role="user", parts=[types.Part.from_text(text="Hello")]),
            types.Content(role="model", parts=[types.Part.from_text(text="Hi")])
        ]

        mock_client = MagicMock()
        compressed = compress_gemini_history(history, "gemini-1.5-flash", mock_client, keep_last_n_turns=10)
        self.assertEqual(len(compressed), 2)
        self.assertEqual(compressed, history)

    def test_compress_gemini_history_compression_needed(self):
        # We need a large history
        history = []
        for i in range(20): # 20 user, 20 model = 40 messages total
            history.append(types.Content(role="user", parts=[types.Part.from_text(text=f"User msg {i} " * 20000)]))
            history.append(types.Content(role="model", parts=[types.Part.from_text(text=f"Model msg {i} " * 20000)]))

        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "Summary of old messages."
        mock_client.models.generate_content.return_value = mock_response

        compressed = compress_gemini_history(history, "gemini-1.5-flash", mock_client, keep_last_n_turns=10)

        # Total history = 40. keep_last_n_turns = 10. to_compress_count = 30.
        # Result: User(Summary) + Model(Ok) + remaining 10 = 12 messages
        self.assertEqual(len(compressed), 12)
        self.assertEqual(compressed[0].role, "user")
        self.assertTrue("ZUSAMMENFASSUNG" in compressed[0].parts[0].text)
        self.assertEqual(compressed[1].role, "model")

if __name__ == '__main__':
    unittest.main()
