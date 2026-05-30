
class KnowledgeGraph:
    def __init__(self):
        self.entities = {}
        self.relationships = []
        self._next_entity_id = 1

    def add_entity(self, name: str, entity_type: str, properties: dict = None) -> dict:
        """
        Fügt eine Entität zum Wissensgraphen hinzu oder aktualisiert sie.
        Gibt die hinzugefügte/aktualisierte Entität zurück.
        """
        if properties is None:
            properties = {}

        entity_id = None
        # Prüfen, ob Entität bereits existiert (einfache Namensprüfung)
        for eid, entity_data in self.entities.items():
            if entity_data['name'] == name and entity_data['type'] == entity_type:
                entity_id = eid
                break

        if entity_id is None:
            entity_id = self._next_entity_id
            self._next_entity_id += 1
            self.entities[entity_id] = {'id': entity_id, 'name': name, 'type': entity_type, 'properties': properties}
            print(f"Entität hinzugefügt: {entity_type} '{name}' (ID: {entity_id})")
        else:
            # Entität aktualisieren
            self.entities[entity_id]['properties'].update(properties)
            print(f"Entität aktualisiert: {entity_type} '{name}' (ID: {entity_id})")

        return self.entities[entity_id]

    def add_relationship(self, source_name: str, source_type: str, target_name: str, target_type: str, relationship_type: str, properties: dict = None) -> dict:
        """
        Fügt eine Beziehung zwischen zwei Entitäten hinzu.
        Erstellt Entitäten, falls sie noch nicht existieren.
        Gibt die hinzugefügte Beziehung zurück.
        """
        if properties is None:
            properties = {}

        source_entity = self.add_entity(source_name, source_type)
        target_entity = self.add_entity(target_name, target_type)

        relationship = {
            'source_id': source_entity['id'],
            'target_id': target_entity['id'],
            'type': relationship_type,
            'properties': properties
        }
        self.relationships.append(relationship)
        print(f"Beziehung hinzugefügt: {source_type} '{source_name}' --({relationship_type})--> {target_type} '{target_name}'")
        return relationship

    def get_entities(self, entity_type: str = None) -> list[dict]:
        """
        Gibt alle Entitäten oder Entitäten eines bestimmten Typs zurück.
        """
        if entity_type:
            return [e for e in self.entities.values() if e['type'] == entity_type]
        return list(self.entities.values())

    def get_relationships(self, relationship_type: str = None) -> list[dict]:
        """
        Gibt alle Beziehungen oder Beziehungen eines bestimmten Typs zurück.
        """
        if relationship_type:
            return [r for r in self.relationships if r['type'] == relationship_type]
        return self.relationships

    def query_graph(self, query_pattern: dict) -> list[dict]:
        """
        Simuliert eine einfache Abfrage des Graphen basierend auf einem Muster.
        (Sehr rudimentär für diese initiale Version)
        """
        results = []
        # Beispiel: Finde alle Entitäten vom Typ 'Person'
        if query_pattern.get('entity_type'):
            results.extend(self.get_entities(query_pattern['entity_type']))
        # Beispiel: Finde alle Beziehungen vom Typ 'HAS_AUTHOR'
        if query_pattern.get('relationship_type'):
            results.extend(self.get_relationships(query_pattern['relationship_type']))
        return results

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    graph = KnowledgeGraph()

    # Entitäten hinzufügen
    sonu = graph.add_entity("Sonu CLI", "Agent", {"version": "1.0"})
    task1 = graph.add_entity("Adaptive Provider Orchestration", "Task", {"priority": "High"})
    task2 = graph.add_entity("Jules Self-Healing", "Task", {"priority": "Medium"})

    # Beziehungen hinzufügen
    graph.add_relationship("Sonu CLI", "Agent", "Adaptive Provider Orchestration", "Task", "PERFORMS", {"status": "in_progress"})
    graph.add_relationship("Sonu CLI", "Agent", "Jules Self-Healing", "Task", "PERFORMS", {"status": "pending"})

    print("\n--- Alle Entitäten ---")
    for entity in graph.get_entities():
        print(entity)

    print("\n--- Alle Beziehungen ---")
    for rel in graph.get_relationships():
        print(rel)

    print("\n--- Abfrage: Alle Tasks ---")
    for task in graph.query_graph({"entity_type": "Task"}):
        print(task)
