# Paket 4: adaptive_router waehlt deterministisch + kosten-optimal (kein random mehr).
from adaptive_router import AdaptiveProviderRouter

PROVS = [
    {'name': 'gemini-3.5-flash', 'status': 'available', 'latency': 150, 'cost_per_token': 0.0005, 'capability': 'fast_exec'},
    {'name': 'groq/llama-3.3-70b', 'status': 'available', 'latency': 80, 'cost_per_token': 0.0002, 'capability': 'reasoning'},
    {'name': 'openrouter/gpt-4o-mini', 'status': 'available', 'latency': 200, 'cost_per_token': 0.001, 'capability': 'reasoning'},
]


def test_deterministic_same_input_same_output():
    r = AdaptiveProviderRouter([dict(p) for p in PROVS])
    picks = {r.get_best_provider('execution')['name'] for _ in range(10)}
    assert len(picks) == 1, f"Auswahl muss deterministisch sein, war: {picks}"


def test_execution_picks_fast_exec():
    r = AdaptiveProviderRouter([dict(p) for p in PROVS])
    assert r.get_best_provider('execution')['capability'] == 'fast_exec'


def test_planning_picks_cheapest_reasoning():
    r = AdaptiveProviderRouter([dict(p) for p in PROVS])
    p = r.get_best_provider('planning')
    assert p['capability'] == 'reasoning'
    # groq (0.0002) ist guenstiger als openrouter (0.001) -> muss gewinnen
    assert p['name'] == 'groq/llama-3.3-70b', p['name']


def test_empty_returns_fallback():
    r = AdaptiveProviderRouter([])
    assert r.get_best_provider()['name'] == 'fallback_provider'


if __name__ == "__main__":
    test_deterministic_same_input_same_output()
    test_execution_picks_fast_exec()
    test_planning_picks_cheapest_reasoning()
    test_empty_returns_fallback()
    print("OK adaptive_router: 4/4")
