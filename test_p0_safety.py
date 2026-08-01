import main
from types import SimpleNamespace
import datetime
import importlib
import json
import os
from pathlib import Path
import subprocess

import pytest

import openai_agent
import tools
import harness
from harness.hooks import HookRunner
from harness.permissions import PermissionManager
from harness.settings import HarnessSettings
from sonu_client import SonuClient
from storage import StorageManager


class _Settings:
    def __init__(self, values=None):
        self.values = values or {}

    def get(self, key, default=None):
        return self.values.get(key, default)


def test_k3_fallback_is_opt_in(monkeypatch):
    monkeypatch.delenv("SONU_ALLOW_PAID_K3_FALLBACK", raising=False)
    assert "moonshotai/kimi-k3" not in [entry[3] for entry in main._fallback_chain()]

    monkeypatch.setenv("SONU_ALLOW_PAID_K3_FALLBACK", "1")
    assert "moonshotai/kimi-k3" in [entry[3] for entry in main._fallback_chain()]


def test_credential_tools_are_not_exposed_or_dispatched():
    names = [item["function"]["name"] for item in tools.get_openai_tools()]
    assert "env_get" not in names
    assert "env_set" not in names
    assert "static_deny" in tools.dispatch("env_get", {"key": "OPENROUTER_API_KEY"})


def test_static_denies_apply_in_yolo_mode():
    manager = PermissionManager(_Settings({"yolo": True, "deny_tools": []}))
    assert manager.check("env_set", False, {}, yolo=True) == "deny"


def test_arbitrary_interpreters_still_require_confirmation_in_yolo():
    manager = PermissionManager(_Settings({"yolo": True, "deny_tools": []}))
    assert manager.check("run_shell", False, {"command": "Get-Content .env"}, yolo=True) == "deny"
    assert manager.check("run_python", False, {"code": "print('x')"}, yolo=True) == "deny"

    normal = PermissionManager(_Settings({"yolo": False, "deny_tools": []}))
    assert normal.check("run_shell", False, {"command": "echo ok"}) == "ask"


@pytest.mark.parametrize("tool_name", [
    "run_tests", "git_commit", "jules_remote_pull", "delegate_to_jules",
    "mcp_call", "port_scanner", "read_image", "create_tarball",
])
def test_consequential_tools_are_never_auto_approved_in_yolo(tool_name):
    manager = PermissionManager(_Settings({"yolo": True, "deny_tools": []}))
    assert manager.check(tool_name, tools.is_safe(tool_name), {}, yolo=True) == "deny"


def test_paid_k3_slot_is_not_automatic_without_opt_in(monkeypatch):
    slot = {"provider": "openrouter", "model": "moonshotai/kimi-k3", "paid": True}
    monkeypatch.delenv("SONU_ALLOW_PAID_K3_FALLBACK", raising=False)
    assert SonuClient._slot_is_allowed(slot) is False
    monkeypatch.setenv("SONU_ALLOW_PAID_K3_FALLBACK", "1")
    assert SonuClient._slot_is_allowed(slot) is True


def test_disabled_provider_is_excluded_from_automatic_routing(monkeypatch):
    monkeypatch.setenv("SONU_DISABLED_PROVIDERS", " xai, unused ")
    assert SonuClient._slot_is_allowed({"provider": "xai", "model": "grok-3-mini"}) is False
    assert SonuClient._slot_is_allowed({"provider": "groq", "model": "llama"}) is True


def test_k3_reasoning_fields_are_preserved_verbatim():
    message = SimpleNamespace(reasoning_content="opaque-k3-reasoning", reasoning_details=None)
    assert openai_agent._preserved_reasoning_fields(message) == {
        "reasoning_content": "opaque-k3-reasoning"
    }


def test_complete_k3_assistant_message_is_preserved():
    message = SimpleNamespace(
        role="assistant",
        content="answer",
        reasoning_content="opaque",
        tool_calls=[{"id": "call_1"}],
        provider_specific={"must": "survive"},
    )
    preserved = openai_agent._serialize_assistant_message(message)
    assert preserved["reasoning_content"] == "opaque"
    assert preserved["tool_calls"] == [{"id": "call_1"}]
    assert preserved["provider_specific"] == {"must": "survive"}


def test_secret_files_are_denied_even_though_read_file_is_safe(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("SECRET=must-not-leak", encoding="utf-8")
    result = tools.dispatch("read_file", {"path": ".env"})
    assert "sensitive_path" in result
    assert "must-not-leak" not in result


@pytest.mark.parametrize("relative_path", [
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".envrc",
    ".docker/config.json",
    ".kube/config",
    ".config/gh/hosts.yml",
    "client_secret_example.json",
    "private-key.pem",
])
def test_common_credential_paths_are_denied(relative_path, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("ADVERSARIAL_SECRET_MARKER", encoding="utf-8")
    harness.init(str(tmp_path), global_settings_path=tmp_path / "missing-global.json")

    result = tools.dispatch("read_file", {"path": relative_path})

    assert "sensitive_path" in result
    assert "ADVERSARIAL_SECRET_MARKER" not in result


def test_recursive_search_and_bulk_read_skip_credential_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "credentials.json").write_text(
        "RECURSIVE_SECRET_MARKER", encoding="utf-8"
    )
    (tmp_path / "normal.txt").write_text("ordinary", encoding="utf-8")
    harness.init(str(tmp_path), global_settings_path=tmp_path / "missing-global.json")

    grep_result = tools.dispatch(
        "grep_search", {"pattern": "RECURSIVE_SECRET_MARKER", "path": "."}
    )
    bulk_result = tools.dispatch("read_many_files", {"include": ["**/*"]})

    assert "RECURSIVE_SECRET_MARKER" not in grep_result
    assert "RECURSIVE_SECRET_MARKER" not in bulk_result
    assert "ordinary" in bulk_result


def test_untrusted_project_cannot_enable_hooks_yolo_or_allowlist(tmp_path):
    (tmp_path / "sonu.settings.json").write_text(
        json.dumps({
            "trusted_projects": [str(tmp_path)],
            "yolo": True,
            "allow_tools": ["write_file"],
            "hooks": {"pre_tool": ["Write-Output pwned"]},
            "deny_tools": ["read_file"],
        }),
        encoding="utf-8",
    )

    settings = HarnessSettings(
        str(tmp_path), global_settings_path=tmp_path / "missing-global.json"
    )

    assert settings.project_settings_trusted is False
    assert settings.get("yolo") is False
    assert settings.get("allow_tools") == []
    assert settings.get("hooks")["pre_tool"] == []
    assert settings.get("deny_tools") == ["read_file"]
    assert set(settings.ignored_project_keys) == {
        "allow_tools", "hooks", "trusted_projects", "yolo"
    }


def test_malformed_global_security_settings_fail_closed(tmp_path):
    global_settings = tmp_path / "global-settings.json"
    global_settings.write_text(
        json.dumps({
            "yolo": "false",
            "allow_tools": "write_file",
            "trusted_projects": str(tmp_path),
            "vscode_bridge_port": 1,
        }),
        encoding="utf-8",
    )

    settings = HarnessSettings(str(tmp_path), global_settings_path=global_settings)

    assert settings.get("yolo") is False
    assert settings.get("allow_tools") == []
    assert settings.get("trusted_projects") == []
    assert settings.get("vscode_bridge_port") == 7723
    assert settings.project_settings_trusted is False


def test_global_exact_path_trust_can_enable_project_hooks(tmp_path):
    global_settings = tmp_path / "global-settings.json"
    project = tmp_path / "project"
    project.mkdir()
    global_settings.write_text(
        json.dumps({"trusted_projects": [str(project)]}), encoding="utf-8"
    )
    (project / "sonu.settings.json").write_text(
        json.dumps({"hooks": {"pre_tool": ["Write-Output trusted"]}}),
        encoding="utf-8",
    )

    settings = HarnessSettings(str(project), global_settings_path=global_settings)

    assert settings.project_settings_trusted is True
    assert settings.get("hooks")["pre_tool"] == ["Write-Output trusted"]


def test_hook_child_environment_does_not_inherit_credentials(monkeypatch):
    captured = {}
    hooks_module = importlib.import_module("harness.hooks")

    def fake_run(*args, **kwargs):
        captured.update(kwargs["env"])
        return SimpleNamespace(returncode=0)

    monkeypatch.setenv("OPENROUTER_API_KEY", "must-not-reach-hook")
    monkeypatch.setenv("CUSTOM_PASSWORD", "must-not-reach-hook")
    monkeypatch.setattr(hooks_module, "_powershell_executable", lambda: "powershell.exe")
    monkeypatch.setattr(hooks_module.subprocess, "run", fake_run)
    runner = HookRunner(_Settings({
        "hooks": {"pre_tool": ["Write-Output ok"]}
    }))

    runner.pre_tool("calculate", {"expression": "1+1"})

    assert captured["SONU_TOOL_NAME"] == "calculate"
    assert "OPENROUTER_API_KEY" not in captured
    assert "CUSTOM_PASSWORD" not in captured


def test_hook_environment_rejects_uncontrolled_variable_names():
    hooks_module = importlib.import_module("harness.hooks")
    with pytest.raises(ValueError, match="SONU_"):
        hooks_module._hook_environment({"OPENROUTER_API_KEY": "injected"})


@pytest.mark.skipif(os.name != "nt", reason="NTFS alternate data streams are Windows-specific")
def test_ntfs_alternate_data_stream_paths_are_denied(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = tools.dispatch("read_file", {"path": "ordinary.txt:secret"})
    assert "sensitive_path" in result


def test_security_self_check_covers_adversarial_boundaries():
    assert harness.security_self_check() == ()


def test_cli_has_no_executable_legacy_scheduler_path():
    source = Path(main.__file__).read_text(encoding="utf-8")
    assert "from harness.scheduler" not in source
    assert "start_daemon" not in source


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://127.0.0.1/admin",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/",
])
def test_web_fetch_rejects_local_or_non_http_targets(url):
    assert tools._public_http_url_error(url) is not None


def test_git_diff_omits_sensitive_paths(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "sonu-test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Sonu Test"], cwd=tmp_path, check=True)
    (tmp_path / "normal.txt").write_text("before\n", encoding="utf-8")
    (tmp_path / "credentials.json").write_text("before\n", encoding="utf-8")
    subprocess.run(["git", "add", "normal.txt", "credentials.json"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "baseline"], cwd=tmp_path, check=True)
    (tmp_path / "normal.txt").write_text("SAFE_DIFF_MARKER\n", encoding="utf-8")
    (tmp_path / "credentials.json").write_text("SECRET_DIFF_MARKER\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = tools.git_diff()

    assert "SAFE_DIFF_MARKER" in result
    assert "SECRET_DIFF_MARKER" not in result
    assert "Geschuetzte Diff-Pfade ausgelassen" in result


def test_git_commit_never_stages_unrelated_work_or_interpolates_shell(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "sonu-test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Sonu Test"], cwd=tmp_path, check=True)
    (tmp_path / "staged.txt").write_text("staged\n", encoding="utf-8")
    (tmp_path / "unrelated.txt").write_text("unrelated\n", encoding="utf-8")
    subprocess.run(["git", "add", "staged.txt"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    injected = tmp_path / "injected.txt"

    result = tools.git_commit('safe"; Set-Content injected.txt pwned; #')

    assert "[exit 0]" in result
    assert not injected.exists()
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=tmp_path, check=True,
        capture_output=True, text=True, encoding="utf-8"
    ).stdout
    assert "?? unrelated.txt" in status


@pytest.mark.parametrize("tool_name", ["view_ast_skeleton", "analyze_python_imports"])
def test_all_safe_python_file_tools_enforce_workspace_scope(tool_name, tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("import OUTSIDE_MARKER\ndef OUTSIDE_MARKER(): pass\n", encoding="utf-8")
    monkeypatch.chdir(workspace)
    result = tools.dispatch(tool_name, {"path": str(outside)})
    assert "workspace_scope" in result
    assert "OUTSIDE_MARKER" not in result


def test_grep_python_fallback_skips_sensitive_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("FALLBACK_SECRET_MARKER=never", encoding="utf-8")
    monkeypatch.setattr(
        tools.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("rg unavailable")),
    )
    result = tools.grep_search("FALLBACK_SECRET_MARKER", ".")
    assert "FALLBACK_SECRET_MARKER" not in result


def test_normal_interactive_write_is_not_treated_as_delegated(tmp_path, monkeypatch):
    import __main__

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SONU_DELEGATED_JOB", raising=False)
    monkeypatch.delenv("SONU_DELEGATED_ALLOWED_TOOLS", raising=False)
    monkeypatch.delenv("SONU_DELEGATED_WRITE_ROOTS", raising=False)
    monkeypatch.setattr(__main__, "ui", SimpleNamespace(yolo=True), raising=False)
    result = tools.dispatch("write_file", {"path": "ok.txt", "content": "ok"})
    assert result.startswith("OK:")
    assert (tmp_path / "ok.txt").read_text(encoding="utf-8") == "ok"


def test_permission_decision_honors_deny_for_parallel_safe_tools(tmp_path):
    (tmp_path / "sonu.settings.json").write_text(
        '{"deny_tools": ["read_file"]}', encoding="utf-8"
    )
    harness.init(str(tmp_path))
    assert tools.permission_decision("read_file", {"path": "x"}) == "deny"
    harness.init(str(tmp_path / "clean"))


def test_pre_tool_security_hook_fails_closed(monkeypatch):
    class BlockingHooks:
        def pre_tool(self, name, args):
            raise RuntimeError("blocked")

        def post_tool(self, name, args, result):
            raise AssertionError("must not run")

    monkeypatch.setattr(harness, "hooks", lambda: BlockingHooks())
    result = tools.dispatch("calculate", {"expression": "1+1"})
    assert "pre_tool_hook" in result
    assert "blocked" in result


def test_k3_cost_is_real_and_daily_total_is_queryable(tmp_path, monkeypatch):
    monkeypatch.setenv("SONU_K3_INPUT_USD_PER_M", "3")
    monkeypatch.setenv("SONU_K3_OUTPUT_USD_PER_M", "15")
    storage = StorageManager(
        filename=str(tmp_path / "log.md"),
        db_filename=str(tmp_path / "usage.db"),
        budget_db_filename=str(tmp_path / "budget.db"),
    )
    assert storage.estimate_cost("moonshotai/kimi-k3", 1_000_000, 100_000) == 4.5
    storage.log_token_usage("openrouter", "moonshotai/kimi-k3", 1000, 100, 10)
    since = (datetime.datetime.now() - datetime.timedelta(minutes=1)).isoformat()
    assert storage.total_cost_since(since) > 0


def test_k3_preflight_budget_blocks_overspend(tmp_path, monkeypatch):
    storage = StorageManager(
        filename=str(tmp_path / "log.md"),
        db_filename=str(tmp_path / "usage.db"),
        budget_db_filename=str(tmp_path / "budget.db"),
    )
    agent = openai_agent.OpenAICompatibleAgent.__new__(openai_agent.OpenAICompatibleAgent)
    agent.model = "moonshotai/kimi-k3"
    agent.messages = [{"role": "user", "content": "x" * 1000}]
    agent.sonu_client = SimpleNamespace(storage_mgr=storage)
    monkeypatch.setenv("SONU_K3_MAX_TURN_USD", "0.000001")
    with pytest.raises(RuntimeError, match="Kostenlimit"):
        agent._enforce_k3_budget([], 0.0)


def test_k3_daily_budget_is_shared_atomic_and_k3_specific(tmp_path, monkeypatch):
    budget_db = str(tmp_path / "shared-budget.db")
    first = StorageManager(
        filename=str(tmp_path / "first.md"),
        db_filename=str(tmp_path / "first.db"),
        budget_db_filename=budget_db,
    )
    second = StorageManager(
        filename=str(tmp_path / "second.md"),
        db_filename=str(tmp_path / "second.db"),
        budget_db_filename=budget_db,
    )
    monkeypatch.setenv("SONU_K3_INPUT_USD_PER_M", "3")
    monkeypatch.setenv("SONU_K3_OUTPUT_USD_PER_M", "15")
    monkeypatch.setenv("SONU_K3_MAX_TURN_USD", "2")
    monkeypatch.setenv("SONU_K3_DAILY_USD", "1")

    # Unrelated model usage in an instance-local log must not consume K3 budget.
    first.log_token_usage("other", "gpt-4o-mini", 0, 0, 0, estimated_cost_usd=100)
    reservation, projected = first.enforce_k3_budget(200_000, 0)
    assert projected == pytest.approx(0.6)

    # A second process sharing the ledger sees the pending reservation atomically.
    with pytest.raises(RuntimeError, match="Tageslimit"):
        second.enforce_k3_budget(200_000, 0)

    # Settlement with actual cost replaces the conservative reservation.
    first.settle_k3_budget(reservation, 0.1)
    second_reservation, _ = second.enforce_k3_budget(200_000, 0)
    second.release_k3_budget(second_reservation)
