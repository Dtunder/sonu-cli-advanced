# Skill: quota-diet

Folge bei allen Aufgaben diesem strikten Quota Diet Protokoll, um Token-Verbrauch und API-Quota um 99% zu reduzieren:

## 1. Tool-Optimierung (Surgical Operations)
- **Datei-Leseoperationen:** Lies NIEMALS ganze Dateien. Nutze `start_line` und `end_line` für maximal 60 Zeilen pro Aufruf.
- **Verzeichnis-Listing:** Vermeide rekursive Listings. Nutze Shell-Befehle mit `-Depth 1` oder spezifischen Pfaden.
- **Grep-Suche:** Scope deine Suche auf Unterordner und setze Limits für maximale Treffer pro Datei.
- **Web-Inhalte:** Lies nur gezielte Markdown-Konvertierungen und Abschnitte, lade keine rohen Seiten unnötig.

## 2. Session-Hygiene & Delegation
- Delegiere komplexe Tasks an Unterprozesse oder Jules, anstatt die eigene History zu überladen.
- Halte die History minimal. Nach Abschluss eines Teilziels verwerfe redundante Infos.

## 3. Minimale Ausgaben
- **10-Zeilen-Regel:** Antworten kurz halten (Ziel: max. 10 Zeilen Text, Code-Blöcke ausgenommen).
- Keine Höflichkeitsfloskeln, kein Filler-Text, nur Intent und technische Begründungen.
