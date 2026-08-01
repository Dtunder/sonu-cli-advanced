"""Offline release gate for Sonu CLI.

The gate performs no provider calls and never reads secret values. Live provider
readiness remains an explicit `python sonu_selftest.py --live` step.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
FORBIDDEN_TRACKED_PREFIXES = (
    "_archive/",
    "agents_swarm/.chroma_db/",
    "recherche_ergebnisse/",
)
SECRET_PATTERNS = (
    re.compile(rb"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(rb"gsk_[0-9A-Za-z]{20,}"),
    re.compile(rb"xai-[0-9A-Za-z_-]{20,}"),
    re.compile(rb"hf_[0-9A-Za-z]{20,}"),
    re.compile(rb"(?<![0-9A-Za-z])sk-[0-9A-Za-z_-]{20,}"),
)


def _run(label: str, command: list[str]) -> str:
    print(f"\n=== {label} ===")
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.stdout:
        print(result.stdout.rstrip())
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}")
    return result.stdout


def _tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return [Path(item.decode("utf-8")) for item in result.stdout.split(b"\0") if item]


def _repository_policy(require_clean: bool) -> None:
    print("\n=== repository policy ===")
    tracked = _tracked_files()
    forbidden = [
        path.as_posix()
        for path in tracked
        if path.as_posix().startswith(FORBIDDEN_TRACKED_PREFIXES)
    ]
    if forbidden:
        raise RuntimeError("generated/archive files are tracked: " + ", ".join(forbidden))

    leaked: list[str] = []
    for relative in tracked:
        path = ROOT / relative
        if not path.is_file() or path.suffix.lower() in {".bin", ".png", ".jpg", ".jpeg"}:
            continue
        payload = path.read_bytes()
        for pattern in SECRET_PATTERNS:
            for match in pattern.findall(payload):
                if b"TEST" not in match and b"example" not in match.lower():
                    leaked.append(relative.as_posix())
                    break
    if leaked:
        raise RuntimeError("possible provider secret in tracked files: " + ", ".join(sorted(set(leaked))))

    _run("whitespace", ["git", "diff", "--check", "HEAD"])
    if require_clean:
        status = _run("clean worktree", ["git", "status", "--porcelain"])
        if status.strip():
            raise RuntimeError("worktree is not clean")
    print("repository_policy=PASS")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-clean", action="store_true")
    args = parser.parse_args(argv)

    try:
        _repository_policy(args.require_clean)
        _run("tracked Python syntax", [sys.executable, "_audit.py"])
        _run("runtime correctness lint", [sys.executable, "-m", "ruff", "check", "."])
        pytest_output = _run(
            "test suite",
            [sys.executable, "-m", "pytest", "-q"],
        )
        if re.search(r"\b\d+ skipped\b", pytest_output):
            raise RuntimeError("test suite contains skipped tests")
        _run("standalone P0 harness", [sys.executable, "test_p0_reliability.py"])
        _run("dependency consistency", [sys.executable, "-m", "pip", "check"])
        _run("CLI version", [sys.executable, "main.py", "--version"])
        _run("CLI help", [sys.executable, "main.py", "--help"])
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"\nRELEASE_GATE=FAIL: {exc}", file=sys.stderr)
        return 1

    print("\nRELEASE_GATE=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
