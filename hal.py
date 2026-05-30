import platform
import os
import shutil
import subprocess
import logging
import re
from typing import List, Optional, Tuple

logger = logging.getLogger("HardwareAbstractionLayer")

class HardwareAbstractionLayer:
    """Hardware-Abstrakte Kybernetik (HAL) für plattformunabhängige OS-Interaktionen.
    
    Abstrahiert Betriebssystemunterschiede (Pfadtrenner, CLI-Werkzeuge, Prozess-Signalisierung)
    und sichert die Ausführung vor Shell-Injections.
    """
    def __init__(self):
        self.os_type: str = platform.system().lower()  # 'windows', 'linux', 'darwin'
        self.is_wsl: bool = self._detect_wsl()
        logger.info(f"HAL initialisiert: OS={self.os_type} (WSL={self.is_wsl})")

    def _detect_wsl(self) -> bool:
        """Erkennt, ob Python innerhalb von Windows Subsystem for Linux (WSL) läuft."""
        if self.os_type == 'linux':
            try:
                if os.path.exists('/proc/version'):
                    with open('/proc/version', 'r', encoding='utf-8') as f:
                        if 'microsoft' in f.read().lower():
                            return True
            except IOError:
                pass
        return False

    def get_process_port_kill_command(self, port: int) -> List[str]:
        """Erstellt den plattformspezifischen Befehl zum Freigeben (Killen) eines TCP-Ports."""
        if not isinstance(port, int) or port < 1 or port > 65535:
            raise ValueError(f"Ungültige Portnummer: {port}")

        if self.os_type == "windows" and not self.is_wsl:
            # Native Windows PowerShell
            return ["powershell", "-NoProfile", "-Command", 
                    f"Stop-Process -Id (Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue).OwningProcess -Force"]
        else:
            # POSIX kompatibel (Linux / macOS / WSL)
            return ["sh", "-c", f"fuser -k {port}/tcp || kill -9 $(lsof -t -i:{port})"]

    def find_executable(self, name: str) -> Optional[str]:
        """Sucht plattformübergreifend nach dem absoluten Pfad eines Programms."""
        # Sicherheits-Regex: Nur alphanumerische Namen erlauben
        if not re.match(r"^[a-zA-Z0-9_\-\.]+$", name):
            raise ValueError(f"Sicherheitswarnung: Ungültiger Programmname '{name}'")
        return shutil.which(name)

    def normalize_path(self, raw_path: str) -> str:
        """Normiert Pfade plattformunabhängig (Konvertierung von / und \\)."""
        return os.path.normpath(raw_path)

    def safe_execute(self, cmd_args: List[str], timeout: int = 30) -> Tuple[bool, str, int]:
        """Führt einen Betriebssystembefehl sicher ohne Shell-Injektionsrisiko aus (shell=False).
        
        Gibt (Erfolg, Output, Exit-Code) zurück.
        """
        # Validierung gegen Shell-Metazeichen in den Argumenten zur absoluten Sicherheit
        for arg in cmd_args:
            if any(char in arg for char in [";", "&", "|", "`", "$", ">", "<"]):
                raise ValueError(f"Sicherheitswarnung: Unerlaubtes Zeichen in Argument gefunden: '{arg}'")
        
        try:
            result = subprocess.run(
                cmd_args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout
            )
            success = (result.returncode == 0)
            return success, result.stdout.strip(), result.returncode
        except subprocess.TimeoutExpired:
            logger.error(f"Timeout bei Befehlsausführung: {' '.join(cmd_args)}")
            return False, "TIMEOUT EXPIRED", -999
        except Exception as e:
            logger.error(f"Fehler bei Befehlsausführung: {e}")
            return False, str(e), -1
