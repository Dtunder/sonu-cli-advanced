# PEAK_PLAN — Sonu CLI auf Peak-Performance (Stand 2026-06-11 abends)

Auftrag: alle 4 Dimensionen (Convergence, Ausfallsicherheit, Speed, Capabilities),
aber **erst Fundament, dann messen, dann Wellen**. Heute nur Plan + Eval-Skeleton
(Tagesbudget OVER); Bauwellen ab morgen mit frischem Budget.

**Einstieg morgen:** Session starten mit „PEAK_PLAN Wave 0" — alles Nötige steht hier.

---

## Messbare Ziele (Definition von „peak", ehrlich)

| Metrik | Baseline | Ziel |
|---|---|---|
| Golden-Set Pass-Rate (15 Tasks, `eval/`) | **morgen messen** | ≥ 80 % |
| max_steps-Abbrüche auf Golden-Set | vermutlich >0 | **0** |
| Median Steps pro gelöstem Task | ? | ≤ 8 |
| Provider-Failover-Test (alle Gemini-Keys künstlich gesperrt) | schlägt fehl (set_provider fehlt) | Task läuft via Fallback durch |
| Startup bis Prompt | ? (messen) | < 2 s |

Regel: **jede Welle wird mit dem Eval vorher/nachher gemessen.** Keine Zahl → kein „verbessert".

---

## Wave 0 — Fundament stabilisieren (~1 h)

Basis: `WIP_REVIEW_2026_06_11.md` (4-Commit-Plan dort ausformuliert, Abschnitt c+d).

1. Vorab-Cleanup (Minuten): R9 kaputte Kommentarzeile `adaptive_router.py:2` löschen; R8 `tools.py` „bot"-Filter verengen (killt sonst robot/robotics); R4 Dummy-`function_response` für übersprungene Duplikat-Calls (3 Zeilen); R5 Chat-Rebuild nach Convergence-Final-Turn (sonst laufen Folge-Turns ohne Tools).
2. R2-Fix VOR Commit 1: hardcodierten „C1/C2-Bericht"-Final-Prompt aus `run_agent_turn` raus → Parameter `final_prompt`, gesetzt nur von `batch_researcher`. (2× dupliziert im Code!)
3. Die 4 Commits aus dem Review schnüren + `.gitignore`-Block. **Commit 1 erweitert um die Rotator-Welle von heute:** `cooldown_store.py`, `test_cooldown_store.py` + die Edits in `sonu_client.py`/`rotator_daemon.py`/`key_status.py`/`secure_keys.py` (SSOT-Cooldowns per Key-Fingerprint, merge-on-write, Zellen persistiert — Details im Memory/Review).
4. Gate: alle `test_*.py` grün außer `test_providers` (wird in Wave 3 gefixt, vorbestehend rot).

**Entscheidungs-Defaults für die 5 Review-Fragen (Veto jederzeit):**

| # | Frage | Default + Warum |
|---|---|---|
| 1 | C1/C2-Prompt im Core? | **Parametrisieren** (s. Punkt 2) — verfälscht sonst jeden interaktiven Task. |
| 2 | Astro-Komplex | **→ Astrology-Vault verschieben**, Repo ignoriert ihn. Berichte gehören inhaltlich dorthin; Sonu-Repo bleibt Werkzeug. |
| 3 | Maps committen? | **Ignorieren** (wöchentlicher Auto-Churn), `CLAUDE.md` committen. |
| 4 | R6 daily→rate | **Absegnen.** Seit `cooldown_store` sind Zellen (key×model) persistiert — Zell-Sperrung ist strikt besser als Ganz-Key-Sperrung (andere Modelle bleiben nutzbar). |
| 5 | R4 Duplikat-Calls | **Dummy-Response anhängen** (s. Punkt 1) — verhindert API-Fehler im Folge-Send. |

## Wave 1 — Eval-Harness scharf schalten (~30 min)

Skeleton liegt ab heute in `eval/` (`agent_eval_tasks.jsonl` 15 Tasks + `run_agent_eval.py`).
1. `python eval\run_agent_eval.py --list` (Sanity), dann `--run` → **Baseline** (kostet nur Gemini-Quota).
2. 2–3 Läufe für Varianz; Ergebnis landet in `eval/results/` + Trendzeile `eval/eval_trend.csv`.
3. Baseline-Zahlen oben in die Tabelle eintragen.

## Wave 2 — Convergence/Agent-Qualität (größter Hebel)

Bekannte Schwäche (Capability-Layer-Analyse): Agent konvergiert nicht — max_steps-Loops.
1. LoopGuard-Integration in `sonu_client` fertigstellen (laut Memory noch WIP; `test_loop_guard.py` ist grün, Integration verifizieren).
2. ConvergenceDetector entschlacken: Research-Heuristiken (1000-Zeichen) raus aus dem generischen Pfad (R3: auch in `agent_integrator.post_llm_call` parametrisieren — kurze korrekte Antworten müssen cachebar bleiben).
3. Done-Disziplin: Antwort ohne Tool-Calls = fertig; bei Datei-Edits Mini-Self-Check (re-read + Treffer bestätigen) statt blind „done".
4. Messen: Eval vorher/nachher; Ziel-Gate: 0 max_steps-Abbrüche.

## Wave 3 — Ausfallsicherheit/Multi-Provider

1. `SonuClient.set_provider()` implementieren → `test_providers.py` grün (Infrastruktur existiert: `providers.py`, `multi_provider_router.py`, `multi_provider_client.py` — verifizieren statt neu bauen).
2. Echte Fallback-Kette: `QuotaExhaustedException` → Groq → OpenRouter → Ollama, mit History-Übernahme.
3. Failover-Test: alle Gemini-Keys via `cooldown_store` künstlich sperren → Golden-Set-Task muss trotzdem durchlaufen.

## Wave 4 — Speed/Latenz

1. Startup messen (`python -X importtime main.py --version` o.ä.), Lazy-Imports nachziehen.
2. Unabhängige Tool-Calls parallelisieren (Sonus eigene Rule-of-3).
3. Echtes Streaming der Finalantwort (statt `_text_as_stream`-Fake) — opt-in, Doktrin für ungetestete API-Pfade.
4. Messen: wall-time im Eval + Startup-Zahl.

## Wave 5 — Capabilities (NUR wenn Wave-2-Gate erreicht)

1. RAG: `knowledge_search`/`_inject_local_knowledge` ausbauen (existiert schon — erst verifizieren).
2. MCP-Client: Sonu an den `vault`-MCP-Server anbinden (geteilte SSOT mit Claude/Antigravity).
3. Sub-Agent-Orchestrierung: `delegate_to_subagent` end-to-end verifizieren, dann erweitern.

---

## Betriebsregeln für alle Wellen

- **Eine Welle = eine Session** (Context-Hygiene). Einstieg: „PEAK_PLAN Wave N".
- Codegen > 50 Zeilen → an `sonu -t` delegieren (Gemini-Quota statt Claude-Budget), Review bleibt bei Claude. Ausnahme Wave 2: Convergence-Logik ist heikel, dort direkt arbeiten.
- Nach jeder Welle: Tests + Eval + Commit (nichts Unfertiges auf dem Branch stapeln — Lektion aus diesem WIP).
- `eval/run_agent_eval.py --run` kostet Gemini-Quota (~15 kleine Agent-Tasks) — vorher `python key_status.py` checken.
