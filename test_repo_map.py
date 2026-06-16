# Paket 3: repo_map liefert kompaktes Symbol-Skelett (ohne Bodies), skippt Junk.
import os, tempfile
from repo_map import file_skeleton, repo_map


def _mk(d, name, src):
    p = os.path.join(d, name)
    os.makedirs(os.path.dirname(p), exist_ok=True) if os.path.dirname(p) != d else None
    with open(p, "w", encoding="utf-8") as f:
        f.write(src)
    return p


def test_file_skeleton_extracts_signatures():
    d = tempfile.mkdtemp()
    p = _mk(d, "m.py", "import os\n\ndef foo(a, b=2, *args, **kw):\n    return a\n\nclass C:\n    def m(self, x):\n        return x\n")
    sk = file_skeleton(p)
    assert "def foo(a, b, *args, **kw)" in sk, sk
    assert "class C:" in sk
    assert "    def m(self, x)" in sk


def test_skeleton_omits_bodies():
    d = tempfile.mkdtemp()
    p = _mk(d, "m.py", "def secret():\n    password = 'LITERAL_BODY_VALUE'\n    return password\n")
    sk = file_skeleton(p)
    assert "LITERAL_BODY_VALUE" not in sk, "Bodies muessen weg sein (Token-Ersparnis)"
    assert "def secret()" in sk


def test_repo_map_skips_junk_dirs():
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "__pycache__"))
    _mk(os.path.join(d, "__pycache__"), "junk.py", "def should_skip(): pass\n")
    _mk(d, "a.py", "def alpha(): pass\n")
    m = repo_map(d)
    assert "def alpha()" in m
    assert "should_skip" not in m


def test_invalid_py_skipped_not_crash():
    d = tempfile.mkdtemp()
    _mk(d, "bad.py", "def broken( :\n")
    _mk(d, "good.py", "def ok(): pass\n")
    m = repo_map(d)
    assert "def ok()" in m


if __name__ == "__main__":
    test_file_skeleton_extracts_signatures()
    test_skeleton_omits_bodies()
    test_repo_map_skips_junk_dirs()
    test_invalid_py_skipped_not_crash()
    print("OK repo_map: 4/4")
