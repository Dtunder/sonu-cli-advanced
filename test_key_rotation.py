# Schlauere Key-Rotation: pick_first_available verteilt Last (Scan ab pid-Offset),
# findet trotzdem einen verfuegbaren Key.
import os, tempfile
from sonu_client import KeyPool


def _pool(n):
    sf = os.path.join(tempfile.mkdtemp(), "pool.json")
    return KeyPool([f"k{i}" for i in range(n)], sf)


def test_picks_available_key():
    kp = _pool(4)
    assert kp.pick_first_available() is True
    assert kp.is_available(kp.active_index())


def test_empty_pool_safe():
    kp = _pool(0)
    assert kp.pick_first_available() is False
    assert kp.active_index() == 0


def test_skips_to_available_when_some_rate_limited():
    kp = _pool(4)
    # markiere den pid-Startkey als rate-limited -> muss zum naechsten verfuegbaren springen
    start = os.getpid() % 4
    kp.mark_rate_limited(start, retry_delay=60)
    assert kp.pick_first_available() is True
    assert kp.active_index() != start
    assert kp.is_available(kp.active_index())


if __name__ == "__main__":
    test_picks_available_key()
    test_empty_pool_safe()
    test_skips_to_available_when_some_rate_limited()
    print("OK key_rotation: 3/3")
