# Sonu CLI

Sonu CLI ist ein lokaler, mehrstufig abgesicherter KI-Agent für Windows. Der
Release-Stand kombiniert Gemini-Routing, optionale OpenAI-kompatible Provider,
Kimi K3 über OpenRouter, lokale Ollama-Fallbacks und einen strikt begrenzten
Job-Runner.

## Installation

Voraussetzung ist Python 3.10 oder neuer. In PowerShell:

```powershell
.\setup.ps1
.\sonu.bat --doctor
.\sonu.bat
```

Analyse-, Dashboard- und Vektorspeicher-Funktionen werden bei Bedarf ergänzt:

```powershell
.\setup.ps1 -WithOptional
```

Der Installer erzeugt eine lokale `.venv`, installiert exakt festgelegte direkte
Abhängigkeiten und legt nur dann eine secret-freie `.env` an, wenn noch keine
existiert. Vorhandene Konfigurationen werden nicht überschrieben.

## Wichtige Befehle

```text
sonu.bat --help
sonu.bat --version
sonu.bat --doctor
sonu.bat --task "Aufgabe"
python sonu_selftest.py
python sonu_selftest.py --live
python sonu_job.py --help
```

Die interaktiven Slash-Befehle zeigt `/help`. Der persistente Job-Runner bleibt
standardmäßig read-only; Schreibzugriff erfordert `workspace-write` und einen
expliziten `--write-scope`.

## Provider und Kimi K3

Keys gehören ausschließlich in `.env`, den geschützten Key-Store oder passende
Umgebungsvariablen. `.env` und Laufzeitdaten werden nicht versioniert.

- Provider lassen sich mit `SONU_DISABLED_PROVIDERS=xai,...` aus dem Routing nehmen.
- Bezahltes Kimi K3 bleibt standardmäßig aus.
- Aktivierung erfordert `SONU_ALLOW_PAID_K3_FALLBACK=1` und die in `.env.example`
  dokumentierten Turn-/Tageslimits.
- `sonu_selftest.py --live` listet Status und Modellverfügbarkeit, aber niemals Keys.

## Release-Gate

Für Entwicklung und Freigabe:

```powershell
.\setup.ps1 -WithOptional -Dev
.\.venv\Scripts\python.exe release_gate.py
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt
```

Das Gate prüft versionierte Python-Syntax, Laufzeitfehler-Lint, alle Tests ohne
Skips oder Warnungen, den P0-Standalone-Harness, Abhängigkeiten, CLI-Hilfe,
Secret-Muster sowie das Verbot generierter Laufzeitdaten im Git-Stand. Provider-
Livechecks sind bewusst separat, weil sie Zugangsdaten und Netzwerk benötigen.

## Sicherheitsgrenzen

- Keine automatische Freigabe von Deployments, Pushes, Nachrichten oder Käufen.
- Keine Provider-Schleifen beim Monitoring persistenter Jobs.
- Fehlerhafte Keys werden über Fingerprints reversibel quarantänisiert, nicht gelöscht.
- Externe Tool-Inhalte gelten als nicht vertrauenswürdig.
- K3-Kosten werden vor dem Call reserviert und anschließend atomar abgerechnet.

Dieses Repository enthält derzeit keine allgemeine Open-Source-Lizenz. Nutzung und
Weitergabe erfolgen daher nur im vom Eigentümer ausdrücklich erlaubten Umfang.
