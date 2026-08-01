# Cross-Agent-Budget-Drossel in route_task: bei geteiltem Budget over/critical
# wird das billigste Modell erzwungen (spiegelt Claudes Auto-Router).
import os
import tempfile

from advanced_quota_diet import AdvancedQuotaDiet

COMPLEX = "refactor the entire architecture and optimize the design for performance " * 3


def _qd():
    db = os.path.join(tempfile.mkdtemp(), "q.db")
    return AdvancedQuotaDiet(db_path=db)


def _clear_env():
    for k in ("ROUTE_FLOOR", "ROUTE_MODEL_SIMPLE", "ROUTE_MODEL_COMPLEX",
              "SONU_BUDGET_AWARE", "SONU_BUDGET_FLOOR_MODEL"):
        os.environ.pop(k, None)


def test_over_budget_forces_cheap_even_for_complex():
    _clear_env()
    os.environ["ROUTE_MODEL_COMPLEX"] = "gemini-2.5-pro"   # teuer
    os.environ["ROUTE_MODEL_SIMPLE"] = "gemini-3.5-flash"  # billig
    qd = _qd()
    qd._budget_status = lambda: "over"                     # geteiltes Budget erschoepft
    assert qd.route_task(COMPLEX) == "gemini-3.5-flash"    # downgrade trotz complex
    _clear_env()


def test_critical_also_throttles():
    _clear_env()
    os.environ["ROUTE_MODEL_COMPLEX"] = "gemini-2.5-pro"
    qd = _qd()
    qd._budget_status = lambda: "critical"
    assert qd.route_task(COMPLEX) == "gemini-3.5-flash-lite"
    _clear_env()


def test_explicit_floor_model_wins_when_over():
    _clear_env()
    os.environ["SONU_BUDGET_FLOOR_MODEL"] = "ollama-local"
    qd = _qd()
    qd._budget_status = lambda: "over"
    assert qd.route_task(COMPLEX) == "ollama-local"
    _clear_env()


def test_budget_aware_off_routes_normally():
    _clear_env()
    os.environ["ROUTE_MODEL_COMPLEX"] = "gemini-2.5-pro"
    os.environ["SONU_BUDGET_AWARE"] = "0"                  # Drossel aus
    qd = _qd()
    qd._budget_status = lambda: "over"
    assert qd.route_task(COMPLEX) == "gemini-2.5-pro"      # kein Downgrade
    _clear_env()


def test_ok_budget_routes_normally():
    _clear_env()
    os.environ["ROUTE_MODEL_COMPLEX"] = "gemini-2.5-pro"
    qd = _qd()
    qd._budget_status = lambda: "ok"
    assert qd.route_task(COMPLEX) == "gemini-2.5-pro"      # over-Pfad nicht getriggert
    _clear_env()


def test_route_floor_env_still_highest_prio():
    _clear_env()
    os.environ["ROUTE_FLOOR"] = "gemini-3.5-pro"
    qd = _qd()
    qd._budget_status = lambda: "over"
    assert qd.route_task(COMPLEX) == "gemini-3.5-pro"      # expliziter Floor schlaegt Budget-Drossel
    _clear_env()


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
    print(f"OK budget_routing: {len(fns)}/{len(fns)}")
