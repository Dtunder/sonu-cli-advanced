#!/usr/bin/env python3
"""key_status.py - Read-only Key-Pool-Observability fuer die Sonu CLI.

Zeigt pro Key den Cooldown-Status (auth/rate/daily) und zusaetzlich die
per-(Key,Modell)-Zellen aus dem geteilten cooldown_store (logs/keys_cooldown.json)
sowie den heutigen Tagesverbrauch aus logs/advanced_quota.db.

Liest NIE die Keys selbst aus - nur deren Fingerprint + letzte 4 Zeichen zur Anzeige.
Nutzt dieselbe Lade-Reihenfolge wie CLI und Daemon, damit die Indizes uebereinstimmen.
"""
import os
import sqlite3
import datetime

from cooldown_store import CooldownStore, load_keys_for_pool

BASE = os.path.dirname(os.path.abspath(__file__))
COOL = os.path.join(BASE, "logs", "keys_cooldown.json")
DB = os.path.join(BASE, "logs", "advanced_quota.db")


def _today_tokens():
    try:
        c = sqlite3.connect(DB, timeout=5.0)
        day = datetime.date.today().isoformat()
        row = c.execute("SELECT total_tokens FROM token_usage WHERE day=?", (day,)).fetchone()
        c.close()
        return int(row[0]) if row else 0
    except Exception:
        return None


def _fmt_until(until: float) -> str:
    remain = until - datetime.datetime.now().timestamp()
    if remain <= 0:
        return "abgelaufen"
    if remain > 86400:
        return f"{remain / 86400:.1f}d"
    if remain > 3600:
        return f"{remain / 3600:.1f}h"
    return f"{int(remain)}s"


def main():
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE, ".env"), override=True)

    print(f"Key-Pool Status ({datetime.datetime.now():%Y-%m-%d %H:%M})")
    keys = load_keys_for_pool(BASE)
    if not keys:
        print("  (keine Keys gefunden - GEMINI_KEY_FILE/DPAPI-Store leer?)")
        return

    store = CooldownStore(COOL, keys)
    snap = store.refresh()
    healthy = sum(1 for i in range(len(keys)) if store.is_key_available(i))
    print(f"  {healthy}/{len(keys)} Keys verfuegbar")

    for i, key in enumerate(keys):
        e = store.key_entry(i)
        if not e:
            tag = "OK"
        elif e.get("kind") == "auth":
            tag = "AUTH-FEHLER (manuell resetten)"
        else:
            tag = f"{e.get('kind')} (noch {_fmt_until(e.get('until', 0))})"
        print(f"  Key #{i:2d} ...{key[-4:]}: {tag}")

    cells = snap.get("cells", {})
    if cells:
        print("  Tageserschoepfte (Key,Modell)-Zellen:")
        for ck, e in sorted(cells.items()):
            fp, _, model = ck.partition("|")
            idx = store._fp_to_idx.get(fp)
            label = f"#{idx}" if idx is not None else fp[:8]
            print(f"    {label} @ {model}: {e.get('kind')} (noch {_fmt_until(e.get('until', 0))})")

    t = _today_tokens()
    print(f"Heute verbraucht: {t:,} Token" if t is not None else "Heute: (keine DB)")


if __name__ == "__main__":
    main()
