"""One-shot repo audit: Syntax-Check + Import-Erreichbarkeit ab main.py.
Read-only. Loescht/aendert nichts. Output: kompakter Report."""
import ast, py_compile, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "venv", ".venv",
             "node_modules", "Sonu-CLI-Advanced-Clone", "licenses",
             "recherche_ergebnisse"}

def iter_py():
    for p in ROOT.rglob("*.py"):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        if p.name == "_audit.py":
            continue
        yield p

# 1) Syntax-Check
broken = {}
files = list(iter_py())
for p in files:
    try:
        py_compile.compile(str(p), doraise=True)
    except py_compile.PyCompileError as e:
        msg = str(e).strip().splitlines()[-1][:120]
        broken[p] = msg

# Map: modulname -> pfad (top-level module name = stem fuer top-level files,
# bzw. paket fuer __init__.py)
local_mods = {}
for p in files:
    rel = p.relative_to(ROOT)
    if p.name == "__init__.py":
        local_mods[rel.parts[0]] = p
    elif len(rel.parts) == 1:
        local_mods[p.stem] = p
    else:
        # paket-submodul: paket.modul UND modul
        local_mods[rel.parts[0]] = ROOT / rel.parts[0] / "__init__.py"

def imports_of(p):
    try:
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                out.add(n.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.level == 0:
                out.add(node.module.split(".")[0])
    return out

# 2) BFS Erreichbarkeit ab Einstiegspunkten
entries = ["main", "sonu_client", "tools", "terminal_ui"]
reached, queue = set(), [e for e in entries if e in local_mods]
while queue:
    m = queue.pop()
    if m in reached:
        continue
    reached.add(m)
    p = local_mods.get(m)
    if not p:
        continue
    for imp in imports_of(p):
        if imp in local_mods and imp not in reached:
            queue.append(imp)

orphans = sorted(set(local_mods) - reached)

print(f"=== AUDIT {ROOT.name} ===")
print(f"Python-Dateien gescannt: {len(files)}")
print(f"\n--- KAPUTT (Syntax-Fehler): {len(broken)} ---")
for p, msg in sorted(broken.items()):
    print(f"  X {p.relative_to(ROOT)}: {msg}")
print(f"\n--- VERWAIST (nicht erreichbar ab {entries}): {len(orphans)} ---")
for m in orphans:
    print(f"  - {m}  ({local_mods[m].relative_to(ROOT)})")
print(f"\n--- ERREICHT (lebend): {len(reached)} ---")
print("  " + ", ".join(sorted(reached)))
