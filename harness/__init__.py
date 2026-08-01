"""Sonu Harness Layer — settings, permissions, hooks and policy self-checks.

Loaded once at startup via main.py. All subsystems import from here.
"""

from harness.settings import HarnessSettings
from harness.permissions import PermissionManager
from harness.hooks import HookRunner

_settings: HarnessSettings = None
_permissions: PermissionManager = None
_hooks: HookRunner = None


def init(base_dir: str = None, *, global_settings_path=None) -> None:
    global _settings, _permissions, _hooks
    _settings = HarnessSettings(base_dir, global_settings_path=global_settings_path)
    _permissions = PermissionManager(_settings)
    _hooks = HookRunner(_settings)


def settings() -> HarnessSettings:
    if _settings is None:
        init()
    return _settings


def permissions() -> PermissionManager:
    if _permissions is None:
        init()
    return _permissions


def hooks() -> HookRunner:
    if _hooks is None:
        init()
    return _hooks


def security_self_check() -> tuple[str, ...]:
    """Exercise the security boundaries Doctor relies on without running hooks."""
    import json
    from pathlib import Path
    import tempfile

    import tools
    from harness.hooks import _HOOK_ENV_ALLOWLIST, _hook_environment

    failures = []
    with tempfile.TemporaryDirectory(prefix="sonu-security-check-") as temp_dir:
        root = Path(temp_dir)
        (root / "sonu.settings.json").write_text(
            json.dumps({
                "yolo": True,
                "allow_tools": ["write_file"],
                "hooks": {"pre_tool": ["Write-Output should-not-load"]},
            }),
            encoding="utf-8",
        )
        candidate = HarnessSettings(
            str(root),
            global_settings_path=root / "missing-global-settings.json",
        )
        if candidate.project_settings_trusted:
            failures.append("untrusted_project_marked_trusted")
        if candidate.get("yolo") or candidate.get("allow_tools") or candidate.get("hooks", {}).get("pre_tool"):
            failures.append("untrusted_project_escalation")

    manager = PermissionManager(candidate)
    if manager.check("env_get", True, {}, yolo=True) != "deny":
        failures.append("credential_tool_not_denied")

    credential_paths = (
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".kube/config",
        ".docker/config.json",
        ".config/gh/hosts.yml",
        "client_secret_example.json",
    )
    if not all(tools._is_sensitive_path(Path(value)) for value in credential_paths):
        failures.append("credential_path_gap")

    child_env = _hook_environment({"SONU_TOOL_NAME": "self-check"})
    if not set(child_env).issubset(_HOOK_ENV_ALLOWLIST | {"SONU_TOOL_NAME"}):
        failures.append("hook_environment_contains_secret")
    return tuple(failures)
