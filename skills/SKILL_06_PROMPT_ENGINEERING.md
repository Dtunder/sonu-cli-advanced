# SKILL 06 — Prompt Engineering for Maximum Agent Performance

> Use when writing instructions for Jules, Gemini CLI, or any AI agent.
> The quality of a prompt determines the quality of the output. This skill makes your prompts elite.

---

## The Core Principle
A great prompt answers four questions before the agent starts:
1. **WHO** is the agent? (role, expertise, authority level)
2. **WHAT** must be produced? (exact output format and success criteria)
3. **HOW** should it think? (constraints, method, priority order)
4. **WHY** does this matter? (stakes, context, downstream impact)

---

## The 7-Layer Prompt Structure

### Layer 1 — Role Assignment
Set the agent's identity and authority level at the very start.
```
"You are an expert HFT systems engineer with deep knowledge of Binance WebSocket APIs
and sub-millisecond latency optimization. You work autonomously without asking questions."
```
**Why:** Agents perform dramatically better when given a specific identity.

### Layer 2 — Context Injection
Give the minimal relevant context, nothing more.
```
"The HFT daemon imports this module as: `from src.risk_barrier import HFTRiskGuard`.
The interface is: HFTRiskGuard(max_position=2.0, max_drawdown=0.03, max_trades_per_sec=10).
The current codebase is missing the DDL ladder implementation."
```
**Why:** Agents fill in missing context with assumptions, which are often wrong.

### Layer 3 — Explicit Success Criteria
Define exactly what "done" looks like.
```
"YOUR TASK IS COMPLETE WHEN:
1. `check_safety()` returns `(bool, reason, latency_us)` on every call
2. DDL ladder correctly de-levers at €10, €100, €1k, €10k thresholds
3. All pytest tests pass with 0 failures
4. PR is pushed to the branch"
```
**Why:** Agents stop too early or overshoot without explicit completion criteria.

### Layer 4 — Numbered Task Decomposition
Break the task into sequentially numbered steps.
```
"YOUR TASK:
1. Verify the existing src/risk_barrier.py fully satisfies the interface contract
2. Implement the DDL Ladder with exact thresholds from the spec
3. Implement trailing stop-loss (0.35%, updates every tick)
4. Implement 3% max daily drawdown hard kill-switch
5. Write pytest tests for DDL, trailing stop, and drawdown scenarios
6. Run tests, fix all failures
7. Push PR"
```
**Why:** Numbered steps prevent agents from skipping steps or losing track.

### Layer 5 — Constraints and Prohibitions
Tell the agent what NOT to do.
```
"CONSTRAINTS:
- Do NOT change the function signature — callers depend on it
- Do NOT add external dependencies beyond the current requirements.txt
- Do NOT ask clarifying questions — use your best engineering judgment
- Do NOT leave any TODO comments in the final code"
```
**Why:** Agents naturally wander. Constraints define the safe corridor.

### Layer 6 — Autonomy Declaration
Explicitly grant authority to make decisions.
```
"Work COMPLETELY AUTONOMOUSLY.
Make all implementation decisions yourself.
Do not wait for approval at any point.
When in doubt between two approaches, choose the one with better testability."
```
**Why:** Without explicit autonomy, agents hedge and ask instead of acting.

### Layer 7 — Output Format Specification
Tell the agent exactly what to output and how.
```
"End your work with a report in this exact format:
COMPLETED: [what was implemented]
TESTS: [X passed / Y failed]
INTERFACE: [satisfied / deviation: ...]
NEXT: [what logically comes after this, if obvious]"
```
**Why:** Structured output makes it easy to chain results into the next prompt.

---

## Jules-Specific Prompt Template

```
Jules, [TASK TITLE for this repo/phase].

CONTEXT:
[1-3 sentences on what exists and what's missing]

YOUR TASK:
1. [Concrete action]
2. [Concrete action]
3. [Concrete action]
[...numbered list to completion...]
N. Work autonomously. Push.

INTERFACE CONTRACT:
[module].check_safety(signal, qty) → (bool, reason, latency_us)
[List all contracts that must be satisfied]

CONSTRAINTS:
- Do NOT change existing interface signatures
- Do NOT ask questions
- All tests must pass before pushing
```

---

## Gemini CLI Headless Prompt Template

```powershell
gemini -p "ROLE: You are [specific expert role].
TASK: [What to produce, in numbered steps].
CONTEXT: [Key files, contracts, or state to be aware of].
OUTPUT: [Exact format: file names, JSON schema, or report structure].
CONSTRAINTS: [What not to do. No manual steps. No questions.]" `
  --approval-mode auto_edit `
  --skip-trust
```

---

## Anti-Patterns (Never Do These)

| Bad Prompt Pattern | Why It Fails | Fix |
|-------------------|-------------|-----|
| "Improve the code" | No success criteria | List exact improvements with measurable targets |
| "Fix the bug" | No context on what broke | Include traceback + reproduction steps |
| "Do your best" | No constraints | Define the boundary of the task explicitly |
| "Make it faster" | No baseline | State current latency, target latency, and measurement method |
| Vague imperative without steps | Agent picks wrong interpretation | Always number the steps |
| No interface contract | Agent changes signatures | Always quote the exact function signatures that must not change |

---

## Prompt Quality Checklist

Before sending any prompt to an agent, verify:
- [ ] Role assigned at the top?
- [ ] Context is minimal and precise (no fluff)?
- [ ] Success criteria are explicit and verifiable?
- [ ] Steps are numbered?
- [ ] Interface contracts quoted where relevant?
- [ ] Autonomy explicitly granted?
- [ ] Output format specified?
- [ ] Key constraints listed?

If all 8 checked: send. If any unchecked: improve first.
