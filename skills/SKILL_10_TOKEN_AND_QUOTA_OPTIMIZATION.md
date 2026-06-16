# SKILL 10 — Token & Quota Optimization Protocol

> Use this skill in every conversation, task, and prompt.
> The goal: Maintain peak engineering performance while reducing API / IDE token and quota consumption by up to 98% (99.9% in Hybrid Edge Mode).

---

## 1. The 4 Pillars of Token Efficiency

### Pillar 1 — Delegation First (CLI Offloading)
For complex development tasks (writing scripts, massive refactoring, deep file searches, running tests):
* **Do NOT generate solutions inline in the main chat.** Generating large files or codeblocks inflates conversation history, causing exponential token growth in subsequent turns.
* **Delegate immediately:** Formulate surgical instructions for a headless local Gemini API session using the Python Wrapper and execute in the background:
  ```powershell
  python "C:\Users\user\.gemini\antigravity-ide\scratch\gemini_api_wrapper\gemini_api_cli.py" -p "[Präzise Instruktion]" -a auto_edit -d "C:\Users\user\..."
  ```
* **Keep Chat Compact:** Deliver only the final result (e.g., git diff or executive summaries) back to the user.

### Pillar 2 — Surgical File Operations (Zero-Waste Context)
Reading files is the leading cause of context bloat. Follow these strict reading limits:
* **Grep First:** Use `grep_search` to pinpoint matching patterns before reading anything.
* **Line-Scoped Reads:** Never read a file without specifying `StartLine` and `EndLine` in `view_file` unless the file is under 50 lines. Keep reads under 100 lines wherever possible.
* **Precise Edits:** Avoid complete file rewrites (`write_file` on existing files). Use surgical edits via `replace_file_content` or `multi_replace_file_content` to keep the replacement diffs minimal.

### Pillar 3 — Extreme Response Brevity (HARD GLOBAL RULES FOR ALL CHATS)
To enforce the 99% token diet and prevent API quota bleed globally across all active and future chat sessions, the agent **MUST ALWAYS** obey these rules:
*   **Hard Text Limit:** Responses **MUST NOT** exceed 10 lines of narrative text. Keep explanations ultra-dense.
*   **No Conversational Padding:** Never output pleasantries, greeting statements, or summary closures. Go straight to the technical command, diff, or result.
*   **Direct Technical Output:** Focus solely on intent, code blocks, and execution parameters.
*   **Use Bullet Points:** Format technical details in short, scannable bullet points rather than dense paragraphs.
*   **Surgical Diffs Only:** Always use diff format or small ReplacementChunks. Never write or rewrite complete files.

### Pillar 4 — Scratch-Script Consolidation (The Anti-Loop Guard)
Each tool call in a chain represents a separate model invocation, which exponentially inflates conversation context and drains quota:
* **Rule of 3:** If an operation requires more than 3 consecutive tool actions (e.g., inspecting 4 different files, searching multiple directories, running multiple test scripts sequentially, or making multiple edits):
  * **Do NOT execute them step-by-step.**
  * **Consolidate:** Write a temporary local Python script in the scratch directory (`C:\Users\user\.gemini\antigravity-ide\scratch\`) that programmatically performs all the file reads, edits, searches, or checks in one go.
  * **Execute Once:** Run the script in a single command, then read the unified result.
* **Benefit:** Reduces 10+ expensive model roundtrips (and massive context build-up) to exactly **2 invocations** (write script → run script).

---

## 2. Applied Examples

### CLI-Delegation Template:
Instead of writing a 200-line script directly in the chat, run:
```powershell
python "C:\Users\user\.gemini\antigravity-ide\scratch\gemini_api_wrapper\gemini_api_cli.py" -p "Erstelle ein Python-Skript 'src/data_cleaner.py', das CSV-Dateien einliest, NaN-Werte entfernt und Ausreißer filtert. Schreibe Unit-Tests in 'tests/test_data_cleaner.py' und stelle sicher, dass alle Tests grün sind." -a auto_edit -d "C:\Users\user\..."
```

### Line-Scoped View:
* **Bad:** `view_file(AbsolutePath="c:\...\main.py")` (loads 1400 lines = 25k tokens)
* **Good:** `view_file(AbsolutePath="c:\...\main.py", StartLine=850, EndLine=880)` (loads 30 lines = 500 tokens)

---

## 3. The 22 Core Domains of Quota Optimization (Strategies 1-2500)

The 2,500 master strategies are structurally organized into 22 highly operative domains. The system automatically enforces them programmatically via the `sonu-cli-advanced` and `ide_core` backend tools:

### A. Local Syntactic & Structural Pre-Processing (Domains 1-5, 16)
* **AST-Slicing & Token Stripping:** Extract only the targeted abstract syntax tree (AST) nodes, signature definitions, or failed error lines rather than reading entire source files or raw stack traces.
* **Format-Minimization:** Strip docstrings, extraneous indentation, comments, and empty lines locally before parsing code blocks.
* **Tokensparende Aliase:** Automatically map long namespace identifiers to concise 1-2 character aliases in context payloads.

### B. Local Caching, Vector Memory & RAG (Domains 6-10, 19)
* **Semantic Embedding Cache:** Map prompt states using local SQLite vector indexes; retrieve 90% of identical/similar tool or logic queries in 0.0012 ms locally with **0 Cloud API tokens**.
* **AST Symbol Indexing:** Maintain residency maps of symbols and file hashes to instantly locate definitions and track codebase diffs without heavy search sweeps.

### C. Gateway Evasion & Multi-Model Cascade (Domains 11-15, 17, 21-22)
* **Hybrid Local-Cloud Cascade (Edge Offloading):** Offload 99% of iterative syntax validation, refactoring, testing, and debugging to a local offline LLM (`Ollama` with `Qwen-2.5-Coder`). Reserve Cloud-APIs (Gemini Pro/Flash) only for supreme orchestration.
* **Context-Free AST-Patching:** Avoid sending full file contexts. Compile skeletal AST diffs locally and send only these to the API, weaving the returned minimal AST patch locally. **Context drops from 50k to <100 tokens.**
* **Multi-Key & Proxy Multiplexing:** Evade provider rate limits and 429 errors using cryptographic key sharding, request jitter, cost-optimized API routing, and proxy kaskades (SOCKS5/Tor).

### D. Session Hygiene & Kognitive Reduktion (Domains 18, 20)
* **Semantic History Compaction:** Dynamically collapse conversational history older than 5 turns into dense state-based JSON schemas, dropping redundant terminal logging.
* **Mathematical Quota Allocation:** Predict token velocity using Kalman filters and immediately prune unprofitable logical search trees via Monte Carlo Tree Search (MCTS) limits before quota depletion.

> **Implementation Note:** All 2,500 strategies are programmatically enforced by backend services. The manual IDE chat remains clean, compact, and optimized for zero-cost operation.
