import json
from types import SimpleNamespace

import tools
from openai_agent import OpenAICompatibleAgent


def test_delegated_tool_allowlist_filters_schema(monkeypatch):
    monkeypatch.setenv("SONU_DELEGATED_ALLOWED_TOOLS", "read_file,git_status")
    names = {
        item.name
        for item in tools.get_tool_object().function_declarations
    }
    assert names == {"read_file", "git_status"}


def test_delegated_tool_denied(monkeypatch):
    monkeypatch.setenv("SONU_DELEGATED_ALLOWED_TOOLS", "read_file")
    assert "delegated_tool_denied" in tools.dispatch("run_shell", {"command": "echo no"})


def test_delegated_write_scope_allows_nested_path(tmp_path, monkeypatch):
    import __main__

    monkeypatch.setenv("SONU_DELEGATED_ALLOWED_TOOLS", "write_file")
    monkeypatch.setenv("SONU_DELEGATED_WRITE_ROOTS", str(tmp_path))
    monkeypatch.setattr(__main__, "ui", SimpleNamespace(yolo=True), raising=False)
    target = tmp_path / "nested" / "ok.txt"
    result = tools.dispatch("write_file", {"path": str(target), "content": "ok"})
    assert result.startswith("OK:")
    assert target.read_text(encoding="utf-8") == "ok"


def test_delegated_write_scope_denies_escape(tmp_path, monkeypatch):
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside.txt"
    allowed.mkdir()
    monkeypatch.setenv("SONU_DELEGATED_ALLOWED_TOOLS", "write_file")
    monkeypatch.setenv("SONU_DELEGATED_WRITE_ROOTS", str(allowed))
    result = tools.dispatch("write_file", {"path": str(outside), "content": "no"})
    assert "delegated_scope" in result
    assert not outside.exists()


def test_delegated_edit_many_checks_every_path(tmp_path, monkeypatch):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    inside = allowed / "in.txt"
    outside = tmp_path / "out.txt"
    inside.write_text("a", encoding="utf-8")
    outside.write_text("a", encoding="utf-8")
    monkeypatch.setenv("SONU_DELEGATED_ALLOWED_TOOLS", "edit_many")
    monkeypatch.setenv("SONU_DELEGATED_WRITE_ROOTS", str(allowed))
    edits = [
        {"path": str(inside), "old_string": "a", "new_string": "b"},
        {"path": str(outside), "old_string": "a", "new_string": "b"},
    ]
    result = tools.dispatch("edit_many", {"edits_json": json.dumps(edits)})
    assert "delegated_scope" in result
    assert inside.read_text(encoding="utf-8") == "a"


def test_delegated_openai_schema_does_not_expose_skill_activation(monkeypatch):
    monkeypatch.setenv("SONU_DELEGATED_JOB", "1")
    monkeypatch.setenv("SONU_DELEGATED_ALLOWED_TOOLS", "read_file")
    agent = OpenAICompatibleAgent.__new__(OpenAICompatibleAgent)
    specs = agent._get_tool_specs()
    names = {item["function"]["name"] for item in specs}
    assert names == {"read_file"}
