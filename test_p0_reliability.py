"""Self-Test fuer P0-Reliability-Edits (Fuzzy-Edit + strukturierte Tool-Errors).
Testet NUR reine tools.py-Funktionen (kein LLM, keine Keys noetig).
Run: python test_p0_reliability.py
"""
import os, tempfile
import sys
import tools

if __name__ != "__main__":
    import pytest
    pytest.skip(
        "Standalone reliability script; run with python test_p0_reliability.py",
        allow_module_level=True,
    )

_fails = []
def check(name, cond):
    print(("  OK   " if cond else "  FAIL ") + name)
    if not cond: _fails.append(name)

# --- _fuzzy_replace_block: Whitespace-Toleranz, Eindeutigkeit, keine Kollateral-Aenderung ---
src = "def f():\n    x = 1\n    y = 2\n    return x + y\n"

# 1) Exakt-Miss durch Trailing-Whitespace -> fuzzy trifft eindeutig
nc, info = tools._fuzzy_replace_block(src, "    x = 1   ", "    x = 10")
check("fuzzy: trailing-ws match", nc == "def f():\n    x = 10\n    y = 2\n    return x + y\n")

# 2) Mehrzeiliger Block mit abweichender Einrueckung -> eindeutig ersetzt, Rest unangetastet.
#    new_string wird verbatim eingesetzt (gleicher Vertrag wie exact) -> Einrueckung mitliefern.
nc2, info2 = tools._fuzzy_replace_block(src, "x = 1\ny = 2", "    x = 1\n    z = 99\n    y = 2")
check("fuzzy: multiline block", nc2 == "def f():\n    x = 1\n    z = 99\n    y = 2\n    return x + y\n")

# 3) Mehrdeutig -> kein Ersatz (None)
dup = "a = 0\na = 0\n"
nc3, info3 = tools._fuzzy_replace_block(dup, "a = 0", "a = 1")
check("fuzzy: ambiguous -> None", nc3 is None and "mehrdeutig" in info3)

# 4) Kein Treffer -> None
nc4, info4 = tools._fuzzy_replace_block(src, "nichtvorhanden = 1", "x")
check("fuzzy: no-match -> None", nc4 is None)

# 5) Leerer needle -> None (kein Crash)
nc5, info5 = tools._fuzzy_replace_block(src, "", "x")
check("fuzzy: empty needle -> None", nc5 is None)

# --- replace(): exakt + fuzzy-Fallback auf echter Datei (yolo, kein Confirm) ---
import __main__
class _UI:  # minimaler yolo-UI-Stub, damit replace/edit_many nicht auf input() warten
    yolo = True
__main__.ui = _UI()

tf = os.path.join(tempfile.gettempdir(), "sonu_p0_test.py")
with open(tf, "w", encoding="utf-8") as f: f.write(src)

r_exact = tools.replace(tf, "    x = 1\n", "    x = 7\n")
with open(tf, encoding="utf-8") as f: after_exact = f.read()
check("replace: exact mode tag", "exakt" in r_exact and "x = 7" in after_exact)

# fuzzy fallback: old_string mit Trailing-Whitespace -> exakter substring-count==0 -> fuzzy
r_fuzzy = tools.replace(tf, "    y = 2  ", "    y = 22")
with open(tf, encoding="utf-8") as f: after_fuzzy = f.read()
check("replace: fuzzy fallback applied", "fuzzy" in r_fuzzy and "y = 22" in after_fuzzy)
check("replace: no collateral damage", "x = 7" in after_fuzzy and "return x + y" in after_fuzzy)

# replace no-match -> strukturierter Fehler, Datei unveraendert
before = after_fuzzy
r_nomatch = tools.replace(tf, "zzz_absent", "x")
with open(tf, encoding="utf-8") as f: still = f.read()
check("replace: no_match structured + file intact", "type=no_match" in r_nomatch and still == before)

# --- dispatch(): strukturierte Fehler ---
d_unknown = tools.dispatch("does_not_exist_xyz", {})
check("dispatch: unknown_tool tag", "type=unknown_tool" in d_unknown)

d_badargs = tools.dispatch("replace", {"path": tf})  # fehlende Pflichtargs old/new -> TypeError
check("dispatch: bad_args tag", "type=bad_args" in d_badargs)

try: os.remove(tf)
except Exception: pass

print("\n" + ("ALL PASS" if not _fails else f"{len(_fails)} FAIL: {_fails}"))
raise SystemExit(1 if _fails else 0)
