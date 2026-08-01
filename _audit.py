"""Deterministic syntax audit for every tracked Python source file."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def tracked_python_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return [ROOT / item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


def audit() -> list[str]:
    failures: list[str] = []
    files = tracked_python_files()
    for path in files:
        relative = path.relative_to(ROOT)
        try:
            source = path.read_text(encoding="utf-8")
            ast.parse(source, filename=str(relative))
            compile(source, str(relative), "exec", dont_inherit=True)
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(f"{relative}: {exc}")

    print(f"tracked_python_files={len(files)}")
    print(f"syntax_failures={len(failures)}")
    for failure in failures:
        print(f"FAIL {failure}")
    return failures


if __name__ == "__main__":
    raise SystemExit(1 if audit() else 0)
