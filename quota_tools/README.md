# quota_tools

Local preprocessing utilities for the Phase-2 token-reduction doctrine. See `feedback_quota_reduction_phase2` memory.

| Script | Phase | Purpose |
|---|---|---|
| `ansi-strip.ps1` | 2/36 | Remove ANSI codes from logs |
| `stack-truncate.ps1` | 2/37 | top-N + bottom-N stacktrace frames |
| `json-minify.ps1` | 2/31 | Whitespace-free JSON |
| `html2text.ps1` | 2/55 | innerText-only from HTML |
| `ctags-map.ps1` | 2/44 | Symbol index of codebase |
| `diff-zero.ps1` | 2/42 | `git diff -U0` wrapper |
| `quota-telemetry.ps1` | 3 | Log token spend per task; `-Report` for top-10 |
| `ollama-summarize.ps1` | 3 | Local LLM (gemma3:1b) summarizes logs to bullets |
| `prompt-expand.ps1` | 3 | Expand `@fix:FILE:LINE` into full context snippet |
| `ab-prompt.ps1` | 3 | Compare two prompts by estimated token cost |
| `heatmap.ps1` | 3 | Track hot files; suggest summary cache at 5+ reads |

All scripts read from stdin or take a `-Path`/`-Range` parameter. Chain them with PowerShell pipes:

```powershell
Get-Content build.log | .\ansi-strip.ps1 | .\stack-truncate.ps1 -Keep 5
```

**Why this directory exists:** Every kB processed locally is a kB not billed by the AI provider. The doctrine is bindend — see [[feedback-quota-reduction-phase2]].
