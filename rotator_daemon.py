import os
import json
import time
import logging
from google import genai
from google.genai import types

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
        self.cooldown_file = COOLDOWN_FILE
        self.keys = self._load_keys()
        self.running = True
        logger.info(f"Rotator Daemon initialisiert mit {len(self.keys)} Keys.")

    def _load_keys(self):
        from dotenv import load_dotenv
        load_dotenv(ENV_PATH, override=True)
        keys = []
        key_file = os.getenv("GEMINI_KEY_FILE", "").strip()
        if key_file:
            if not os.path.isabs(key_file):
                key_file = os.path.join(BASE_DIR, key_file)
            if os.path.exists(key_file):
                try:
                    with open(key_file, "r", encoding="utf-8-sig") as f:
                        keys.extend(k.strip() for k in f if k.strip() and not k.strip().startswith("#"))
                except Exception as e:
                    logger.error(f"Fehler beim Laden von GEMINI_KEY_FILE: {e}")
        pool = os.getenv("GEMINI_KEY_POOL", "")
        if pool:
            keys.extend(k.strip() for k in pool.split(",") if k.strip())
        standalone = os.getenv("GEMINI_API_KEY")
        if standalone and standalone not in keys:
            keys.insert(0, standalone)
        return list(dict.fromkeys(keys))

    def _load_cooldowns(self):
        # KeyPool-Format: {idx_str: {"until": float, "kind": str}}
        if not os.path.exists(self.cooldown_file):
            return {}
        try:
            with open(self.cooldown_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            return {k: v for k, v in raw.items() if isinstance(v, dict)}
        except Exception:
            return {}

    def _save_cooldowns(self, cooldowns):
        try:
            now = time.time()
            # Abgelaufene (außer auth) entfernen — passives Pruning, kostenlos
            active = {
                k: v for k, v in cooldowns.items()
                if v.get("kind") == "auth" or v.get("until", 0) > now
            }
            with open(self.cooldown_file, "w", encoding="utf-8") as f:
                json.dump(active, f)
            return len(cooldowns) - len(active)
        except Exception as e:
            logger.error(f"Fehler beim Speichern: {e}")
            return 0

    def check_health(self):
        cooldowns = self._load_cooldowns()
        if not cooldowns:
            return
        now = time.time()

        # Passiver Pruner (Default): nur abgelaufene Einträge wegräumen — kein API-Call.
        # KeyPool probiert abgelaufene Keys bei echten Requests von selbst wieder.
        if not PROBE_ENABLED:
            pruned = self._save_cooldowns(cooldowns)
            if pruned:
                logger.info(f"{pruned} abgelaufene Cooldown(s) entfernt (passiv, 0 Quota).")
            return

        # Aktives Proben (nur mit ROTATOR_PROBE=1): nur 403/auth-Keys testen,
        # ob sie manuell repariert wurden. Daily/rate laufen ohnehin von selbst ab.
        needs_check = [k for k, e in cooldowns.items() if e.get("kind") == "auth"]
        if not needs_check:
            self._save_cooldowns(cooldowns)
            return

        logger.info(f"Probe {len(needs_check)} auth-Key(s) auf Reaktivierung...")
        changed = False
        for idx_str in needs_check:
            try:
                idx = int(idx_str)
                if not (0 <= idx < len(self.keys)):
                    continue
                actual_key = self.keys[idx]
            except (ValueError, TypeError):
                continue

            res = self._verify_key(actual_key)
            tail = actual_key[-6:] if len(actual_key) > 6 else ''
            if res is True:
                logger.info(f"✅ Key {idx} (...{tail}) wieder gesund.")
                del cooldowns[idx_str]
                changed = True
            elif res == "FATAL":
                cooldowns[idx_str] = {"until": now + 86400 * 30, "kind": "auth"}
            # sonst: bleibt wie es ist

        if changed:
            self._save_cooldowns(cooldowns)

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
