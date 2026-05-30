
import time
import random

class JulesDelegationTracker:
    def __init__(self):
        self.delegations = {}

    def start_delegation(self, task_id: str, prompt: str) -> str:
        """
        Startet die Verfolgung einer Jules-Delegation.
        """
        if task_id in self.delegations:
            return f"FEHLER: Task-ID '{task_id}' bereits in Verwendung."

        self.delegations[task_id] = {
            "prompt": prompt,
            "status": "pending",
            "start_time": time.time(),
            "last_update": time.time(),
            "result": None,
            "progress": 0 # 0-100
        }
        print(f"Jules-Delegation '{task_id}' gestartet: {prompt[:50]}...")
        return "OK"

    def update_delegation_status(self, task_id: str, status: str, progress: int = None, result: str = None) -> str:
        """
        Aktualisiert den Status einer Jules-Delegation.
        """
        if task_id not in self.delegations:
            return f"FEHLER: Task-ID '{task_id}' nicht gefunden."

        delegation = self.delegations[task_id]
        delegation['status'] = status
        delegation['last_update'] = time.time()
        if progress is not None:
            delegation['progress'] = max(0, min(100, progress))
        if result is not None:
            delegation['result'] = result
        
        print(f"Jules-Delegation '{task_id}' aktualisiert: Status={status}, Fortschritt={delegation['progress']}%")
        return "OK"

    def get_delegation_status(self, task_id: str) -> dict:
        """
        Gibt den aktuellen Status einer Jules-Delegation zurück.
        """
        return self.delegations.get(task_id, {"status": "not_found"})

    def list_active_delegations(self) -> list[dict]:
        """
        Listet alle aktiven (nicht abgeschlossenen) Delegationen auf.
        """
        active = []
        for task_id, data in self.delegations.items():
            if data['status'] not in ["completed", "failed", "cancelled"]:
                active.append({"task_id": task_id, **data})
        return active

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    tracker = JulesDelegationTracker()

    print("--- Delegation starten ---")
    tracker.start_delegation("jules_task_1", "Entwickle eine neue HFT-Strategie.")
    print(tracker.get_delegation_status("jules_task_1"))

    print("\n--- Status aktualisieren ---")
    tracker.update_delegation_status("jules_task_1", "in_progress", 30)
    print(tracker.get_delegation_status("jules_task_1"))

    print("\n--- Weitere Aktualisierung ---")
    tracker.update_delegation_status("jules_task_1", "in_progress", 75, "Zwischenergebnis: Erste Analyse abgeschlossen.")
    print(tracker.get_delegation_status("jules_task_1"))

    print("\n--- Delegation abschließen ---")
    tracker.update_delegation_status("jules_task_1", "completed", 100, "Finale Strategie-Empfehlung.")
    print(tracker.get_delegation_status("jules_task_1"))

    print("\n--- Aktive Delegationen ---")
    tracker.start_delegation("jules_task_2", "Optimiere den Regelkreis.")
    print(tracker.list_active_delegations())
