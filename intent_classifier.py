
class IntentClassifier:
    def __init__(self, intent_keywords: dict = None):
        # intent_keywords: Ein Dictionary, das Intents auf Listen von Keywords abbildet.
        # Beispiel: {'code_generation': ['generiere code', 'schreibe funktion'], 'file_management': ['datei lesen', 'ordner erstellen']}
        self.intent_keywords = intent_keywords or {
            'code_generation': ['generiere code', 'schreibe funktion', 'implementiere', 'erstelle skript'],
            'file_management': ['datei lesen', 'ordner erstellen', 'lösche datei', 'liste dateien'],
            'git_operations': ['git commit', 'git status', 'pushe', 'ziehe'],
            'research': ['recherchiere', 'finde informationen', 'suche nach'],
            'debugging': ['debugge', 'fehler beheben', 'warum funktioniert nicht'],
            'performance_optimization': ['optimiere leistung', 'mach schneller', 'profiling'],
            'testing': ['schreibe tests', 'führe tests aus', 'testfall'],
            'general_query': ['was ist', 'erkläre', 'wie funktioniert']
        }

    def classify_intent(self, prompt: str) -> list[str]:
        """
        Klassifiziert die Absicht (Intent) eines Benutzer-Prompts basierend auf Keywords.
        Gibt eine Liste der erkannten Intents zurück.
        """
        detected_intents = []
        normalized_prompt = prompt.lower()

        for intent, keywords in self.intent_keywords.items():
            for keyword in keywords:
                if keyword in normalized_prompt:
                    detected_intents.append(intent)
                    break # Nur einmal pro Intent zählen
        
        if not detected_intents:
            return ['unknown']
        return detected_intents

    def get_primary_intent(self, prompt: str) -> str:
        """
        Gibt den primären Intent des Prompts zurück (den ersten gefundenen).
        """
        intents = self.classify_intent(prompt)
        return intents[0] if intents else 'unknown'

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    classifier = IntentClassifier()

    print("--- Intent Klassifizierung ---")
    print(f"Prompt: 'Generiere Python-Code für eine API-Integration' -> Intent: {classifier.classify_intent('Generiere Python-Code für eine API-Integration')}")
    print(f"Prompt: 'Lies die Datei config.json' -> Intent: {classifier.classify_intent('Lies die Datei config.json')}")
    print(f"Prompt: 'Warum ist der Test fehlgeschlagen?' -> Intent: {classifier.classify_intent('Warum ist der Test fehlgeschlagen?')}")
    print(f"Prompt: 'Optimiere die Performance dieses Algorithmus' -> Intent: {classifier.classify_intent('Optimiere die Performance dieses Algorithmus')}")
    print(f"Prompt: 'Was ist ein Neuronales Netz?' -> Intent: {classifier.classify_intent('Was ist ein Neuronales Netz?')}")
    print(f"Prompt: 'Unbekannte Anfrage' -> Intent: {classifier.classify_intent('Unbekannte Anfrage')}")

    print("\n--- Primärer Intent ---")
    print(f"Prompt: 'Generiere Code und schreibe Tests' -> Primärer Intent: {classifier.get_primary_intent('Generiere Code und schreibe Tests')}")
