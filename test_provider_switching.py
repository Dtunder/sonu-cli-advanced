from types import SimpleNamespace

import openai_agent
from sonu_client import SonuClient
from terminal_ui import TerminalUI
import tools


class _FakeAgent:
    def __init__(self, provider_name, model, sonu_client):
        self.provider_name = provider_name
        self.model = model
        self.messages = [{"role": "system", "content": "test"}]

    def _build_system_message(self):
        return None

    def sync_history(self, history):
        return None

    def sync_openai_history(self, messages):
        self.messages.extend(messages)


def _bare_client():
    client = SonuClient.__new__(SonuClient)
    client.provider = "gemini"
    client.model_name = "gemini-3.5-flash"
    client.oa_agents = {}
    client._pool = SimpleNamespace(_store=SimpleNamespace())
    client._chat = None
    client._client = None
    client._current_key_index = -1
    client.model_manually_set = False
    return client


def test_non_gemini_model_switch_does_not_initialize_gemini(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(openai_agent, "OpenAICompatibleAgent", _FakeAgent)
    client = _bare_client()
    client._ensure_client = lambda: (_ for _ in ()).throw(
        AssertionError("Gemini client must not initialize for OpenRouter")
    )

    client.set_model("nvidia/nemotron-3-super-120b-a12b:free")

    assert client.provider == "openrouter"
    assert client.model_name == "nvidia/nemotron-3-super-120b-a12b:free"
    assert client.oa_agents["openrouter"].model == client.model_name


def test_explicit_k3_model_selects_openrouter_without_enabling_auto_fallback(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("SONU_ALLOW_PAID_K3_FALLBACK", raising=False)
    monkeypatch.setattr(openai_agent, "OpenAICompatibleAgent", _FakeAgent)
    client = _bare_client()
    client._ensure_client = lambda: (_ for _ in ()).throw(
        AssertionError("Gemini client must not initialize for explicit K3")
    )

    client.set_model("moonshotai/kimi-k3", manual=True)

    assert client.provider == "openrouter"
    assert client.model_name == "moonshotai/kimi-k3"
    assert client.model_manually_set is True


def test_terminal_ui_is_not_yolo_by_default():
    assert TerminalUI().yolo is False


def test_empty_directory_path_means_current_directory():
    result = tools.list_dir("")
    assert "FEHLER" not in result
