"""repo_map.py - Aider-Stil Repo-Map ohne externe Deps (pure `ast`).

Liefert ein kompaktes Symbol-Skelett (Klassen/Funktionen/Signaturen) statt
ganzer Dateien -> drastisch weniger Kontext-Token fuer den Agenten (Paket 3
der Best-CLI-Roadmap). tree-sitter ist NICHT installiert; `ast` reicht fuer
das Python-zentrische Repo und vermeidet eine neue harte Dependency.
"""
from __future__ import annotations
import ast
import os
from typing import List, Optional

_SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "env", "node_modules",
    ".pytest_cache", ".mypy_cache", "bin", ".sonu", "recherche_ergebnisse",
}


def _signature(node) -> str:
    a = node.args
    parts: List[str] = []
    for arg in list(getattr(a, "posonlyargs", [])) + list(a.args):
        parts.append(arg.arg)
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    for arg in a.kwonlyargs:
        parts.append(arg.arg)
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({', '.join(parts)})"


def file_skeleton(path: str) -> Optional[str]:
    """Top-level Funktionen + Klassen (mit Methoden) einer .py-Datei. Bodies
    werden weggelassen. Gibt None bei Syntaxfehler/Leseproblem oder leerem Modul."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            tree = ast.parse(f.read(), filename=path)
    except (SyntaxError, OSError, ValueError):
        return None
    lines: List[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lines.append(_signature(node))
        elif isinstance(node, ast.ClassDef):
            lines.append(f"class {node.name}:")
            methods = [s for s in node.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
            for m in methods:
                lines.append("    " + _signature(m))
            if not methods:
                lines.append("    ...")
    return "\n".join(lines) if lines else None


def repo_map(root: str, max_files: int = 200, rel_to: Optional[str] = None) -> str:
    """Kompaktes Symbol-Skelett aller .py unter `root` (rekursiv, _SKIP_DIRS gefiltert)."""
    rel_to = rel_to or root
    out: List[str] = []
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            if count >= max_files:
                out.append("... [repo_map: max_files erreicht]")
                return "\n".join(out)
            full = os.path.join(dirpath, fn)
            skel = file_skeleton(full)
            if not skel:
                continue
            rel = os.path.relpath(full, rel_to)
            out.append(f"### {rel}\n{skel}\n")
            count += 1
    return "\n".join(out) if out else "(keine .py-Symbole gefunden)"


if __name__ == "__main__":
    import sys
    print(repo_map(sys.argv[1] if len(sys.argv) > 1 else "."))
