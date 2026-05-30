
import time

class UIFeedbackManager:
    def __init__(self, ui_instance=None):
        self.ui = ui_instance # Annahme: Eine Instanz des Rich-UI-Objekts wird übergeben
        self.tasks = {}

    def show_progress(self, task_id: str, message: str, percentage: int = None) -> str:
        """
        Zeigt den Fortschritt einer Aufgabe im UI an.
        """
        self.tasks[task_id] = {"message": message, "percentage": percentage, "last_update": time.time()}
        
        if self.ui and hasattr(self.ui, 'update_progress'):
            # Hier würde die tatsächliche UI-Aktualisierung erfolgen
            # z.B. self.ui.update_progress(task_id, message, percentage)
            pass
        
        progress_str = f"[{percentage}%] " if percentage is not None else ""
        print(f"[UI-FEEDBACK] Task '{task_id}': {progress_str}{message}")
        return "OK"

    def update_status(self, task_id: str, status: str) -> str:
        """
        Aktualisiert den Status einer Aufgabe im UI.
        """
        if task_id not in self.tasks:
            return f"FEHLER: Task '{task_id}' nicht gefunden."

        self.tasks[task_id]["status"] = status
        self.tasks[task_id]["last_update"] = time.time()

        if self.ui and hasattr(self.ui, 'update_status'):
            # Hier würde die tatsächliche UI-Aktualisierung erfolgen
            # z.g. self.ui.update_status(task_id, status)
            pass

        print(f"[UI-FEEDBACK] Task '{task_id}' Status: {status.upper()}")
        return "OK"

    def complete_task(self, task_id: str, final_message: str = "Abgeschlossen") -> str:
        """
        Markiert eine Aufgabe als abgeschlossen und entfernt sie ggf. aus der Anzeige.
        """
        if task_id in self.tasks:
            del self.tasks[task_id]
            if self.ui and hasattr(self.ui, 'remove_task'):
                # self.ui.remove_task(task_id)
                pass
            print(f"[UI-FEEDBACK] Task '{task_id}' {final_message}.")
            return "OK"
        return f"FEHLER: Task '{task_id}' nicht gefunden."

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    manager = UIFeedbackManager()

    print("--- Fortschritt anzeigen ---")
    manager.show_progress("task_research", "Starte Web-Recherche", 10)
    time.sleep(0.5)
    manager.show_progress("task_research", "Daten werden gesammelt", 50)
    time.sleep(0.5)
    manager.update_status("task_research", "in_progress")
    time.sleep(0.5)
    manager.show_progress("task_research", "Analyse läuft", 80)
    time.sleep(0.5)
    manager.complete_task("task_research", "Recherche abgeschlossen")

    print("\n--- Neue Aufgabe ---")
    manager.show_progress("task_report", "Berichtsentwurf erstellen", 0)
    manager.update_status("task_report", "pending")
    manager.complete_task("task_report", "Bericht abgebrochen")
