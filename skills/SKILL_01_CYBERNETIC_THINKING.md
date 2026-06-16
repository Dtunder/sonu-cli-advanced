# SKILL 01 — Cybernetic Thinking Framework

> Use this whenever you're analyzing a problem, not just coding a solution.
> The goal: treat every system as a control loop and find where it's breaking.

---

## The 6-Step Protocol

### Step 1 — Define the System State
What is the system currently doing (measured, not assumed)?
- What are the key variables? (e.g., capital, population, quota usage, application count)
- What is their current value?
- How are they being measured?

### Step 2 — Define the Target State
What should the system be doing?
- What is the desired output?
- What does "stable" look like? (Define the Stability Corridor: min ↔ max)
- What is the success condition?

### Step 3 — Find the Drift Source
Why is the system not at target state?
- What input is wrong, missing, or misconfigured?
- What external force is pushing it off course?
- Is it a one-time fault or a recurring structural problem?

### Step 4 — Design the Correction Mechanism
How does the system correct itself?
- What signal triggers a correction? (threshold, timer, event)
- What action does the corrector take?
- Is the correction proportional (PID) or bang-bang (on/off)?
- Who/what executes the correction? (daemon, script, agent, human)

### Step 5 — Define Second-Order Effects
What does the correction break downstream?
- Does fixing Variable A cause Variable B to drift?
- Are there coupled feedback loops that reinforce each other?
- What's the worst-case oscillation (overcorrection ↔ undercorrection)?

### Step 6 — Encode It Autonomously
The correction mechanism must not require human intervention.
- Write it as a daemon, cron job, or event hook.
- Add logging so drift history is traceable.
- Add a kill-switch for runaway correction.

---

## Applied Examples

**HFT Risk Guard:**
State = current capital. Target = reach €50k. Drift = losing trades / liquidation.
Correction = DDL Ladder (reduce leverage as capital drops). Kill-switch = 3% daily drawdown halt.

**Gemini Key Rotator:**
State = active API key. Target = healthy key always selected. Drift = quota exhaustion → 429.
Correction = probe each key on interval, rotate to next healthy. Kill-switch = alert if all keys exhausted.

**Oekolopoly CYBERNETIC_MASTER:**
State = Population, Education, Stability metrics. Target = 30-year survival.
Correction = dynamic reward shaping (boost Education weight when Stability drops below 10).

**Job Application Pipeline:**
State = interview callback rate. Target = 15%+ response rate. Drift = poor CV-job match.
Correction = SCAMPER matching (map requirements to Shubham's proven history before writing).
