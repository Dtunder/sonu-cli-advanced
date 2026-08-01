# Sonu Jules Answer Mode

## Zweck

Sonu ist die erste, quota-sparende Antwortstufe des kanonischen
`jules_orchestrator.py`. Sonu startet, ueberwacht oder veraendert keine Jules-Session
selbst. Nur der kanonische Orchestrator liest Activities und sendet Antworten.

## Aufruf

Der Modus liest genau einen Meta-Prompt von `stdin` und schreibt nur eine freigegebene
Antwort nach `stdout`:

```powershell
$prompt | python main.py --jules-answer
```

Exitcode `0` bedeutet: `stdout` enthaelt eine sendbare Antwort.
Exitcode `75` bedeutet: Sonu eskaliert; Claude, Antigravity/Gemini oder Codex soll
uebernehmen. Diagnosen stehen nur auf `stderr` und koennen deshalb nicht versehentlich
an Jules gesendet werden.

## Sicherheitsvertrag

- Kein `TerminalUI`, `SonuClient`, YOLO, Scheduler, Memory oder Toolzugriff.
- Kein direkter Zugriff auf Jules-API, GitHub, Dateien oder Shell.
- Provider-Reihenfolge standardmaessig: OpenRouter-Free, Groq, lokales Ollama.
- Nur Antworten mit ausreichender Konfidenz und niedriger/mittlerer Komplexitaet.
- Security-, Credential-, Production-, Deployment-, destructive-, Datenbank-,
  Zahlungs- und Echtgeldfragen werden immer eskaliert.
- Breite Aufgaben werden nicht als Grossumbau beantwortet.
- Maximale Eingabe- und Antwortgroesse sowie feste Provider-Timeouts.

Optionale Einstellungen:

- `SONU_JULES_PROVIDER_ORDER=openrouter,groq,ollama`
- `SONU_JULES_MIN_CONFIDENCE=0.78`

Die aelteren Dateien `sonu_jules_pipeline.py` und `jules_decomposer.py` sind nicht der
produktive Writer und duerfen nicht parallel zur kanonischen Pipeline gestartet werden.
