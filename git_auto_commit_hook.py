
import subprocess
import os

def _is_git_repo(path: str) -> bool:
    return os.path.isdir(os.path.join(path, ".git"))

def _get_git_status(repo_path: str) -> str:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_path,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30
        )
        return result.stdout.strip()
    except Exception:
        return ""

def auto_commit_changes(message_prefix: str = "Auto-Commit by Sonu CLI", repo_path: str = ".") -> str:
    """
    Prüft auf Änderungen im Git-Repository und committet diese automatisch.
    """
    if not _is_git_repo(repo_path):
        return f"FEHLER: '{repo_path}' ist kein Git-Repository."

    status_output = _get_git_status(repo_path)
    if not status_output:
        return "OK: Keine Änderungen zum Committen gefunden."

    print(f"Änderungen im Repository '{repo_path}' gefunden. Versuche Auto-Commit...")
    try:
        # Alle Änderungen stagen
        subprocess.run(
            ["git", "add", "."],
            cwd=repo_path,
            check=True, capture_output=True, text=True, timeout=60
        )

        # Commit mit generierter Nachricht
        commit_message = f"{message_prefix}: Automatische Änderungen durch Tools"
        subprocess.run(
            ["git", "commit", "-m", commit_message],
            cwd=repo_path,
            check=True, capture_output=True, text=True, timeout=60
        )
        return f"OK: Änderungen erfolgreich committed mit Nachricht: '{commit_message}'."

    except subprocess.CalledProcessError as e:
        return f"FEHLER beim Auto-Commit: {e.stderr}"
    except Exception as e:
        return f"UNBEKANNTER FEHLER beim Auto-Commit: {e}"

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    # Annahme: Aktuelles Verzeichnis ist ein Git-Repo
    # Erstelle eine Dummy-Datei, um Änderungen zu simulieren
    with open("temp_file_for_git.txt", "w") as f:
        f.write("Test content for auto commit.")

    print(auto_commit_changes("Simulated Auto-Commit"))

    # Aufräumen (Datei entfernen und Commit rückgängig machen, falls gewünscht)
    # subprocess.run(["git", "reset", "--hard", "HEAD~"], check=True)
    # os.remove("temp_file_for_git.txt")
