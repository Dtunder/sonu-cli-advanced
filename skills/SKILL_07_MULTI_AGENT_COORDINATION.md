# SKILL 07 — Multi-Agent Coordination

> Use when a task is too large for one agent, or requires different agents' strengths.
> Goal: clean division of labor, zero duplicated effort, lossless handoff.

---

## The Agent Roster

| Agent | Best At | Avoid Using For |
|-------|---------|----------------|
| **Claude Code** | Architecture, complex reasoning, code review, debugging, documentation | Bulk code generation (expensive), repetitive file ops |
| **Gemini CLI (headless)** | Fast bulk execution, batch code gen, pattern application, background tasks | Deep architectural reasoning, complex multi-file analysis |
| **Jules** | GitHub repo implementation, writing tests, pushing PRs, autonomous multi-step coding | Local file ops, cross-repo coordination |
| **Goose** | Local system automation, shell scripting, file operations, data pipelines | Code quality decisions, architectural reasoning |

---

## Task Decomposition Protocol

### Step 1 — Classify the Task
Before assigning work, classify the task:

```
DESIGN task?     → Claude Code (architecture + contracts)
                    → then hand implementation to Jules/Gemini
IMPLEMENT task?  → Jules (if GitHub repo) or Gemini CLI (if local)
DEBUG task?      → Claude Code (diagnosis) → Gemini CLI (fix + test)
BULK task?       → Gemini CLI (headless, parallel if possible)
SYSTEM task?     → Goose (local automation)
```

### Step 2 — Write the Division of Labor

Always define boundaries before starting:
```
TASK: Build HFT Risk Guard module

Claude Code:
  - Design interface contract
  - Review DDL ladder logic
  - Diagnose any test failures

Jules (Dtunder/hft-risk-guard):
  - Implement HFTRiskGuard class
  - Write all pytest tests
  - Push PR

Gemini CLI:
  - NOT involved (this is a GitHub repo task → Jules only)
```

### Step 3 — Define the Handoff Package

Every handoff between agents must include:
1. **Context** — What was decided and why
2. **Artifacts** — Files created, contracts established
3. **Open questions** — Any unresolved decisions (should be minimal)
4. **Success criteria** — What "done" means for the next agent

---

## The Master Orchestration Pattern

```
CLAUDE CODE (Architect)
    │
    ├── Designs system, writes interface contracts
    ├── Writes NEXT_PHASE_PROMPT for Jules (using SKILL_06)
    │
    ▼
SMART_MANAGER_BOT.PY (Coordinator)
    │
    ├── Monitors Jules session status via GitHub API
    ├── Sends NEXT_PHASE_PROMPT when session completes
    ├── Sends RESUME_PROMPT when session stalls
    │
    ▼
JULES (Executor on GitHub repos)
    │
    ├── Implements code in repo
    ├── Writes and runs tests
    ├── Pushes PR
    │
    ▼
CLAUDE CODE (Reviewer)
    │
    ├── Reviews PR output
    ├── Identifies next phase
    └── Updates NEXT_PHASE_PROMPT for next cycle
```

---

## Parallel Execution Rules

When multiple agents run simultaneously:
1. **No shared mutable state** — each agent works in its own repo/file/branch
2. **Interface contracts are frozen** — no agent changes a contract mid-execution
3. **Logs are agent-namespaced** — log entries include which agent produced them
4. **Conflict resolution** — Claude Code is the tiebreaker for design conflicts

### HFT Parallel Execution Example
```
Parallel (all at once):
  Jules on hft-risk-guard    → implementing DDL ladder
  Jules on hft-alpha-signals → implementing OBI momentum filter
  Jules on hft-backtest      → building tick-level replay engine

Sequential (one after other):
  hft-execution-engine → AFTER alpha-signals and risk-guard are complete
  (depends on their interface contracts being finalized)
```

---

## Handoff Templates

### Claude → Jules
```
Handoff Package:
  Interface contract: [paste exact function signatures]
  Constraints: [list what must not change]
  Context files: [list which repo files to read first]
  PR target branch: [branch name]
  Success definition: [tests pass + interface satisfied + PR pushed]
```

### Jules → Claude (PR Review)
```
PR Review Request:
  Repo: Dtunder/[repo-name]
  PR #: [number]
  What was implemented: [summary]
  Tests: [X/Y passing]
  Known risks: [anything Claude should verify]
```

### Claude → Gemini CLI
```powershell
# Delegation Command
gemini -p "ROLE: [expert role].
CONTEXT: [file paths + relevant state].
TASK: [numbered steps].
OUTPUT: [exact format].
CONSTRAINTS: [what not to do]." --approval-mode auto_edit --skip-trust
```

---

## Coordination Anti-Patterns

| Anti-Pattern | Problem | Fix |
|-------------|---------|-----|
| Same task sent to 2 agents | Duplicated work, conflicting output | Always assign one primary agent per task |
| Interface designed mid-implementation | Breaks callers | Always freeze contracts BEFORE implementation starts |
| Agent works in main branch | Can't isolate failures | Always use feature branch or worktree |
| Unclear completion criteria | Agent doesn't know when to stop | Always define explicit "done" state |
| Claude does bulk code gen | Token-expensive, slow | Delegate to Gemini CLI headless |
| Jules asked design questions | Jules doesn't do architecture | All design → Claude first, then implement → Jules |

---

## Status Tracking

Always maintain a status entry in `G:\Meine Ablage\Antigravity\AGENT_STATUS.json`:
```json
{
  "last_updated": "2026-05-22",
  "tasks": [
    {
      "id": "hft-risk-guard-phase-integration",
      "assigned_to": "Jules",
      "repo": "Dtunder/hft-risk-guard",
      "status": "in_progress",
      "phase": "INTEGRATION",
      "blocker": null
    }
  ]
}
```

Claude Code updates this when changing assignments.
smart_manager_bot.py reads this to know what to monitor.
