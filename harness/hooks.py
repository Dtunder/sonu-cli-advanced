"""Trusted hook runner with a credential-free child environment."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from harness.settings import HarnessSettings


_HOOK_ENV_ALLOWLIST = frozenset({
    "APPDATA",
    "COMSPEC",
    "LANG",
    "LOCALAPPDATA",
    "PATH",
    "PATHEXT",
    "SYSTEMDRIVE",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "WINDIR",
})


def _hook_environment(env_extra: dict) -> dict[str, str]:
    """Return only OS plumbing plus the explicit, non-secret hook payload."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _HOOK_ENV_ALLOWLIST
    }
    if not all(isinstance(key, str) and key.startswith("SONU_") for key in env_extra):
        raise ValueError("Hook-Payload darf nur kontrollierte SONU_-Variablen enthalten")
    env.update({key: str(value) for key, value in env_extra.items()})
    return env


def _powershell_executable() -> str:
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    if system_root:
        candidate = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if candidate.is_file():
            return str(candidate)
    executable = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not executable:
        raise RuntimeError("PowerShell fuer Sonu-Hook nicht gefunden")
    return str(Path(executable).resolve(strict=False))


class HookRunner:
    def __init__(self, settings: "HarnessSettings"):
        self._settings = settings

    def _run_hooks(self, hook_type: str, env_extra: dict, *, fail_closed: bool = False) -> None:
        commands = self._settings.get("hooks", {}).get(hook_type, [])
        if not commands:
            return
        if not isinstance(commands, list) or not all(
            isinstance(command, str) and command.strip() for command in commands
        ):
            if fail_closed:
                raise RuntimeError(f"{hook_type}-Hook-Konfiguration ist ungueltig")
            return

        env = _hook_environment(env_extra)
        executable = _powershell_executable()
        for command in commands:
            try:
                completed = subprocess.run(
                    [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command],
                    env=env,
                    timeout=30,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    shell=False,
                )
                if fail_closed and completed.returncode != 0:
                    raise RuntimeError(
                        f"{hook_type}-Hook fehlgeschlagen (exit {completed.returncode})"
                    )
            except Exception:
                if fail_closed:
                    raise

    def pre_tool(self, tool_name: str, args: dict) -> None:
        self._run_hooks("pre_tool", {
            "SONU_TOOL_NAME": tool_name,
            "SONU_TOOL_ARGS": json.dumps(args or {}, ensure_ascii=False),
        }, fail_closed=True)

    def post_tool(self, tool_name: str, args: dict, result: str) -> None:
        self._run_hooks("post_tool", {
            "SONU_TOOL_NAME": tool_name,
            "SONU_TOOL_ARGS": json.dumps(args or {}, ensure_ascii=False),
            "SONU_TOOL_RESULT": result[:2000] if result else "",
        })

    def on_response(self, response: str) -> None:
        self._run_hooks("on_response", {
            "SONU_RESPONSE": response[:4000] if response else "",
        })
