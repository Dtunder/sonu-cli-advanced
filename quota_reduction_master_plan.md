# Antigravity & LLM Quota Reduction Master Plan
**Target:** Maximize efficiency, minimize token consumption, and preserve API quotas.
**Philosophy:** Cybernetic thinking, automation-first, precise delegation.

## 1. Context & State Optimization (Token Diet)
1. **Aggressive `.aiignore` / `.geminiignore`:** Exclude all non-essential directories (`node_modules`, `venv`, `.git`, `logs`, `tmp`, `__pycache__`, compiled binaries, minified files).
2. **Targeted Context Loading:** Instead of sending whole files, use tools like `grep_search` to find and load only the specific functions or classes needed.
3. **Context Checkpointing (Summarization):** Periodically summarize long chat histories into a single paragraph and drop the rest of the history.
4. **Knowledge Items (KIs) over Web Search:** Pre-compile domain knowledge into local KIs. Reading a concise KI is cheaper than re-researching or guessing.
5. **Abstract Syntax Tree (AST) Extraction:** When analyzing large codebases, extract and send only the AST (signatures of classes and functions) instead of the full implementation.
6. **Limit File View Size:** When using `view_file`, restrict to `StartLine` and `EndLine` rather than reading 800-line blocks if the target is known.
7. **Clear Chat History:** Frequently restart conversations or create new sessions for distinct tasks.

## 2. Prompt Engineering & Output Constraints
8. **Diff-Only Edits:** Instruct models to output only the exact lines to change (e.g., `TargetContent` -> `ReplacementContent`) rather than rewriting the entire file.
9. **No Pleasantries:** Add system instructions to omit "Sure, I can help with that," "Here is the code," and summary conclusions.
10. **Structured Outputs (JSON/YAML):** Force outputs into strict JSON schemas to avoid verbose prose.
11. **Abbreviations and Acronyms:** Use standard abbreviations in prompts when the model is known to understand them.
12. **Zero-Shot whenever possible:** Avoid long Few-Shot examples if the model is capable enough to handle Zero-Shot instructions.
13. **"Grill Me" / Interactive Alignment:** Instead of generating 5 variations of code, use the `/grill-me` approach to ask the user clarifying questions *before* writing any code.
14. **Stop Sequences:** Implement stop sequences in API calls to halt generation exactly when the core logic is complete.

## 3. Architecture & Task Delegation (The Jules Protocol)
15. **Headless Delegation (`gemini -p`)**: Delegate large, repetitive, or exploratory tasks to headless background CLI instances. This keeps the main chat context clean and small.
16. **Sub-Agent Specialization:** Route tasks to smaller, specialized models (e.g., Gemini Flash instead of Pro) for simple tasks like formatting, linting, or basic file creation.
17. **Caching via Vector DBs:** If you repeatedly ask questions about a large dataset, embed it into a local Vector DB and use RAG (Retrieval-Augmented Generation) to only pull the top-k relevant snippets.
18. **Swarm Consensus Filtering:** If running multiple agents, have a lightweight "Judge" model consolidate their findings into a minimal summary before returning it to the main context.
19. **Asynchronous Batching:** Group multiple small file modifications into a single prompt/tool call rather than doing them sequentially.
20. **Rotator Daemon Implementation:** (Like in `rotator_daemon.py`) Rotate API keys or provider endpoints when quotas are near exhaustion to balance load.

## 4. Codebase Management for AI
21. **High Modularity:** Break large files (1000+ lines) into smaller, single-purpose files (100-300 lines). A model uses fewer tokens reading a small module.
22. **Self-Documenting Code:** Clean code with excellent variable names requires fewer explanatory tokens in prompts.
23. **Unified Logging / Telemetry:** Instead of having the AI debug by printing variables and reading huge logs, write a script that parses the logs and outputs a 3-line summary for the AI.
24. **Test-Driven AI Development:** Provide the AI with failing unit tests. The AI only needs the test file and the target function, not the whole system, to fix the bug.

## 5. Strategic Maneuvers
25. **The "Plan First" Rule:** Always require an `implementation_plan.md`. Reviewing a 500-token plan is cheaper than reverting a 5000-token incorrect code generation.
26. **Local Fallbacks:** Use local models (like Llama 3 via Ollama) for trivial tasks, reserving premium Antigravity/Claude quotas for complex reasoning.
27. **Prompt Caching:** If the API provider supports prompt caching (like Anthropic/Google), organize prompts so the system prompt and large context files are at the beginning and remain static across turns.
28. **Regex over AI:** Do not use AI to reformat text, replace strings, or extract data if a simple Regex or `sed`/`awk` script can do it instantly for zero quota.
29. **Binary File Exclusion:** Ensure the AI tools never accidentally read images, compiled PDFs, or databases as text, which burns massive amounts of tokens.
30. **Minified Prompts:** Strip unnecessary whitespace, comments, and markdown from your system prompts.

## Summary Checklist for Claude/Antigravity Link:
- [ ] Are we using `gemini -p` for background tasks?
- [ ] Is the `.aiignore` file populated?
- [ ] Are we requesting Diff-only modifications?
- [ ] Have we split large files into smaller modules?
- [ ] Are we using local scripts for regex/formatting instead of AI?
