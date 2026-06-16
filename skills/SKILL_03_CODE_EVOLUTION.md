# SKILL 03 — Code Evolution Protocol

> Use when iterating on existing code — refactoring, optimizing, or extending.
> Rule: never break what works. Evolve in verified steps.

---

## The Evolution Protocol

### Step 1 — Audit Current State
Before changing anything, understand what exists:
1. Read every relevant file (don't assume you know)
2. Run existing tests — are they passing? (baseline)
3. Identify: what is the system's weakest point right now?
4. Identify: what does the user want that doesn't exist yet?

### Step 2 — Define the Evolution Target
Write it as a contract diff:
```
BEFORE: <what the current behavior is>
AFTER:  <what the new behavior must be>
UNCHANGED: <what must not regress>
```
If you can't write this, you don't understand the task yet. Stop and re-read.

### Step 3 — Smallest Possible Change First
Evolution, not revolution:
- Make the smallest change that moves toward the target
- Run tests after each change
- If tests fail: revert the change, understand why, try differently
- Never accumulate multiple unverified changes

### Step 4 — Maintain the Interface Contract
If a component's interface changes, every caller breaks.
- Prefer adding new parameters with defaults (backward-compatible)
- If breaking change is necessary: update ALL callers in the same commit
- Never leave the codebase in a half-migrated state

### Step 5 — Measure the Improvement
Every evolution claim needs a number:
- Performance: `time.perf_counter_ns()` before/after
- Accuracy: run against test dataset, compare metrics
- Reliability: count failures before/after over N runs
- Don't say "it's faster now" — say "latency dropped from 12ms to 0.8ms"

### Step 6 — Encode the Evolution Phase
Name it and document it like Jules phases:
```python
# Evolution Phase: 7 — BugFix
# Previous: reward shaping caused oscillation above Year 20
# This phase: applied stability corridor clamp [10, 22] to Stability metric
# Result: 30-year survival rate increased from 12% to 67%
```
This makes the git history meaningful and lets future agents understand WHY the code is this way.

---

## Nasuta Evolution Reference
The `NASUTA_EVOLUTION_WORKSPACE` follows this protocol explicitly:
- Evo 1: Baseline (DeepRollout)
- Evo 2: RewardShaper
- Evo 3: ActionMasker
- Evo 4: HyperTuner
- Evo 5: Curriculum
- Evo 6: Ensemble
- Evo 7: BugFix / PureXAI
- Evo 8: Equilibrium
- Evo 9: BugFix

Each evolution has its own directory. Never overwrite an old evolution — archive it.

## Anti-Patterns to Avoid
- Rewriting everything at once (big bang) — always breaks something
- Optimizing before profiling — fix the right bottleneck
- Removing logging to "clean up" — logging is the system's memory
- Hardcoding what should be configurable — especially model names, thresholds, paths
