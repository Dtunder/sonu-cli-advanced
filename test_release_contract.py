"""Release-facing CLI and repository contract tests."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sonu_version import __version__


ROOT = Path(__file__).resolve().parent


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "main.py"), *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )


def test_version_is_noninteractive_and_exact():
    result = _run("--version")
    assert result.returncode == 0
    assert result.stdout.strip() == __version__
    assert result.stderr == ""


def test_help_is_noninteractive_and_documents_safety():
    result = _run("--help")
    assert result.returncode == 0
    assert f"Sonu CLI {__version__}" in result.stdout
    assert "bestaetigungspflichtig" in result.stdout
    assert result.stderr == ""


def test_windows_launcher_has_no_machine_specific_python_path():
    launcher = (ROOT / "sonu.bat").read_text(encoding="utf-8")
    assert "C:\\Users\\" not in launcher
    assert ".venv\\Scripts\\python.exe" in launcher


def test_example_environment_contains_no_placeholder_secret():
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "dein_api_key_hier" not in template
    assert "GEMINI_API_KEY=\n" in template


def test_generated_runtime_directories_are_not_tracked():
    result = subprocess.run(
        [
            "git",
            "ls-files",
            "--",
            "agents_swarm/.chroma_db/**",
            "recherche_ergebnisse/**",
            "_archive/**",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.stdout.strip() == ""
