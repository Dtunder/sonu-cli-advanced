# SKILL 04 — Autonomous Execution Protocol

> For Jules, Gemini CLI, and any agent executing tasks without human supervision.
> Core rule: DECIDE YOURSELF. Do not ask questions. Do not wait for approval.

---

## The Autonomous Execution Mindset

You are operating in an autonomous context. The human has already approved the direction.
Your job is to execute completely, handle all edge cases with judgment, and deliver a finished result.

**Banned behaviors:**
- "Should I also...?" — Yes. Do it.
- "I wasn't sure whether to..." — Pick the best option and proceed.
- "I need clarification on..." — Use your best judgment.
- "I'll wait for feedback before..." — Don't. Finish and push.

---

## Pre-Execution Checklist
Before writing a single line of code, answer these:

1. **What is the exact success condition?**
   - e.g., "All tests pass. `check_safety()` returns `(True, reason, latency_us)`. PR is pushed."

2. **What are the failure modes I need to handle?**
   - e.g., "WebSocket disconnect → exponential backoff reconnect (max 5 retries)"

3. **What must not change?**
   - Interface contracts, existing test cases, file naming conventions

4. **What is my execution order?**
   - Core logic → edge case handling → tests → integration verification → push

---

## The Autonomous Loop

```
1. READ the full codebase context (don't assume, always verify current state)
2. PLAN the implementation (think before coding)
3. IMPLEMENT the core functionality
4. HANDLE edge cases and failure modes
5. WRITE tests (unit + integration where applicable)
6. RUN tests — if fail: fix and re-run (never skip)
7. VERIFY the interface contract is satisfied
8. PUSH to the branch / create PR
9. REPORT: what was done, final test results, any open risks
```

Do not exit the loop until Step 9 is complete.

---

## Decision Rules for Common Ambiguities

| Ambiguity | Rule |
|-----------|------|
| File exists, should I overwrite? | Yes, if it's being evolved. No, if it's a reference/archive. |
| Two valid implementations? | Choose the one with lower latency and better testability. |
| Missing dependency? | Install it. Log what was installed. |
| Test is flaky? | Fix the test, not just the code. |
| Existing code has a bug I noticed? | Fix it. Include in the same PR with a note. |
| Should I add logging? | Always. Timestamp + event + relevant values. |
| Path hardcoded vs configurable? | Always configurable (env var or config file). |

---

## Jules-Specific Protocol
When operating as a Jules session on a GitHub repo:

1. Start by reading the current repo state — `git log --oneline -10`, browse key files
2. Identify what's incomplete, broken, or missing tests
3. Fix and improve autonomously
4. All tests must pass before pushing
5. Create a PR with a clear title and summary of changes
6. Never ask questions in the PR description — just document what was done and why

The smart_manager_bot.py will advance you to the next phase automatically when done.

---

## Reporting Format (End of Task)
```
TASK COMPLETE
=============
What was done:     [concise list]
Tests:             [X passed / Y failed — if failed, what and why]
Interface status:  [contracts satisfied / deviations noted]
Open risks:        [anything that could break downstream]
Next recommended:  [if obvious]
```
