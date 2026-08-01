#!/usr/bin/env python3
"""Tests fuer cooldown_store.py — Fingerprint-Identitaet, Persistenz, Legacy-
Migration, Merge-on-Write (kein Clobbering zwischen zwei "Prozessen") und Prune.

Lauf: python test_cooldown_store.py   (kein pytest noetig)
"""
import os
import sys
import json
import time
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cooldown_store import CooldownStore, key_fp  # noqa: E402

KEYS = [f"AIzaTESTKEY{i:02d}xxxxxxxxxxxxxxxxxxxxxxx" for i in range(5)]


def _tmp():
    d = tempfile.mkdtemp(prefix="cdstore_")
    return os.path.join(d, "keys_cooldown.json")


def test_fp_stable_and_order_independent():
    a = key_fp(KEYS[0])
    assert a == key_fp(KEYS[0]) and len(a) == 12
    # Reihenfolge der Key-Liste aendert die Identitaet NICHT.
    s1 = CooldownStore(_tmp(), KEYS)
    s2 = CooldownStore(_tmp(), list(reversed(KEYS)))
    assert s1.fps[0] == s2.fps[-1]
    print("OK fp stable + order-independent")


def test_mark_and_persist():
    path = _tmp()
    s = CooldownStore(path, KEYS)
    s.mark_key(2, "rate", 60)
    assert not s.is_key_available(2)
    assert s.is_key_available(0)
    # Neue Instanz (== frischer Prozess) liest denselben Zustand.
    s2 = CooldownStore(path, KEYS)
    assert not s2.is_key_available(2)
    # Selbst mit anderer Key-Reihenfolge bleibt es derselbe physische Key.
    s3 = CooldownStore(path, list(reversed(KEYS)))
    assert not s3.is_key_available(2)  # reversed: index 2 ist hier KEYS[2]
    print("OK mark persists across processes + key orders")


def test_cell_persist():
    path = _tmp()
    s = CooldownStore(path, KEYS)
    s.mark_cell(1, "gemini-3.5-flash", "daily", 3600)
    assert not s.is_cell_available(1, "gemini-3.5-flash")
    # Anderes Modell auf demselben Key bleibt verfuegbar.
    assert s.is_cell_available(1, "gemini-2.5-flash")
    s2 = CooldownStore(path, KEYS)
    assert not s2.is_cell_available(1, "gemini-3.5-flash")
    print("OK per-(key,model) cell persists")


def test_legacy_migration():
    path = _tmp()
    # Altes Index-Format direkt schreiben.
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"3": {"until": time.time() + 999, "kind": "auth"}}, f)
    s = CooldownStore(path, KEYS)
    assert not s.is_key_available(3), "Legacy-Index 3 muss als auth migriert sein"
    assert 3 in s.auth_locked_indices()
    print("OK legacy idx-format migrated to fp")


def test_merge_no_clobber():
    """Zwei Stores auf derselben Datei (== Daemon + CLI). Wer als zweiter
    schreibt, darf den Eintrag des ersten NICHT loeschen."""
    path = _tmp()
    a = CooldownStore(path, KEYS)
    b = CooldownStore(path, KEYS)
    a.mark_key(0, "rate", 600)   # "CLI" sperrt Key 0
    b.mark_key(4, "auth", 600)   # "Daemon" sperrt Key 4 (kennt 0 noch nicht)
    fresh = CooldownStore(path, KEYS)
    assert not fresh.is_key_available(0), "Key0 (vom ersten Writer) wurde geclobbert!"
    assert not fresh.is_key_available(4), "Key4 (vom zweiten Writer) fehlt!"
    print("OK merge-on-write: kein Clobbering zwischen zwei Prozessen")


def test_prune_and_remove():
    path = _tmp()
    s = CooldownStore(path, KEYS)
    s.mark_key(1, "rate", 600)
    # Abgelaufenen Eintrag direkt auf die Platte schreiben (umgeht _mutate-Prune).
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)
    raw["keys"][s.fps[2]] = {"until": time.time() - 5, "kind": "rate"}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(raw, handle)
    removed = s.prune_now()
    assert removed >= 1, f"removed={removed}"
    assert s.is_key_available(2)        # abgelaufen -> weg
    assert not s.is_key_available(1)    # noch aktiv -> bleibt
    s.remove_key(1)
    assert s.is_key_available(1)
    print("OK prune removes expired + remove_key clears")


def test_first_available_logic():
    path = _tmp()
    s = CooldownStore(path, KEYS)
    s.mark_key(0, "rate", 600)
    s.mark_key(1, "rate", 600)
    first = next((i for i in range(len(KEYS)) if s.is_key_available(i)), None)
    assert first == 2, f"erwartet 2, war {first}"
    print("OK first-available skips cooled keys (pick_first_available-Logik)")


def main():
    tests = [
        test_fp_stable_and_order_independent,
        test_mark_and_persist,
        test_cell_persist,
        test_legacy_migration,
        test_merge_no_clobber,
        test_prune_and_remove,
        test_first_available_logic,
    ]
    for t in tests:
        t()
    print(f"\n{len(tests)} Tests bestanden.")


if __name__ == "__main__":
    main()
