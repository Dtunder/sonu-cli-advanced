# SKILL 05 — Problem Diagnosis Protocol

> Use when something is broken, behaving unexpectedly, or performing below target.
> Rule: form a hypothesis first. Don't randomly poke at the code.

---

## The Diagnosis Protocol

### Step 1 — Reproduce It Deterministically
Before investigating, ensure you can reliably trigger the problem.
- What exact input causes the failure?
- Does it always fail, or intermittently? (intermittent = race condition, quota, network)
- What is the exact error message, log line, or symptom?

If you can't reproduce it, you can't verify the fix. Reproduce first.

### Step 2 — Read the Actual Error (Don't Guess)
Read the full traceback or log, top to bottom.
- What file and line is the origin of the failure?
- Is it a `KeyError`? `AttributeError`? `HTTPError 404`? `429`?
- What was the system state at the moment of failure? (check logs)

The error message is almost always telling you exactly what's wrong.

### Step 3 — Form a Hypothesis
State your hypothesis as a falsifiable claim:
```
HYPOTHESIS: The rotator daemon stays on Key 0 because HTTP 404 responses
are treated as non-fatal, preventing the key from being marked exhausted.
```
A good hypothesis names: the cause, the mechanism, and the symptom it produces.

### Step 4 — Find the Failure Point
Navigate to the relevant code section.
- Trace the execution path from input → failure
- Add temporary `print()` or logging at key checkpoints if needed
- Identify the exact line where the wrong decision is made

### Step 5 — Verify the Hypothesis
Test it — don't just assume you're right.
- If possible: write a minimal reproduction script
- Check: does removing/changing the suspected line make the failure disappear?
- Check: does adding the fix make the failure disappear on all test cases?

### Step 6 — Fix the Root Cause, Not the Symptom
- **Symptom fix**: add a `try/except` to suppress the error → wrong
- **Root cause fix**: find why the 404 was not being treated as fatal → right

Ask: "If I apply this fix, can this exact failure happen again?"
If yes: you fixed a symptom. Keep digging.

### Step 7 — Prevent Recurrence
- Add a test that would have caught this bug
- Add logging so if it happens again, the cause is immediately visible
- Update any related documentation or CLAUDE.md with the lesson learned

---

## Common Failure Patterns in This Workspace

### HTTP 404 / 429 Masking (Gemini API)
Pattern: daemon treats all HTTP errors as transient → masks real quota exhaustion.
Probe with a known-good model on the correct API endpoint before marking a key healthy.
Fix: distinguish 404 (wrong endpoint), 429 (quota exhausted), 5xx (transient).

### Jules Session Stalling
Pattern: session appears active but no commits for >30 min.
Diagnosis: check session activity API → if last event is old → send RESUME_PROMPT.
Root cause usually: Jules hit an ambiguous decision point and is "waiting" silently.

### RecurrentPPO Reward Collapse
Pattern: agent gets stuck in a local optimum (e.g., always sets Education=0 for stability).
Diagnosis: plot reward components separately — which component dominates?
Fix: adjust reward shaping weights to rebalance incentives. Apply stability corridor clamp.

### PDF Generation Placeholder Bugs
Pattern: `[ANREDE]` or `[UNTERNEHMEN]` appears in final PDF.
Diagnosis: the data-injection step failed silently — field was missing in source data.
Fix: add validation before generation — assert all required fields are non-empty.

### Streamlit State Loss
Pattern: session state resets unexpectedly mid-workflow.
Diagnosis: check if page reload was triggered (URL change, button with `st.rerun()`).
Fix: persist critical state to session_state keys explicitly, not local variables.
