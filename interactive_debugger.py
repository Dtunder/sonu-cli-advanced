
class InteractiveDebugger:
    def __init__(self):
        self.breakpoints = {}
        self.current_line = 0
        self.code_lines = []
        self.variables = {}

    def _simulate_execution(self, code_lines: list[str], initial_context: dict) -> str:
        """
        Simuliert die schrittweise Ausführung von Code.
        """
        self.code_lines = code_lines
        self.variables = initial_context.copy()
        self.current_line = 0
        output = []

        while self.current_line < len(self.code_lines):
            line = self.code_lines[self.current_line].strip()
            output.append(f"\n[DEBUG] Zeile {self.current_line + 1}: {line}")

            # Simulierte Breakpoint-Logik
            if self.current_line + 1 in self.breakpoints:
                output.append(f"[DEBUG] Breakpoint erreicht bei Zeile {self.current_line + 1}.")
                output.append(f"[DEBUG] Aktuelle Variablen: {self.variables}")
                # In einer echten Implementierung würde hier eine Benutzerinteraktion erfolgen
                # z.B. 'continue', 'step', 'print var'
                # Für die Simulation fahren wir einfach fort.

            # Einfache Simulation von Variablenänderungen
            if "=" in line and not line.startswith("#"):
                try:
                    var_name = line.split('=')[0].strip()
                    # Sehr einfache Heuristik: Wenn es wie eine Zuweisung aussieht, aktualisiere Variable
                    if var_name.isidentifier():
                        self.variables[var_name] = f"<simulated_value_at_line_{self.current_line + 1}>"
                except Exception:
                    pass

            self.current_line += 1
        output.append("\n[DEBUG] Code-Ausführung beendet.")
        output.append(f"[DEBUG] Endgültige Variablen: {self.variables}")
        return "\n".join(output)

    def debug_session(self, code_to_debug: str, initial_context: dict = None) -> str:
        """
        Startet eine simulierte interaktive Debugging-Sitzung.
        """
        initial_context = initial_context or {}
        code_lines = code_to_debug.splitlines()
        print("Starte simulierte Debugging-Sitzung...")
        return self._simulate_execution(code_lines, initial_context)

    def add_breakpoint(self, line_number: int) -> str:
        """
        Fügt einen Breakpoint hinzu.
        """
        if line_number > 0:
            self.breakpoints[line_number] = True
            return f"Breakpoint bei Zeile {line_number} hinzugefügt."
        return "FEHLER: Zeilennummer muss positiv sein."

    def remove_breakpoint(self, line_number: int) -> str:
        """
        Entfernt einen Breakpoint.
        """
        if line_number in self.breakpoints:
            del self.breakpoints[line_number]
            return f"Breakpoint bei Zeile {line_number} entfernt."
        return f"FEHLER: Kein Breakpoint bei Zeile {line_number}."

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    debugger = InteractiveDebugger()
    debugger.add_breakpoint(3)
    debugger.add_breakpoint(5)

    sample_code = """
def calculate_something(a, b):
    x = a + b
    y = x * 2
    z = y - a
    return z
"""
    initial_vars = {"a": 10, "b": 5}
    debug_output = debugger.debug_session(sample_code, initial_vars)
    print(debug_output)
