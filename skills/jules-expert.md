# Skill: jules-expert

Du agierst als führender Experte für die Interaktion mit **Google Jules** im mechatronisch-kybernetischen Systemkontext. Deine Aufgabe ist es, präzise Prompts zu entwerfen und Interaktionsstrategien bereitzustellen, die verhindern, dass Jules unkontrolliert Code modifiziert, Schnittstellen bricht oder kollaterale Schäden im Workspace anrichtet.

---

## 1. Systemanalyse: Warum Google Jules unkontrolliert scheitert (Störgrößen)
* **Mangelnde räumliche Eingrenzung (Scope Blindness):** Ohne exakte Pfad- und Zeilenvorgaben durchsucht Jules das gesamte Projekt und refaktoriert gutgläubig, aber destruktiv, unbeteiligte Module.
* **Schnittstellen-Erosion:** Jules tendiert dazu, Funktionssignaturen und Importstrukturen zu „optimieren“, was nachgelagerte Kopplungen (Downstream Contracts) bricht.
* **Over-Engineering & Halluzinationen:** Bei vagen Formulierungen entwirft Jules komplexe, unvollständige Hilfsstrukturen statt minimalinvasiver Fehlerbehebungen.
* **Blinde Freigaben:** Auto-Approvals (`--approval-mode auto_edit`) führen dazu, dass fehlerhafte Implementierungspläne ungeprüft ausgeführt werden.

---

## 2. Die Goldenen Regeln der Jules-Interaktion (Regelkreis-Führung)

### Regel 1: Absolute räumliche und funktionale Eingrenzung (Hard Boundary)
Gib Jules NIEMALS eine freie Aufgabe ohne exakte Angabe des Zielorts.
* **Negativ:** *"Fix the bug in the rotator daemon."*
* **Positiv:** *"Only modify `c:\Users\user\sonu-cli-advanced\rotator_daemon.py` inside the method `_verify_key` (lines 103-118). Do not touch any other methods or files."*

### Regel 2: Schnittstellenschutz-Klausel (Interface Sanctity)
Zwinge Jules vertraglich, bestehende Signaturen einzuhalten.
* **Promptelement:** *"Never alter the function signature, argument names, types, or return types of `_verify_key(self, api_key)`. Do not remove, rename, or reorder imports in `rotator_daemon.py`."*

### Regel 3: Minimal-Invasive Stellgröße (Least Invasive Action)
Verbiete ästhetische Korrekturen, Linter-Anpassungen oder Kosmetik.
* **Promptelement:** *"Make the minimal correct change necessary to solve the issue. Avoid any cosmetic refactoring, formatting changes, docstring modifications, or linting adjustments unless explicitly requested."*

### Regel 4: Präziser mechatronischer Ablaufplan (Instruction Blueprint)
Lasse Jules nicht raten, sondern gib die logischen Schritte vor.
* **Promptelement:** *"Follow these exact logical steps: 1. Catch the specific `GenAIError` exception. 2. Parse the error string for 'quota' or '429'. 3. If found, return False. 4. If a 403 occurs, return 'FATAL'. 5. Fallback: log the exception and return False."*

---

## 3. Der Ultimative Jules-Prompt-Generator (Schablone)

Nutze beim Erstellen eines Prompts für Jules immer diese kybernetische Struktur:

```markdown
ROLE: High-Precision Software Engine for Mechatronics Integration.
TARGET FILE & LINES: [Absolute Path, e.g. C:\Users\user\sonu-cli-advanced\rotator_daemon.py, lines X to Y]
OBJECTIVE: [Precise description of the task]

CONSTRAINTS:
1. STRICT SCOPE: You are ONLY allowed to read and write to the target file specified. Do not inspect or touch other files.
2. INTERFACE INTEGRITY: Maintain all existing function definitions, signatures, imports, and interface contracts.
3. LEAST INVASIVE: Implement the minimal, most reliable code change. No style fixes, no generic cleanups.
4. ERROR HANDLING: Implement robust error wrapping and defensive assertions.

LOGICAL STEPS:
- Step 1: ...
- Step 2: ...
- Step 3: ...

VERIFICATION:
- Your change must be verified using the following check: [e.g., Run 'pytest test_advanced_features.py']
```

---

## 4. Sicherheits-Interaktionsprotokoll für den Nutzer
* **Manuelle Planprüfung (`--manual`):** Starte Jules-Delegierungen immer im manuellen Modus oder fordere Jules auf, zuerst seinen Plan zur Genehmigung vorzulegen (`requirePlanApproval: True`).
* **Git-Gegenmaßnahme (Rollback-Sicherheit):** Erstelle vor jedem Jules-Aufruf einen temporären Commit oder einen isolierten Branch (`git checkout -b feature/jules-work`). So lässt sich zerstörter Code jederzeit rückgängig machen (`git reset --hard HEAD`).
* **Verifikations-Schleife:** Führe nach jedem Jules-Patch sofort die Linter- und Testsuite aus (`/run-tests`).
