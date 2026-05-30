
import asyncio
import random

class MultiAgentOrchestrator:
    def __init__(self, available_agents: list[str]):
        self.available_agents = available_agents
        self.agent_tasks = {}

    async def _simulate_agent_work(self, agent_id: str, task_description: str) -> str:
        """
        Simuliert die Arbeit eines Agenten an einer Aufgabe.
        """
        print(f"Agent {agent_id} startet Aufgabe: {task_description[:50]}...")
        await asyncio.sleep(random.uniform(1, 5)) # Simulierte Arbeitszeit
        result = f"Agent {agent_id} hat Aufgabe \'{task_description[:20]}...\' abgeschlossen mit Ergebnis: Erfolgreich."
        print(f"Agent {agent_id} beendet Aufgabe.")
        return result

    async def assign_task(self, agent_id: str, task_description: str) -> str:
        """
        Weist einem spezifischen Agenten eine Aufgabe zu.
        """
        if agent_id not in self.available_agents:
            return f"FEHLER: Agent '{agent_id}' nicht verfügbar."
        
        # In einer echten Implementierung würde hier die Aufgabe an den Agenten delegiert werden
        # und dessen Ergebnis asynchron erwartet werden.
        self.agent_tasks[agent_id] = task_description
        return await self._simulate_agent_work(agent_id, task_description)

    async def coordinate_agents(self, tasks_for_agents: dict[str, str]) -> dict[str, str]:
        """
        Koordiniert mehrere Agenten, indem Aufgaben parallel zugewiesen und deren Ergebnisse gesammelt werden.
        tasks_for_agents: dict, z.B. {'agent1': 'research topic', 'agent2': 'write report'}
        """
        if not tasks_for_agents:
            return {"status": "Keine Aufgaben zugewiesen."}

        assigned_tasks = []
        for agent_id, task_desc in tasks_for_agents.items():
            if agent_id in self.available_agents:
                assigned_tasks.append(self.assign_task(agent_id, task_desc))
            else:
                print(f"WARNUNG: Agent '{agent_id}' nicht verfügbar. Aufgabe '{task_desc[:20]}...' übersprungen.")
        
        if not assigned_tasks:
            return {"status": "Keine Aufgaben an verfügbare Agenten zugewiesen."}

        results = await asyncio.gather(*assigned_tasks)
        
        # Ordne Ergebnisse den Agenten zu (vereinfacht)
        agent_results = {agent: res for agent, res in zip(tasks_for_agents.keys(), results)}
        return agent_results

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    async def main():
        orchestrator = MultiAgentOrchestrator(["agent_alpha", "agent_beta", "agent_gamma"])

        print("--- Einzelne Aufgaben zuweisen ---")
        result1 = await orchestrator.assign_task("agent_alpha", "Führe eine Web-Recherche zu Quantencomputing durch.")
        print(result1)

        print("\n--- Agenten koordinieren ---")
        coordinated_results = await orchestrator.coordinate_agents({
            "agent_beta": "Analysiere Finanzdaten für Q3",
            "agent_gamma": "Erstelle einen Berichtsentwurf"
        })
        print(coordinated_results)

    asyncio.run(main())
