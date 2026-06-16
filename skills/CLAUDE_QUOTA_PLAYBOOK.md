# Claude Code — Quota-Optimierung: Vollständiger Plan & Handoff

> Ehrliche, verifizierte Doktrin für Claude Code (nicht Antigravity-IDE).
> Stand: 2026-05-29. Companion zu `SKILL_10_TOKEN_AND_QUOTA_OPTIMIZATION.md`,
> aber entmarketet: nur was real implementiert & gemessen ist.

---

## 0. TL;DR (für Eilige)

- **Verlustfreies Maximum Claude-only: ~98,1% realistisch, ~99,3% theoretischer Floor.**
- **99,9% gibt es NUR mit lokalem Offload** (Ollama macht den Großteil) — das ist ein
  Hardware-Shift (Strom/Zeit), kein Quota-Zaubertrick, und hier bewusst NICHT umgesetzt.
- Alles dauerhaft aktiv über: `~/.claude/CLAUDE.md` + 2 PreToolUse-Hooks + `permissions.deny`.
- Der größte Hebel (Caching ~86%) läuft automatisch. Der Rest ist Disziplin + 2 Hooks.

---

## 1. Die ehrliche Mathematik (warum 98,1% und nicht 99,9%)

Modell: `quota_model.py` (siehe §4). 120-Turn-Coding-Kampagne, normalisierte Token-Units.

| Stufe | Tokens | Ersparnis |
|---|---|---|
| 0  Naive (kein Cache, Full-Read, 1 Riesensession) | 16.782.000 | 0% |
| 1  + Prompt-Caching (automatisch) | 2.332.800 | 86,1% |
| 2  + Local Preprocessing (AST/grep, keep 20%) | 1.365.120 | 91,9% |
| 3  + Subagent-Delegation (60%) | 1.252.426 | 92,5% |
| 4  + Session-Hygiene (split @30) | 755.410 | 95,5% |
| 5  + Diff-only Output (Edit statt Write) = **MAX zero-loss** | **321.130** | **98,1%** |
| — INFORMATION FLOOR (Shannon-Grenze) | 118.800 | **99,3%** |

**Warum die Wand bei ~99,3% steht:** Der Floor besteht zu ~91% aus **Output** — dem
Code/Diff, den Claude emittieren MUSS. Eine 50-Zeilen-Änderung passt nicht in 0,1% der
Tokens, ohne weniger/schlechteren Code zu erzeugen = Leistungsverlust. Das ist die
Informationsgrenze, kein Setup-Defizit.

**Zwei verschiedene Fragen, nicht verwechseln:**
- „Wie billig kann die Arbeit werden, wenn Claude alles denkt?" → Floor **99,3%**.
- „Wie wenig muss die metered Cloud-API anfassen?" → mit lokalem Offload **99,9%+**,
  aber die Arbeit wandert nur auf eigene Hardware (~239k Work-Units lokal). Nicht gratis.

---

## 2. Die 4 Pillars + 2 Zero-Loss-Hebel (die Doktrin)

1. **Delegation First** — schwere Arbeit (>50 Z. generieren, großes Refactoring, tiefe
   Suchen) an `Agent`/`Task`-Subagent oder Background-Bash. Nie große Codeblöcke inline.
2. **Surgical File Operations** — Grep zuerst, dann gezielt; `Read` mit offset/limit;
   für Reviews `ast_extractor.py` statt ganzes File.
3. **Extreme Brevity** — kein Intro/Outro, Bullets, direkt zur Sache.
4. **Rule-of-3 (Anti-Loop)** — >3 unabhängige Calls → 1 paralleler Block oder 1 Script.

**Zero-Loss-Hebel (heben die Decke auf 98,1%):**
- **A. Subagent-First** — Exploration über >3 Files → Claude-Subagent (volle Opus-Qualität!),
  Tokens akkumulieren NICHT im Haupt-Thread → bricht die O(Turns²)-Kurve.
- **B. Diff-only Output** — bestehende Dateien NUR via `Edit` ändern, nie ganzen File
  neu schreiben (Output kostet ~5x Input). Code nie zur Bestätigung zurück-zitieren.

---

## 3. Real vs. Marketing (Kalibrierung von SKILL_10)

**Echt & wertvoll:** Pillars 1-4, Regeln 1-50, Caching, die 2 Hooks, `quota_monitor.ps1`,
`ai_ignorer.ps1`.

**Aspirational/Scaffolding (NICHT „aktiv"):** Die „2.500 Strategien / 99,9%". Phasen 2-8
sind Domain-Header ohne implementierte Backends (`ide_core/*`, `neuro_logic.py` etc.
existieren nicht). `test_zero_marginal_token.py` erzeugt die 99,9% per fix verdrahteter
90%-Cache-Annahme — self-fulfilling, kein Beweis.

**NICHT übernehmen (ToS-Risiko + für Claude Code nicht ausführbar):** IP/Tor-Rotation,
TLS/User-Agent-Spoofing, Multi-Key-Rate-Limit-Evasion, Key-Harvesting.

---

## 4. Installierte Infrastruktur (Pfade — user-spezifisch, ggf. anpassen)

| Artefakt | Pfad | Zweck |
|---|---|---|
| Globale Doktrin | `~/.claude/CLAUDE.md` | 4 Pillars + 2 Hebel, lädt jede Session |
| Hook-Config | `~/.claude/settings.json` | PreToolUse-Hooks + permissions.deny |
| Read-Guard | `~/.claude/hooks/read_guard.ps1` | AST-Nudge bei ungescoptem .py-Read |
| Write-Guard | `~/.claude/hooks/write_guard.ps1` | Diff-only-Nudge bei Write auf große Datei |
| AST-Extraktor | `~/.claude/tools/ast_extractor.py` | Signaturen statt Bodies |
| Log-Summary | `~/.claude/tools/log_summarizer.py` | Logs → 3 Zeilen |
| .aiignore-Setter | `~/.claude/tools/apply_aiignore.ps1` | Noise-Block in Projekten |
| Quota-Monitor | `.gemini/antigravity-ide/scratch/quota_tools/quota_monitor.ps1` | Session-Bloat-Check |
| Ehrliches Modell | `.gemini/antigravity-ide/scratch/quota_tools/quota_model.py` | Zahlen oben reproduzieren |
| Master-Doktrin | `Antigravity/Skills/SKILL_10_TOKEN_AND_QUOTA_OPTIMIZATION.md` | Volltext (mit Marketing) |

---

## 5. settings.json — exakte Hook-Config

WICHTIG (Windows + git-bash): Hook-Kommandos laufen per bash → Backslash-Pfade brechen.
Lösung = **`args`-exec-form** (keine Shell-Parsing-Mangelung).

```json
"permissions": {
  "deny": [
    "Read(**/.env)", "Read(**/.env.*)", "Read(**/*.key)", "Read(**/*.pem)",
    "Read(**/jules_api_key.txt)", "Read(**/id_rsa)", "Read(**/credentials.json)"
  ]
},
"hooks": {
  "PreToolUse": [
    { "matcher": "Read",  "hooks": [ { "type": "command", "command": "powershell",
      "args": ["-NoProfile","-NonInteractive","-File","C:\\Users\\user\\.claude\\hooks\\read_guard.ps1"],
      "timeout": 10, "statusMessage": "Quota-Guard" } ] },
    { "matcher": "Write", "hooks": [ { "type": "command", "command": "powershell",
      "args": ["-NoProfile","-NonInteractive","-File","C:\\Users\\user\\.claude\\hooks\\write_guard.ps1"],
      "timeout": 10, "statusMessage": "Quota-Guard" } ] }
  ]
}
```

Nach Änderung: `/hooks` einmal öffnen ODER Claude Code neu starten (Config-Reload).

---

## 6. Hook-Scripts (selbst-enthalten, zum Nachbauen)

### read_guard.ps1
```powershell
$ErrorActionPreference = 'SilentlyContinue'
$raw = [Console]::In.ReadToEnd(); if (-not $raw) { exit 0 }
try { $j = $raw | ConvertFrom-Json } catch { exit 0 }
$fp = $j.tool_input.file_path; if (-not $fp) { exit 0 }
if ($fp -notlike '*.py') { exit 0 }
$names = @($j.tool_input.PSObject.Properties.Name)
if (($names -contains 'offset') -or ($names -contains 'limit')) { exit 0 }
$msg = "Quota-Doktrin (Pillar 2): '$fp' ungescoped gelesen. Erst ast_extractor.py (Signaturen) oder Read mit offset/limit."
@{ hookSpecificOutput = @{ hookEventName='PreToolUse'; additionalContext=$msg } } | ConvertTo-Json -Depth 5 -Compress
exit 0
```

### write_guard.ps1
```powershell
$ErrorActionPreference = 'SilentlyContinue'
$raw = [Console]::In.ReadToEnd(); if (-not $raw) { exit 0 }
try { $j = $raw | ConvertFrom-Json } catch { exit 0 }
$fp = $j.tool_input.file_path; if (-not $fp) { exit 0 }
if (-not (Test-Path -LiteralPath $fp -PathType Leaf)) { exit 0 }   # neue Datei: Write ok
$lines = @(Get-Content -LiteralPath $fp -EA SilentlyContinue).Count
if ($lines -lt 50) { exit 0 }                                      # kleine Datei: ok
$msg = "Output-Disziplin: '$fp' existiert ($lines Z.). Write re-emittiert ganzen File (~5x Input). Fuer Aenderungen 'Edit' (nur Diff)."
@{ hookSpecificOutput = @{ hookEventName='PreToolUse'; additionalContext=$msg } } | ConvertTo-Json -Depth 5 -Compress
exit 0
```

---

## 7. Handoff: auf neuer Maschine installieren

1. `~/.claude/CLAUDE.md` kopieren (Pfade auf neuen User anpassen).
2. `~/.claude/hooks/read_guard.ps1` + `write_guard.ps1` anlegen (§6).
3. `~/.claude/settings.json`: `permissions.deny` + `hooks.PreToolUse` mergen (§5) —
   **mergen, nicht ersetzen**, sonst killt man bestehende Settings.
4. Tools nach `~/.claude/tools/` kopieren (ast_extractor, log_summarizer, apply_aiignore).
5. `/hooks` öffnen oder neu starten.
6. Verifizieren: Read auf `.env` → muss blocken; Read auf große `.py` ohne limit → Nudge;
   Write auf existierende >50-Z.-Datei → Nudge.

---

## 8. Alltags-Taktik (so holt man die 98,1% wirklich)

- Lange Sessions **splitten** bevor O(Turns²) zuschlägt (Faustregel: >30 Turns oder
  >500k Tokens laut `quota_monitor.ps1` = neue Session).
- Exploration **immer per Subagent**, nie 10 Files in den Haupt-Context lesen.
- Änderungen **immer per Edit** (Diff), nie File neu schreiben.
- Antworten **knapp**, kein Code zurück-zitieren.
- Bei Unsicherheit `/grill-me` statt auf Annahmen bauen.

> Merksatz: Die letzten 0,6 Punkte (99,3→99,9%) sind Output, den Claude emittieren MUSS.
> Das ist Physik, kein Defizit. 98,1% verlustfrei ist das echte Maximum — und es ist
> jetzt durchgesetzt, nicht nur ein Diagramm.
