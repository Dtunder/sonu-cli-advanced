#!/usr/bin/env python3
"""cooldown_store.py - Single Source of Truth fuer Key-Cooldowns.

Geteilt von CLI (KeyPool/ModelKeyPool in sonu_client.py), rotator_daemon.py und
key_status.py. Behebt zwei Klassen von Bugs, die entstehen, wenn mehrere Prozesse
sich dieselbe logs/keys_cooldown.json teilen:

1. Index-Drift: Frueher war ein Cooldown per Positions-Index gespeichert
   ({"0": {...}}). Die CLI laedt Keys aus dem DPAPI-Store (z.B. 9 Keys), der
   Daemon aus GEMINI_KEY_FILE (z.B. 20 Keys) -> derselbe Index meint physisch
   verschiedene Keys. Loesung: Cooldowns werden per KEY-FINGERPRINT (sha256[:12])
   gespeichert. Der Fingerprint ist reihenfolge-unabhaengig -> beide Prozesse
   meinen denselben physischen Key, egal wie/woher sie laden.

2. Clobbering-Race: Frueher schrieb jeder Prozess seinen kompletten In-Memory-Dict
   zurueck und ueberschrieb damit, was der andere geprunt/gesetzt hatte. Loesung:
   merge-on-write unter Advisory-Lock (read -> modify -> atomar os.replace).

Datenmodell (v2):
    {"v": 2,
     "keys":  {"<fp>": {"until": float, "kind": "auth|rate|daily"}},   # pro Key
     "cells": {"<fp>|<model>": {"until": float, "kind": "daily|rate"}}} # pro (Key,Modell)

Key-Werte werden NIE gespeichert/geloggt - nur der Hash und (anderswo) die letzten 4
Zeichen zur Anzeige.
"""
import os
import json
import time
import hashlib
import tempfile

FORMAT_VERSION = 2

# Health-Score: EWMA ueber Call-Ausgaenge (1.0=ok, 0.0=fehler). Neutral-Start 1.0,
# alpha=0.3 -> ein Fehler drueckt sofort spuerbar, Erholung ueber mehrere ok-Calls.
HEALTH_ALPHA = 0.3
HEALTH_NEUTRAL = 1.0

# Advisory-Lock: kurzes Halten (nur read-modify-write), darum aggressives Retry.
_LOCK_RETRIES = 100
_LOCK_SLEEP = 0.02
_LOCK_STALE_S = 10.0


def key_fp(key: str) -> str:
    """Stabiler, reihenfolge-unabhaengiger Fingerprint eines API-Keys (nicht umkehrbar)."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Gemeinsame Key-Lade-Reihenfolge (eine Definition fuer CLI + Daemon + Status).
# Reihenfolge ist fuer die Cooldown-Identitaet egal (Fingerprint), aber alle
# Konsumenten sollen dieselbe MENGE an Keys sehen.
# ---------------------------------------------------------------------------

def load_keys_for_pool(base_dir: str) -> list[str]:
    """DPAPI-Store -> GEMINI_KEY_FILE -> GEMINI_KEY_POOL -> GEMINI_API_KEY.

    Dedupliziert unter Erhalt der Reihenfolge. Leere Liste, wenn nichts gefunden.
    """
    keys: list[str] = []

    # 0. Verschluesselter DPAPI-Store (bevorzugt; Keys nicht im Klartext noetig).
    try:
        from secure_keys import load_keys as _dpapi_load
        keys = list(_dpapi_load() or [])
    except Exception:
        keys = []

    # 1. Key-Datei (utf-8-sig entfernt BOM). Nur wenn Store leer.
    if not keys:
        key_file = os.getenv("GEMINI_KEY_FILE", "").strip()
        if key_file:
            if not os.path.isabs(key_file):
                key_file = os.path.join(base_dir, key_file)
            if os.path.exists(key_file):
                try:
                    with open(key_file, "r", encoding="utf-8-sig") as f:
                        keys = [ln.strip() for ln in f
                                if ln.strip() and not ln.strip().startswith("#")]
                except Exception:
                    keys = []

    # 2. Komma-Pool aus der .env.
    if not keys:
        pool = os.getenv("GEMINI_KEY_POOL", "")
        if pool:
            keys = [k.strip() for k in pool.split(",") if k.strip()]

    # 3. Einzel-Key als Fallback.
    if not keys:
        single = os.getenv("GEMINI_API_KEY", "").strip()
        if single:
            keys = [single]

    return list(dict.fromkeys(keys))  # dedupe, Reihenfolge erhalten


# ---------------------------------------------------------------------------
# Lock-Helfer (portabel, kein externer Dep). Exklusive Datei-Erstellung als Mutex.
# ---------------------------------------------------------------------------

def _acquire_lock(lockpath: str):
    for _ in range(_LOCK_RETRIES):
        try:
            return os.open(lockpath, os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError:
            # Verwaiste Lock-Datei (Prozess gecrasht) nach _LOCK_STALE_S freigeben.
            try:
                if time.time() - os.path.getmtime(lockpath) > _LOCK_STALE_S:
                    os.remove(lockpath)
                    continue
            except OSError:
                pass
            time.sleep(_LOCK_SLEEP)
        except OSError:
            time.sleep(_LOCK_SLEEP)
    return None  # Lock nicht bekommen -> Aufrufer schreibt best-effort ohne Lock


def _release_lock(fd, lockpath: str):
    try:
        os.close(fd)
    except OSError:
        pass
    try:
        os.remove(lockpath)
    except OSError:
        pass


def _cell_key(fp: str, model: str) -> str:
    return f"{fp}|{model}"


def _pt_today() -> str:
    """Datum in Pacific Time (UTC-8, ohne DST-Feinheit) als YYYYMMDD.

    Gemini-Tagesquota resettet ~Mitternacht PT; fuer die Headroom-Heuristik
    (calls-pro-Tag) reicht ein grober PT-Tagesstempel ohne Sommerzeit-Logik.
    """
    return time.strftime("%Y%m%d", time.gmtime(time.time() - 8 * 3600))


class CooldownStore:
    """Fingerprint-basierter, prozess-sicherer Cooldown-Speicher.

    Liest fuer Reads aus einem In-Memory-Snapshot (refresh() laedt neu). Writes
    gehen immer ueber merge-on-write -> nie wird der State des anderen Prozesses
    ueberschrieben.
    """

    AUTH_COOLDOWN = 86400.0 * 30  # 30 Tage bei hartem Auth-Fehler (manuell resetten)

    def __init__(self, path: str, keys: list[str]):
        self.path = path
        self._lock = path + ".lock"
        self.keys = list(keys)
        self.fps = [key_fp(k) for k in self.keys]
        self._fp_to_idx = {fp: i for i, fp in enumerate(self.fps)}
        self._snap = {"v": FORMAT_VERSION, "keys": {}, "cells": {}, "health": {}}
        self.refresh()

    # -- Low-Level I/O ------------------------------------------------------

    def _load_disk(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except Exception:
            return None

    def _normalize(self, d):
        """Beliebiges Rohformat -> v2 {keys, cells}. Migriert das alte
        Index-Format {idx_str: {until,kind}} per fp (soweit der Index in der
        aktuellen Key-Menge aufloesbar ist; nicht aufloesbare Eintraege werden
        verworfen - sie sind ohnehin mehrdeutig)."""
        if not isinstance(d, dict):
            return {"v": FORMAT_VERSION, "keys": {}, "cells": {}, "health": {}}
        if "keys" in d or "cells" in d or "health" in d:
            return {
                "v": FORMAT_VERSION,
                "keys": dict(d.get("keys") or {}),
                "cells": dict(d.get("cells") or {}),
                "health": dict(d.get("health") or {}),
            }
        # Legacy-Index-Format -> per-Key uebersetzen.
        keys_map = {}
        for k, v in d.items():
            if not isinstance(v, dict):
                continue
            try:
                idx = int(k)
            except (TypeError, ValueError):
                continue
            if 0 <= idx < len(self.fps):
                keys_map[self.fps[idx]] = v
        return {"v": FORMAT_VERSION, "keys": keys_map, "cells": {}, "health": {}}

    @staticmethod
    def _prune(d):
        now = time.time()
        d["keys"] = {fp: e for fp, e in d["keys"].items()
                     if e.get("kind") == "auth" or e.get("until", 0) > now}
        d["cells"] = {ck: e for ck, e in d["cells"].items()
                      if e.get("kind") == "auth" or e.get("until", 0) > now}
        return d

    def _atomic_write(self, d):
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self.path)  # atomar, auch auf Windows
            tmp = None
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # -- Public: Reads (aus Snapshot) --------------------------------------

    def refresh(self):
        """Snapshot von der Platte neu laden (sieht Prunes/Sets anderer Prozesse)."""
        self._snap = self._prune(self._normalize(self._load_disk()))
        return self._snap

    def _fp(self, idx: int):
        return self.fps[idx] if 0 <= idx < len(self.fps) else None

    def key_entry(self, idx: int):
        fp = self._fp(idx)
        return self._snap["keys"].get(fp) if fp else None

    def cell_entry(self, idx: int, model: str):
        fp = self._fp(idx)
        return self._snap["cells"].get(_cell_key(fp, model)) if fp else None

    def is_key_available(self, idx: int) -> bool:
        e = self.key_entry(idx)
        if not e:
            return True
        if e.get("kind") == "auth":
            return False
        return time.time() > e.get("until", 0)

    def is_cell_available(self, idx: int, model: str) -> bool:
        e = self.cell_entry(idx, model)
        if not e:
            return self.is_key_available(idx)
        if e.get("kind") == "auth":
            return False
        return time.time() > e.get("until", 0)

    # -- Public: Health/Quota-Headroom (Reads aus Snapshot) ----------------

    def _health_entry(self, idx: int, model: str):
        fp = self._fp(idx)
        return self._snap.get("health", {}).get(_cell_key(fp, model)) if fp else None

    def cell_health(self, idx: int, model: str) -> float:
        """EWMA-Gesundheit der Zelle (key,model) in [0,1]. Default 1.0 (neutral)."""
        e = self._health_entry(idx, model)
        return float(e.get("ewma", HEALTH_NEUTRAL)) if e else HEALTH_NEUTRAL

    def cell_calls_today(self, idx: int, model: str) -> int:
        """Anzahl heute (PT) ueber diese Zelle abgesetzter Calls. 0 wenn neuer Tag."""
        e = self._health_entry(idx, model)
        if not e or e.get("day") != _pt_today():
            return 0
        return int(e.get("calls", 0))

    # -- Public: Writes (merge-on-write unter Lock) ------------------------

    def _mutate(self, fn):
        fd = _acquire_lock(self._lock)
        try:
            d = self._normalize(self._load_disk())
            fn(d)
            self._prune(d)
            self._atomic_write(d)
        finally:
            if fd is not None:
                _release_lock(fd, self._lock)
        return self.refresh()

    def mark_key(self, idx: int, kind: str, duration: float):
        fp = self._fp(idx)
        if not fp:
            return
        until = time.time() + max(0.0, float(duration))
        self._mutate(lambda d: d["keys"].__setitem__(fp, {"until": until, "kind": kind}))

    def mark_cell(self, idx: int, model: str, kind: str, duration: float):
        fp = self._fp(idx)
        if not fp:
            return
        until = time.time() + max(0.0, float(duration))
        ck = _cell_key(fp, model)
        self._mutate(lambda d: d["cells"].__setitem__(ck, {"until": until, "kind": kind}))

    def remove_key(self, idx: int):
        """Cooldown eines Keys aufheben (z.B. Daemon-Probe ergab: wieder gesund)."""
        fp = self._fp(idx)
        if not fp:
            return
        def _rm(d):
            d["keys"].pop(fp, None)
            for ck in [c for c in d["cells"] if c.split("|", 1)[0] == fp]:
                d["cells"].pop(ck, None)
        self._mutate(_rm)

    def record_outcome(self, idx: int, model: str, ok: bool, count_call: bool = True):
        """Aktualisiert EWMA-Health + Tages-Call-Zaehler der Zelle (key,model).

        ok=True nach erfolgreichem Send, ok=False bei rate/daily/server-Fehler.
        Idempotent gegen Prune (eigene health-Sektion, nicht zeitbasiert geprunt).
        """
        fp = self._fp(idx)
        if not fp:
            return
        hk = _cell_key(fp, model)
        today = _pt_today()

        def _upd(d):
            h = d.setdefault("health", {})
            e = h.get(hk) or {}
            ewma = e.get("ewma", HEALTH_NEUTRAL)
            ewma = HEALTH_ALPHA * (1.0 if ok else 0.0) + (1.0 - HEALTH_ALPHA) * ewma
            if e.get("day") != today:  # neuer PT-Tag -> Zaehler resetten
                calls = ok_n = fail_n = 0
            else:
                calls, ok_n, fail_n = e.get("calls", 0), e.get("ok", 0), e.get("fail", 0)
            if count_call:
                calls += 1
            ok_n += 1 if ok else 0
            fail_n += 0 if ok else 1
            h[hk] = {"ewma": round(ewma, 4), "calls": calls,
                     "day": today, "ok": ok_n, "fail": fail_n}

        self._mutate(_upd)

    def clear(self):
        self._mutate(lambda d: (d["keys"].clear(), d["cells"].clear(),
                                d.get("health", {}).clear()))

    def prune_now(self) -> int:
        """Abgelaufene Eintraege von der Platte entfernen (passiver Daemon-Pruner).
        Gibt die Anzahl tatsaechlich entfernter Eintraege zurueck."""
        fd = _acquire_lock(self._lock)
        try:
            raw = self._normalize(self._load_disk())  # noch NICHT geprunt
            before = len(raw["keys"]) + len(raw["cells"])
            self._prune(raw)
            after = len(raw["keys"]) + len(raw["cells"])
            self._atomic_write(raw)
        finally:
            if fd is not None:
                _release_lock(fd, self._lock)
        self.refresh()
        return max(0, before - after)

    # -- Public: Status ----------------------------------------------------

    def auth_locked_indices(self) -> list[int]:
        out = []
        for idx, fp in enumerate(self.fps):
            e = self._snap["keys"].get(fp)
            if e and e.get("kind") == "auth":
                out.append(idx)
        return out
