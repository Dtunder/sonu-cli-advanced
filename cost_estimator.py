
class CostEstimator:
    def __init__(self, cost_models: dict = None):
        # cost_models: Ein Dictionary, das Kosten pro Tool oder pro Token für LLMs enthält.
        # Beispiel: {'read_file': 0.0001, 'gemini-3.5-flash': {'input': 0.000001, 'output': 0.000002}}
        self.cost_models = cost_models or {}

    def estimate_tool_cost(self, tool_name: str, args: dict = None) -> float:
        """
        Schätzt die Kosten für die Ausführung eines Tools.
        """
        base_cost = self.cost_models.get(tool_name, 0.00001) # Standard-Mikrokosten
        # Hier könnte komplexere Logik basierend auf args implementiert werden
        # z.B. Kosten für read_file abhängig von Dateigröße
        return base_cost

    def estimate_llm_call_cost(self, model_name: str, prompt_tokens: int, completion_tokens: int) -> float:
        """
        Schätzt die Kosten für einen LLM-Aufruf basierend auf Modell und Token-Anzahl.
        """
        model_costs = self.cost_models.get(model_name)
        if not model_costs or not isinstance(model_costs, dict):
            return 0.0 # Unbekanntes Modell oder keine Kosteninformation

        input_cost_per_token = model_costs.get('input', 0.0)
        output_cost_per_token = model_costs.get('output', 0.0)

        total_cost = (prompt_tokens * input_cost_per_token) + (completion_tokens * output_cost_per_token)
        return total_cost

    def get_cost_warning(self, estimated_cost: float, threshold: float = 0.01) -> str:
        """
        Gibt eine Warnung zurück, wenn die geschätzten Kosten einen Schwellenwert überschreiten.
        """
        if estimated_cost > threshold:
            return f"WARNUNG: Geschätzte Kosten von {estimated_cost:.4f} USD überschreiten den Schwellenwert von {threshold:.4f} USD."
        return ""

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    # Beispiel-Kostenmodelle
    sample_cost_models = {
        'read_file': 0.00005,
        'grep_search': 0.0001,
        'gemini-3.5-flash': {'input': 0.0000005, 'output': 0.0000015},
        'gpt-4o-mini': {'input': 0.00000015, 'output': 0.0000006}
    }
    estimator = CostEstimator(sample_cost_models)

    # Tool-Kosten schätzen
    tool_cost = estimator.estimate_tool_cost("read_file", {"path": "large_file.txt"})
    print(f"Geschätzte Kosten für read_file: {tool_cost:.6f} USD")

    # LLM-Kosten schätzen
    llm_cost = estimator.estimate_llm_call_cost("gemini-3.5-flash", 1000, 500)
    print(f"Geschätzte Kosten für Gemini-Aufruf: {llm_cost:.6f} USD")

    # Warnung prüfen
    warning = estimator.get_cost_warning(llm_cost, threshold=0.001)
    if warning: print(warning)

    high_cost_llm = estimator.estimate_llm_call_cost("gpt-4o-mini", 100000, 50000) # Hohe Token-Anzahl
    print(f"Geschätzte Kosten für großen GPT-Aufruf: {high_cost_llm:.6f} USD")
    warning_high = estimator.get_cost_warning(high_cost_llm, threshold=0.01)
    if warning_high: print(warning_high)
