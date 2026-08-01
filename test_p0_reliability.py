"""P0 reliability tests for fuzzy edits and structured tool errors.

Runs as normal pytest tests and remains directly executable for local diagnosis.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import tools


SOURCE = "def f():\n    x = 1\n    y = 2\n    return x + y\n"


def test_fuzzy_replace_accepts_trailing_whitespace():
    changed, _ = tools._fuzzy_replace_block(SOURCE, "    x = 1   ", "    x = 10")
    assert changed == "def f():\n    x = 10\n    y = 2\n    return x + y\n"


def test_fuzzy_replace_accepts_multiline_indentation_difference():
    changed, _ = tools._fuzzy_replace_block(
        SOURCE,
        "x = 1\ny = 2",
        "    x = 1\n    z = 99\n    y = 2",
    )
    assert changed == "def f():\n    x = 1\n    z = 99\n    y = 2\n    return x + y\n"


@pytest.mark.parametrize(
    ("source", "needle", "expected_fragment"),
    [
        ("a = 0\na = 0\n", "a = 0", "mehrdeutig"),
        (SOURCE, "nichtvorhanden = 1", "kein fuzzy-Treffer"),
        (SOURCE, "", "leer"),
    ],
)
def test_fuzzy_replace_fails_closed(source, needle, expected_fragment):
    changed, info = tools._fuzzy_replace_block(source, needle, "x")
    assert changed is None
    assert expected_fragment in info


class _YoloUI:
    yolo = True


@pytest.fixture
def editable_file(tmp_path, monkeypatch):
    import __main__

    monkeypatch.setattr(__main__, "ui", _YoloUI(), raising=False)
    path = tmp_path / "sonu_p0_test.py"
    path.write_text(SOURCE, encoding="utf-8")
    return path


def test_replace_exact_mode(editable_file):
    result = tools.replace(str(editable_file), "    x = 1\n", "    x = 7\n")
    assert "exakt" in result
    assert "x = 7" in editable_file.read_text(encoding="utf-8")


def test_replace_fuzzy_mode_has_no_collateral_damage(editable_file):
    tools.replace(str(editable_file), "    x = 1\n", "    x = 7\n")
    result = tools.replace(str(editable_file), "    y = 2  ", "    y = 22")
    changed = editable_file.read_text(encoding="utf-8")
    assert "fuzzy" in result
    assert "x = 7" in changed
    assert "y = 22" in changed
    assert "return x + y" in changed


def test_replace_no_match_preserves_file(editable_file):
    before = editable_file.read_text(encoding="utf-8")
    result = tools.replace(str(editable_file), "zzz_absent", "x")
    assert "type=no_match" in result
    assert editable_file.read_text(encoding="utf-8") == before


def test_dispatch_returns_structured_unknown_tool_error():
    assert "type=unknown_tool" in tools.dispatch("does_not_exist_xyz", {})


def test_dispatch_returns_structured_bad_args_error(editable_file):
    result = tools.dispatch("replace", {"path": str(editable_file)})
    assert "type=bad_args" in result


def _standalone_main() -> int:
    """Run this module through pytest without maintaining a second test path."""
    return pytest.main([str(Path(__file__).resolve()), "-q"])


if __name__ == "__main__":
    raise SystemExit(_standalone_main())
