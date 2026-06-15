
# Task-Type Routing
import time
import random

class AdaptiveProviderRouter:
    def __init__(self, providers: list[dict]):
        # providers: Liste von Dictionaries, z.B. [{'name': 'gemini', 'latency': 100, 'cost_per_token': 0.001}]
        self.providers = providers
        for p in self.providers:
            if 'capability' not in p:
                name = p.get('name', '')
                if name == 'gemini-3.5-flash':
                    p['capability'] = 'fast_exec'
                elif name == 'groq/llama-3.3-70b':
                    p['capability'] = 'reasoning'
                elif name == 'openrouter/gpt-4o-mini':
                    p['capability'] = 'reasoning'
                else:
                    p['capability'] = 'fast_exec'

    def get_best_provider(self, task_type: str = 'execution') -> dict:
        """
        Wählt den 'besten' Provider basierend auf simulierten Metriken.
        Dies ist eine initiale Implementierung und wird später erweitert.
        """
        if not self.providers:
            return {"name": "fallback_provider", "status": "unavailable"}

        # Einfache Logik: Wähle zufällig einen Provider, simuliere Latenz
        # Später: Berücksichtigung von Echtzeit-Latenz, Quota, Kosten, Performance
        eligible_providers = [p for p in self.providers if p.get('status', 'available') == 'available']
        if not eligible_providers:
            return {"name": "fallback_provider", "status": "unavailable"}

        if task_type == 'planning':
            planning_providers = [p for p in eligible_providers if p.get('capability') == 'reasoning']
            if planning_providers:
                eligible_providers = planning_providers
        elif task_type == 'execution':
            exec_providers = [p for p in eligible_providers if p.get('capability') == 'fast_exec']
            if exec_providers:
                eligible_providers = exec_providers

        # Für den Anfang: Zufällige Auswahl, später gewichtet nach Metriken
        best_provider = random.choice(eligible_providers)
        
        # Simulierte Latenz-Aktualisierung (Platzhalter)
        best_provider['last_latency'] = random.randint(50, 500) # ms
        best_provider['last_check'] = time.time()

        return best_provider

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    sample_providers = [
        {'name': 'gemini-3.5-flash', 'status': 'available', 'latency': 150, 'cost_per_token': 0.0005, 'capability': 'fast_exec'},
        {'name': 'groq/llama-3.3-70b', 'status': 'available', 'latency': 80, 'cost_per_token': 0.0002, 'capability': 'reasoning'},
        {'name': 'openrouter/gpt-4o-mini', 'status': 'available', 'latency': 200, 'cost_per_token': 0.001, 'capability': 'reasoning'}
    ]
    router = AdaptiveProviderRouter(sample_providers)
    print(f"Bester Provider (default/execution): {router.get_best_provider()['name']}")
    print(f"Bester Provider (planning): {router.get_best_provider(task_type='planning')['name']}")
    time.sleep(0.5)
    print(f"Bester Provider: {router.get_best_provider()['name']}")
