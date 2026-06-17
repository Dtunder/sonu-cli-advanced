"""
Kybernetischer Feedback-Sensor (Feature 1) — HealthMonitor.
Closed-Loop Regelkreis: Messen → Bewerten → Stabilisieren.

Sampling-Rate: 0.5 Hz (alle 2s). Cool-down: 180s nach erzwungenem Kill.
Kommunikation via threading.Event + shared dict (lock-free reads, lock-guarded writes).
"""
import gc
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("sonu.health")

# Schwellenwerte
RAM_WARN_BYTES  = 300 * 1024 * 1024   # 300 MB — Warnung
RAM_CRIT_BYTES  = 450 * 1024 * 1024   # 450 MB — Stellglied aktiv
CPU_WARN_PCT    = 85.0                  # % über 2 Samples (reserviert für Erweiterung)
KILL_COOLDOWN   = 180.0                # Sekunden zwischen erzwungenen Kills
SAMPLE_INTERVAL = 2.0                  # Abtastperiode in Sekunden


@dataclass
class SensorSnapshot:
    ts:           float
    cpu_pct:      float
    ram_bytes:    int
    thread_count: int
    ram_trend:    float = 0.0   # Bytes/s Delta zum Vorgänger-Sample


class HealthMonitor(threading.Thread):
    """
    Daemon-Thread: läuft für die gesamte Sonu-Laufzeit.
    Kein direkter Zugriff auf den Chat-Loop — kommuniziert via Events.
    """

    def __init__(self, sample_interval: float = SAMPLE_INTERVAL):
        super().__init__(daemon=True, name="SonuHealthMonitor")
        self._interval   = sample_interval
        self._stop_evt   = threading.Event()
        self._lock       = threading.Lock()

        # Zirkulärer Puffer (100 Samples ≈ 200s Gedächtnishorizont)
        self._history: list[SensorSnapshot] = []
        self._max_history = 100

        # Stellglied-Zustand
        self._last_kill_ts: float = 0.0
        self._gc_triggered: int   = 0
        self._kills_issued: int   = 0

        # Externes Event: wird gesetzt wenn kritischer Zustand anhält
        self.critical_event = threading.Event()

        # Öffentlich lesbar (hot-path: kein Lock nötig, CPython GIL schützt int/float)
        self.last_ram_bytes: int   = 0
        self.last_cpu_pct:   float = 0.0
        self.is_critical:    bool  = False

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def stop(self):
        self._stop_evt.set()

    def get_snapshot(self) -> Optional[SensorSnapshot]:
        with self._lock:
            return self._history[-1] if self._history else None

    def get_status_line(self) -> str:
        snap = self.get_snapshot()
        if snap is None:
            return "[HealthMonitor] Noch kein Sample."
        mb       = snap.ram_bytes / 1024 / 1024
        trend_kb = snap.ram_trend / 1024
        crit     = " *** KRITISCH" if self.is_critical else ""
        return (
            f"[Health] RAM={mb:.0f}MB (D{trend_kb:+.0f}KB/s) "
            f"CPU={snap.cpu_pct:.0f}% "
            f"Threads={snap.thread_count} "
            f"GC={self._gc_triggered} Kills={self._kills_issued}{crit}"
        )

    # ------------------------------------------------------------------ #
    # Thread-Loop                                                          #
    # ------------------------------------------------------------------ #

    def run(self):
        logger.info("[HealthMonitor] Gestartet. Abtastrate=%.1fs", self._interval)
        while not self._stop_evt.is_set():
            try:
                snap = self._sample()
                self._record(snap)
                self._evaluate(snap)
            except Exception as exc:
                logger.warning("[HealthMonitor] Sample-Fehler: %s", exc)
            self._stop_evt.wait(timeout=self._interval)
        logger.info("[HealthMonitor] Gestoppt.")

    # ------------------------------------------------------------------ #
    # Sensorik                                                             #
    # ------------------------------------------------------------------ #

    def _sample(self) -> SensorSnapshot:
        try:
            import psutil
            proc = psutil.Process(os.getpid())
            cpu  = proc.cpu_percent(interval=None)
            ram  = proc.memory_info().rss
        except ImportError:
            cpu = 0.0
            ram = self._estimate_ram_fallback()

        prev_ram = self.last_ram_bytes
        dt       = self._interval or 1.0
        trend    = (ram - prev_ram) / dt if prev_ram > 0 else 0.0

        self.last_ram_bytes = ram
        self.last_cpu_pct   = cpu

        return SensorSnapshot(
            ts=time.time(),
            cpu_pct=cpu,
            ram_bytes=ram,
            thread_count=threading.active_count(),
            ram_trend=trend,
        )

    @staticmethod
    def _estimate_ram_fallback() -> int:
        """Schätzung via /proc/self/status (Linux) wenn psutil fehlt."""
        try:
            with open("/proc/self/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        kb = int(re.search(r"\d+", line).group())
                        return kb * 1024
        except Exception:
            pass
        return 0

    # ------------------------------------------------------------------ #
    # Regelglied                                                           #
    # ------------------------------------------------------------------ #

    def _record(self, snap: SensorSnapshot):
        with self._lock:
            self._history.append(snap)
            if len(self._history) > self._max_history:
                self._history.pop(0)

    def _evaluate(self, snap: SensorSnapshot):
        """PID-ähnlicher Schwellenwert-Diskriminator."""
        if snap.ram_bytes > RAM_WARN_BYTES:
            logger.debug(
                "[HealthMonitor] RAM-Warnung: %.0f MB",
                snap.ram_bytes / 1024 / 1024,
            )

        if snap.ram_bytes > RAM_CRIT_BYTES:
            self._trigger_stabilization(snap)
        else:
            if self.is_critical:
                logger.info("[HealthMonitor] RAM wieder im Normbereich.")
            self.is_critical = False
            self.critical_event.clear()

    def _trigger_stabilization(self, snap: SensorSnapshot):
        self.is_critical = True
        self.critical_event.set()

        mb = snap.ram_bytes / 1024 / 1024
        logger.warning("[HealthMonitor] RAM kritisch: %.0f MB — Stabilisierung.", mb)

        # Stufe 1: Garbage Collection
        before = snap.ram_bytes
        gc.collect()
        self._gc_triggered += 1

        try:
            import psutil
            after = psutil.Process(os.getpid()).memory_info().rss
        except Exception:
            after = before

        freed_mb = (before - after) / 1024 / 1024
        logger.info("[HealthMonitor] GC freigegeben: %.1f MB", freed_mb)

        if after <= RAM_CRIT_BYTES:
            self.is_critical = False
            self.critical_event.clear()
            return

        # Stufe 2: Thread-Kill (mit Cool-down)
        now = time.time()
        if now - self._last_kill_ts < KILL_COOLDOWN:
            remaining = KILL_COOLDOWN - (now - self._last_kill_ts)
            logger.warning("[HealthMonitor] Kill-Cooldown: noch %.0fs.", remaining)
            return

        victim = self._find_heaviest_non_critical_thread()
        if victim is None:
            logger.warning("[HealthMonitor] Kein killbarer Thread gefunden.")
            return

        logger.warning("[HealthMonitor] Sende Kill-Signal an Thread: %s", victim.name)
        self._last_kill_ts = now
        self._kills_issued += 1
        get_kill_registry().request_kill(victim.name)

    def _find_heaviest_non_critical_thread(self) -> Optional[threading.Thread]:
        protected = {"MainThread", "SonuHealthMonitor"}
        candidates = [
            t for t in threading.enumerate()
            if t.name not in protected and t.is_alive()
        ]
        return candidates[0] if candidates else None


# ------------------------------------------------------------------ #
# Thread-Kill-Registry                                                 #
# ------------------------------------------------------------------ #

class _ThreadKillRegistry:
    """
    Singleton Signal-Protokoll: HealthMonitor schreibt Kill-Requests,
    Worker-Threads lesen via should_stop().
    """

    def __init__(self):
        self._pending: set[str] = set()
        self._lock = threading.Lock()

    def request_kill(self, thread_name: str):
        with self._lock:
            self._pending.add(thread_name)

    def should_stop(self, thread_name: str) -> bool:
        with self._lock:
            if thread_name in self._pending:
                self._pending.discard(thread_name)
                return True
            return False


_thread_kill_registry = _ThreadKillRegistry()


def get_kill_registry() -> _ThreadKillRegistry:
    return _thread_kill_registry


# ------------------------------------------------------------------ #
# Singleton-Accessor                                                   #
# ------------------------------------------------------------------ #

_monitor_instance: Optional[HealthMonitor] = None
_monitor_lock = threading.Lock()


class DummyMonitor:
    ident = 0
    is_critical = False
    def is_alive(self): return False
    def start(self): pass
    def stop(self): pass
    def get_status_line(self): return "[Health] HealthMonitor deaktiviert."
    def get_snapshot(self): return None

def get_monitor():
    """Gibt den globalen HealthMonitor zurück, startet ihn beim ersten Aufruf."""
    global _monitor_instance
    if os.getenv("SONU_DISABLE_HEALTH_MONITOR", "").lower() == "true":
        return DummyMonitor()

    if _monitor_instance is not None and getattr(_monitor_instance, "is_alive", lambda: False)():
        return _monitor_instance
    with _monitor_lock:
        if _monitor_instance is None or not getattr(_monitor_instance, "is_alive", lambda: False)():
            _monitor_instance = HealthMonitor()
            _monitor_instance.start()
    return _monitor_instance



def stop_monitor():
    global _monitor_instance
    if _monitor_instance is not None:
        _monitor_instance.stop()


# ------------------------------------------------------------------ #
# Self-Test                                                            #
# ------------------------------------------------------------------ #

def run_test():
    import sys
    print("Running health_monitor.py self-test...")

    mon = HealthMonitor(sample_interval=0.5)
    mon.start()
    time.sleep(1.5)  # >= 3 Samples

    snap = mon.get_snapshot()
    if snap is None:
        print("SELF-TEST FAILED: Kein Sample nach 1.5s.")
        mon.stop()
        return False

    print(f"Snapshot: RAM={snap.ram_bytes // 1024}KB CPU={snap.cpu_pct}%")
    print(mon.get_status_line())

    # Simuliere RAM-Alarm direkt über _trigger_stabilization (deterministisch)
    before_gc = mon._gc_triggered
    mon._trigger_stabilization(snap)
    after_gc = mon._gc_triggered

    mon.stop()
    mon.join(timeout=2.0)

    gc_triggered = after_gc > before_gc
    if gc_triggered:
        print(f"GC wurde {after_gc - before_gc}x getriggert (direkt).")
        print("health_monitor.py SELF-TEST PASSED!")
        return True
    else:
        print("SELF-TEST FAILED: GC wurde nicht getriggert.")
        return False


if __name__ == "__main__":
    import argparse
    import sys
    p = argparse.ArgumentParser(description="Sonu HealthMonitor")
    p.add_argument("--test",   action="store_true", help="Self-Test")
    p.add_argument("--status", action="store_true", help="Status einmalig ausgeben")
    args = p.parse_args()

    if args.test:
        sys.exit(0 if run_test() else 1)
    elif args.status:
        mon = get_monitor()
        time.sleep(2.5)
        print(mon.get_status_line())
        stop_monitor()
    else:
        p.print_help()
