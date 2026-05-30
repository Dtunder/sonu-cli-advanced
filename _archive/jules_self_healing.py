
import os
import requests
import tarfile

JULES_TARBALL_PATH = "C:\Users\developer\AppData\Local\Temp\jules_tmp\jules_external_v0.1.42_windows_amd64.tar.gz"
JULES_DOWNLOAD_URL = "https://example.com/jules_external_v0.1.42_windows_amd64.tar.gz" # Platzhalter
JULES_EXTRACT_DIR = "C:\Users\developer\AppData\Local\Temp\jules_tmp"

def ensure_jules_tarball_present() -> str:
    """
    Stellt sicher, dass der Jules Tarball vorhanden ist. Lädt ihn herunter und entpackt ihn bei Bedarf.
    """
    if os.path.exists(JULES_TARBALL_PATH):
        return "OK: Jules Tarball bereits vorhanden."

    print(f"Jules Tarball nicht gefunden. Versuche Download von {JULES_DOWNLOAD_URL}...")
    try:
        os.makedirs(os.path.dirname(JULES_TARBALL_PATH), exist_ok=True)
        response = requests.get(JULES_DOWNLOAD_URL, stream=True, timeout=300)
        response.raise_for_status()
        with open(JULES_TARBALL_PATH, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        print("Download abgeschlossen. Entpacke Tarball...")

        with tarfile.open(JULES_TARBALL_PATH, "r:gz") as tar:
            tar.extractall(path=JULES_EXTRACT_DIR)
        return "OK: Jules Tarball erfolgreich heruntergeladen und entpackt."

    except requests.exceptions.RequestException as e:
        return f"FEHLER beim Download des Jules Tarballs: {e}"
    except tarfile.ReadError as e:
        return f"FEHLER beim Entpacken des Jules Tarballs: {e}"
    except Exception as e:
        return f"UNBEKANNTER FEHLER beim Jules Tarball Self-Healing: {e}"

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    print(ensure_jules_tarball_present())
