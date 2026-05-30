"""Repariert die 3 self_improve-zerstoerten Dateien (literale \\n -> echte Newlines).
Backup nach _archive/ VOR jeder Aenderung. py_compile-Verify NACH Fix.
Schlaegt der Fix fehl -> Datei wird NICHT geschrieben, bleibt unveraendert."""
import py_compile, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCH = ROOT / "_archive"
ARCH.mkdir(exist_ok=True)
TARGETS = ["skill_composer.py", "jules_self_healing.py", "generator_tools.py"]

def looks_escaped(text: str) -> bool:
    # viele literale \n, kaum echte Zeilen -> kaputt
    return text.count("\\n") > 10 and text.count("\n") < 5

for name in TARGETS:
    p = ROOT / name
    if not p.exists():
        print(f"SKIP {name}: nicht gefunden"); continue
    raw = p.read_text(encoding="utf-8", errors="replace")
    # Backup
    shutil.copy2(p, ARCH / (name + ".bak"))
    if not looks_escaped(raw):
        print(f"SKIP {name}: kein \\n-Schadensmuster (echte Zeilen={raw.count(chr(10))})")
        continue
    fixed = raw.replace("\\n", "\n").replace("\\t", "    ").replace('\\"', '"')
    tmp = p.with_suffix(".pyfix")
    tmp.write_text(fixed, encoding="utf-8")
    try:
        py_compile.compile(str(tmp), doraise=True)
        tmp.replace(p)  # atomar ueberschreiben
        print(f"OK   {name}: repariert + compiliert ({fixed.count(chr(10))} Zeilen)")
    except py_compile.PyCompileError as e:
        tmp.unlink(missing_ok=True)
        last = str(e).strip().splitlines()[-1][:100]
        print(f"FAIL {name}: nach \\n-fix immer noch kaputt -> {last}")
        print(f"     -> Backup liegt in _archive/{name}.bak, Original unveraendert")

print("\nFertig. Backups in _archive/.")
