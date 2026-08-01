import sys
import time
import logging
from difflib import get_close_matches
from rich import box

# UTF-8 erzwingen, damit Emojis/Unicode auch bei Umleitung (>) nicht crashen.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Root-Logger auf WARNING setzen, um Konsolen-Spam von HealthMonitor/HTTPX zu unterdrücken
logging.basicConfig(level=logging.WARNING, force=True)
# Verbose HTTP- und API-Logs von Drittanbieter-Bibliotheken unterdrücken
for logger_name in ("httpx", "httpcore", "urllib3", "google", "openai"):
    logging.getLogger(logger_name).setLevel(logging.WARNING)

from terminal_ui import TerminalUI
from sonu_version import __version__


CLI_HELP = f"""Sonu CLI {__version__}

Verwendung:
  sonu.bat                         Interaktive Sitzung starten
  sonu.bat --task \"AUFGABE\"      Einzelnen Agent-Turn ausfuehren
  sonu.bat --doctor               Lokale Installation diagnostizieren
  sonu.bat --jules-answer ...     Sichere Jules-Antwortpruefung
  sonu.bat --version              Version anzeigen
  sonu.bat --help                 Diese Hilfe anzeigen

Sicherheitsstandard:
  Schreibende oder externe Aktionen bleiben bestaetigungspflichtig. Provider
  koennen mit SONU_DISABLED_PROVIDERS explizit aus dem Routing genommen werden.
"""

def save_session_to_sonu_md(session_turns):
    if not session_turns:
        return
    import os
    import datetime
    try:
        topic = session_turns[0].get("user", "Interactive Session")[:60]
        turns_count = len(session_turns)
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        note = f"\n\n## Session Updates — {timestamp}\n- **Primary Topic:** {topic}\n- **Turns:** {turns_count}\n- **Status:** Completed cleanly\n"
        
        if os.path.exists("SONU.md"):
            with open("SONU.md", "a", encoding="utf-8") as f:
                f.write(note)
    except Exception:
        pass

ui = None

COMMAND_ALIASES = {
    "/?": "/help",
    "/h": "/help",
    "/q": "/exit",
    "/quit": "/exit",
    "/bye": "/exit",
    "/cls": "/clear",
}

KNOWN_SLASH_COMMANDS = [
    "/help",
    "/docs",
    "/models",
    "/model",
    "/history",
    "/provider",
    "/tools",
    "/yolo",
    "/skills",
    "/activate",
    "/deactivate",
    "/memory",
    "/tasks",
    "/bg",
    "/debate",
    "/delegate",
    "/selfimprove",
    "/health",
    "/keys",
    "/rotator",
    "/predict",
    "/redundancy",
    "/ghost",
    "/distill",
    "/generate-problems",
    "/batch",
    "/loop",
    "/watchdog",
    "/map",
    "/recall",
    "/refactor",
    "/style",
    "/jules-batch",
    "/swarm",
    "/cost",
    "/checkpoint",
    "/status",
    "/router",
    "/clear",
    "/exit",
    # New features
    "/undo",
    "/export",
    "/compact",
    "/pin",
    "/unpin",
    "/multiline",
    "/search",
    "/save",
    "/load",
    "/set",
    "/summarize",
    "/retry",
    "/diff",
    "/count",
    "/alias",
    "/theme",
    "/clip",
    "/pwd", "/cd", "/ls", "/run", "/open",
    "/temp", "/sys", "/inject", "/forget",
    "/tag", "/note", "/stats", "/raw", "/width",
    "/pipe", "/template", "/templates", "/ask",
    "/word", "/tee", "/quiet", "/env",
    "/calc", "/reload", "/cache", "/gc", "/time",
    "/quota",
]


def normalize_command(raw_input: str) -> str:
    cmd = raw_input.strip()
    if not cmd:
        return cmd

    head, sep, tail = cmd.partition(" ")
    alias = COMMAND_ALIASES.get(head.lower())
    if alias:
        return f"{alias}{sep}{tail}" if sep else alias
    return cmd


def suggest_command(cmd: str):
    slash_name = cmd.split()[0].lower()
    return get_close_matches(slash_name, KNOWN_SLASH_COMMANDS, n=3, cutoff=0.55)

def _fallback_chain():
    """Return a free/local-first fallback chain; paid K3 is explicit opt-in."""
    import os

    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    chain = [
        ("openrouter", openrouter_key, "https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
        ("openrouter", openrouter_key, "https://openrouter.ai/api/v1", "qwen/qwen3-next-80b-a3b-instruct:free"),
        ("openrouter", openrouter_key, "https://openrouter.ai/api/v1", "qwen/qwen3-coder:free"),
    ]
    if os.getenv("SONU_ALLOW_PAID_K3_FALLBACK", "0") == "1":
        chain.append(("openrouter", openrouter_key, "https://openrouter.ai/api/v1", "moonshotai/kimi-k3"))
    chain.extend([
        ("groq", os.getenv("GROQ_API_KEY"), "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
        ("ollama", "ollama", "http://localhost:11434/v1", os.getenv("OLLAMA_FALLBACK_MODEL", "llama3.2:3b")),
    ])
    return chain


def _try_fallback_providers(user_input: str, ui, qe) -> str | None:
    """Bei Gemini-Quota-Exhaustion: OpenRouter (free) → Groq → xAI → HuggingFace als Fallback."""
    import os
    from openai import OpenAI
    from context_compressor import count_openai_message_tokens
    from storage import StorageManager

    storage = StorageManager()

    # OpenRouter-Free-Modelle sind stark, aber stark rate-limited (429). Daher MEHRERE
    # gueltige Free-IDs hintereinander, damit ein 429 nicht sofort auf das schwache
    # Ollama-3B durchfaellt (= Hauptursache fuer "schlechte Antwortqualitaet" wenn
    # Gemini limitiert ist). IDs am 2026-06-16 live gegen /api/v1/models verifiziert;
    # das alte "deepseek/deepseek-v4-flash:free" gab 404 (nicht mehr gratis).
    for name, key, base_url, model in _fallback_chain():
        if not key:
            continue
        reservation_id = None
        projected_cost = 0.0
        try:
            ui.show_info(f"[yellow]Gemini erschoepft → Fallback: {name} ({model})[/yellow]")
            oai = OpenAI(api_key=key, base_url=base_url)
            messages = [{"role": "user", "content": user_input}]
            max_tokens = 4096
            if "kimi-k3" in model.lower():
                max_tokens = min(
                    max_tokens,
                    max(1, int(os.getenv("SONU_K3_MAX_OUTPUT_TOKENS", "32768"))),
                )
                reservation_id, projected_cost = storage.enforce_k3_budget(
                    count_openai_message_tokens(messages, model),
                    max_tokens,
                )
            resp = oai.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
            )
            usage = getattr(resp, "usage", None)
            actual_cost = None
            if usage:
                prompt_tokens = getattr(usage, "prompt_tokens", 0)
                completion_tokens = getattr(usage, "completion_tokens", 0)
                actual_cost = storage.estimate_cost(model, prompt_tokens, completion_tokens)
                storage.log_token_usage(
                    name,
                    model,
                    prompt_tokens,
                    completion_tokens,
                    0.0,
                    actual_cost,
                )
            if reservation_id:
                storage.settle_k3_budget(reservation_id, actual_cost)
            return resp.choices[0].message.content
        except Exception as e:
            storage.release_k3_budget(reservation_id)
            ui.show_info(f"[dim]{name} fehlgeschlagen: {e}[/dim]")
            continue

    ui.show_error(f"Alle {qe.key_count} Gemini-Keys + alle Fallback-Provider erschoepft. Warte ~1h.")
    return None


def main():
    import os
    global ui

    if any(arg in ("--help", "-h") for arg in sys.argv[1:]):
        print(CLI_HELP)
        return 0
    if "--version" in sys.argv[1:]:
        print(__version__)
        return 0

    ui = TerminalUI()

    # --- JULES-ANSWER MODE (safe, text-only, no tools, no interactive loop) ---
    if "--jules-answer" in sys.argv:
        from sonu_jules_answer import cli_main as _jules_cli_main
        sys.exit(_jules_cli_main())

    from sonu_client import SonuClient, QuotaExhaustedException

    # --- DOCTOR MODE ---
    if any(arg in ("--doctor", "-d") for arg in sys.argv):
        ui.show_info("[bold blue]Gemini CLI Diagnostic Tool (Doctor Mode)[/bold blue]")
        import os
        import subprocess
        from rich.table import Table
        _doctor_failed = False

        table = Table(title="System Health Check")
        table.add_column("Component", style="cyan")
        table.add_column("Status", justify="center")
        table.add_column("Details", style="magenta")

        # 1. Python Check
        v = sys.version_info
        table.add_row("Python Version", "[green]✓[/green]", f"{v.major}.{v.minor}.{v.micro}")

        # 2. Imports Check
        imports = ["google.genai", "prompt_toolkit", "dotenv", "rich", "openai"]
        missing = []
        for imp in imports:
            try:
                __import__(imp)
            except ImportError:
                missing.append(imp)
        
        if not missing:
            table.add_row("Crucial Imports", "[green]✓[/green]", "All present")
        else:
            table.add_row("Crucial Imports", "[red]✗[/red]", f"Missing: {', '.join(missing)}")
            _doctor_failed = True

        # 3. Env File Check
        base_dir = os.path.dirname(os.path.abspath(__file__))
        env_path = os.path.join(base_dir, ".env")
        env_exists = os.path.exists(env_path)
        if env_exists:
            from dotenv import dotenv_values
            env_vars = dotenv_values(env_path)
            has_key = "GEMINI_API_KEY" in env_vars or "GEMINI_KEY_POOL" in env_vars
            table.add_row(".env File", "[green]✓[/green]", "Found & accessible")
            table.add_row("Gemini Keys", "[green]✓[/green]" if has_key else "[red]✗[/red]", "Keys present" if has_key else "No keys found")
            if not has_key:
                _doctor_failed = True
        else:
            table.add_row(".env File", "[red]✗[/red]", "File missing")
            _doctor_failed = True

        # 4. Git Check
        try:
            subprocess.run(["git", "--version"], capture_output=True, check=True)
            table.add_row("Git Repository", "[green]✓[/green]", "Git installed")
        except Exception:
            table.add_row("Git Repository", "[red]✗[/red]", "Git missing")
            _doctor_failed = True
        
        # 5. Client Test
        try:
            with ui.show_spinner("Testing genai.Client initialization..."):
                c = SonuClient()
                c._ensure_client()
                if c._client:
                    ui.show_info("[bold green]✓ Client initialized successfully.[/bold green]")
                else:
                    ui.show_info("[bold yellow]! Client initialized without Gemini key.[/bold yellow]")
        except Exception as e:
            ui.show_error(f"Client test failed: {e}")
            sys.exit(1)

        # 6. Ollama-Smoke-Test
        try:
            import urllib.request as _ur, json as _json
            _req = _ur.Request("http://localhost:11434/api/tags", headers={"Accept": "application/json"})
            with _ur.urlopen(_req, timeout=3) as _r:
                _models = [m["name"] for m in _json.loads(_r.read()).get("models", [])]
            _fb = os.getenv("OLLAMA_FALLBACK_MODEL", "llama3.2:3b")
            _ok = any(_fb.split(":")[0] in m for m in _models)
            table.add_row("Ollama Fallback", "[green]✓[/green]" if _ok else "[yellow]![/yellow]",
                          f"{_fb} {'ready' if _ok else 'nicht gepullt'} | {len(_models)} Modelle lokal")
        except Exception as _oe:
            table.add_row("Ollama Fallback", "[dim]–[/dim]", f"Offline ({_oe})")

        # 7. Exercise the actual trust, credential and permission boundaries.
        try:
            import harness as _doctor_harness
            _doctor_harness.init(base_dir=base_dir)
            _security_failures = _doctor_harness.security_self_check()
            _harness_ok = not _security_failures
            table.add_row(
                "Security Harness",
                "[green]✓[/green]" if _harness_ok else "[red]✗[/red]",
                "Runtime attack checks passed"
                if _harness_ok
                else f"Failed: {', '.join(_security_failures)}",
            )
            if not _harness_ok:
                _doctor_failed = True
        except Exception as _harness_error:
            table.add_row("Security Harness", "[red]✗[/red]", f"Failed: {_harness_error}")
            _doctor_failed = True

        # A healthy local runtime is not the same as a committed release.
        try:
            _source_status = subprocess.run(
                [
                    "git", "status", "--porcelain", "--",
                    "harness", "tools.py", "main.py", "test_p0_safety.py",
                ],
                cwd=base_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout.strip()
            table.add_row(
                "Source State",
                "[yellow]![/yellow]" if _source_status else "[green]✓[/green]",
                "Local changes present; Doctor is not a release proof"
                if _source_status
                else "Relevant security sources clean",
            )
        except Exception as _source_error:
            table.add_row("Source State", "[yellow]![/yellow]", f"Unknown ({_source_error})")
        ui.console.print(table)

        sys.exit(1 if _doctor_failed else 0)

    # Instanz-ID via Startargument: --instance 3 (oder -i 3 / --instance-id 3)
    instance_id = None
    for i, arg in enumerate(sys.argv):
        if arg in ("--instance", "-i", "--instance-id") and i + 1 < len(sys.argv):
            instance_id = sys.argv[i + 1]
            import os
            os.environ["SONU_INSTANCE_ID"] = instance_id
            break

    # --resume: letzten gespeicherten Task wiederholen
    if any(arg == "--resume" for arg in sys.argv):
        import json as _json, os as _os
        _last = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".sonu_last_task.json")
        if _os.path.exists(_last):
            try:
                _lt = _json.load(open(_last, encoding="utf-8"))
                sys.argv += ["--task", _lt["task"]]
                ui.show_info(f"[cyan]Resume: {_lt['task'][:80]}[/cyan] (Step ~{_lt.get('step', '?')})")
            except Exception as _re:
                ui.show_error(f"--resume fehlgeschlagen: {_re}")
        else:
            ui.show_error("Kein gespeicherter Task (.sonu_last_task.json nicht gefunden).")

    # --dry-run: Task analysieren, Tool-Sequenz schaetzen, OHNE Ausfuehren
    if any(arg == "--dry-run" for arg in sys.argv):
        import os as _os
        _task_idx = next((i+1 for i,a in enumerate(sys.argv) if a in ("--task","-t","-p","--prompt")), None)
        _dry_task = sys.argv[_task_idx] if _task_idx and _task_idx < len(sys.argv) else None
        if not _dry_task:
            ui.show_error("--dry-run benoetigt --task 'aufgabe'")
            sys.exit(1)
        _kw_tools = {
            "lese": "Read", "lies": "Read", "oeffne": "Read",
            "schreibe": "Write", "erstelle": "Write", "neue datei": "Write",
            "edit": "Edit", "aender": "Edit", "modifiz": "Edit",
            "suche": "Grep", "grep": "Grep", "finde": "Glob",
            "fuehre aus": "Bash", "run": "Bash", "install": "Bash",
            "commit": "Bash(git commit)", "push": "Bash(git push)",
        }
        _tl = _dry_task.lower()
        _predicted = [v for k,v in _kw_tools.items() if k in _tl]
        _predicted = list(dict.fromkeys(_predicted)) or ["Read", "Edit"]  # dedupe
        _base_tok = len(_dry_task) // 4
        _est_tok = _base_tok * (3 + len(_predicted))
        ui.show_info(f"[bold yellow]DRY-RUN:[/bold yellow] {_dry_task[:100]}")
        ui.show_info(f"  Voraussichtliche Tools: {' → '.join(_predicted)}")
        ui.show_info(f"  Geschaetzte Schritte:   ~{len(_predicted)+2}")
        ui.show_info(f"  Token-Forecast:         ~{_est_tok//1000}k")
        ui.show_info(f"  [dim]Kein LLM-Call. Starte ohne --dry-run zum Ausfuehren.[/dim]")
        sys.exit(0)

    # Headless Task-Mode via Startargument: --task "aufgabe" (oder -t/-p/--prompt "aufgabe")
    task_description = None
    for i, arg in enumerate(sys.argv):
        if arg in ("--task", "-t", "-p", "--prompt") and i + 1 < len(sys.argv):
            task_description = sys.argv[i + 1]
            break

    if not task_description:
        ui.show_welcome()
        # Preflight: Key-Pool + Ollama kurz prüfen
        try:
            import os as _pos
            from dotenv import load_dotenv as _pld
            _sc = __import__("sonu_client")
            _pf_base = _pos.path.dirname(_pos.path.abspath(_sc.__file__))
            _pld(_pos.path.join(_pf_base, ".env"), override=True)
            _pf_client = _sc.SonuClient.__new__(_sc.SonuClient)
            _pf_keys = _pf_client._load_keys(_pf_base)
            _pf_client._pool = _sc.KeyPool(_pf_keys, _pos.path.join(_pf_base, "logs", "keys_cooldown.json"))
            _avail = _pf_client._pool.available_count()
            _total = _pf_client._pool.count()
            try:
                import urllib.request as _pur
                _pur.urlopen("http://localhost:11434/api/tags", timeout=1).close()
                _ollama_s = "✓"
            except Exception:
                _ollama_s = "–"
            ui.show_info(f"[dim]Keys: {_avail}/{_total} verfügbar | Ollama: {_ollama_s}[/dim]")
        except Exception:
            pass

    # YOLO-Mode via Startargument: .\sonu.bat --yolo  (oder -y)
    if task_description or any(arg in ("--yolo", "-y") for arg in sys.argv[1:]):
        ui.set_yolo(True)

    # Harness init (layered settings + permissions + hooks)
    try:
        import harness as _harness
        import os as _os
        _harness.init(base_dir=_os.getcwd())
        if _harness.settings().ignored_project_keys:
            ui.show_info(
                "[yellow]Untrusted project settings ignored: "
                + ", ".join(_harness.settings().ignored_project_keys)
                + ". Trust must be granted in ~/.sonu/settings.json.[/yellow]"
            )
        # Apply harness settings to UI if yolo is set in settings
        if _harness.settings().get("yolo"):
            ui.set_yolo(True)
        # Scheduling remains exclusively in the canonical external orchestrator.
    except Exception as _he:
        ui.show_error(f"Sicherheits-Harness konnte nicht initialisiert werden: {_he}")
        sys.exit(2)

    try:
        # Standardmodell
        client = SonuClient()

    except Exception as e:
        ui.show_error(f"Fehler bei der Initialisierung: {str(e)}")
        sys.exit(1)

    client.prewarm()

    from storage import StorageManager
    storage = StorageManager()
    session_turns = []

    # Feature 18: session greeting with memory summary
    if not task_description:
        try:
            import os as _os_greet
            _icount = storage.interaction_count
            if _icount > 0:
                _sonu_md = _os_greet.path.expanduser("~/.sonu/SONU.md")
                _mem_note = ""
                if _os_greet.path.exists(_sonu_md):
                    with open(_sonu_md, encoding="utf-8") as _mf:
                        _first5 = "".join(_mf.readline() for _ in range(5)).strip()
                    _mem_note = f" Gedächtnis geladen: [dim cyan]~/.sonu/SONU.md[/dim cyan]"
                ui.show_info(f"Willkommen zurück! [bold green]{_icount}[/bold green] Interaktionen bisher.{_mem_note}")
        except Exception:
            pass

    if task_description:
        from sonu_client import QuotaExhaustedException as _QEx
        try:
            response = client.run_agent_turn(task_description, ui)
            ui.display_response(response)
            sys.exit(0)
        except _QEx as qe:
            # Headless darf bei Gemini-Erschoepfung nicht hart sterben -> Provider-Fallback
            response = _try_fallback_providers(task_description, ui, qe)
            if response is not None:
                ui.display_response(response)
                sys.exit(0)
            ui.show_error("Alle Provider erschoepft (Gemini-Pool + Fallbacks).")
            sys.exit(1)
        except Exception as e:
            ui.show_error(f"Fehler bei der autonomen Ausführung: {str(e)}")
            sys.exit(1)

    # Lazy import for prompt_toolkit
    from prompt_toolkit import prompt
    from prompt_toolkit.formatted_text import FormattedText
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.auto_suggest import AutoSuggestFromHistory

    def _make_prompt():
        """Minimaler Prompt wie bei Gemini CLI."""
        return FormattedText([
            ("", "> "),
        ])


    from prompt_toolkit.styles import Style
    from prompt_toolkit.completion import WordCompleter
    import re as _re_complete

    _THEMES = {
        "dark": {"bottom-toolbar": "bg:#1a1a2e #888888"},
        "hacker": {"bottom-toolbar": "bg:#000000 #00ff00"},
        "light": {"bottom-toolbar": "bg:#ffffff #333333"},
    }
    _prompt_style = Style.from_dict(_THEMES["dark"])

    # Load saved theme
    import os as _os_theme
    _theme_file = _os_theme.path.expanduser("~/.sonu/theme.txt")
    try:
        with open(_theme_file, encoding="utf-8") as _tf:
            _saved_theme = _tf.read().strip()
            if _saved_theme in _THEMES:
                _prompt_style = Style.from_dict(_THEMES[_saved_theme])
    except Exception:
        pass

    _cmd_completer = WordCompleter(KNOWN_SLASH_COMMANDS, pattern=_re_complete.compile(r'(/\w*)'), sentence=True)

    import os as _os_hist
    _history_file = _os_hist.path.expanduser("~/.sonu/prompt_history")
    _os_hist.makedirs(_os_hist.path.dirname(_history_file), exist_ok=True)
    _history = FileHistory(_history_file)

    _session_tokens = [0]  # list for closure mutation
    _multiline = [False]   # Feature 5: multiline toggle
    _style_holder = [_prompt_style]  # Feature 15: theme holder (mutable for theme switching)

    # Feature 14: load aliases
    import json as _json_alias
    import os as _os_alias
    _aliases_file = _os_alias.path.expanduser("~/.sonu/aliases.json")
    try:
        with open(_aliases_file, encoding="utf-8") as _af:
            _aliases: dict = _json_alias.load(_af)
    except Exception:
        _aliases: dict = {}

    def _make_toolbar():
        model_short = client.model_name.replace("gemini-", "g-").replace("-flash", "f").replace("-lite", "l")
        pool = client.key_pool
        healthy = sum(1 for i in range(pool.count()) if pool.is_available(i))
        skill = client.skills_mgr.active_skill or "—"
        tc = getattr(client, "_tool_call_count", 0)
        return FormattedText([
            ("class:bottom-toolbar", f"  ~{_session_tokens[0]:,} tok · keys {healthy}/{pool.count()} · skill: {skill} · tools: {tc}  "),
        ])

    while True:
        try:
            # Eingabe über prompt_toolkit mit Fallback auf standard input()
            try:
                user_input = prompt(
                    _make_prompt,
                    style=_style_holder[0],
                    bottom_toolbar=_make_toolbar,
                    history=_history,
                    auto_suggest=AutoSuggestFromHistory(),
                    completer=_cmd_completer,
                    multiline=_multiline[0],
                )
            except Exception:
                user_input = input("› ")

            # Entferne führende/folgende Leerzeichen
            cmd = normalize_command(user_input)

            if not cmd:
                continue

            # Feature 14: alias expansion
            _alias_head = cmd.split(maxsplit=1)[0]
            if _alias_head in _aliases:
                _alias_tail = cmd[len(_alias_head):].strip()
                cmd = _aliases[_alias_head] + (" " + _alias_tail if _alias_tail else "")

            # Überprüfung auf Slash-Befehle oder klassische Exit-Befehle
            if cmd.lower() in ["exit", "quit", "beenden", "/exit"]:
                save_session_to_sonu_md(session_turns)
                client.save_session(session_turns)
                print("Auf Wiedersehen!")
                break

            # @search(query) Syntax: inline Web-Suche vor dem Turn
            import re as _re
            _search_hits = _re.findall(r'@search\(([^)]+)\)', cmd)
            if _search_hits:
                import tools as _tools
                search_results = []
                for q in _search_hits:
                    r = _tools.google_search(q.strip())
                    search_results.append(f"@search({q}):\n{r}")
                    cmd = cmd.replace(f"@search({q})", f"[Suchergebnis für '{q}' weiter unten]", 1)
                cmd = cmd + "\n\n--- Suchergebnisse ---\n" + "\n\n".join(search_results)

            # Plan mode: intercept approval/rejection before processing
            if client.plan_mode.active and not cmd.startswith("/"):
                if client.plan_mode.is_approval(cmd):
                    pending = client.plan_mode.exit()
                    client._config_cache = None
                    ui.show_info("[bold green]Plan genehmigt.[/bold green] Führe jetzt aus...")
                    if pending:
                        cmd = pending
                    # fall through to normal processing with tools enabled
                elif client.plan_mode.is_rejection(cmd):
                    client.plan_mode.exit()
                    client._config_cache = None
                    ui.show_info("Plan [bold red]abgebrochen[/bold red].")
                    continue

            if not cmd.startswith("/"):
                # Prepend IDE selection context if fresh
                try:
                    from vscode_bridge.selection_reader import SelectionReader as _SR
                    _sel_ctx = _SR().format_for_prompt()
                    if _sel_ctx:
                        cmd = _sel_ctx + "\n" + cmd
                except Exception:
                    pass
                ui.start_thinking(f"Denke nach...")
                
            if cmd == "/help":
                ui.stop_thinking()
                ui.show_help()
                continue

            elif cmd == "/clear":
                ui.stop_thinking()
                ui.console.clear()
                from jit_context import reset_session_cache
                reset_session_cache()
                ui.show_info("Terminalansicht geleert.")
                continue

            elif cmd == "/status":
                ui.stop_thinking()
                tasks = client.process_mgr.list_tasks()
                running_tasks = sum(1 for t in tasks if t["status"] == "running")
                ui.show_status_snapshot(
                    provider="gemini",
                    model=client.model_name,
                    yolo=ui.yolo,
                    active_skill=client.skills_mgr.active_skill,
                    running_tasks=running_tasks,
                    interaction_count=storage.interaction_count,
                )
                continue
                
            elif cmd == "/docs":
                ui.stop_thinking()
                with ui.show_spinner("Generiere COMMANDS.md Dokumentation..."):
                    try:
                        md = client.living_docs.generate_help_md()
                        ui.show_info("Dokumentation [bold cyan]COMMANDS.md[/bold cyan] erfolgreich generiert!")
                    except Exception as e:
                        ui.show_error(f"Fehler bei der Dokumentationserstellung: {str(e)}")
                continue
                
            elif cmd == "/models":
                ui.stop_thinking()
                with ui.show_spinner("Lade verfügbare Modelle..."):
                    try:
                        models = client.list_available_models()
                    except Exception as e:
                        ui.show_error(str(e))
                        continue
                print("\nVerfügbare Gemini Modelle:")
                for m in models:
                    print(f"  • {m}")
                print()
                continue
                
            elif cmd.startswith("/model"):
                ui.stop_thinking()
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_info(f"Aktives Modell: [bold cyan]{client.model_name}[/bold cyan]")
                else:
                    new_model = parts[1].strip()
                    with ui.show_spinner(f"Wechsle zu Modell '{new_model}'..."):
                        try:
                            client.set_model(new_model, manual=True)
                            ui.show_info(f"Erfolgreich zu Modell [bold cyan]{new_model}[/bold cyan] gewechselt!")
                        except Exception as e:
                            ui.show_error(f"Modellwechsel fehlgeschlagen: {str(e)}")
                continue
                
            elif cmd == "/history":
                ui.stop_thinking()
                path = storage.get_log_path()
                count = storage.interaction_count
                ui.show_info(
                    f"Log-Datei: [cyan]{path}[/cyan]\n"
                    f"  Anzahl bisheriger Interaktionen: [bold green]{count}[/bold green]"
                )
                continue

            elif cmd == "/copy":
                ui.stop_thinking()
                last = storage.get_last_response()
                if last:
                    try:
                        import pyperclip as _pyperclip
                        _pyperclip.copy(last)
                    except ImportError:
                        import subprocess as _sub
                        _sub.run(["clip"], input=last.encode("utf-16-le"), check=False)
                    except Exception as e:
                        ui.show_error(f"Clipboard-Fehler: {e}")
                    else:
                        ui.show_info(f"[green]Kopiert[/green] ({len(last)} Zeichen in Clipboard)")
                else:
                    ui.show_info("Kein letzter Response vorhanden.")
                continue

            elif cmd.startswith("/provider"):
                ui.stop_thinking()
                parts = cmd.split(maxsplit=1)
                import providers
                if len(parts) == 1:
                    ui.show_info(f"Aktiver Provider: [bold cyan]gemini[/bold cyan] | Modell: {client.model_name}")
                else:
                    new_model = parts[1].strip()
                    client.set_model(new_model, manual=True)
                    ui.show_info(f"Modell gewechselt zu: [bold]{new_model}[/bold]")
                continue

            elif cmd == "/tools":
                ui.stop_thinking()
                ui.show_tools()
                continue

            elif cmd == "/yolo":
                ui.stop_thinking()
                ui.set_yolo(not ui.yolo)
                continue

            elif cmd == "/skills":
                ui.stop_thinking()
                skills = client.skills_mgr.list_skills()
                active = client.skills_mgr.active_skill
                print("\nVerfügbare Experten-Skills:")
                for s in skills:
                    marker = "[bold green](AKTIV)[/bold green]" if s == active else ""
                    print(f"  • {s} {marker}")
                print()
                continue
                
            elif cmd.startswith("/activate"):
                ui.stop_thinking()
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_error("Bitte gib den Namen des Skills an, z.B. `/activate cybernetic-thinking`")
                else:
                    skill_name = parts[1].strip()
                    try:
                        client.skills_mgr.activate_skill(skill_name)
                        client.reset_chat()
                        ui.show_info(f"Experten-Skill [bold yellow]{skill_name}[/bold yellow] erfolgreich aktiviert!")
                    except Exception as e:
                        ui.show_error(str(e))
                continue
                
            elif cmd == "/deactivate":
                ui.stop_thinking()
                client.skills_mgr.deactivate_skill()
                client.reset_chat()
                ui.show_info("Experten-Skill deaktiviert. Baseline-Prompt wiederhergestellt.")
                continue

            elif cmd == "/memory":
                ui.stop_thinking()
                import os as _os
                mem = client.memory_mgr.load_memory(_os.getcwd())
                if mem.strip():
                    print("\n--- Aktives 4-Ebenen-Gedächtnis ---\n")
                    print(mem)
                    print("-" * 40 + "\n")
                else:
                    ui.show_info("Kein SONU.md-Gedächtnis gefunden.")
                continue

            elif cmd.startswith("/xmemory") or cmd.startswith("/xmem"):
                ui.stop_thinking()
                from cross_project_memory import load_index, save_memory, delete_memory, search_memories
                parts = cmd.split(maxsplit=2)
                subcmd = parts[1] if len(parts) > 1 else "list"
                if subcmd == "list":
                    print("\n" + load_index())
                elif subcmd == "search" and len(parts) > 2:
                    print(search_memories(parts[2]))
                elif subcmd == "delete" and len(parts) > 2:
                    print(delete_memory(parts[2]))
                elif subcmd == "save":
                    # /xmemory save <type> <name> | <description> | <body>
                    if len(parts) > 2:
                        fields = parts[2].split("|")
                        if len(fields) >= 3:
                            mtype, mname, mdesc = fields[0].strip(), fields[1].strip(), fields[2].strip()
                            mbody = fields[3].strip() if len(fields) > 3 else mdesc
                            print(save_memory(mname, mdesc, mtype, mbody))
                        else:
                            ui.show_error("Format: /xmemory save <type> | <name> | <description> | <body>")
                    else:
                        ui.show_error("Format: /xmemory save <type> | <name> | <description> | <body>")
                else:
                    ui.show_info("[bold]Cross-Project Memory Befehle:[/bold]\n"
                                 "  /xmemory list\n"
                                 "  /xmemory search <query>\n"
                                 "  /xmemory save user | <name> | <description> | <body>\n"
                                 "  /xmemory delete <name>")
                continue

            elif cmd.startswith("/todo"):
                ui.stop_thinking()
                parts = cmd.split(maxsplit=2)
                subcmd = parts[1] if len(parts) > 1 else "list"
                if subcmd == "list":
                    print("\n" + client.todo_mgr.format_for_display() + "\n")
                elif subcmd == "add" and len(parts) > 2:
                    t = client.todo_mgr.add(parts[2])
                    ui.show_info(f"Task [{t['id']}] hinzugefügt: {t['content']}")
                    client._config_cache = None  # rebuild prompt
                elif subcmd in ("done", "complete") and len(parts) > 2:
                    print(client.todo_mgr.update(int(parts[2]), "completed"))
                    client._config_cache = None
                elif subcmd == "progress" and len(parts) > 2:
                    print(client.todo_mgr.update(int(parts[2]), "in_progress"))
                    client._config_cache = None
                elif subcmd in ("remove", "delete") and len(parts) > 2:
                    print(client.todo_mgr.remove(int(parts[2])))
                    client._config_cache = None
                elif subcmd == "clear":
                    n = client.todo_mgr.clear_completed()
                    ui.show_info(f"{n} abgeschlossene Tasks gelöscht.")
                else:
                    ui.show_info("[bold]Todo Befehle:[/bold]\n"
                                 "  /todo list\n"
                                 "  /todo add <aufgabe>\n"
                                 "  /todo done <id>\n"
                                 "  /todo progress <id>\n"
                                 "  /todo remove <id>\n"
                                 "  /todo clear")
                continue

            elif cmd.startswith("/schedule") or cmd.startswith("/cron"):
                ui.stop_thinking()
                ui.show_info(
                    "[yellow]Der unsichere lokale Sonu-Scheduler ist deaktiviert.[/yellow]\n"
                    "Zeitpläne werden ausschließlich über den freigabepflichtigen "
                    "Jules-Orchestrator verwaltet; Sonu erstellt oder aktiviert hier keine Jobs."
                )
                continue

            elif cmd.startswith("/plan"):
                ui.stop_thinking()
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1 or parts[1].strip() == "":
                    # Toggle plan mode
                    if client.plan_mode.active:
                        client.plan_mode.exit()
                        client._config_cache = None
                        ui.show_info("Plan Mode [bold red]deaktiviert[/bold red]. Tools sind wieder aktiv.")
                    else:
                        client.plan_mode.enter()
                        client._config_cache = None
                        ui.show_info("Plan Mode [bold yellow]aktiviert[/bold yellow]. Gemini produziert nur Pläne — tippe 'ja' zum Genehmigen.")
                elif parts[1].strip().lower() in ("off", "exit", "deactivate", "aus"):
                    client.plan_mode.exit()
                    client._config_cache = None
                    ui.show_info("Plan Mode deaktiviert.")
                else:
                    # /plan <aufgabe> — enter plan mode with pre-loaded prompt
                    client.plan_mode.enter(parts[1].strip())
                    client._config_cache = None
                    ui.show_info(f"Plan Mode aktiviert für: [cyan]{parts[1].strip()}[/cyan]")
                continue

            elif cmd == "/tasks" or cmd == "/bg":
                ui.stop_thinking()
                tasks = client.process_mgr.list_tasks()
                if not tasks:
                    ui.show_info("Keine aktiven Hintergrundprozesse.")
                else:
                    print("\nAktive Hintergrundprozesse:")
                    for t in tasks:
                        print(f"  [{t['id']}] {t['command']} - Status: {t['status']} (Laufzeit: {t['elapsed']})")
                    print()
                continue

            elif cmd.startswith("/bg watch"):
                parts = cmd.split()
                if len(parts) < 3:
                    ui.show_error("Bitte gib die Task-ID an, z.B. `/bg watch 1`")
                else:
                    try:
                        tid = int(parts[2].strip())
                        ui.show_info(f"[dim]Live-Output für Task-ID {tid} (Ctrl+C zum Stoppen)...[/dim]")
                        try:
                            for chunk in client.process_mgr.watch_task_output(tid):
                                print(chunk, end="", flush=True)
                            print()
                            ui.show_info(f"[dim]Task-ID {tid} beendet.[/dim]")
                        except KeyboardInterrupt:
                            print("\n")
                            ui.show_info("[dim]Live-Beobachtung abgebrochen.[/dim]")
                    except ValueError:
                        ui.show_error("Ungültige Task-ID.")
                    except Exception as e:
                        ui.show_error(str(e))
                continue

            elif cmd.startswith("/bg output"):
                parts = cmd.split()
                if len(parts) < 3:
                    ui.show_error("Bitte gib die Task-ID an, z.B. `/bg output 1`")
                else:
                    try:
                        tid = int(parts[2].strip())
                        output = client.process_mgr.read_task_output(tid)
                        print(f"\n--- Output für Task-ID {tid} ---")
                        print(output)
                        print("-" * 30 + "\n")
                    except ValueError:
                        ui.show_error("Ungültige Task-ID.")
                    except Exception as e:
                        ui.show_error(str(e))
                continue

            elif cmd.startswith("/bg kill"):
                parts = cmd.split()
                if len(parts) < 3:
                    ui.show_error("Bitte gib die Task-ID an, z.B. `/bg kill 1`")
                else:
                    try:
                        tid = int(parts[2].strip())
                        client.process_mgr.kill_task(tid)
                        ui.show_info(f"Task-ID {tid} wurde erfolgreich beendet.")
                    except ValueError:
                        ui.show_error("Ungültige Task-ID.")
                    except Exception as e:
                        ui.show_error(str(e))
                continue

            elif cmd.startswith("/debate"):
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_error("Bitte gib ein Thema an, z.B. `/debate Wie sollten wir Caching implementieren?`")
                else:
                    topic = parts[1].strip()
                    try:
                        from debate_engine import GroupDebateEngine
                        engine = GroupDebateEngine(client, ui)
                        with ui.show_spinner("Starte Gruppen-Debatte..."):
                            result = engine.run_debate(topic)
                        print(f"\n--- Bestes Proposal ({result['best_provider']}) ---")
                        print(result['best_proposal'])
                    except Exception as e:
                        ui.show_error(f"Fehler bei der Debatte: {str(e)}")
                continue

            elif cmd.startswith("/delegate"):
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_error("Bitte gib die Aufgabe an, z.B. `/delegate Refactor active_client.py`")
                else:
                    import os
                    prompt_text = parts[1].strip()
                    with ui.show_spinner("Initialisiere Google Jules im Hintergrund..."):
                        try:
                            script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jules_delegator.py")
                            jcmd = f"python \"{script_path}\" \"{prompt_text}\""
                            tid = client.process_mgr.start_task(jcmd)
                            ui.show_info(
                                f"Google Jules erfolgreich im Hintergrund delegiert (Task-ID [bold yellow]{tid}[/bold yellow]).\n"
                                f"Nutze `/bg output {tid}`, um den Live-Status zu überwachen."
                            )
                        except Exception as e:
                            ui.show_error(f"Fehler bei der Jules-Delegierung: {str(e)}")
                continue

            elif cmd.startswith("/selfimprove"):
                parts = cmd.split()
                minutes = 60
                if len(parts) > 1:
                    try:
                      minutes = int(parts[1].strip())
                    except ValueError:
                        ui.show_error("Ungültige Zeit. Beispiel: /selfimprove 60")
                        continue
                import os as _os
                script = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "self_improve.py")
                bg_cmd = f"python \"{script}\" {minutes}"
                try:
                    tid = client.process_mgr.start_task(bg_cmd)
                    ui.show_info(
                        f"🔁 Selbstverbesserurungs-Loop gestartet (Task-ID [bold yellow]{tid}[/bold yellow]) — {minutes} Minuten via Groq.\n"
                        f"Live beobachten: [yellow]/bg watch {tid}[/yellow]   "
                        f"Log: [yellow]/bg output {tid}[/yellow]   "
                        f"Stoppen: [yellow]/bg kill {tid}[/yellow]"
                    )
                except Exception as e:
                    ui.show_error(f"Fehler beim Starten: {str(e)}")
                continue

            elif cmd == "/health":
                pool = client.key_pool
                healthy = sum(1 for i in range(pool.count()) if pool.is_available(i))
                ui.show_info(f"Keys: {healthy}/{pool.count()} verfuegbar | Modell: {client.model_name}")
                continue

            elif cmd == "/keys":
                pool = client.key_pool
                lines = pool.status_lines()
                healthy = sum(1 for i in range(pool.count()) if pool.is_available(i))
                ui.show_info(f"[bold]Key Pool [{healthy}/{pool.count()} verfuegbar][/bold]\n" + "\n".join(lines))
                continue

            elif cmd.startswith("/rotator"):
                parts = cmd.split(maxsplit=1)
                subcmd = parts[1].strip() if len(parts) > 1 else "status"
                if subcmd == "status":
                    cooldowns = client._load_shared_cooldowns()
                    if not cooldowns:
                        ui.show_info("Key-Rotator: Alle Keys sind [bold green]gesund[/bold green].")
                    else:
                        ui.console.print("\n[bold yellow]Erschöpfte Keys im Cooldown (global):[/bold yellow]")
                        for key, expiry in cooldowns.items():
                            remain = int(expiry - time.time())
                            ui.console.print(f"  • {key[:12]}... - Noch [bold red]{remain}s[/bold red]")
                        ui.console.print("")
                elif subcmd == "start":
                    tasks = client.process_mgr.list_tasks()
                    if any("rotator_daemon.py" in t["command"] and t["status"] == "running" for t in tasks):
                        ui.show_info("Rotator-Daemon läuft bereits.")
                    else:
                        daemon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rotator_daemon.py")
                        client.process_mgr.start_task(f'python "{daemon_path}"')
                        ui.show_info("Rotator-Daemon [bold green]gestartet[/bold green].")
                elif subcmd == "stop":
                    tasks = client.process_mgr.list_tasks()
                    found = False
                    for t in tasks:
                        if "rotator_daemon.py" in t["command"]:
                            client.process_mgr.kill_task(t["id"])
                            found = True
                    if found:
                        ui.show_info("Rotator-Daemon [bold red]gestoppt[/bold red].")
                    else:
                        ui.show_error("Kein laufender Rotator-Daemon gefunden.")
                else:
                    ui.show_info("Verwendung: /rotator [status|start|stop]")
                continue

            elif cmd == "/predict":
                warnings = client.predictive.analyze()
                if warnings:
                    ui.show_error("Predictive Debugger hat potenzielle Probleme gefunden:")
                    for warning in warnings:
                        print(f"  - {warning}")
                else:
                    ui.show_info("Predictive Debugger: Keine auffälligen Fehlermuster in den aktuellen Logs gefunden.")
                continue

            elif cmd == "/redundancy":
                status = client.redundancy_mgr.get_status()
                ui.show_info(
                    f"Redundancy-Fallback Status:\n"
                    f"  Aktiver Provider: [bold cyan]{status['current_provider']}[/bold cyan]\n"
                    f"  Historie: {status['history'] if status['history'] else 'Keine Vorfaelle'}"
                )
                continue

            elif cmd.startswith("/ghost"):
                parts = cmd.split(maxsplit=1)
                subcmd = parts[1].strip() if len(parts) > 1 else "help"
                if subcmd == "audit":
                    with ui.show_spinner("Ghost-Integrator: Linter + Tests..."):
                        ok, log = client.ghost.run_pre_commit_audit()
                    if ok:
                        ui.show_info("[bold green]Audit OK[/bold green] — alle Tests grün, Formatierung sauber.")
                    else:
                        ui.show_error(f"Audit fehlgeschlagen:\n{log[:800]}")
                elif subcmd == "fix":
                    with ui.show_spinner("Ghost-Integrator: Autonome Reparatur..."):
                        ok, log = client.ghost.run_pre_commit_audit()
                    if ok:
                        ui.show_info("Nichts zu reparieren — Audit bereits grün.")
                    else:
                        fixed = client.ghost.autonomous_repair(log)
                        if fixed:
                            ui.show_info("[bold green]Reparatur erfolgreich.[/bold green]")
                        else:
                            ui.show_error("Reparatur fehlgeschlagen — Git-Rollback wurde ausgeführt.")
                elif subcmd == "watch":
                    client.ghost.start_watcher()
                    ui.show_info("Ghost-Watcher [bold green]gestartet[/bold green] — überwacht .py-Änderungen.")
                elif subcmd == "stop":
                    client.ghost.stop_watcher()
                    ui.show_info("Ghost-Watcher [bold yellow]gestoppt[/bold yellow].")
                elif subcmd == "status":
                    watching = client.ghost.is_watching()
                    state = "[bold green]aktiv[/bold green]" if watching else "[bold red]inaktiv[/bold red]"
                    ui.show_info(f"Ghost-Watcher: {state}")
                else:
                    ui.show_info(
                        "Ghost-Integrator Befehle:\n"
                        "  [bold]/ghost audit[/bold]  — Linter + Tests manuell ausführen\n"
                        "  [bold]/ghost fix[/bold]    — Audit + autonome Reparatur bei Fehlern\n"
                        "  [bold]/ghost watch[/bold]  — Datei-Watcher starten (auto-audit bei Änderungen)\n"
                        "  [bold]/ghost stop[/bold]   — Watcher stoppen\n"
                        "  [bold]/ghost status[/bold] — Watcher-Status anzeigen"
                    )
                continue

            elif cmd.startswith("/distill"):
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_error("Bitte gib einen Namen fuer das Skill an, z.B. `/distill react-debugger`")
                else:
                    skill_name = parts[1].strip()
                    with ui.show_spinner(f"Distilliere Workflow in Skill '{skill_name}'..."):
                        try:
                            # Lese die letzten ~10.000 Zeichen aus dem Log
                            log_path = storage.get_log_path()
                            log_content = ""
                            if __import__("os").path.exists(log_path):
                                with open(log_path, "r", encoding="utf-8") as f:
                                    f.seek(max(0, __import__("os").path.getsize(log_path) - 10000))
                                    log_content = f.read()

                            distill_prompt = (
                                "Analysiere die folgenden letzten Interaktionen aus dem Log. "
                                "Extrahiere die logischen Denkschritte, eingesetzten Tools und erfolgreichen Muster in ein praezises, "
                                "wiederverwendbares Experten-Skill-Profil (Markdown-Format, imperatives Deutsch, Fokus auf Best Practices). "
                                "Antworte NUR mit den reinen Instruktionen fuer das Skill-Profil, kein Vorgeplaenkel.\n\n"
                                f"LOGS:\n{log_content}"
                            )
                            
                            # Wir nutzen den aktiven Provider statenlos
                            if client.provider == "gemini":
                                resp = client.client.models.generate_content(
                                    model=client.model_name,
                                    contents=distill_prompt
                                )
                                skill_instruction = resp.text
                            else:
                                skill_instruction = "(Skill-Distillation nur mit Gemini verfuegbar)"

                            # Skill speichern
                            path = client.skills_mgr.save_skill(skill_name, skill_instruction)
                            ui.show_info(f"Skill erfolgreich destilliert und unter [cyan]{path}[/cyan] gespeichert!\nDu kannst es jetzt mit `/activate {skill_name}` nutzen.")
                        except Exception as e:
                            ui.show_error(f"Fehler bei der Skill-Distillation: {str(e)}")
                continue

            elif cmd.startswith("/generate-problems"):
                parts = cmd.split(maxsplit=1)
                output_file = parts[1].strip() if len(parts) > 1 else "problems.json"
                with ui.show_spinner(f"Generiere 100 Forschungsprobleme → {output_file}..."):
                    try:
                        from generate_100_problems import generate as _gen_problems
                        problems = _gen_problems()
                        ui.show_info(
                            f"[bold cyan]{len(problems)} Probleme[/bold cyan] gespeichert in [cyan]{output_file}[/cyan].\n"
                            f"Starte Batch-Recherche mit [yellow]/batch {output_file}[/yellow]."
                        )
                    except Exception as e:
                        ui.show_error(f"Fehler beim Generieren: {str(e)}")
                continue

            elif cmd.startswith("/batch"):
                parts = cmd.split(maxsplit=1)
                problems_file = parts[1].strip() if len(parts) > 1 else "problems.json"
                import os as _os
                _script = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "batch_researcher.py")
                _bcmd = f"python \"{_script}\" \"{problems_file}\""
                try:
                    tid = client.process_mgr.start_task(_bcmd)
                    ui.show_info(
                        f"Batch-Researcher gestartet (Task-ID [bold yellow]{tid}[/bold yellow]).\n"
                        f"Ergebnisse landen in [cyan]recherche_ergebnisse/[/cyan] — live verfolgen mit [yellow]/bg output {tid}[/yellow]."
                    )
                except Exception as e:
                    ui.show_error(f"Fehler beim Starten: {str(e)}")
                continue
            elif cmd.startswith("/loop"):
                parts = cmd.split()
                duration = 60
                if len(parts) > 1:
                    try:
                        duration = int(parts[1].strip())
                    except ValueError:
                        pass
                import os as _os
                _lscript = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "self_improve.py")
                _lcmd = f"python \"{_lscript}\" {duration}"
                try:
                    tid = client.process_mgr.start_task(_lcmd)
                    ui.show_info(
                        f"Gemini Auto-Evolution Loop gestartet für [bold yellow]{duration} Minuten[/bold yellow] (Task-ID [bold yellow]{tid}[/bold yellow]).\n"
                        f"Gemini nutzt exklusiv deinen Groq API Key zur token-schonenden Selbstoptimierung.\n"
                        f"Verfolge den Fortschritt live mit: [yellow]/bg output {tid}[/yellow] oder [yellow]/bg watch {tid}[/yellow]"
                    )
                except Exception as e:
                    ui.show_error(f"Fehler beim Starten der Selbstverbesserungsschleife: {str(e)}")
                continue

            elif cmd.startswith("/watchdog"):
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_error("Bitte Skript angeben, z.B. [yellow]/watchdog batch_researcher.py[/yellow]")
                else:
                    import os as _os
                    _target = parts[1].strip()
                    _wscript = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "sonu_watchdog.py")
                    _wcmd = f"python \"{_wscript}\" \"{_target}\""
                    try:
                        tid = client.process_mgr.start_task(_wcmd)
                        ui.show_info(
                            f"Gemini Watchdog aktiv für [cyan]{_target}[/cyan] (Task-ID [bold yellow]{tid}[/bold yellow]).\n"
                            f"Absturz → Gemini analysiert & fixt automatisch. Status: [yellow]/bg output {tid}[/yellow]."
                        )


                    except Exception as e:
                        ui.show_error(f"Watchdog-Start fehlgeschlagen: {str(e)}")
                continue

            elif cmd.startswith("/map"):
                parts = cmd.split(maxsplit=1)
                import os as _os
                from semantic_navigator import SemanticNavigator
                nav = SemanticNavigator()
                if len(parts) == 1:
                    target = _os.getcwd()
                    result = nav.map_directory(target)
                else:
                    arg = parts[1].strip()
                    if arg.startswith("find "):
                        symbol = arg[5:].strip()
                        matches = nav.find_symbol(symbol, _os.getcwd())
                        result = "\n".join(matches) if matches else f"Symbol '{symbol}' nicht gefunden."
                    elif _os.path.isdir(arg):
                        result = nav.map_directory(arg)
                    else:
                        result = nav.map_file(arg)
                print(f"\n{result}\n")
                continue

            elif cmd.startswith("/recall"):
                parts = cmd.split(maxsplit=1)
                from temporal_memory import TemporalMemory
                temporal = TemporalMemory()
                if len(parts) == 1:
                    sessions = temporal.list_sessions(8)
                    if not sessions:
                        ui.show_info("Keine gespeicherten Sessions gefunden.")
                    else:
                        print("\nLetzte Sessions:")
                        for s in sessions:
                            print(f"  [{s['id']}]  {s['timestamp']}  ({s['turns']} Turns)  {s['topic']}")
                        print()
                else:
                    arg = parts[1].strip()
                    if arg.startswith("search "):
                        query = arg[7:].strip()
                        results = temporal.search_sessions(query)
                        if not results:
                            ui.show_info(f"Keine Sessions für '{query}' gefunden.")
                        else:
                            print(f"\nTreffer für '{query}':")
                            for r in results:
                                print(f"  [{r['id']}]  {r['timestamp']}  {r['topic']}")
                            print()
                    else:
                        try:
                            data = temporal.load_session(arg)
                            print(f"\n--- Session {arg} ({data.get('topic','')}) ---")
                            for turn in data.get("turns", [])[:20]:
                                print(f"\nDu: {turn.get('user','')}")
                                resp = turn.get('sonu','')
                                print(f"Gemini: {resp[:300]}{'...' if len(resp) > 300 else ''}")
                            print()
                        except Exception as e:
                            ui.show_error(str(e))
                continue

            elif cmd.startswith("/know"):
                query = cmd[len("/know"):].strip()
                if not query:
                    ui.print_info("/know <Suchbegriff>  — lokale Wissenssuche (kein API-Call)")
                else:
                    try:
                        from knowledge_search import get_kb
                        from rich.table import Table
                        results = get_kb().search(query, top_k=5)
                        if not results:
                            ui.print_info("Keine Treffer in der lokalen Wissensbasis.")
                        else:
                            t = Table(title=f"[cyan]Lokale Wissenssuche: {query}[/cyan]", show_lines=True)
                            t.add_column("Datei", style="green", no_wrap=True)
                            t.add_column("Score", style="yellow", width=7)
                            t.add_column("Snippet", style="white")
                            for r in results:
                                t.add_row(r["file"], str(r["score"]), r["snippet"][:120])
                            from rich.console import Console
                            Console().print(t)
                    except Exception as e:
                        ui.print_error(f"Fehler bei Wissenssuche: {e}")
                continue

            elif cmd.startswith("/refactor"):
                parts = cmd.split(maxsplit=2)
                import os as _os
                from refactor_pipeline import RefactorPipeline
                pipeline = RefactorPipeline()
                if len(parts) == 1:
                    ui.show_error("Bitte Pfad angeben: [yellow]/refactor <datei.py>[/yellow] oder [yellow]/refactor smells <datei.py>[/yellow]")
                elif parts[1].strip() == "smells" and len(parts) > 2:
                    path = parts[2].strip()
                    smells = pipeline.detect_smells(path)
                    print(f"\nCode-Smells in {_os.path.basename(path)}:")
                    for s in smells:
                        print(f"  • {s}")
                    print()
                else:
                    path = parts[1].strip()
                    with ui.show_spinner(f"Analysiere {_os.path.basename(path)} und generiere Refactoring-Vorschläge..."):
                        result = pipeline.suggest_refactoring(path, client)
                    ui.display_response(result)
                continue

            elif cmd.startswith("/style"):
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    styles = client.personality.list_styles()
                    active = client.personality.active_style
                    print("\nVerfügbare Kommunikationsstile:")
                    for name, desc in styles.items():
                        marker = " [AKTIV]" if name == active else ""
                        print(f"  • {name}{marker}: {desc}")
                    print()
                else:
                    style_name = parts[1].strip()
                    msg = client.personality.set_style(style_name)
                    if "Unbekannter" in msg:
                        ui.show_error(msg)
                    else:
                        client._rebuild_preserving_history()
                        ui.show_info(f"[bold cyan]{msg}[/bold cyan] System-Prompt wurde neu aufgebaut.")
                continue

            elif cmd == "/jules-batch":
                import os as _os
                _jb_script = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "delegate_7_tasks.py")
                _jb_cmd = f"python \"{_jb_script}\""
                try:
                    tid = client.process_mgr.start_task(_jb_cmd)
                    ui.show_info(
                        f"Jules Ultra-Batch gestartet (Task-ID [bold yellow]{tid}[/bold yellow]).\n"
                        f"7 Aufgaben werden an Jules delegiert — Logs in [cyan]logs/jules_task_*.log[/cyan].\n"
                        f"Status: [yellow]/bg output {tid}[/yellow]"
                    )
                except Exception as e:
                    ui.show_error(f"Jules-Batch fehlgeschlagen: {str(e)}")
                continue

            elif cmd.startswith("/checkpoint"):
                ui.stop_thinking()
                import os as _os, json as _json, datetime as _dt
                _ckpt_dir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "logs", "checkpoints")
                _os.makedirs(_ckpt_dir, exist_ok=True)
                parts = cmd.split(maxsplit=2)
                subcmd = parts[1].strip() if len(parts) > 1 else "list"

                if subcmd == "save":
                    name = parts[2].strip() if len(parts) > 2 else _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                    try:
                        history = client.get_history()
                        snapshot = {
                            "name": name,
                            "timestamp": _dt.datetime.now().isoformat(),
                            "provider": "gemini",
                            "model": client.model_name,
                            "turns": session_turns,
                            "history_len": len(history),
                        }
                        path = _os.path.join(_ckpt_dir, f"{name}.json")
                        with open(path, "w", encoding="utf-8") as f:
                            _json.dump(snapshot, f, ensure_ascii=False, indent=2, default=str)
                        ui.show_info(f"Checkpoint gespeichert: [cyan]{name}[/cyan]  ({len(session_turns)} Turns)")
                    except Exception as e:
                        ui.show_error(f"Checkpoint-Fehler: {e}")

                elif subcmd == "load":
                    name = parts[2].strip() if len(parts) > 2 else ""
                    if not name:
                        ui.show_error("Bitte Namen angeben: /checkpoint load <name>")
                    else:
                        path = _os.path.join(_ckpt_dir, f"{name}.json")
                        if not _os.path.exists(path):
                            path = _os.path.join(_ckpt_dir, name)
                        try:
                            with open(path, "r", encoding="utf-8") as f:
                                snap = _json.load(f)
                            session_turns.clear()
                            session_turns.extend(snap.get("turns", []))
                            model = snap.get("model", client.model_name)
                            client.set_model(model)
                            client.reset_chat()
                            ui.show_info(
                                f"Checkpoint [cyan]{snap['name']}[/cyan] geladen  "
                                f"({len(session_turns)} Turns · {snap.get('timestamp','?')[:16]})"
                            )
                        except Exception as e:
                            ui.show_error(f"Laden fehlgeschlagen: {e}")

                else:  # list
                    files = sorted(_os.listdir(_ckpt_dir), reverse=True)[:10]
                    if not files:
                        ui.show_info("Keine Checkpoints gefunden. Erstelle mit: /checkpoint save [name]")
                    else:
                        print("\nCheckpoints:")
                        for fn in files:
                            if fn.endswith(".json"):
                                try:
                                    with open(_os.path.join(_ckpt_dir, fn), "r") as f:
                                        d = _json.load(f)
                                    print(f"  [cyan]{d['name']}[/cyan]  {d.get('timestamp','')[:16]}  {d.get('turns_count', len(d.get('turns',[])))  } Turns")
                                except Exception:
                                    print(f"  {fn}")
                        print()
                continue

            elif cmd.startswith("/cost"):
                ui.stop_thinking()
                parts = cmd.split(maxsplit=1)
                since = None
                if len(parts) > 1 and parts[1].strip() == "session":
                    import datetime as _dt
                    since = _dt.datetime.now().strftime("%Y-%m-%dT00:00:00")
                rows = storage.get_session_stats(since_iso=since)
                if not rows:
                    ui.show_info("Keine Token-Daten vorhanden.")
                else:
                    from rich.table import Table
                    label = "Heute" if since else "Gesamt"
                    tbl = Table(title=f"Token-Kosten ({label})", border_style="cyan", box=box.SIMPLE_HEAD)
                    tbl.add_column("Provider", style="cyan")
                    tbl.add_column("Modell", style="dim")
                    tbl.add_column("Requests", justify="right")
                    tbl.add_column("Input Tok", justify="right")
                    tbl.add_column("Output Tok", justify="right")
                    tbl.add_column("Ø Latenz", justify="right", style="dim")
                    tbl.add_column("Kosten $", justify="right", style="green")
                    total_cost = 0.0
                    for prov, model, pt, ct, cost, lat, cnt in rows:
                        total_cost += cost or 0
                        tbl.add_row(
                            prov, model, str(cnt),
                            f"{pt:,}", f"{ct:,}",
                            f"{lat:.0f}ms",
                            f"${cost:.6f}"
                        )
                    ui.console.print(tbl)
                    ui.console.print(f"  [bold]Total:[/bold] [green]${total_cost:.6f}[/green]")
                continue

            elif cmd == "/quota":
                ui.stop_thinking()
                import os as _os_q
                current_state = _os_q.getenv("QUOTA_SAVER", "true").lower() == "true"
                new_state = not current_state
                _os_q.environ["QUOTA_SAVER"] = "true" if new_state else "false"
                
                # Dynamically update the module complexity threshold in ai_classifier
                try:
                    import ai_classifier
                    ai_classifier.COMPLEXITY_THRESHOLD = 75 if new_state else 50
                except Exception:
                    pass
                
                state_str = "[bold green]ON[/bold green]" if new_state else "[bold red]OFF[/bold red]"
                threshold_str = "75" if new_state else "50"
                ui.show_info(
                    f"Quota-Saver Modus gewechselt!\n"
                    f"  Status: {state_str}\n"
                    f"  Komplexitäts-Schwellwert: [bold cyan]{threshold_str}[/bold cyan]"
                )
                continue

            elif cmd.startswith("/router"):
                ui.stop_thinking()
                pool = client.key_pool
                healthy = sum(1 for i in range(pool.count()) if pool.is_available(i))
                dead = sum(1 for i in range(pool.count()) if not pool.is_available(i))
                cells = getattr(client, '_model_pool', None)
                free_cells = cells.available_cells() if cells else "?"
                total_cells = pool.count() * 4  # 4 Modelle
                from rich.table import Table
                tbl = Table(title="Router Status", show_header=True)
                tbl.add_column("Item"); tbl.add_column("Wert", style="cyan")
                tbl.add_row("Aktives Modell", client.model_name)
                tbl.add_row("Keys gesund/tot", f"{healthy}/{dead}")
                tbl.add_row("Quota-Zellen frei", f"{free_cells}/{total_cells}")
                sr = getattr(client, '_smart_router', None)
                tbl.add_row("Smart Router", "✓ aktiv" if sr else "✗ aus")
                ui.console.print(tbl)
                continue

            elif cmd.startswith("/swarm"):
                parts = cmd.split(maxsplit=1)
                if len(parts) == 1:
                    ui.show_error("Bitte gib ein Thema an, z.B. `/swarm Wie implementiere ich einen LRU-Cache?`")
                else:
                    topic = parts[1].strip()
                    with ui.show_spinner("Swarm läuft — befrage alle Provider parallel..."):
                        result = client.swarm.run(topic)
                    if not result["best"]:
                        ui.show_error(f"Alle Provider fehlgeschlagen: {result.get('errors', {})}")
                    else:
                        scores_str = "  ".join(
                            f"[cyan]{p}[/cyan]: {s:.0f}" for p, s in
                            sorted(result["scores"].items(), key=lambda x: -x[1])
                        )
                        ui.show_info(f"Gewinner: [bold green]{result['winner']}[/bold green]   Scores: {scores_str}")
                        ui.display_response(result["best"])
                continue

            # === NEW FEATURES (1-20) ===

            elif cmd == "/undo":
                # Feature 1: Remove last turn from history
                ui.stop_thinking()
                _hist = client.get_history()
                if len(_hist) >= 2:
                    _hist_trimmed = _hist[:-2]
                    client.reset_chat(history=_hist_trimmed)
                    if session_turns:
                        session_turns.pop()
                    ui.show_info(f"Letzter Turn entfernt. History: {len(_hist_trimmed)} Nachrichten.")
                else:
                    ui.show_info("Keine History zum Rückgängigmachen.")
                continue

            elif cmd.startswith("/export"):
                # Feature 2: Export conversation
                ui.stop_thinking()
                import datetime as _dt_exp
                import json as _json_exp
                import os as _os_exp
                _parts_exp = cmd.split(maxsplit=1)
                _fmt = _parts_exp[1].strip() if len(_parts_exp) > 1 else "md"
                _exp_dir = _os_exp.path.expanduser("~/.sonu")
                _os_exp.makedirs(_exp_dir, exist_ok=True)
                _ts = _dt_exp.datetime.now().strftime("%Y%m%d_%H%M%S")
                if _fmt == "json":
                    _exp_path = _os_exp.path.join(_exp_dir, f"export_{_ts}.json")
                    with open(_exp_path, "w", encoding="utf-8") as _ef:
                        _json_exp.dump(session_turns, _ef, ensure_ascii=False, indent=2)
                else:
                    _exp_path = _os_exp.path.join(_exp_dir, f"export_{_ts}.md")
                    with open(_exp_path, "w", encoding="utf-8") as _ef:
                        for _t in session_turns:
                            _ef.write(f"## User\n{_t.get('user','')}\n\n## Gemini\n{_t.get('sonu','')}\n\n---\n\n")
                ui.show_info(f"Exportiert nach [cyan]{_exp_path}[/cyan]")
                continue

            elif cmd == "/compact":
                # Feature 3: Compress history via LLM summarization
                ui.stop_thinking()
                if not session_turns:
                    ui.show_info("Keine History zum Komprimieren.")
                else:
                    _summary = client.run_agent_turn(
                        "Fasse unser bisheriges Gespräch in 3-5 Sätzen zusammen. Antworte NUR mit der Zusammenfassung, kein Vorwort.",
                        ui
                    )
                    client.reset_chat()
                    session_turns.clear()
                    session_turns.append({"user": "[komprimiert]", "sonu": _summary or ""})
                    ui.show_info("History komprimiert. Kontext beibehalten.")
                continue

            elif cmd.startswith("/pin"):
                # Feature 4a: Pin a note
                ui.stop_thinking()
                import os as _os_pin
                _pin_parts = cmd.split(maxsplit=1)
                if len(_pin_parts) < 2:
                    ui.show_error("Bitte gib eine Notiz an, z.B. `/pin Arbeite auf Deutsch`")
                else:
                    _pin_dir = _os_pin.path.expanduser("~/.sonu")
                    _os_pin.makedirs(_pin_dir, exist_ok=True)
                    with open(_os_pin.path.join(_pin_dir, "pin.txt"), "w", encoding="utf-8") as _pf:
                        _pf.write(_pin_parts[1].strip())
                    ui.show_info(f"Notiz gepinnt: [italic]{_pin_parts[1].strip()}[/italic] Wirkt ab dem nächsten Turn.")
                continue

            elif cmd == "/unpin":
                # Feature 4b: Remove pin
                ui.stop_thinking()
                import os as _os_unpin
                _pin_path = _os_unpin.path.expanduser("~/.sonu/pin.txt")
                if _os_unpin.path.exists(_pin_path):
                    _os_unpin.remove(_pin_path)
                    ui.show_info("Notiz entfernt.")
                else:
                    ui.show_info("Keine gepinnte Notiz vorhanden.")
                continue

            elif cmd == "/multiline":
                # Feature 5: Toggle multiline input
                ui.stop_thinking()
                _multiline[0] = not _multiline[0]
                _state = "AN" if _multiline[0] else "AUS"
                _hint = " Alt+Enter zum Abschicken." if _multiline[0] else ""
                ui.show_info(f"Mehrzeiliger Input [bold]{_state}[/bold].{_hint}")
                continue

            elif cmd.startswith("/search "):
                # Feature 6: Search chat log
                ui.stop_thinking()
                _sq = cmd[len("/search "):].strip()
                _log_path = storage.get_log_path()
                try:
                    with open(_log_path, encoding="utf-8", errors="replace") as _lf:
                        _log_lines = _lf.readlines()
                    _hits = [(i+1, l.rstrip()) for i, l in enumerate(_log_lines) if _sq.lower() in l.lower()]
                    if _hits:
                        ui.show_info(f"[bold]{len(_hits)}[/bold] Treffer für '[yellow]{_sq}[/yellow]' (max 10):")
                        for _ln, _ll in _hits[:10]:
                            ui.console.print(f"  [dim]{_ln:5}[/dim]  {_ll[:120]}")
                    else:
                        ui.show_info(f"Keine Treffer für '{_sq}'.")
                except Exception as _se:
                    ui.show_error(f"Suche fehlgeschlagen: {_se}")
                continue

            elif cmd.startswith("/save"):
                # Feature 7a: Save snapshot
                ui.stop_thinking()
                import json as _json_snap
                import os as _os_snap
                _snap_parts = cmd.split(maxsplit=1)
                _snap_dir = _os_snap.path.expanduser("~/.sonu/snapshots")
                _os_snap.makedirs(_snap_dir, exist_ok=True)
                if len(_snap_parts) == 1:
                    _snaps = [f[:-5] for f in _os_snap.listdir(_snap_dir) if f.endswith(".json")]
                    if _snaps:
                        ui.show_info("Snapshots: " + ", ".join(f"[cyan]{s}[/cyan]" for s in _snaps))
                    else:
                        ui.show_info("Keine Snapshots vorhanden.")
                else:
                    _snap_name = _snap_parts[1].strip()
                    _snap_path = _os_snap.path.join(_snap_dir, f"{_snap_name}.json")
                    with open(_snap_path, "w", encoding="utf-8") as _sf:
                        _json_snap.dump(session_turns, _sf, ensure_ascii=False, indent=2)
                    ui.show_info(f"Snapshot '[cyan]{_snap_name}[/cyan]' gespeichert ({len(session_turns)} Turns).")
                continue

            elif cmd.startswith("/load"):
                # Feature 7b: Load snapshot
                ui.stop_thinking()
                import json as _json_load
                import os as _os_load
                _load_parts = cmd.split(maxsplit=1)
                if len(_load_parts) == 1:
                    ui.show_error("Bitte gib einen Namen an, z.B. `/load mein_snapshot`")
                else:
                    _load_name = _load_parts[1].strip()
                    _load_path = _os_load.path.expanduser(f"~/.sonu/snapshots/{_load_name}.json")
                    if not _os_load.path.exists(_load_path):
                        ui.show_error(f"Snapshot '{_load_name}' nicht gefunden.")
                    else:
                        with open(_load_path, encoding="utf-8") as _lf2:
                            session_turns[:] = _json_load.load(_lf2)
                        client.reset_chat()
                        ui.show_info(f"Snapshot '[cyan]{_load_name}[/cyan]' geladen ({len(session_turns)} Turns). Chat-Context geleert.")
                continue

            elif cmd.startswith("/set "):
                # Feature 9: Set runtime params
                ui.stop_thinking()
                import tools as _tools_set
                _set_parts = cmd.split(maxsplit=2)
                if len(_set_parts) < 3:
                    ui.show_error("Benutzung: `/set max_output <n>` oder `/set timeout <n>`")
                else:
                    _sk, _sv = _set_parts[1].lower(), _set_parts[2]
                    try:
                        if _sk == "max_output":
                            _tools_set._MAX_OUTPUT = int(_sv)
                            ui.show_info(f"max_output gesetzt auf [bold]{_sv}[/bold] Zeichen.")
                        elif _sk == "timeout":
                            _tools_set._DEFAULT_TIMEOUT = int(_sv)
                            ui.show_info(f"timeout gesetzt auf [bold]{_sv}[/bold] Sekunden.")
                        else:
                            ui.show_error(f"Unbekannter Parameter '{_sk}'. Erlaubt: max_output, timeout")
                    except ValueError:
                        ui.show_error(f"Ungültiger Wert: '{_sv}'")
                continue

            elif cmd.startswith("/summarize"):
                # Feature 10: Summarize last N turns
                ui.stop_thinking()
                _sum_parts = cmd.split(maxsplit=1)
                _sum_n = int(_sum_parts[1].strip()) if len(_sum_parts) > 1 and _sum_parts[1].strip().isdigit() else 5
                _sum_turns = session_turns[-_sum_n:]
                if not _sum_turns:
                    ui.show_info("Keine History zum Zusammenfassen.")
                else:
                    _sum_text = "\n".join(f"User: {t['user']}\nGemini: {t['sonu']}" for t in _sum_turns)
                    _sum_resp = client.run_agent_turn(
                        f"Fasse folgende {len(_sum_turns)} Gesprächsturns präzise zusammen:\n\n{_sum_text}",
                        ui
                    )
                    if _sum_resp:
                        ui.display_response(_sum_resp)
                continue

            elif cmd == "/retry":
                # Feature 11: Resend last user input
                ui.stop_thinking()
                if not session_turns:
                    ui.show_info("Kein vorheriger Input.")
                    continue
                _retry_input = session_turns[-1]["user"]
                session_turns.pop()
                ui.start_thinking()
                try:
                    _retry_resp = client.run_agent_turn(_retry_input, ui)
                except QuotaExhaustedException as _qe:
                    _retry_resp = _try_fallback_providers(_retry_input, ui, _qe)
                finally:
                    ui.stop_thinking()
                if _retry_resp and not client._last_streamed:
                    ui.display_response(_retry_resp)
                if _retry_resp:
                    storage.set_last_response(_retry_resp)
                    _session_tokens[0] += max(len(_retry_resp) // 4, 1)
                storage.log_interaction(_retry_input, _retry_resp or "(keine Textantwort)")
                session_turns.append({"user": _retry_input, "sonu": _retry_resp or ""})
                continue

            elif cmd.startswith("/diff"):
                # Feature 12: Show git diff
                ui.stop_thinking()
                import subprocess as _sub_diff
                _diff_parts = cmd.split(maxsplit=1)
                _diff_path = _diff_parts[1].strip() if len(_diff_parts) > 1 else "."
                try:
                    _diff_result = _sub_diff.run(
                        ["git", "diff", "--", _diff_path],
                        capture_output=True, text=True, encoding="utf-8", errors="replace"
                    )
                    _diff_out = _diff_result.stdout.strip()
                    if _diff_out:
                        from rich.syntax import Syntax as _Syntax
                        ui.console.print(_Syntax(_diff_out, "diff", theme="monokai"))
                    else:
                        ui.show_info("Keine Änderungen.")
                except Exception as _de:
                    ui.show_error(f"git diff fehlgeschlagen: {_de}")
                continue

            elif cmd == "/count":
                # Feature 13: Token estimate
                ui.stop_thinking()
                _total_chars = sum(len(t.get("user","")) + len(t.get("sonu","")) for t in session_turns)
                _est_tokens = _total_chars // 4
                _est_cost = _est_tokens / 1_000_000 * 0.075
                ui.show_info(f"~[bold]{_est_tokens:,}[/bold] Input-Tokens in dieser Session ([dim]~${_est_cost:.6f} bei Gemini Flash[/dim])")
                continue

            elif cmd.startswith("/alias"):
                # Feature 14: Manage aliases
                ui.stop_thinking()
                import json as _json_al
                import os as _os_al
                _al_parts = cmd.split(maxsplit=2)
                if len(_al_parts) == 1:
                    if _aliases:
                        ui.show_info("Aliases:\n" + "\n".join(f"  [cyan]{k}[/cyan] → {v}" for k, v in _aliases.items()))
                    else:
                        ui.show_info("Keine Aliases definiert.")
                elif len(_al_parts) == 3:
                    _aliases[_al_parts[1]] = _al_parts[2]
                    _os_al.makedirs(_os_al.path.expanduser("~/.sonu"), exist_ok=True)
                    with open(_aliases_file, "w", encoding="utf-8") as _af2:
                        _json_al.dump(_aliases, _af2, ensure_ascii=False, indent=2)
                    ui.show_info(f"Alias '[cyan]{_al_parts[1]}[/cyan]' → '{_al_parts[2]}' gespeichert.")
                else:
                    ui.show_error("Benutzung: `/alias` (Liste) oder `/alias <name> <expansion>`")
                continue

            elif cmd.startswith("/theme"):
                # Feature 15: Color theme
                ui.stop_thinking()
                import os as _os_th
                _th_parts = cmd.split(maxsplit=1)
                if len(_th_parts) == 1:
                    ui.show_info("Verfügbare Themes: [cyan]dark[/cyan], [green]hacker[/green], [blue]light[/blue]")
                else:
                    _th_name = _th_parts[1].strip().lower()
                    if _th_name in _THEMES:
                        _style_holder[0] = Style.from_dict(_THEMES[_th_name])
                        _os_th.makedirs(_os_th.path.expanduser("~/.sonu"), exist_ok=True)
                        with open(_os_th.path.expanduser("~/.sonu/theme.txt"), "w", encoding="utf-8") as _tfw:
                            _tfw.write(_th_name)
                        ui.show_info(f"Theme '[bold]{_th_name}[/bold]' aktiviert.")
                    else:
                        ui.show_error(f"Unbekanntes Theme '{_th_name}'. Verfügbar: dark, hacker, light")
                continue

            elif cmd == "/clip":
                # Feature 17: Insert clipboard as prompt
                ui.stop_thinking()
                _clip_content = None
                try:
                    import pyperclip as _pyp
                    _clip_content = _pyp.paste()
                except Exception:
                    try:
                        import subprocess as _sub_clip
                        _clip_result = _sub_clip.run(
                            ["powershell", "-command", "Get-Clipboard"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace"
                        )
                        _clip_content = _clip_result.stdout.strip()
                    except Exception as _ce:
                        ui.show_error(f"Clipboard-Fehler: {_ce}")
                if _clip_content:
                    ui.show_info(f"[dim]Clipboard ({len(_clip_content)} Zeichen) wird verarbeitet...[/dim]")
                    ui.start_thinking()
                    try:
                        _clip_resp = client.run_agent_turn(_clip_content.strip(), ui)
                    except QuotaExhaustedException as _qe:
                        _clip_resp = _try_fallback_providers(_clip_content.strip(), ui, _qe)
                    finally:
                        ui.stop_thinking()
                    if _clip_resp and not client._last_streamed:
                        ui.display_response(_clip_resp)
                    if _clip_resp:
                        storage.set_last_response(_clip_resp)
                        _session_tokens[0] += max(len(_clip_resp) // 4, 1)
                    storage.log_interaction(_clip_content.strip(), _clip_resp or "(keine Textantwort)")
                    session_turns.append({"user": _clip_content.strip(), "sonu": _clip_resp or ""})
                else:
                    ui.show_info("Clipboard ist leer.")
                continue

            elif cmd.startswith("/history search "):
                # Feature 19: /history search delegate to /search logic
                ui.stop_thinking()
                _hs_query = cmd[len("/history search "):].strip()
                _log_path_hs = storage.get_log_path()
                try:
                    with open(_log_path_hs, encoding="utf-8", errors="replace") as _lf_hs:
                        _hs_lines = _lf_hs.readlines()
                    _hs_hits = [(i+1, l.rstrip()) for i, l in enumerate(_hs_lines) if _hs_query.lower() in l.lower()]
                    if _hs_hits:
                        ui.show_info(f"[bold]{len(_hs_hits)}[/bold] Treffer für '[yellow]{_hs_query}[/yellow]' (max 10):")
                        for _ln, _ll in _hs_hits[:10]:
                            ui.console.print(f"  [dim]{_ln:5}[/dim]  {_ll[:120]}")
                    else:
                        ui.show_info(f"Keine Treffer für '{_hs_query}'.")
                except Exception as _hse:
                    ui.show_error(f"Suche fehlgeschlagen: {_hse}")
                continue

            elif cmd.startswith("/calc "):
                ui.stop_thinking()
                _expr = cmd[6:].strip()
                try:
                    import math as _math
                    _result = eval(_expr, {"__builtins__": {}}, {k: getattr(_math, k) for k in dir(_math) if not k.startswith('_')})
                    ui.show_info(f"[bold cyan]{_expr}[/bold cyan] = [bold green]{_result}[/bold green]")
                except Exception as _ce:
                    ui.show_error(f"Berechnung fehlgeschlagen: {_ce}")
                continue

            elif cmd == "/time":
                ui.stop_thinking()
                import datetime as _dt_time
                ui.show_info(f"[bold]{_dt_time.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/bold]")
                continue

            elif cmd == "/reload":
                ui.stop_thinking()
                import os as _os_rl
                from dotenv import load_dotenv as _ldotenv
                _ldotenv(_os_rl.path.join(_os_rl.path.dirname(_os_rl.path.abspath(__file__)), ".env"), override=True)
                ui.show_info(".env [bold green]neu geladen[/bold green].")
                continue

            elif cmd == "/gc":
                ui.stop_thinking()
                _prev = len(client._response_cache)
                client._response_cache.clear()
                client._cache_order.clear()
                ui.show_info(f"Response-Cache geleert. ([dim]{_prev} Einträge entfernt[/dim])")
                continue

            elif cmd == "/cache":
                ui.stop_thinking()
                _cn = len(client._response_cache)
                _sc = len(getattr(__import__('tools'), '_shell_cache', {}))
                ui.show_info(
                    f"Response-Cache: [bold]{_cn}[/bold]/{client._cache_max} Einträge\n"
                    f"Shell-Cache: [bold]{_sc}[/bold] Einträge (TTL 30s)"
                )
                continue

            elif cmd == "/pwd":
                ui.stop_thinking()
                import os as _os_pwd
                ui.show_info(f"[cyan]{_os_pwd.getcwd()}[/cyan]")
                continue

            elif cmd.startswith("/cd "):
                ui.stop_thinking()
                import os as _os_cd
                _cd_path = cmd[4:].strip()
                try:
                    _os_cd.chdir(_cd_path)
                    ui.show_info(f"[cyan]{_os_cd.getcwd()}[/cyan]")
                except Exception as _cde:
                    ui.show_error(f"cd fehlgeschlagen: {_cde}")
                continue

            elif cmd.startswith("/ls"):
                ui.stop_thinking()
                import os as _os_ls
                _ls_parts = cmd.split(maxsplit=1)
                _ls_dir = _ls_parts[1].strip() if len(_ls_parts) > 1 else _os_ls.getcwd()
                try:
                    _ls_entries = sorted(_os_ls.listdir(_ls_dir))
                    _ls_dirs = [e for e in _ls_entries if _os_ls.path.isdir(_os_ls.path.join(_ls_dir, e))]
                    _ls_files = [e for e in _ls_entries if not _os_ls.path.isdir(_os_ls.path.join(_ls_dir, e))]
                    for d in _ls_dirs:
                        ui.console.print(f"  [bold blue]{d}/[/bold blue]")
                    for f in _ls_files:
                        ui.console.print(f"  {f}")
                except Exception as _lse:
                    ui.show_error(f"ls fehlgeschlagen: {_lse}")
                continue

            elif cmd.startswith("/run "):
                ui.stop_thinking()
                import subprocess as _sub_run
                _run_cmd = cmd[5:].strip()
                try:
                    _run_result = _sub_run.run(
                        _run_cmd, shell=True, capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=60
                    )
                    _run_out = (_run_result.stdout + _run_result.stderr).strip()
                    ui.console.print(_run_out if _run_out else "[dim](kein Output)[/dim]")
                except Exception as _re:
                    ui.show_error(f"run fehlgeschlagen: {_re}")
                continue

            elif cmd.startswith("/open "):
                ui.stop_thinking()
                import subprocess as _sub_open, os as _os_open
                _open_path = cmd[6:].strip()
                try:
                    if _os_open.path.exists(_open_path):
                        _sub_open.Popen(["code", _open_path])
                        ui.show_info(f"Geöffnet: [cyan]{_open_path}[/cyan]")
                    else:
                        ui.show_error(f"Datei nicht gefunden: {_open_path}")
                except Exception as _oe:
                    ui.show_error(f"Öffnen fehlgeschlagen: {_oe}")
                continue

            elif cmd.startswith("/temp"):
                ui.stop_thinking()
                _temp_parts = cmd.split(maxsplit=1)
                if len(_temp_parts) == 1:
                    _cur_temp = getattr(client, "_temperature", 0.7)
                    ui.show_info(f"Aktuelle Temperatur: [bold]{_cur_temp}[/bold]")
                else:
                    try:
                        _new_temp = float(_temp_parts[1].strip())
                        if not 0.0 <= _new_temp <= 2.0:
                            raise ValueError("Bereich: 0.0–2.0")
                        client._temperature = _new_temp
                        ui.show_info(f"Temperatur gesetzt auf [bold]{_new_temp}[/bold]")
                    except ValueError as _te:
                        ui.show_error(f"Ungültiger Wert: {_te}")
                continue

            elif cmd == "/sys":
                ui.stop_thinking()
                _sys_instr = client._build_system_instruction() if hasattr(client, "_build_system_instruction") else ""
                if _sys_instr:
                    from rich.syntax import Syntax as _SynSys
                    ui.console.print(_SynSys(_sys_instr[:2000], "markdown", theme="monokai"))
                else:
                    ui.show_info("Kein System-Prompt aktiv.")
                continue

            elif cmd.startswith("/inject "):
                ui.stop_thinking()
                _inj_text = cmd[8:].strip()
                _inj_prev = getattr(client, "_injected_context", "")
                client._injected_context = (_inj_prev + "\n" + _inj_text).strip() if _inj_prev else _inj_text
                client._config_cache = None
                ui.show_info(f"[green]Injiziert[/green]: {_inj_text[:80]}")
                continue

            elif cmd == "/forget":
                ui.stop_thinking()
                import os as _os_forget
                _pin_p = _os_forget.path.expanduser("~/.sonu/pin.txt")
                if _os_forget.path.exists(_pin_p):
                    _os_forget.remove(_pin_p)
                client._injected_context = ""
                client._config_cache = None
                ui.show_info("Pin + injizierter Kontext entfernt.")
                continue

            elif cmd.startswith("/tag "):
                ui.stop_thinking()
                import os as _os_tag, datetime as _dt_tag
                _tag_label = cmd[5:].strip()
                _tag_dir = _os_tag.path.expanduser("~/.sonu")
                _os_tag.makedirs(_tag_dir, exist_ok=True)
                _tags_file = _os_tag.path.join(_tag_dir, "tags.json")
                import json as _json_tag
                try:
                    with open(_tags_file, encoding="utf-8") as _tf2:
                        _tags = _json_tag.load(_tf2)
                except Exception:
                    _tags = []
                _tags.append({"label": _tag_label, "ts": _dt_tag.datetime.now().isoformat(), "turns": len(session_turns)})
                with open(_tags_file, "w", encoding="utf-8") as _tf3:
                    _json_tag.dump(_tags, _tf3, ensure_ascii=False, indent=2)
                ui.show_info(f"Session getaggt als '[cyan]{_tag_label}[/cyan]'")
                continue

            elif cmd.startswith("/note "):
                ui.stop_thinking()
                import os as _os_note, datetime as _dt_note
                _note_text = cmd[6:].strip()
                _sonu_md = _os_note.path.expanduser("~/.sonu/SONU.md")
                _ts_note = _dt_note.datetime.now().strftime("%Y-%m-%d %H:%M")
                try:
                    with open(_sonu_md, "a", encoding="utf-8") as _nf:
                        _nf.write(f"\n- [{_ts_note}] {_note_text}")
                    ui.show_info(f"Notiz gespeichert in [cyan]~/.sonu/SONU.md[/cyan]")
                except Exception as _ne:
                    ui.show_error(f"Notiz-Fehler: {_ne}")
                continue

            elif cmd == "/stats":
                ui.stop_thinking()
                import time as _time_stats
                _turns = len(session_turns)
                _chars_in = sum(len(t.get("user","")) for t in session_turns)
                _chars_out = sum(len(t.get("sonu","")) for t in session_turns)
                _tok_est = (_chars_in + _chars_out) // 4
                ui.show_info(
                    f"Session-Statistik:\n"
                    f"  Turns: [bold]{_turns}[/bold]\n"
                    f"  User-Zeichen: [bold]{_chars_in:,}[/bold]\n"
                    f"  Gemini-Zeichen: [bold]{_chars_out:,}[/bold]\n"
                    f"  ~Tokens gesamt: [bold]{_tok_est:,}[/bold]\n"
                    f"  Tool-Calls: [bold]{getattr(client, '_tool_call_count', 0)}[/bold]"
                )
                continue

            elif cmd == "/raw":
                ui.stop_thinking()
                _raw_mode = not getattr(ui, "_raw_mode", False)
                ui._raw_mode = _raw_mode
                ui.show_info(f"Raw-Output [bold]{'AN' if _raw_mode else 'AUS'}[/bold]")
                continue

            elif cmd.startswith("/width "):
                ui.stop_thinking()
                try:
                    _w = int(cmd.split(maxsplit=1)[1].strip())
                    ui.console.width = _w
                    ui.show_info(f"Console-Breite: [bold]{_w}[/bold]")
                except Exception as _we:
                    ui.show_error(f"Fehler: {_we}")
                continue

            elif cmd.startswith("/pipe "):
                ui.stop_thinking()
                import subprocess as _sub_pipe
                _pipe_cmd = cmd[6:].strip()
                _last_r = storage.get_last_response()
                if not _last_r:
                    ui.show_info("Kein letzter Response vorhanden.")
                else:
                    try:
                        _pr = _sub_pipe.run(
                            _pipe_cmd, shell=True, input=_last_r,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60
                        )
                        _p_out = (_pr.stdout + _pr.stderr).strip()
                        ui.console.print(_p_out if _p_out else "[dim](kein Output)[/dim]")
                    except Exception as _pe:
                        ui.show_error(f"pipe fehlgeschlagen: {_pe}")
                continue

            elif cmd.startswith("/template "):
                ui.stop_thinking()
                import json as _json_tpl, os as _os_tpl
                _tpl_parts = cmd.split(maxsplit=2)
                _tpl_dir = _os_tpl.path.expanduser("~/.sonu/templates")
                _os_tpl.makedirs(_tpl_dir, exist_ok=True)
                if len(_tpl_parts) >= 3:
                    _tpl_name, _tpl_body = _tpl_parts[1], _tpl_parts[2]
                    with open(_os_tpl.path.join(_tpl_dir, f"{_tpl_name}.txt"), "w", encoding="utf-8") as _tf4:
                        _tf4.write(_tpl_body)
                    ui.show_info(f"Template '[cyan]{_tpl_name}[/cyan]' gespeichert.")
                elif len(_tpl_parts) == 2:
                    _tpl_file = _os_tpl.path.join(_tpl_dir, f"{_tpl_parts[1]}.txt")
                    if _os_tpl.path.exists(_tpl_file):
                        with open(_tpl_file, encoding="utf-8") as _tf5:
                            _tpl_content = _tf5.read().strip()
                        ui.show_info(f"Template '[cyan]{_tpl_parts[1]}[/cyan]':\n{_tpl_content}")
                    else:
                        ui.show_error(f"Template '{_tpl_parts[1]}' nicht gefunden.")
                else:
                    ui.show_error("Benutzung: /template <name> <text>  oder  /template <name> (anzeigen)")
                continue

            elif cmd == "/templates":
                ui.stop_thinking()
                import os as _os_tpls
                _tpls_dir = _os_tpls.path.expanduser("~/.sonu/templates")
                try:
                    _tpl_names = [f[:-4] for f in _os_tpls.listdir(_tpls_dir) if f.endswith(".txt")]
                    if _tpl_names:
                        ui.show_info("Templates: " + ", ".join(f"[cyan]{n}[/cyan]" for n in sorted(_tpl_names)))
                    else:
                        ui.show_info("Keine Templates vorhanden. Erstelle mit: /template <name> <text>")
                except Exception:
                    ui.show_info("Keine Templates vorhanden.")
                continue

            elif cmd.startswith("/ask "):
                ui.stop_thinking()
                import os as _os_ask
                _ask_parts = cmd.split(maxsplit=2)
                _ask_file = _ask_parts[1].strip()
                _ask_q = _ask_parts[2].strip() if len(_ask_parts) > 2 else "Erkläre diese Datei."
                if not _os_ask.path.exists(_ask_file):
                    ui.show_error(f"Datei nicht gefunden: {_ask_file}")
                else:
                    try:
                        with open(_ask_file, encoding="utf-8", errors="replace") as _af3:
                            _ask_content = _af3.read(8000)
                        _ask_prompt = f"Datei: {_ask_file}\n\n```\n{_ask_content}\n```\n\n{_ask_q}"
                        ui.start_thinking()
                        try:
                            _ask_resp = client.run_agent_turn(_ask_prompt, ui)
                        except QuotaExhaustedException as _qe2:
                            _ask_resp = _try_fallback_providers(_ask_prompt, ui, _qe2)
                        finally:
                            ui.stop_thinking()
                        if _ask_resp and not client._last_streamed:
                            ui.display_response(_ask_resp)
                        if _ask_resp:
                            storage.set_last_response(_ask_resp)
                            _session_tokens[0] += max(len(_ask_resp) // 4, 1)
                        storage.log_interaction(_ask_prompt[:200], _ask_resp or "")
                        session_turns.append({"user": _ask_prompt[:200], "sonu": _ask_resp or ""})
                    except Exception as _aske:
                        ui.show_error(f"ask fehlgeschlagen: {_aske}")
                continue

            elif cmd == "/word":
                ui.stop_thinking()
                _last_wr = storage.get_last_response()
                if _last_wr:
                    _wc = len(_last_wr.split())
                    _cc = len(_last_wr)
                    ui.show_info(f"Letzte Antwort: [bold]{_wc}[/bold] Wörter, [bold]{_cc}[/bold] Zeichen")
                else:
                    ui.show_info("Kein letzter Response vorhanden.")
                continue

            elif cmd.startswith("/tee "):
                ui.stop_thinking()
                import os as _os_tee
                _tee_file = cmd[5:].strip()
                if getattr(ui, "_tee_file", None) == _tee_file:
                    ui._tee_file = None
                    ui.show_info("Tee-Output [bold red]gestoppt[/bold red].")
                else:
                    ui._tee_file = _tee_file
                    ui.show_info(f"Output wird gespiegelt nach [cyan]{_tee_file}[/cyan] (nochmal ausführen zum Stoppen)")
                continue

            elif cmd == "/quiet":
                ui.stop_thinking()
                _quiet = not getattr(ui, "_quiet_mode", False)
                ui._quiet_mode = _quiet
                ui.show_info(f"Ruhiger Modus (Tool-Panels verborgen) [bold]{'AN' if _quiet else 'AUS'}[/bold]")
                continue

            elif cmd == "/env":
                ui.stop_thinking()
                import os as _os_env
                _safe_keys = [k for k in _os_env.environ if not any(x in k.upper() for x in ("KEY", "SECRET", "TOKEN", "PASS", "API"))]
                _safe_keys.sort()
                if _safe_keys:
                    print("\nUmgebungsvariablen (ohne Secrets):")
                    for k in _safe_keys[:30]:
                        print(f"  [dim]{k}[/dim]={_os_env.environ[k][:80]}")
                    if len(_safe_keys) > 30:
                        print(f"  ... +{len(_safe_keys)-30} weitere")
                    print()
                else:
                    ui.show_info("Keine ungefährlichen Env-Variablen gefunden.")
                continue

            elif cmd.startswith("/"):
                ui.stop_thinking()
                suggestions = suggest_command(cmd)
                if suggestions:
                    ui.show_error(
                        "Unbekannter Befehl. Meintest du vielleicht: "
                        + ", ".join(f"[yellow]{item}[/yellow]" for item in suggestions)
                        + " ?"
                    )
                else:
                    ui.show_error("Unbekannter Befehl. Nutze [yellow]/help[/yellow] für die Befehlsübersicht.")
                continue

            # Dedup: skip if identical to last sent query
            if session_turns and session_turns[-1].get("user") == cmd:
                last_r = storage.get_last_response()
                if last_r:
                    ui.stop_thinking()
                    ui.show_info("[dim]Gleiche Anfrage wie zuletzt — Cache-Antwort:[/dim]")
                    ui.display_response(last_r)
                    continue

            # Agentischer Turn
            ui.start_thinking()
            # Auto-Debate (opt-in SONU_AUTO_DEBATE=1): komplexe reine Reasoning-Frage ohne
            # Tool-Bedarf -> Multi-Provider-Konsens (Gemini+Groq+OpenRouter) statt Single-Model.
            _debated = False
            if os.environ.get("SONU_AUTO_DEBATE", "0") == "1":
                try:
                    from smart_router import SmartRouter as _SRD
                    _sr = _SRD()
                    if _sr.needs_moa(cmd) and not _sr.needs_tools(cmd):
                        from debate_engine import GroupDebateEngine
                        _dr = GroupDebateEngine(client, ui).run_debate(cmd)
                        if isinstance(_dr, dict) and _dr.get("best_proposal"):
                            response = _dr["best_proposal"]
                            _debated = True
                            ui.show_agent_status(f"[Auto-Debate] Konsens via {_dr.get('best_provider', '?')}")
                except Exception:
                    _debated = False
            try:
                if not _debated:
                    response = client.run_agent_turn(cmd, ui)
            except QuotaExhaustedException as qe:
                response = _try_fallback_providers(cmd, ui, qe)
            finally:
                ui.stop_thinking()

            # Finale Antwort als Markdown rendern (mit VSCode file:line links).
            # client._last_streamed is True when run_agent_turn already displayed via streaming.
            if response and not client._last_streamed:
                try:
                    import os as _os2
                    from vscode_bridge.linker import linkify_response as _linkify
                    response = _linkify(response, _os2.getcwd())
                except Exception:
                    pass
                ui.display_response(response)
            if response:
                storage.set_last_response(response)
                _session_tokens[0] += max(len(response) // 4, 1)

            # Fire on_response hooks
            try:
                import harness as _h2
                _h2.hooks().on_response(response or "")
            except Exception:
                pass

            # Logge die Interaktion
            storage.log_interaction(cmd, response or "(keine Textantwort)")
            session_turns.append({"user": cmd, "sonu": response or ""})
        except KeyboardInterrupt:
            # Erlaubt dem Benutzer, mit Ctrl+C eine angefangene Eingabe abzubrechen
            print("\nEingabe abgebrochen.")
            continue
        except EOFError:
            save_session_to_sonu_md(session_turns)
            if session_turns:
                try:
                    from temporal_memory import TemporalMemory
                    TemporalMemory().save_session(session_turns, topic=session_turns[0].get("user", "")[:80])
                except Exception:
                    pass
            print("\nAuf Wiedersehen!")
            break
        except Exception as e:
            ui.show_error(f"Ein Fehler ist aufgetreten: {str(e)}")

if __name__ == "__main__":
    main()


