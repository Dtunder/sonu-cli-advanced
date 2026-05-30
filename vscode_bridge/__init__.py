"""VSCode Bridge — reads editor selection context written by the VS Code extension
to .antigravity-ide/selection.json in the current workspace.

No VS Code extension required for basic operation — Sonu can also read this file
if another tool (Claude Code, Antigravity, etc.) writes it.
"""

from vscode_bridge.selection_reader import SelectionReader
from vscode_bridge.linker import make_file_link

__all__ = ["SelectionReader", "make_file_link"]
