# sonu-cli-advanced — Projekt-Kontext (Claude Code)

Autonomer Gemini-Agent-CLI (36 Module). Start: `sonu` (Antigravity PATH). Modell: gemini-3.5-flash (providers.py).

## Hot-File-Regel (Top-Waste-File laut transcript_miner: sonu_client.py, 27 Reads/7d)
- **`sonu_client.py` NICHT komplett lesen.** Reihenfolge: erst `SONU_CLIENT_MAP.md` (AST-Skelett) konsultieren → Grep aufs Symbol → Read mit offset/limit.
- Map nach größeren Edits auffrischen:
  ```powershell
  python C:\Users\user\.claude\tools\ast_extractor.py C:\Users\user\sonu-cli-advanced\sonu_client.py | Out-File SONU_CLIENT_MAP.md -Encoding utf8
  ```

## Architektur-Anker
- `main.py` — Entry/CLI
- `sonu_client.py` — Gemini-Client: Key-Rotation, Quota/Retry-Klassifikation, Agent-Loop (`run_agent_turn`), ConvergenceDetector + LoopGuard-Integration
- `loop_guard.py` — Anti-Loop: 2× identischer Call → Warn-Injektion, 3×/5er-Fenster → Abort; `SONU_LOOP_GUARD=0` deaktiviert; Tests: `python test_loop_guard.py`
- `adaptive_router.py` — Smart Router (Env-Tiering `ROUTE_MODEL_SIMPLE/COMPLEX`)
- `tools.py` — Agent-Tools, `providers.py` — Modell-Defaults

## Betriebsregeln
- Branch `capability-layer-v1` (nicht direkt auf main); Tree oft dirty mit User-WIP → additiv arbeiten, nichts ungefragt committen.
- Secrets tabu: `.env`, `jules_api_key.txt`, Key-Material aus `secure_keys.py`.
