"""Reads IDE selection context from .antigravity-ide/selection.json.

The file is written by the VS Code extension (or compatible tool) and has this shape:
{
  "file": "/absolute/path/to/file.py",
  "startLine": 42,
  "endLine": 55,
  "text": "selected code here",
  "timestamp": 1717000000.0
}

TTL: 10 seconds — stale selections are ignored to avoid confusing the agent.
"""

import json
import os
import time
from pathlib import Path


SELECTION_FILE_NAMES = [
    ".antigravity-ide/selection.json",
    ".sonu/selection.json",
    ".vscode-shared/selection.json",
]
SELECTION_TTL = 10.0  # seconds


class SelectionReader:
    def __init__(self, workspace_dir: str = None):
        self._workspace = workspace_dir or os.getcwd()

    def _find_selection_file(self) -> Path | None:
        for name in SELECTION_FILE_NAMES:
            path = Path(self._workspace) / name
            if path.exists():
                return path
        return None

    def get_selection(self) -> dict | None:
        """Returns selection dict if fresh (within TTL), else None."""
        path = self._find_selection_file()
        if not path:
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            ts = data.get("timestamp", 0)
            if time.time() - ts > SELECTION_TTL:
                return None
            return data
        except Exception:
            return None

    def format_for_prompt(self) -> str:
        """Returns a string to prepend to the user's message if selection is active."""
        sel = self.get_selection()
        if not sel:
            return ""
        file_path = sel.get("file", "")
        start = sel.get("startLine", "?")
        end = sel.get("endLine", "?")
        text = sel.get("text", "")
        if not text:
            return ""
        rel_path = os.path.relpath(file_path, self._workspace) if file_path else "?"
        return (
            f"[IDE Selection: {rel_path}:{start}-{end}]\n"
            f"```\n{text[:3000]}\n```\n"
        )

    def write_selection(self, file_path: str, start_line: int, end_line: int, text: str) -> None:
        """Write a selection (for testing or programmatic use)."""
        out_dir = Path(self._workspace) / ".antigravity-ide"
        out_dir.mkdir(parents=True, exist_ok=True)
        data = {
            "file": os.path.abspath(file_path),
            "startLine": start_line,
            "endLine": end_line,
            "text": text,
            "timestamp": time.time(),
        }
        (out_dir / "selection.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
