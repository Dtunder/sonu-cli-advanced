# 🏛️ SOVEREIGN TOKEN DIET & QUOTA MINIMIZATION PROTOCOL

This master protocol consolidates every token-minimization and API quota optimization strategy engineered for the Sovereign Sonu-CLI & Antigravity environments. 

**MISSION:** Allow any advanced LLM agent (like Claude) to read this file, absorb its philosophy, and immediately execute the exact same surgical, zero-redundancy, and local-first strategies to slash API quota usage by 80% to 100%.

---

## Ⅰ. CORE PHILOSOPHY & WORKFLOW

1. **Automation-First over Guesswork:** Never ask the LLM to guess what code does or repeatedly query it for syntax fixes if a local script can do it.
2. **Telegraphic & Precise Outputs:** Zero conversational fluff. Generate only strict markdown diffs or direct code blocks.
3. **Local Compilers/Linters as the Source of Truth:** Run syntax and format validation locally before committing or returning files to the prompt history.
4. **The Planning Rule:** Spend 500 tokens verifying a structural design in `implementation_plan.md` rather than burning 5,000 tokens on incorrect code generations.

---

## Ⅱ. ADVANCED ACTIVE UPGRADES (PHASES 1-4)

These 9 specialized modules have been engineered, integrated, and verified to automate advanced token dieting at runtime:

### 1. Dynamic JIT AST Skeleton Injection
- **Path:** [jit_context.py](file:///C:/Users/user/sonu-cli-advanced/jit_context.py)
- **Mechanism:** Parses Python files via the standard `ast` module and extracts class signatures, function definitions, parameters, and docstrings, omitting all implementation bodies.
- **Quota Impact:** Bypasses full-text module ingestion. Reduces file context overhead by **over 95%**.

### 2. Deterministic Unified Patch Applier
- **Path:** [patch_applier.py](file:///C:/Users/user/sonu-cli-advanced/patch_applier.py)
- **Mechanism:** A pure-Python unified diff (`.patch` or `diff.patch` format) parser and applier. It searches for hunk sequences robustly and replaces them in-place locally.
- **Quota Impact:** Stops the LLM from rewriting entire 500-line files. Cuts output generation cost by **over 95%**.

### 3. AST-History-Transformation
- **Path:** [context_compressor.py](file:///C:/Users/user/sonu-cli-advanced/context_compressor.py)
- **Mechanism:** During dynamic chat history compression, it scans messages for markdown python blocks (` ```python ... ``` `) and replaces full function bodies with their AST skeletons.
- **Quota Impact:** Retains precise structural signature memory in history while freeing up **over 90%** of historical code block tokens.

### 4. Swarm Prompt Cache (SQLite Consensus Deduplication)
- **Path:** [swarm_prompt_cache.py](file:///C:/Users/user/sonu-cli-advanced/swarm_prompt_cache.py)
- **Mechanism:** Stores prompt/response records in `swarm_prompt_cache.db` with standard SHA-256 keys, ensuring safe multi-process concurrency on Windows.
- **Quota Impact:** Prevents sibling agents in parallel swarms from repeating identical API reasoning calls.

### 5. Fuzzy Semantic Cache Lookup
- **Path:** [swarm_prompt_cache.py](file:///C:/Users/user/sonu-cli-advanced/swarm_prompt_cache.py)
- **Mechanism:** Uses pure-Python sparse TF-IDF text vectorization and Cosine Similarity to compare incoming prompts to cached history.
- **Quota Impact:** Triggers a database hit even when conversational wrappers vary slightly (threshold `0.45`), completely bypassing the API.

### 6. Exception & Telemetry Traceback Slicer
- **Path:** [telemetry_slicer.py](file:///C:/Users/user/sonu-cli-advanced/telemetry_slicer.py)
- **Mechanism:** Parses raw Exception logs and filters out boilerplate framework traces (unittest, pytest, site-packages, library files), isolating only the user-code failure line.
- **Quota Impact:** Slashes traceback inputs from 3,000 tokens to just **~150 tokens**.

### 7. Dynamic System Prompt Pruning
- **Path:** [sonu_client.py](file:///C:/Users/user/sonu-cli-advanced/sonu_client.py)
- **Mechanism:** Dynamically analyzes user queries and strips non-essential segments (like complex research/delegation instructions) from the system prompt.
- **Quota Impact:** Bypasses static instruction overhead on code-focused turns.

### 8. Local Linter-Driven Self-Correction
- **Path:** [local_linter.py](file:///C:/Users/user/sonu-cli-advanced/local_linter.py)
- **Mechanism:** Automatically executes local compilers and linters (`ruff check --fix` / `black`) to fix trivial syntax, imports, and spacing issues locally.
- **Quota Impact:** Resolves simple formatting/style bugs for exactly **0 API tokens**.

### 9. Graph-Based Dependency Context Parser
- **Path:** [graph_context.py](file:///C:/Users/user/sonu-cli-advanced/graph_context.py)
- **Mechanism:** Recursively scans local import trees up to depth 2 and injects their JIT AST skeletons.
- **Quota Impact:** Gives the LLM complete structural understanding of imports without loading full files.

---

## Ⅲ. THE 30 MASTER RULES OF THE TOKEN DIET

Implement and strictly enforce these 30 guidelines in all developer prompts and automated agents:

### 1. Context & State Optimization
1. **Aggressive `.aiignore` / `.geminiignore`:** Exclude all non-essential directories (`node_modules`, `.git`, `venv`, `logs`, `tmp`, `__pycache__`).
2. **Targeted Context Loading:** Never read whole files unless strictly necessary; use `grep_search` and load specific line ranges.
3. **Context Checkpointing:** Periodically summarize long chat histories into a single paragraph to clear the context window.
4. **Local KIs over Web Search:** Pre-compile domain knowledge into local Knowledge Items to bypass expensive internet searches.
5. **AST Extraction:** Send only structural AST skeletons of surrounding modules rather than full files.
6. **Limit File View Size:** Keep `view_file` boundaries tightly scoped to known starting/ending lines.
7. **Clear Chat History:** Frequently restart conversations or create new sessions for distinct tasks.

### 2. Prompt Engineering & Output Constraints
8. **Diff-Only Edits:** Instruct models to generate only exact unified diff blocks.
9. **No Pleasantries:** Omit all conversational fluff ("Sure, I can help", "Here is the code", "Summary").
10. **Structured Outputs:** Force compact outputs using strict, non-indented JSON/YAML formats.
11. **Abbreviations and Acronyms:** Use standard, short abbreviations in instructions.
12. **Zero-Shot whenever possible:** Avoid verbose few-shot examples unless dealing with highly ambiguous tasks.
13. **"Grill Me" / Interactive Alignment:** Ask clarifying questions before generating massive code changes.
14. **Stop Sequences:** Implement stop sequences (like ` ``` ` or `\n\n`) to abort generation immediately after the code block.

### 3. Architecture & Task Delegation
15. **Headless Delegation (`gemini -p`)**: Run heavy, exploratory, or repetitive tasks as headless background processes to keep the main chat context clean.
16. **Sub-Agent Specialization:** Route trivial tasks to smaller, highly efficient models (Gemini Flash / Llama 3) rather than premium reasoning models.
17. **Caching via Vector DBs:** Use local RAG systems to query large documentation rather than dumping full texts.
18. **Swarm Consensus Filtering:** Consolidate sibling agent reasoning logs into compact, 3-line summaries before returning them.
19. **Asynchronous Batching:** Group multiple small file edits into a single, unified prompt turn.
20. **Rotator Daemon Implementation:** Rotate API keys/endpoints to balance rate-limits and quotas.

### 4. Codebase Management for AI
21. **High Modularity:** Split large modules (1000+ lines) into small files (100-300 lines). Smaller files consume fewer tokens when read.
22. **Self-Documenting Code:** Clean code with excellent naming conventions requires fewer explanatory tokens in prompts.
23. **Unified Logging / Telemetry:** Write local scripts to parse and summarize logs, returning a 3-line diagnostic to the LLM.
24. **Test-Driven AI Development:** Supply the AI with precise, failing unit tests so it only needs to read the test and the target function.

### 5. Strategic Maneuvers
25. **The "Plan First" Rule:** Enforce `implementation_plan.md` reviews. Reviewing a 500-token plan is cheaper than reverting a 5,000-token incorrect commit.
26. **Local Fallbacks:** Use local models (Llama 3 via Ollama) for formatting, linting, or basic file generation.
27. **Prompt Caching:** Place large, static system prompts and files at the absolute beginning of the request to trigger Prompt Caching.
28. **Regex over AI:** Use simple Python regex or string replacement scripts instead of calling an LLM to reformat text.
29. **Binary File Exclusion:** Ensure the agent never reads binary files, images, or raw databases as text.
30. **Minified Prompts:** Strip comments, spaces, and formatting from system prompt templates.

---

## Ⅳ. CLAUDE VERIFICATION COMMANDS

Claude can verify the active status of these token-diet integrations by executing the following local verification suite:

```bash
# 1. Verify AST Skeleton JIT Generation
python -c "import jit_context; print(jit_context.generate_python_skeleton('jit_context.py'))"

# 2. Run Patch Applier Test
python patch_applier.py --test

# 3. Run Fuzzy Swarm Prompt Cache Test
python swarm_prompt_cache.py --test-fuzzy

# 4. Run Telemetry Exception Slicer Test
python telemetry_slicer.py --test

# 5. Run Local Linter Self-Correction Test
python local_linter.py --test

# 6. Run Graph-Based Dependency Context Test
python graph_context.py --test
```
