"""Layered Sonu settings with an external trust boundary.

Global settings live in ``~/.sonu/settings.json``. Repository-controlled
``sonu.settings.json`` files are untrusted by default: they may only add tool
denials. All other project overrides, especially hooks, YOLO and allow-lists,
require the exact canonical project path in the global ``trusted_projects``
list. A repository cannot grant that trust to itself.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path


DEFAULTS = {
    "yolo": False,
    "max_tool_timeout": 600,
    "allow_tools": [],
    "deny_tools": [],
    "hooks": {
        "pre_tool": [],
        "post_tool": [],
        "on_response": [],
    },
    "model": None,
    "provider": None,
    "auto_memory": True,
    "vscode_bridge": True,
    "vscode_bridge_port": 7723,
    # Global-only. Exact canonical paths; parent directories do not imply trust.
    "trusted_projects": [],
}

_GLOBAL_ONLY_KEYS = frozenset({"trusted_projects"})
_UNTRUSTED_PROJECT_KEYS = frozenset({"deny_tools"})
_HOOK_TYPES = frozenset(DEFAULTS["hooks"])


def _canonical_path(value: str | os.PathLike[str]) -> str:
    return os.path.normcase(str(Path(value).expanduser().resolve(strict=False)))


def _validated_value(key: str, value):
    """Return a normalized setting or ``None`` when its type/range is unsafe."""
    if key in {"yolo", "auto_memory", "vscode_bridge"}:
        return value if isinstance(value, bool) else None
    if key == "max_tool_timeout":
        return value if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 3600 else None
    if key == "vscode_bridge_port":
        return value if isinstance(value, int) and not isinstance(value, bool) and 1024 <= value <= 65535 else None
    if key in {"allow_tools", "deny_tools", "trusted_projects"}:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            return None
        return list(dict.fromkeys(item for item in value if item.strip()))
    if key in {"model", "provider"}:
        return value if value is None or isinstance(value, str) else None
    return None


class HarnessSettings:
    def __init__(
        self,
        project_dir: str | None = None,
        *,
        global_settings_path: str | os.PathLike[str] | None = None,
    ):
        self._project_dir = Path(project_dir or os.getcwd()).expanduser().resolve(strict=False)
        self._global_settings_path = Path(
            global_settings_path or (Path.home() / ".sonu" / "settings.json")
        ).expanduser()
        self._data = copy.deepcopy(DEFAULTS)
        self._project_updates: dict = {}
        self._ignored_project_keys: set[str] = set()
        self._project_settings_trusted = False
        self._load_layers()

    @staticmethod
    def _read_mapping(path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            with path.open("r", encoding="utf-8") as handle:
                value = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def _merge(self, overrides: dict, *, allow_global_only: bool) -> None:
        for key, value in overrides.items():
            if key not in DEFAULTS:
                continue
            if key in _GLOBAL_ONLY_KEYS and not allow_global_only:
                continue
            if key == "hooks":
                if not isinstance(value, dict):
                    continue
                for hook_type, commands in value.items():
                    if hook_type not in _HOOK_TYPES or not isinstance(commands, list):
                        continue
                    if all(isinstance(command, str) and command.strip() for command in commands):
                        self._data["hooks"][hook_type] = list(commands)
                continue
            validated = _validated_value(key, value)
            if validated is not None:
                self._data[key] = copy.deepcopy(validated)

    def _load_layers(self) -> None:
        global_overrides = self._read_mapping(self._global_settings_path)
        self._merge(global_overrides, allow_global_only=True)

        trusted_values = self._data.get("trusted_projects", [])
        trusted = {
            _canonical_path(path)
            for path in trusted_values
            if isinstance(path, (str, os.PathLike)) and str(path).strip()
        }
        self._project_settings_trusted = _canonical_path(self._project_dir) in trusted

        project_layers = (
            self._project_dir / "sonu.settings.json",
            self._project_dir / ".sonu" / "settings.json",
        )
        for path in project_layers:
            overrides = self._read_mapping(path)
            if self._project_settings_trusted:
                self._merge(overrides, allow_global_only=False)
                continue

            # Untrusted repositories may only make policy stricter. Their deny
            # entries are unioned so they cannot erase global denials.
            project_denials = overrides.get("deny_tools", [])
            if isinstance(project_denials, list):
                current = self._data.get("deny_tools", [])
                merged = list(dict.fromkeys([
                    *(item for item in current if isinstance(item, str)),
                    *(item for item in project_denials if isinstance(item, str)),
                ]))
                self._data["deny_tools"] = merged
            self._ignored_project_keys.update(set(overrides) - _UNTRUSTED_PROJECT_KEYS)

    @property
    def project_settings_trusted(self) -> bool:
        return self._project_settings_trusted

    @property
    def ignored_project_keys(self) -> tuple[str, ...]:
        return tuple(sorted(self._ignored_project_keys))

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value) -> None:
        if key in _GLOBAL_ONLY_KEYS:
            raise ValueError(f"{key} kann nur in den globalen Sonu-Settings gesetzt werden")
        self._data[key] = copy.deepcopy(value)
        self._project_updates[key] = copy.deepcopy(value)

    def save_project(self) -> None:
        """Persist explicit updates without copying global settings into a repo."""
        if not self._project_settings_trusted:
            raise PermissionError(
                "Projekt-Settings sind nicht vertraut; Pfad zuerst global in trusted_projects freigeben"
            )
        path = self._project_dir / "sonu.settings.json"
        current = self._read_mapping(path)
        current.update(self._project_updates)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2, ensure_ascii=False)

    def __repr__(self):
        return (
            "HarnessSettings("
            f"project={self._project_dir!s}, trusted={self._project_settings_trusted}, "
            f"ignored_keys={self.ignored_project_keys!r})"
        )
