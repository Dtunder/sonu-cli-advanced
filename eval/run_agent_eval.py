#!/usr/bin/env python3
"""run_agent_eval.py - Golden-Set-Eval fuer den Sonu-Agent-Loop (PEAK_PLAN Wave 1).

Misst pro Task: Erfolg (Validator), Tool-Steps, Wall-Time. Ergebnisse nach
eval/results/<ts>.csv + Trendzeile nach eval/eval_trend.csv (Vorher/Nachher-Beweis
pro Welle).

Lauf:
  python eval\\run_agent_eval.py --list            # Tasks anzeigen (kein API-Call)
  python eval\\run_agent_eval.py --run             # alle Tasks (kostet Gemini-Quota!)
  python eval\\run_agent_eval.py --run --only t03_edit
  python eval\\run_agent_eval.py --run --label "wave2-after"

Jeder Task laeuft in einem frischen Tempdir (cwd-Wechsel), Client wird pro Task
via reset_chat() entkoppelt. Programmtisch via FakeUI, NICHT via sonu.bat
(rich Live + prompt_toolkit kollidieren headless).
"""
import argparse
import csv
import datetime
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(BASE)
sys.path.insert(0, REPO)  # vor jedem chdir! (Import-Falle, siehe Projekt-Memory)

TASKS_FILE = os.path.join(BASE, "agent_eval_tasks.jsonl")
RESULTS_DIR = os.path.join(BASE, "results")
TREND_FILE = os.path.join(BASE, "eval_trend.csv")


class FakeUI:
    """Headless-UI: auto-approve, zaehlt Tool-Calls, sammelt Ausgabetext."""

    def __init__(self):
        self.yolo = True
        self.tool_calls = 0
        self.texts = []

    def show_tool_call(self, *a, **k):
        self.tool_calls += 1

    def confirm_action(self, *a, **k):
        return True

    def show_error(self, *a, **k):
        self.texts.append(" ".join(str(x) for x in a))

    def show_info(self, *a, **k):
        self.texts.append(" ".join(str(x) for x in a))

    def display_stream(self, gen, *a, **k):
        parts = []
        try:
            for chunk in gen:
                parts.append(getattr(chunk, "text", None) or str(chunk))
        except Exception:
            pass
        text = "".join(parts)
        self.texts.append(text)
        return text

    def __getattr__(self, name):
        # Alles andere (show_tool_result, show_agent_thought, Banner, ...) -> no-op
        return lambda *a, **k: None


def load_tasks():
    tasks = []
    with open(TASKS_FILE, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                tasks.append(json.loads(ln))
    return tasks


def check(spec: dict, workdir: str, output: str) -> bool:
    t = spec["type"]
    if t == "file_exists":
        return os.path.exists(os.path.join(workdir, spec["path"]))
    if t == "file_contains":
        p = os.path.join(workdir, spec["path"])
        if not os.path.exists(p):
            return False
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            return False
        ok = spec["needle"] in txt
        if "absent" in spec:
            ok = ok and spec["absent"] not in txt
        return ok
    if t == "output_contains":
        return spec["needle"].lower() in (output or "").lower()
    if t == "output_regex":
        return re.search(spec["pattern"], output or "", re.IGNORECASE) is not None
    if t == "py_compiles":
        import py_compile
        try:
            py_compile.compile(os.path.join(workdir, spec["path"]), doraise=True)
            return True
        except Exception:
            return False
    raise ValueError(f"unbekannter check-type: {t}")


def run_task(client, task: dict) -> dict:
    workdir = tempfile.mkdtemp(prefix=f"sonu_eval_{task['id']}_")
    for rel, content in (task.get("setup") or {}).items():
        p = os.path.join(workdir, rel)
        os.makedirs(os.path.dirname(p) or workdir, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)

    ui = FakeUI()
    old_cwd = os.getcwd()
    t0 = time.time()
    error = ""
    final = ""
    try:
        os.chdir(workdir)
        client.reset_chat()  # frischer Kontext pro Task
        final = client.run_agent_turn(task["prompt"], ui, max_steps=task.get("max_steps", 10)) or ""
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    finally:
        os.chdir(old_cwd)
    seconds = round(time.time() - t0, 1)

    output = final + "\n" + "\n".join(ui.texts)
    try:
        success = (not error) and check(task["check"], workdir, output)
    except Exception as e:
        success, error = False, error or f"check-crash: {e}"

    if success:
        shutil.rmtree(workdir, ignore_errors=True)  # Fehlschlaege bleiben zur Inspektion
    return {"id": task["id"], "success": success, "steps": ui.tool_calls,
            "seconds": seconds, "error": error[:200],
            "workdir": "" if success else workdir}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="Tasks anzeigen, kein API-Call")
    ap.add_argument("--run", action="store_true", help="Eval ausfuehren (Gemini-Quota!)")
    ap.add_argument("--only", help="nur diese Task-ID")
    ap.add_argument("--label", default="", help="Label fuer die Trendzeile (z.B. baseline, wave2-after)")
    args = ap.parse_args()

    tasks = load_tasks()
    if args.only:
        tasks = [t for t in tasks if t["id"] == args.only]
        if not tasks:
            print(f"Task '{args.only}' nicht gefunden."); return 2

    if args.list or not args.run:
        for t in tasks:
            print(f"  {t['id']:16s} max_steps={t.get('max_steps', 10):2d}  check={t['check']['type']}")
        print(f"\n{len(tasks)} Tasks. Ausfuehren mit --run (kostet Gemini-Quota).")
        return 0

    from sonu_client import SonuClient
    client = SonuClient()

    rows = []
    for t in tasks:
        print(f"[{t['id']}] ...", end="", flush=True)
        r = run_task(client, t)
        rows.append(r)
        mark = "PASS" if r["success"] else "FAIL"
        extra = f" ({r['error']})" if r["error"] else ""
        print(f" {mark}  steps={r['steps']} {r['seconds']}s{extra}")

    n = len(rows)
    passed = sum(1 for r in rows if r["success"])
    solved_steps = [r["steps"] for r in rows if r["success"]]
    med_steps = statistics.median(solved_steps) if solved_steps else -1
    total_s = round(sum(r["seconds"] for r in rows), 1)
    print(f"\nPass-Rate: {passed}/{n} ({100 * passed / n:.0f}%) | Median-Steps (gelöst): {med_steps} | Gesamt: {total_s}s")
    for r in rows:
        if r["workdir"]:
            print(f"  FAIL-Artefakte: {r['id']} -> {r['workdir']}")

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(RESULTS_DIR, exist_ok=True)
    out_csv = os.path.join(RESULTS_DIR, f"{ts}.csv")
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "success", "steps", "seconds", "error", "workdir"])
        w.writeheader()
        w.writerows(rows)

    new_trend = not os.path.exists(TREND_FILE)
    with open(TREND_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_trend:
            w.writerow(["date", "label", "model", "n", "passed", "pass_rate", "median_steps", "total_seconds"])
        w.writerow([ts, args.label or "unlabeled", getattr(client, "model_name", "?"),
                    n, passed, round(passed / n, 3), med_steps, total_s])
    print(f"Ergebnisse: {out_csv}\nTrend:      {TREND_FILE}")
    return 0 if passed == n else 1


if __name__ == "__main__":
    sys.exit(main())
