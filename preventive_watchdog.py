
import subprocess
import os

class PreventiveWatchdog:
    def __init__(self, threshold: int = 5):
        self.pylint_threshold = threshold # Maximale Anzahl an Pylint-Fehlern/Warnungen

    def _run_pylint(self, file_path: str) -> tuple[str, int]:
        """
        Führt Pylint für eine gegebene Datei aus und gibt den Output sowie den Returncode zurück.
        """
        try:
            result = subprocess.run(
                ["pylint", file_path],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                check=False, timeout=60
            )
            return result.stdout + result.stderr, result.returncode
        except FileNotFoundError:
            return "FEHLER: Pylint ist nicht installiert. Bitte `pip install pylint` ausführen.", -1
        except Exception as e:
            return f"FEHLER beim Ausführen von Pylint: {e}", -1

    def _parse_pylint_output(self, output: str) -> int:
        """
        Parst den Pylint-Output und zählt die Anzahl der Fehler/Warnungen.
        Dies ist eine vereinfachte Zählung.
        """
        error_count = 0
        for line in output.splitlines():
            if ": E" in line or ": W" in line: # Zählt Fehler (E) und Warnungen (W)
                error_count += 1
        return error_count

    def analyze_and_prevent(self, file_path: str) -> str:
        """
        Führt präventive Code-Analyse durch und schlägt Maßnahmen vor, falls Schwellenwerte überschritten werden.
        """
        if not os.path.exists(file_path):
            return f"FEHLER: Datei '{file_path}' nicht gefunden."

        print(f"Führe präventive Pylint-Analyse für '{file_path}' aus...")
        pylint_output, return_code = self._run_pylint(file_path)
        error_warning_count = self._parse_pylint_output(pylint_output)

        if error_warning_count > self.pylint_threshold:
            return f"WARNUNG: Pylint hat {error_warning_count} Fehler/Warnungen in '{file_path}' gefunden (Schwellenwert: {self.pylint_threshold}).\n" \
                   f"Empfehlung: Code vor Ausführung überprüfen und korrigieren.\n\n{pylint_output}"
        elif return_code == -1:
            return f"Pylint-Analyse für '{file_path}' konnte nicht durchgeführt werden: {pylint_output}"
        else:
            return f"OK: Pylint-Analyse für '{file_path}' erfolgreich. {error_warning_count} Fehler/Warnungen gefunden (unter Schwellenwert)."

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    watchdog = PreventiveWatchdog(threshold=3)
    # Erstelle eine Dummy-Datei für den Test
    dummy_code_good = """
def my_func():\n    pass\n"""
    dummy_code_bad = """
def my_bad_func():\n    x = 1\n    if x == 1: # Bad indentation\n        pass\n"""
    
    with open("temp_good.py", "w") as f: f.write(dummy_code_good)
    with open("temp_bad.py", "w") as f: f.write(dummy_code_bad)

    print(watchdog.analyze_and_prevent("temp_good.py"))
    print("\n" + watchdog.analyze_and_prevent("temp_bad.py"))

    os.remove("temp_good.py")
    os.remove("temp_bad.py")
