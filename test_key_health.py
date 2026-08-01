# Smart Key-Rotation: Health-Score (EWMA) + quota-aware Headroom je (key,model)-Zelle.
# Verifiziert: Recording, Persistenz ueber Prozesse, Prune-Sicherheit der health-Sektion,
# und dass find_best_cell den gesuendesten / am wenigsten belasteten Key bevorzugt.
import os
import tempfile

from cooldown_store import CooldownStore, HEALTH_NEUTRAL
from sonu_client import KeyPool, ModelKeyPool

M = "gemini-3.5-flash"
M2 = "gemini-2.5-pro"


def _store(n=3):
    sf = os.path.join(tempfile.mkdtemp(), "cd.json")
    return CooldownStore(sf, [f"k{i}" for i in range(n)]), sf


def _pool(n=3):
    sf = os.path.join(tempfile.mkdtemp(), "pool.json")
    kp = KeyPool([f"k{i}" for i in range(n)], sf)
    return kp, ModelKeyPool(kp, M)


def test_neutral_default():
    st, _ = _store()
    assert st.cell_health(0, M) == HEALTH_NEUTRAL
    assert st.cell_calls_today(0, M) == 0


def test_failure_drops_success_recovers():
    st, _ = _store()
    st.record_outcome(0, M, False)            # 0.3*0 + 0.7*1.0 = 0.7
    assert abs(st.cell_health(0, M) - 0.7) < 1e-6
    st.record_outcome(0, M, True)             # 0.3*1 + 0.7*0.7 = 0.79
    assert st.cell_health(0, M) > 0.7
    assert st.cell_calls_today(0, M) == 2     # beide Calls gezaehlt


def test_persists_across_processes():
    st, sf = _store()
    st.record_outcome(1, M, False)
    other = CooldownStore(sf, [f"k{i}" for i in range(3)])  # frischer Prozess, gleiche Datei
    assert abs(other.cell_health(1, M) - 0.7) < 1e-6


def test_health_survives_prune():
    st, _ = _store()
    st.record_outcome(0, M, False)            # health 0.7
    st.mark_key(0, "rate", 0.0)               # Cooldown sofort abgelaufen -> wird geprunt
    st.refresh()                              # prune laeuft hier
    assert st.is_key_available(0) is True     # Cooldown weg
    assert abs(st.cell_health(0, M) - 0.7) < 1e-6  # health NICHT weggeprunt


def test_find_best_prefers_healthiest():
    kp, mkp = _pool(3)
    mkp.record_failure(0, "rate")             # key0 health 0.7
    ki, model = mkp.find_best_cell()
    assert model == M
    assert ki != 0                            # degradierter Key gemieden
    assert kp.is_available(ki)


def test_find_best_prefers_headroom_on_tie():
    kp, mkp = _pool(3)
    mkp.record_success(0)                     # key0 calls=1, health 1.0
    mkp.record_success(0)                     # key0 calls=2
    ki, _ = mkp.find_best_cell()
    assert ki != 0                            # gleicher Health -> wenigste calls gewinnt


def test_smart_rotate_off_falls_back_to_first():
    kp, mkp = _pool(3)
    mkp.record_failure(0, "rate")             # key0 unhealthy
    os.environ["SONU_SMART_ROTATE"] = "0"
    try:
        ki, _ = mkp.find_best_cell()
        assert ki == 0                        # altes Verhalten: erster verfuegbarer
    finally:
        os.environ.pop("SONU_SMART_ROTATE", None)


def test_model_fallback_when_current_exhausted():
    kp, mkp = _pool(3)
    for i in range(3):                        # alle Zellen des aktuellen Modells tages-erschoepft
        mkp.mark_cell_daily_exhausted(i)
    ki, model = mkp.find_best_cell()
    print(f"DEBUG: model={model}, M2={M2}")
    assert model == M2                        # auf Fallback-Modell ausgewichen
    assert kp.is_available(ki)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
    print(f"OK key_health: {len(fns)}/{len(fns)}")
