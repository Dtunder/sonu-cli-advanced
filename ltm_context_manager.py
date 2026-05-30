
class LTMContextManager:
    def __init__(self, memory_manager_instance=None):
        self.memory_manager = memory_manager_instance # Annahme: Eine Instanz des Memory Managers wird übergeben
        self.active_contexts = set()

    def _determine_relevant_contexts(self, prompt: str, tools_used: list[str]) -> list[str]:
        """
        Platzhalter-Logik zur Bestimmung relevanter LTM-Ebenen basierend auf Prompt und Tools.
        In einer echten Implementierung würde hier NLP und eine Mapping-Logik verwendet.
        """
        relevant = []
        if "hft" in prompt.lower() or "trading" in prompt.lower():
            relevant.append("project_hft")
        if "mechatronik" in prompt.lower() or "regelung" in prompt.lower():
            relevant.append("project_mechatronik")
        if "git" in tools_used or "file" in tools_used:
            relevant.append("machine_filesystem")
        # Weitere Heuristiken hier...
        return list(set(relevant))

    def load_context(self, prompt: str, tools_used: list[str]) -> str:
        """
        Lädt relevante LTM-Ebenen proaktiv.
        """
        if not self.memory_manager:
            return "FEHLER: Memory Manager nicht initialisiert."

        contexts_to_load = self._determine_relevant_contexts(prompt, tools_used)
        loaded_count = 0
        for context_name in contexts_to_load:
            if context_name not in self.active_contexts:
                print(f"Lade LTM-Kontext: {context_name}")
                # Hier würde die tatsächliche Lade-Logik des Memory Managers aufgerufen
                # self.memory_manager.load_level(context_name)
                self.active_contexts.add(context_name)
                loaded_count += 1
        return f"OK: {loaded_count} neue Kontexte geladen. Aktive Kontexte: {', '.join(self.active_contexts)}"

    def unload_context(self, context_name: str = None) -> str:
        """
        Entlädt spezifische oder alle aktiven LTM-Ebenen.
        """
        if not self.memory_manager:
            return "FEHLER: Memory Manager nicht initialisiert."

        if context_name and context_name in self.active_contexts:
            print(f"Entlade LTM-Kontext: {context_name}")
            # self.memory_manager.unload_level(context_name)
            self.active_contexts.remove(context_name)
            return f"OK: Kontext '{context_name}' entladen."
        elif not context_name:
            unloaded_count = 0
            for ctx in list(self.active_contexts): # Iteriere über eine Kopie, da das Set geändert wird
                print(f"Entlade LTM-Kontext: {ctx}")
                # self.memory_manager.unload_level(ctx)
                self.active_contexts.remove(ctx)
                unloaded_count += 1
            return f"OK: {unloaded_count} Kontexte entladen. Keine aktiven Kontexte mehr."
        return f"FEHLER: Kontext '{context_name}' nicht aktiv."

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    # Annahme: Ein Dummy Memory Manager für die Demonstration
    class DummyMemoryManager:
        def load_level(self, name): print(f"Dummy: Lade {name}")
        def unload_level(self, name): print(f"Dummy: Entlade {name}")

    dummy_mm = DummyMemoryManager()
    ltm_manager = LTMContextManager(dummy_mm)

    print(ltm_manager.load_context("Analysiere HFT-Strategien mit Git", ["git_run", "read_file"]))
    print(ltm_manager.load_context("Regelkreisoptimierung", ["analyze_code"]))
    print(ltm_manager.unload_context("project_hft"))
    print(ltm_manager.unload_context())
