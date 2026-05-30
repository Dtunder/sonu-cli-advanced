"""File:line link formatter.

Sonu's responses in VS Code terminal can include clickable file:line references.
VS Code renders file:///path/to/file.py:42 as a clickable link in the terminal.

Usage:
    from vscode_bridge.linker import make_file_link, linkify_response
    print(make_file_link("src/main.py", 42))
    response = linkify_response(response_text, base_dir)
"""

import os
import re
from pathlib import Path


def make_file_link(path: str, line: int = None, end_line: int = None, base_dir: str = None) -> str:
    """Returns a VS Code terminal-clickable file link.

    Format: [filename.py:42](vscode://file/C:/path/to/file.py:42)
    """
    abs_path = os.path.abspath(os.path.join(base_dir or os.getcwd(), path)) if not os.path.isabs(path) else path
    # Normalize to forward slashes for URI
    uri_path = abs_path.replace("\\", "/")
    if not uri_path.startswith("/"):
        uri_path = "/" + uri_path  # Windows: C:/... → /C:/...

    if line is not None:
        label = f"{os.path.basename(path)}:{line}"
        if end_line and end_line != line:
            label = f"{os.path.basename(path)}:{line}-{end_line}"
        uri = f"vscode://file{uri_path}:{line}"
    else:
        label = os.path.basename(path)
        uri = f"vscode://file{uri_path}"

    return f"[{label}]({uri})"


def linkify_response(text: str, base_dir: str = None) -> str:
    """Scan agent response for 'path.py:42' patterns and convert to clickable links.

    Only linkifies paths that actually exist on disk.
    """
    base = base_dir or os.getcwd()

    # Pattern: word/path chars + .py/.ts/.js/.md etc + optional :line
    pattern = re.compile(
        r'(?<!\[)(?<!\()([a-zA-Z0-9_\-./\\]+\.[a-zA-Z]{1,6})(?::(\d+)(?:-(\d+))?)?(?!\))'
    )

    def replacer(m):
        path_part = m.group(1)
        line = int(m.group(2)) if m.group(2) else None
        end_line = int(m.group(3)) if m.group(3) else None

        # Check if file exists (absolute or relative to base)
        abs_p = path_part if os.path.isabs(path_part) else os.path.join(base, path_part)
        if not os.path.isfile(abs_p):
            return m.group(0)  # leave as-is

        return make_file_link(abs_p, line, end_line)

    return pattern.sub(replacer, text)
