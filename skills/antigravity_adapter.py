import re

class AntigravityAdapter:
    """
    Adapter für den 'antigravity-mode' Skill in der Sonu CLI.
    Bietet Methoden zur automatischen Aktivierung basierend auf der Aufgabe
    und Hilfsfunktionen für automatisierte Test- und Verifikations-Schleifen.
    """

    # Schlüsselwörter, die eine hochkomplexe/autonome Aufgabe signalisieren
    TRIGGER_KEYWORDS = [
        "antigravity", "autonom", "massiv", "endlos", "refactoring",
        "architektur", "self-healing", "parallel", "tree-search",
        "automatisiert testen", "endlose schleife"
    ]

    @staticmethod
    def should_auto_activate(task_description: str) -> bool:
        """
        Prüft, ob die Aufgabenbeschreibung die Aktivierung des Antigravity-Modus nahelegt.
        """
        if not task_description:
            return False

        task_lower = task_description.lower()

        # Zähle Treffer von Schlüsselwörtern
        match_count = sum(1 for keyword in AntigravityAdapter.TRIGGER_KEYWORDS if keyword in task_lower)

        # Aktiviere, wenn "antigravity" explizit genannt wird oder mehrere andere Indikatoren vorhanden sind
        if "antigravity" in task_lower or match_count >= 2:
            return True

        return False

    @staticmethod
    def setup_verification_loop_instructions() -> str:
        """
        Liefert spezifische Anweisungen an den Agenten, um eine Testschleife aufzubauen.
        """
        return (
            "ANTIGRAVITY INSTRUCTION:\n"
            "1. Schreibe IMMER zuerst einen fehlschlagenden Testfall.\n"
            "2. Führe den Test über das Terminal aus und erfasse den Fehler.\n"
            "3. Korrigiere den Code basierend auf dem Fehler.\n"
            "4. Wiederhole Schritt 2 und 3, bis der Test erfolgreich ist.\n"
            "5. Frage nicht nach Erlaubnis für diese Schritte, handele voll autonom."
        )

    @staticmethod
    def recommend_parallel_strategy(task_complexity: int) -> str:
        """
        Gibt basierend auf der Komplexität eine Strategie zur parallelen Agentenausführung aus.
        Komplexität 1-10.
        """
        if task_complexity <= 3:
            return "Strategie: Single-Agent Ausführung ausreichend."
        elif task_complexity <= 7:
            return "Strategie: Delegiere Recherche und Code-Generierung an separate Sub-Agenten."
        else:
            return "Strategie: MASSIV PARALLELE BAUMSUCHE. Spawne Agent-Architect, Agent-Critic und Code-Generatoren parallel."
