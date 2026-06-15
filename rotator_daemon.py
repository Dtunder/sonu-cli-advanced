import os
import time
import logging
from google import genai
from google.genai import types

from cooldown_store import CooldownStore, load_keys_for_pool

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
ENV_PATH = os.path.join(BASE_DIR, ".env")

# Setup Logging
os.makedirs(LOGS_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] RotatorDaemon: %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(LOGS_DIR, "rotator_daemon.log")),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("RotatorDaemon")

# Konfiguration
COOLDOWN_FILE = os.path.join(LOGS_DIR, "keys_cooldown.json")
# 10 Min statt 30s: aktives Proben verbrennt sonst ~2880 Calls/Tag nur für Health.
CHECK_INTERVAL = 600
# Aktives Key-Proben (kostet Quota!) nur wenn explizit aktiviert. Default: passiver Pruner.
PROBE_ENABLED = os.getenv("ROTATOR_PROBE", "0") == "1"
# WICHTIG: Nutze ein Modell, das sicher existiert!
PROBE_MODEL = "gemini-3.5-flash"

class APIRotatorDaemon:
    def __init__(self):
        from dotenv import load_dotenv
        load_dotenv(ENV_PATH, override=True)
        self.cooldown_file = COOLDOWN_FILE
        self.keys = self._load_keys()
        # Geteilter SSOT-Store (fingerprint-gekeyt). Dieselbe Datei + dieselbe
        # Key-Menge wie die CLI -> kein Index-Drift, kein Clobbering-Race.
        self.store = CooldownStore(self.cooldown_file, self.keys)
        self.running = True
        logger.info(f"Rotator Daemon initialisiert mit {len(self.keys)} Keys.")

    def _load_keys(self):
        # Dieselbe Lade-Reihenfolge wie die CLI (cooldown_store): DPAPI-Store zuerst.
        # Frueher las der Daemon nur GEMINI_KEY_FILE/.env -> nach 'purge-env' 0 Keys
        # und ein anderes Key-Set als die CLI.
        return load_keys_for_pool(BASE_DIR)

    def check_health(self):
        self.store.refresh()

        # Passiver Pruner (Default): abgelaufene Einträge wegräumen — kein API-Call.
        # Der Pool probiert abgelaufene Keys bei echten Requests ohnehin selbst wieder.
        if not PROBE_ENABLED:
            pruned = self.store.prune_now()
            if pruned:
                logger.info(f"{pruned} abgelaufene Cooldown(s) entfernt (passiv, 0 Quota).")
            return

        # Aktives Proben (nur mit ROTATOR_PROBE=1): nur auth-gesperrte Keys testen,
        # ob sie manuell repariert wurden. Daily/rate laufen von selbst ab.
        self.store.prune_now()
        needs_check = self.store.auth_locked_indices()
        if not needs_check:
            return

        logger.info(f"Probe {len(needs_check)} auth-Key(s) auf Reaktivierung...")
        for idx in needs_check:
            if not (0 <= idx < len(self.keys)):
                continue
            actual_key = self.keys[idx]
            res = self._verify_key(actual_key)
            tail = actual_key[-6:] if len(actual_key) > 6 else ''
            if res is True:
                logger.info(f"✅ Key {idx} (...{tail}) wieder gesund.")
                self.store.remove_key(idx)
            elif res == "FATAL":
                self.store.mark_key(idx, "auth", CooldownStore.AUTH_COOLDOWN)
            # sonst: bleibt gesperrt

    def _verify_key(self, api_key):
        try:
            client = genai.Client(api_key=api_key)
            client.models.generate_content(
                model=PROBE_MODEL,
                contents="hi",
                config=types.GenerateContentConfig(max_output_tokens=1)
            )
            return True
        except Exception as e:
            err = str(e).lower()
            if "quota" in err or "429" in err or "limit" in err:
                return False
            if "403" in err or "forbidden" in err:
                return "FATAL"
            return False

    def run_loop(self):
        logger.info("Daemon-Loop gestartet.")
        while self.running:
            try:
                self.check_health()
                time.sleep(CHECK_INTERVAL)
            except KeyboardInterrupt:
                self.running = False
            except Exception as e:
                logger.error(f"Loop-Fehler: {e}")
                time.sleep(10)

if __name__ == "__main__":
    daemon = APIRotatorDaemon()
    daemon.run_loop()
