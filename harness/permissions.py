"""Permission manager — controls which tools need confirmation and which are always allowed/denied.

Rules (highest priority first):
1. deny_tools list → always block
2. allow_tools list (non-empty) → only these are auto-approved; everything else needs confirmation
3. yolo=True → approve all
4. tool.is_safe → auto-approve
5. Otherwise → ask
"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from harness.settings import HarnessSettings


class PermissionManager:
    # Credentials must never become model-readable or model-writable, including
    # in YOLO mode. Humans change provider configuration outside the agent.
    STATIC_DENY_TOOLS = frozenset({"env_get", "env_set"})
    # Arbitrary interpreters can bypass path guards. Even YOLO requires an
    # explicit human confirmation before granting them host access.
    ALWAYS_CONFIRM_TOOLS = frozenset({
        "run_shell",
        "run_python",
        "run_tests",
        "git_commit",
        "jules_remote_pull",
        "delegate_to_jules",
        "mcp_call",
        "port_scanner",
        "read_image",
        "create_tarball",
    })

    def __init__(self, settings: "HarnessSettings"):
        self._settings = settings

    def is_denied(self, tool_name: str) -> bool:
        return (
            tool_name in self.STATIC_DENY_TOOLS
            or tool_name in self._settings.get("deny_tools", [])
        )

    def is_auto_approved(self, tool_name: str, tool_is_safe: bool, *, yolo: bool = False) -> bool:
        if self.is_denied(tool_name):
            return False
        if tool_name in self.ALWAYS_CONFIRM_TOOLS:
            return False
        if yolo or self._settings.get("yolo", False):
            return True
        allow_list = self._settings.get("allow_tools", [])
        if allow_list:
            return tool_name in allow_list
        return tool_is_safe

    def check(self, tool_name: str, tool_is_safe: bool, args: dict, *, yolo: bool = False) -> str:
        """Returns 'allow', 'deny', or 'ask'."""
        if self.is_denied(tool_name):
            return "deny"
        if tool_name in self.ALWAYS_CONFIRM_TOOLS:
            if yolo or self._settings.get("yolo", False):
                return "deny"
            return "ask"
        if self.is_auto_approved(tool_name, tool_is_safe, yolo=yolo):
            return "allow"
        return "ask"
