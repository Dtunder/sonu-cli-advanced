
import subprocess
import tempfile
import os
import shutil

class DynamicPythonRunner:
    def __init__(self):
        pass

    def _create_venv(self, venv_path: str) -> str:
        """
        Erstellt eine virtuelle Umgebung.
        """
        try:
            subprocess.run(["python", "-m", "venv", venv_path], check=True, capture_output=True, text=True)
            return "OK"
        except subprocess.CalledProcessError as e:
            return f"FEHLER beim Erstellen der virtuellen Umgebung: {e.stderr}"
        except Exception as e:
            return f"UNBEKANNTER FEHLER beim Erstellen der virtuellen Umgebung: {e}"

    def _install_packages(self, venv_path: str, packages: list[str]) -> str:
        """
        Installiert Pakete in der virtuellen Umgebung.
        """
        if not packages:
            return "OK: Keine Pakete zu installieren."

        python_executable = os.path.join(venv_path, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_path, "bin", "python")
        pip_command = [python_executable, "-m", "pip", "install"] + packages
        try:
            subprocess.run(pip_command, check=True, capture_output=True, text=True, timeout=300)
            return "OK"
        except subprocess.CalledProcessError as e:
            return f"FEHLER beim Installieren von Paketen: {e.stderr}"
        except subprocess.TimeoutExpired:
            return "FEHLER: Timeout beim Installieren von Paketen."
        except Exception as e:
            return f"UNBEKANNTER FEHLER beim Installieren von Paketen: {e}"

    def run_with_dependencies(self, code: str, requirements_list: list[str] = None, timeout: int = 120) -> str:
        """
        Führt Python-Code in einer temporären virtuellen Umgebung aus, installiert benötigte Pakete.
        """
        requirements_list = requirements_list or []
        temp_dir = tempfile.mkdtemp()
        venv_path = os.path.join(temp_dir, "venv")
        script_path = os.path.join(temp_dir, "script.py")
        
        try:
            # 1. Virtuelle Umgebung erstellen
            venv_status = self._create_venv(venv_path)
            if not venv_status.startswith("OK"):
                return f"FEHLER: {venv_status}"
            print(f"Virtuelle Umgebung erstellt unter: {venv_path}")

            # 2. Pakete installieren
            install_status = self._install_packages(venv_path, requirements_list)
            if not install_status.startswith("OK"):
                return f"FEHLER: {install_status}"
            print(f"Pakete installiert: {', '.join(requirements_list) or 'Keine'}")

            # 3. Code in temporäre Datei schreiben
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(code)

            # 4. Code ausführen
            python_executable = os.path.join(venv_path, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_path, "bin", "python")
            result = subprocess.run(
                [python_executable, script_path],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout
            )
            output = (result.stdout + result.stderr).strip()
            return f"[exit {result.returncode}]\n{output or '(kein Output)'}"

        except subprocess.TimeoutExpired:
            return f"FEHLER: Timeout nach {timeout}s"
        except Exception as e:
            return f"UNBEKANNTER FEHLER beim Ausführen des Codes: {e}"
        finally:
            # Aufräumen
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)
                print(f"Temporäres Verzeichnis {temp_dir} aufgeräumt.")

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    async def main():
        runner = DynamicPythonRunner()

        print("--- Code ohne Abhängigkeiten ausführen ---")
        code_no_deps = "print('Hello from venv!')"
        result_no_deps = runner.run_with_dependencies(code_no_deps)
        print(result_no_deps)

        print("\n--- Code mit Abhängigkeiten ausführen (z.B. requests) ---")
        code_with_deps = """
import requests
response = requests.get('http://httpbin.org/get')
print(f'Status Code: {response.status_code}')
"""
        result_with_deps = runner.run_with_dependencies(code_with_deps, ["requests"])
        print(result_with_deps)

    import asyncio
    asyncio.run(main())
