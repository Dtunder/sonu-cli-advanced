
import inspect
import ast

def generate_tool_definition(function_code: str) -> str:
    """
    Generiert eine grundlegende Tool-Definition aus Python-Funktionscode.
    Extrahiert Funktionsname, Docstring als Beschreibung und Parameter.
    """
    try:
        tree = ast.parse(function_code)
        func_node = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                func_node = node
                break

        if not func_node:
            return "Fehler: Keine Funktion im bereitgestellten Code gefunden."

        name = func_node.name
        description = ast.get_docstring(func_node) or f"Tool für die Funktion {name}."

        parameters = []
        for arg in func_node.args.args:
            param_name = arg.arg
            # Einfache Typannotation extrahieren, falls vorhanden
            param_type = ast.unparse(arg.annotation) if arg.annotation else "str"
            parameters.append(f"{{'name': '{param_name}', 'type': '{param_type}'}}")

        params_str = ", ".join(parameters)
        return f"""
Tool-Definition für '{name}':
  Name: {name}
  Beschreibung: {description}
  Parameter: [{params_str}]
"""
    except Exception as e:
        return f"Fehler beim Generieren der Tool-Definition: {e}"

def generate_unit_test(function_code: str) -> str:
    """
    Generiert einen einfachen Unit-Test-Stub für eine Python-Funktion.
    Nutzt das unittest-Framework.
    """
    try:
        tree = ast.parse(function_code)
        func_node = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                func_node = node
                break

        if not func_node:
            return "Fehler: Keine Funktion im bereitgestellten Code gefunden."

        name = func_node.name
        test_class_name = f"Test{name.capitalize()}"
        test_method_name = f"test_{name}_basic"

        return f"""
import unittest
# from your_module import {name} # Annahme: Funktion ist importierbar

class {test_class_name}(unittest.TestCase):
    def {test_method_name}(self):
        # TODO: Implementiere hier Testfälle für die Funktion {name}
        # Beispiel:
        # result = {name}(arg1, arg2)
        # self.assertEqual(result, expected_value)
        self.fail("Test noch nicht implementiert")

if __name__ == '__main__':
    unittest.main()
"""
    except Exception as e:
        return f"Fehler beim Generieren des Unit-Tests: {e}"

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    sample_function_code = """
def calculate_sum(a: int, b: int) -> int:
    """Calculates the sum of two integers."""
    return a + b
"""
    print("--- Generierte Tool-Definition ---")
    print(generate_tool_definition(sample_function_code))
    print("\n--- Generierter Unit-Test ---")
    print(generate_unit_test(sample_function_code))
