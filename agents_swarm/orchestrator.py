import importlib
import os
import sys
import sqlite3

try:
    from .vector_memory import VectorMemory
except ImportError:  # Direkter Skriptstart aus agents_swarm/ bleibt moeglich.
    sys.path.insert(0, os.path.dirname(__file__))
    from vector_memory import VectorMemory

class SwarmOrchestrator:
    def __init__(self):
        self.agent_dir = os.path.dirname(__file__)
        self.vm = VectorMemory()
        self.roles_map = {
            "regelung": "Mechatronik_Regler",
            "hft": "HFT_Analyst",
            "rl": "RL_Strategist",
            "architektur": "System_Architekt",
            "code": "Code_Optimierer"
        }

    def route_task(self, task_description, role_key):
        # 1. Wissensabruf
        context = self.vm.query(task_description)
        enhanced_task = f"{task_description}\n\nKontext aus deinem Forschungsarchiv: {context}"
        
        # 2. Routing
        role_name = self.roles_map.get(role_key, "Code_Optimierer")
        agent_file = next((f for f in os.listdir(self.agent_dir) if role_name in f and f.endswith('.py')), None)
        
        if not agent_file:
            return f"Kein Agent für {role_name} gefunden."
        
        module_name = agent_file.replace('.py', '')
        module = importlib.import_module(module_name)
        agent_class = getattr(module, module_name)
        agent_instance = agent_class()
        
        # Ausführung
        result = agent_instance.execute(enhanced_task)
        
        # 3. Protokollierung in sonu.db
        db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills", "sonu.db")
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE IF NOT EXISTS swarm_logs (timestamp DATETIME, role TEXT, task TEXT, result TEXT)")
        cursor.execute("INSERT INTO swarm_logs VALUES (CURRENT_TIMESTAMP, ?, ?, ?)", (role_name, task_description, result))
        conn.commit()
        conn.close()
        
        return result
