# SKILL 09 — Jules Communication Protocol

> Use when delegating GitHub implementation tasks to Jules.
> Goal: zero failed sessions, predictable output, minimal back-and-forth.

---

## Jules Architecture (What Jules Actually Is)

| Property | Fact |
|----------|------|
| **Access** | Web UI (jules.google.com) + REST API (alpha) + GitHub label |
| **Trigger** | Assign `jules` label to GitHub issue → Jules auto-starts |
| **Branch behavior** | ALWAYS creates new branch from `main` — cannot be changed |
| **Capabilities** | Read repo, write files, run code, push commits, open PR |
| **Cannot do** | Local file ops, cross-repo tasks, interactive clarification |
| **API** | `https://developers.google.com/jules/api` (alpha, X-Goog-Api-Key header) |
| **CLI** | Jules Tools — `jules` CLI for programmatic session creation |

---

## The One Immutable Jules Behavior

**Jules always branches from `main`.** This is hardcoded. Do not fight it.

**Workaround:** Always include `git merge origin/<your-branch>` as Step 2 in every prompt so Jules merges your fixes before running.

```
# MANDATORY in every Jules prompt when working on a non-main branch:
1. git fetch origin
2. git merge origin/evo9-bugfix-base   ← ALWAYS INCLUDE THIS
3. grep "_your_fix_signature_" src/file.py  ← VERIFY merge worked
   If empty: STOP and report "merge failed"
```

---

## Jules Prompt Template (Copy-Paste Ready)

```
Jules, [TASK TITLE in one line].

CONTEXT:
Repo: [owner/repo], Branch to merge from: [branch], Commit: [hash].
[What exists. What is broken. Key files to read first.]

YOUR TASK:
1. git fetch origin
2. git merge origin/[source-branch]
3. grep "[unique_fix_signature]" src/[file].py
   → Must return output. If empty: STOP, report "merge failed"
4. [First real task step]
5. [Continue numbered, every step explicit]
6. [Verification step — run the script, check output]
7. git add [specific file only]
8. git commit -m "[type]: [description]"
9. Push

CONSTRAINTS:
- Do NOT modify any .py files  [or: ONLY modify src/X.py]
- Do NOT add external dependencies
- Do NOT ask questions — decide autonomously
- Step 2 (merge) is MANDATORY

SUCCESS CRITERIA:
- [ ] grep "[fix_signature]" returns output (merge verified)
- [ ] [Specific measurable output criterion]
- [ ] Only [allowed files] modified
- [ ] PR pushed

REPORT FORMAT:
MERGE_OK: yes/no
COMPLETED: [what was done]
OUTPUT: [key numbers/results]
FILES_MODIFIED: [list or "none"]
RISKS: [anything that could break downstream]
```

---

## Retrieving Jules' Output

Jules NEVER pushes to your branch directly — he pushes to a new auto-named branch like `evo9-bugfix-base-169300648551`.

**Standard retrieval pattern:**
```powershell
# 1. Fetch Jules' branch
git fetch origin

# 2. Find Jules' branch
git branch -r | Select-String "evo9-bugfix-base-"

# 3. Cherry-pick only the file you need
git checkout origin/[jules-branch] -- evo10/logs/multiseed_raw_X_Y.csv

# 4. Commit to your real branch
git add evo10/logs/multiseed_raw_X_Y.csv
git commit -m "data: [description] (from Jules)"
git push origin [your-branch]
```

---

## What Jules Is Good For vs. Not

| Good | Bad |
|------|-----|
| Running scripts, saving CSV output | Local execution (can't run GUI) |
| Pushing data files | Pushing to your exact branch |
| Writing/fixing Python files | Complex multi-repo coordination |
| Running pytest, verifying output | Interactive debugging |
| Generating benchmark data | Anything requiring user input |

---

## Jules vs. Other Agents

| Task | Use |
|------|-----|
| Fix a bug in a GitHub repo | Jules |
| Run something locally right now | Claude Code (Bash/PowerShell) |
| Bulk data generation, many seeds | Jules (parallel sessions) |
| Architecture decision | Claude Code |
| File search / analysis | Claude Code (Explore agent) |

---

## API Access (Alpha) & Continuing Sessions

Jules has a REST API for programmatic triggering. Instead of always starting new sessions, you MUST send follow-up prompts to existing sessions using the `:sendMessage` endpoint.

### 1. Refreshing Access Token from VS Code Extension
To authorize API calls, load and refresh the Google OAuth2 token from the VS Code extension:
```python
import json
import requests

CREDENTIALS_PATH = r"C:\Users\user\AppData\Local\google-vscode-extension\auth\credentials.json"
client_id = "681255809395-oo8ft2oprdnyp9ea3qf6av3hmdib135j.apps.googleusercontent.com"

with open(CREDENTIALS_PATH, "r") as f:
    creds = json.load(f)

# Refresh Token
res = requests.post('https://oauth2.googleapis.com/token', data={
    'client_id': client_id,
    'refresh_token': creds.get("refreshToken"),
    'grant_type': 'refresh_token'
})
access_token = res.json().get("access_token")
```

### 2. Creating a Session
```python
resp = requests.post(
    "https://jules.googleapis.com/v1/sessions",
    headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
    json={
        "source": "github.com/Dtunder/nasuta-evo8",
        "prompt": "...",
        "branch": "main"
    }
)
```

### 3. Sending Prompts to Existing Sessions (Mandatory Continuation Protocol)
To send a prompt to an active session, use the `:sendMessage` endpoint with `"prompt"`:
```python
session_id = "1234567890" # Target session
url = f"https://jules.googleapis.com/v1alpha/sessions/{session_id}:sendMessage"

payload = {
    "prompt": "Jules, check if the previous task is done. If yes, proceed with..."
}

res = requests.post(
    url, 
    headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}, 
    json=payload
)
```

---

## Lessons Learned (Nasuta-evo Project)

1. **Merge step is non-negotiable** — without it Jules runs broken code from main
2. **Verify merge with grep** — if grep fails, abort immediately  
3. **Stage only specific files** — Jules tends to `git add .` and stage pycache; tell him exactly which file
4. **Jules' branch has a long hash suffix** — always use `git branch -r | Select-String` to find it
5. **Data CSVs may be gitignored** — Jules needs `git add -f` for ignored files; tell him explicitly
6. **NUM_SIMS env var** — must be set explicitly; default (100) makes each session take much longer
7. **Session Continuation (Always Reuse)** — Never spam new sessions. Always target existing active session IDs using the `:sendMessage` API endpoint to conserve tokens and maintain task memory.

