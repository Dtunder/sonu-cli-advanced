# SKILL 02 — System Architecture Thinking

> Use before designing any new module, refactoring a system, or reviewing existing architecture.
> Goal: build systems that are modular, autonomous, and evolvable.

---

## The Architecture Protocol

### Phase 1 — Decompose into Responsibilities
Split the system into components where each component owns exactly ONE thing.
Ask: "If this component disappeared, what specific capability would be lost?"
- Too broad = it's doing multiple jobs (split it)
- Too narrow = it's just a function (merge it up)

### Phase 2 — Define the Interface Contracts
For each component, write the contract BEFORE writing code:
```
Component: <Name>
Input:  <type, shape, source>
Output: <type, shape, destination>
Side effects: <what state does it change?>
Failure mode: <what does it return/raise if it fails?>
```
This forces clarity. If you can't write the contract, the component isn't designed yet.

### Phase 3 — Map the Data Flow
Draw the pipeline: data enters → transforms → exits.
- Where is state stored? (in-memory, file, DB, queue)
- Where can it go stale? (add TTL or invalidation)
- Where is it mutated concurrently? (add locks or atomic ops)
- Where is it lost on crash? (add persistence or checkpointing)

### Phase 4 — Design for Autonomous Operation
Every system Shubham builds runs headless. Design accordingly:
- **No human-in-the-loop**: All decisions must be encoded as logic, not prompts.
- **Self-healing**: On failure, retry with backoff, then escalate to log/alert.
- **State persistence**: On crash, resume from last checkpoint (not from zero).
- **Observability**: Every key decision and state transition must be logged with timestamp.

### Phase 5 — Identify the Bottleneck
Where does the system slow down or fail under load?
- What is the slowest component? (instrument with timing)
- Can it be parallelized? (async, threading, multiprocessing)
- Can it be cached? (avoid recomputing stable results)

### Phase 6 — Plan the Evolution Path
Systems in this workspace evolve in phases (like Jules repos). Define:
- **Phase N (current)**: What works now.
- **Phase N+1**: The next capability to add.
- **Interface stability**: What must NOT change between phases (the contract).

---

## Antigravity-Specific Patterns

### HFT Module Architecture
```
MarketDataFeed → [LockFreeRingBuffer] → AlphaSignals → RiskGuard → ExecutionEngine
                                                              ↓
                                                       [Kill-switch on 3% drawdown]
```
Each module is independently testable. Data flows left to right. Failures stop at RiskGuard.

### Jules Orchestration Architecture
```
smart_manager_bot.py → polls GitHub API → checks session status
                     → if complete: sends NEXT_PHASE_PROMPT via Jules API
                     → if stalled:  sends RESUME_PROMPT
                     → logs state to manager_state.json
```

### QuantumCFO Architecture
```
invoices_in/ → invoice_parser → duplicate_detector → compliance_shield
                                                   → [needs_review/] if flagged
                                                   → vendor_intelligence
                                                   → [processed/] if clean
                                                   → datev_exporter → datev_out/
                                                   → audit_logger (always)
```
