# Verify-after-Edit-Gate (Paket 1): kaputte .py-Edits werden abgelehnt + revertiert.
import os, tempfile
from redundancy_manager import RedundancyManager


def _write(p, s):
    with open(p, 'w', encoding='utf-8') as f:
        f.write(s)


def _read(p):
    with open(p, 'r', encoding='utf-8') as f:
        return f.read()


def test_invalid_py_edit_rejected_and_reverted():
    rm = RedundancyManager()
    p = os.path.join(tempfile.mkdtemp(), "mod.py")
    orig = "def f():\n    return 1\n"
    _write(p, orig)
    # Edit erzeugt Syntaxfehler (unbalancierte Klammer):
    ok, msg = rm.execute_edit(p, "return 1", "return (1")
    assert ok is False, f"ungueltiger Edit muss abgelehnt werden, got: {msg}"
    assert _read(p) == orig, "Datei muss nach Verify-Fail auf Original revertiert sein"


def test_valid_py_edit_applied():
    rm = RedundancyManager()
    p = os.path.join(tempfile.mkdtemp(), "mod.py")
    _write(p, "def f():\n    return 1\n")
    ok, msg = rm.execute_edit(p, "return 1", "return 2")
    assert ok is True, msg
    assert "return 2" in _read(p)


def test_non_py_not_verified():
    rm = RedundancyManager()
    p = os.path.join(tempfile.mkdtemp(), "notes.txt")
    _write(p, "hello world")
    ok, msg = rm.execute_edit(p, "world", "there")
    assert ok is True, msg
    assert _read(p) == "hello there"


if __name__ == "__main__":
    test_invalid_py_edit_rejected_and_reverted()
    test_valid_py_edit_applied()
    test_non_py_not_verified()
    print("OK verify-gate: 3/3")
