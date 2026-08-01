"""Agent-Werkzeuge fuer Sonu CLI: Die volle Power von Gemini CLI + Sonu Custom Addons.

Jedes Tool gibt einen String zurueck (Erfolg ODER lesbare Fehlermeldung).
Read-only-Tools sind als sicher markiert; schreibende/ausfuehrende Tools verlangen
eine Bestaetigung (ausser im YOLO-Modus).
"""

import os
import subprocess
import glob
import re
import time
import concurrent.futures
import json
from pathlib import Path

class LazyTypesProxy:
    def __getattr__(self, name):
        from google.genai import types
        return getattr(types, name)
types = LazyTypesProxy()

_MAX_OUTPUT = 6000
_DEFAULT_TIMEOUT = 120

# run_shell result cache: cmd_hash -> (timestamp, result)
_shell_cache: dict = {}
_SHELL_CACHE_TTL = 30  # seconds

_SENSITIVE_DIR_NAMES = frozenset({
    ".ssh",
    ".aws",
    ".azure",
    ".gnupg",
    ".kube",
    ".docker",
    ".terraform.d",
    ".pulumi",
    ".cargo",
    ".m2",
    ".gradle",
    ".nuget",
    ".sonu",
    ".codex",
    ".claude",
    ".gemini",
    ".git",
})
_SENSITIVE_FILE_NAMES = frozenset({
    ".env",
    ".envrc",
    ".gemini_keys",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "_netrc",
    ".dockercfg",
    ".git-credentials",
    ".gitconfig",
    ".htpasswd",
    ".vault-token",
    "auth.json",
    "credentials",
    "credentials.json",
    "credentials.tfrc.json",
    "application_default_credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "pip.conf",
    "pip.ini",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
})
_SENSITIVE_PATH_SEQUENCES = (
    (".config", "gh"),
    (".config", "gcloud"),
    (".config", "hub"),
    (".config", "op"),
    (".config", "pypoetry"),
    (".config", "rclone"),
    (".config", "sentry"),
    (".config", "stripe"),
    (".local", "share", "keyrings"),
)
_SENSITIVE_EXTENSIONS = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".ovpn")


def _contains_path_sequence(parts: tuple[str, ...], sequence: tuple[str, ...]) -> bool:
    width = len(sequence)
    return any(parts[index:index + width] == sequence for index in range(len(parts) - width + 1))


def _is_delegated_job() -> bool:
    return (
        os.environ.get("SONU_DELEGATED_JOB") == "1"
        or bool(os.environ.get("SONU_DELEGATED_ALLOWED_TOOLS", "").strip())
        or bool(os.environ.get("SONU_DELEGATED_WRITE_ROOTS", "").strip())
        or bool(os.environ.get("SONU_DELEGATED_READ_ROOTS", "").strip())
    )


def _configured_roots(env_name: str, *, default_cwd: bool) -> list[Path]:
    raw = os.environ.get(env_name, "").strip()
    roots = [
        Path(value).expanduser().resolve()
        for value in (raw.split(os.pathsep) if raw else [])
        if value.strip()
    ]
    if default_cwd and not roots:
        roots.append(Path.cwd().resolve())
    return roots


def _resolve_model_path(value) -> Path:
    candidate = Path(str(value or ".")).expanduser()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    return candidate.resolve(strict=False)


def _is_sensitive_path(path: Path) -> bool:
    ordered_parts = tuple(part.lower() for part in path.parts)
    lowered_parts = set(ordered_parts)
    name = path.name.lower()
    # On Windows, a colon inside the final component addresses an NTFS
    # alternate data stream (for example safe.txt:secret).
    if os.name == "nt" and ":" in name:
        return True
    if lowered_parts & _SENSITIVE_DIR_NAMES:
        return True
    if any(_contains_path_sequence(ordered_parts, sequence) for sequence in _SENSITIVE_PATH_SEQUENCES):
        return True
    if name == ".env.example":
        return False
    if name.endswith(".json") and name.startswith(("client_secret_", "service-account-", "service_account_")):
        return True
    return (
        name in _SENSITIVE_FILE_NAMES
        or name.startswith(".env.")
        or name.endswith(_SENSITIVE_EXTENSIONS)
    )


def _ripgrep_sensitive_excludes() -> list[str]:
    """Build ripgrep globs mirroring the path classifier for recursive scans."""
    patterns = [f"!**/{name}/**" for name in sorted(_SENSITIVE_DIR_NAMES)]
    patterns.extend(f"!**/{name}" for name in sorted(_SENSITIVE_FILE_NAMES))
    patterns.extend(f"!**/*{extension}" for extension in _SENSITIVE_EXTENSIONS)
    patterns.extend([
        "!**/.env.*",
        "!**/client_secret_*.json",
        "!**/service-account-*.json",
        "!**/service_account_*.json",
    ])
    for sequence in _SENSITIVE_PATH_SEQUENCES:
        patterns.append(f"!**/{'/'.join(sequence)}/**")
    args = []
    for pattern in patterns:
        args.extend(("--glob", pattern))
    return args


def _path_access_error(value, *, write: bool) -> str | None:
    path = _resolve_model_path(value)
    if _is_sensitive_path(path):
        return f"FEHLER [type=sensitive_path]: Zugriff auf geschuetzten Pfad verweigert: {path.name}"

    if _is_delegated_job() and write:
        roots = _configured_roots("SONU_DELEGATED_WRITE_ROOTS", default_cwd=False)
    elif _is_delegated_job():
        roots = _configured_roots("SONU_DELEGATED_READ_ROOTS", default_cwd=True)
    else:
        roots = _configured_roots("SONU_WORKSPACE_ROOTS", default_cwd=True)

    if not any(path == root or root in path.parents for root in roots):
        scope = "delegated_scope" if _is_delegated_job() else "workspace_scope"
        return f"FEHLER [type={scope}]: Pfad liegt ausserhalb des freigegebenen Workspace: {path}"
    return None

def _truncate(text: str) -> str:
    if len(text) > _MAX_OUTPUT:
        return text[:_MAX_OUTPUT] + f"\n\n[... gekuerzt, {len(text) - _MAX_OUTPUT} Zeichen weggelassen ...]"
    return text

import re as _re_ansi
_ANSI_RE = _re_ansi.compile(r'\x1b\[[0-9;]*[mGKHF]')

def _clean_output(text: str) -> str:
    """Strip ANSI codes and collapse blank lines — reduces LLM token cost."""
    text = _ANSI_RE.sub('', text)
    # Collapse 3+ consecutive blank lines to 1
    text = _re_ansi.sub(r'\n{3,}', '\n\n', text)
    return text.strip()

# --- DATEI OPERATIONEN ---

def read_file(path: str, start_line: int = None, end_line: int = None) -> str:
    """Liest den Inhalt einer Textdatei. Unterstuetzt chirurgische Reads."""
    access_error = _path_access_error(path, write=False)
    if access_error:
        return access_error
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if start_line is not None or end_line is not None:
                lines = f.readlines()
                start = (start_line - 1) if start_line else 0
                end = end_line if end_line else len(lines)
                content = "".join(lines[start:end])
                return _truncate(content) if content else "(Kein Inhalt im Bereich)"
            content = f.read()
        return _truncate(content) if content else "(Datei leer)"
    except Exception as e:
        return f"FEHLER beim Lesen von '{path}': {e}"

def list_dir(path: str = ".") -> str:
    """Listet Dateien und Verzeichnisse auf."""
    try:
        path = path or "."
        entries = sorted(os.listdir(path))
        lines = []
        for name in entries:
            full = os.path.join(path, name)
            marker = "[DIR] " if os.path.isdir(full) else "      "
            lines.append(f"{marker}{name}")
        return _truncate("\n".join(lines))
    except Exception as e:
        return f"FEHLER: {e}"

def glob_files(pattern: str, path: str = ".") -> str:
    """Findet Dateien via Glob-Pattern (z.B. '**/*.py')."""
    try:
        path = path or "."
        files = glob.glob(os.path.join(path, pattern), recursive=True)
        if not files: return "Keine Treffer."
        files.sort(key=lambda x: os.path.getmtime(x) if os.path.isfile(x) else 0, reverse=True)
        return _truncate("\n".join(files[:100]))
    except Exception as e:
        return f"FEHLER: {e}"

def grep_search(pattern: str, path: str = ".", context: int = 0) -> str:
    """Sucht Regex in Dateien mit Kontextzeilen. Nutzt ripgrep wenn verfügbar (10-50x schneller)."""
    # Try ripgrep first
    try:
        rg_args = ["rg", "--line-number", "--no-heading", "--color=never", "--max-count=200"]
        rg_args.extend(_ripgrep_sensitive_excludes())
        if context > 0:
            rg_args += ["-C", str(context)]
        rg_args += [pattern, path]
        result = subprocess.run(rg_args, capture_output=True, text=True, timeout=30)
        if result.returncode in (0, 1):  # 0=matches, 1=no matches
            out = result.stdout.strip()
            return _truncate(out) if out else "Keine Treffer."
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass  # rg not available, fall through to Python impl

    # Python fallback
    matches = []
    try: regex = re.compile(pattern, re.IGNORECASE)
    except re.error as e: return f"Ungueltiger Regex: {e}"

    skip = {".git", "__pycache__", "node_modules", "venv"}
    try:
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in skip]
            for fname in files:
                fpath = os.path.join(root, fname)
                if _path_access_error(fpath, write=False):
                    continue
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        lines = f.readlines()
                        for i, line in enumerate(lines):
                            if regex.search(line):
                                s, e = max(0, i-context), min(len(lines), i+context+1)
                                match_block = [f"{j+1:4}: {'>> ' if j==i else '   '}{lines[j].strip()[:200]}" for j in range(s, e)]
                                matches.append(f"--- {fpath} ---\n" + "\n".join(match_block))
                                if len(matches) >= 50: return _truncate("\n\n".join(matches) + "\n[Limit erreicht]")
                except: continue
        return _truncate("\n\n".join(matches)) if matches else "Keine Treffer."
    except Exception as e: return f"FEHLER: {e}"

def view_ast_skeleton(path: str) -> str:
    """Extrahiert ein AST-Skelett einer Python-Datei (Klassen und Funktionssignaturen)."""
    try:
        import ast
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        tree = ast.parse(content, filename=path)
        skeleton = []
        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.ClassDef):
                skeleton.append(f"class {node.name}:")
                for subnode in node.body:
                    if isinstance(subnode, ast.FunctionDef):
                        args = [a.arg for a in subnode.args.args]
                        skeleton.append(f"    def {subnode.name}({', '.join(args)}):")
                    elif isinstance(subnode, ast.AsyncFunctionDef):
                        args = [a.arg for a in subnode.args.args]
                        skeleton.append(f"    async def {subnode.name}({', '.join(args)}):")
            elif isinstance(node, ast.FunctionDef):
                args = [a.arg for a in node.args.args]
                skeleton.append(f"def {node.name}({', '.join(args)}):")
            elif isinstance(node, ast.AsyncFunctionDef):
                args = [a.arg for a in node.args.args]
                skeleton.append(f"async def {node.name}({', '.join(args)}):")
        return "\n".join(skeleton) if skeleton else "(Keine Klassen oder Funktionen gefunden)"
    except Exception as e:
        return f"FEHLER bei AST-Extraktion: {e}"

def batch_grep_search(path: str, queries: str) -> str:
    """Führt mehrere Grep-Suchen gleichzeitig aus. queries: JSON-Liste oder kommaseparierte Strings."""
    try:
        q_list = json.loads(queries)
        if not isinstance(q_list, list):
            q_list = [str(q_list)]
    except:
        q_list = [q.strip() for q in queries.split(",") if q.strip()]
    
    if not q_list:
        return "Keine Suchbegriffe angegeben."
        
    results = []
    for q in q_list:
        res = grep_search(q, path)
        results.append(f"SEARCH: {q}\n{res}")
    return "\n" + "\n\n".join(results)

def _show_diff(old_lines: list, new_lines: list, path: str) -> str:
    """Gibt einen farbigen unified diff als String zurück."""
    import difflib
    diff = list(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{path}", tofile=f"b/{path}", lineterm=""))
    if not diff:
        return ""
    lines = []
    for line in diff[:80]:  # max 80 Zeilen zeigen
        if line.startswith("+++") or line.startswith("---"):
            lines.append(f"\033[1m{line}\033[0m")
        elif line.startswith("+"):
            lines.append(f"\033[32m{line}\033[0m")
        elif line.startswith("-"):
            lines.append(f"\033[31m{line}\033[0m")
        elif line.startswith("@@"):
            lines.append(f"\033[36m{line}\033[0m")
        else:
            lines.append(line)
    if len(diff) > 80:
        lines.append(f"\033[33m... +{len(diff)-80} weitere Zeilen ...\033[0m")
    return "\n".join(lines)


def _confirm_edit(path: str, diff_str: str) -> bool:
    """Zeigt Diff und fragt nach Bestätigung. Gibt True zurück bei yolo oder y/j."""
    import __main__
    ui = getattr(__main__, "ui", None)
    if ui and getattr(ui, "yolo", False):
        return True
    print(f"\n\033[1mDiff für {path}:\033[0m")
    print(diff_str)
    try:
        ans = input("\n  Apply? [y/N]: ").strip().lower()
        return ans in ("y", "yes", "j", "ja")
    except (EOFError, KeyboardInterrupt):
        return False


def write_file(path: str, content: str) -> str:
    """Schreibt/Ueberschreibt eine Datei. Zeigt Diff und fragt nach Bestätigung."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        old_lines = []
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    old_lines = f.readlines()
            except Exception:
                pass
        new_lines = content.splitlines(keepends=True)
        diff_str = _show_diff(old_lines, new_lines, path)
        if diff_str:
            if not _confirm_edit(path, diff_str):
                return "ABGEBROCHEN: Nutzer hat Änderung abgelehnt."
        with open(path, "w", encoding="utf-8") as f: f.write(content)
        return f"OK: {len(content)} Bytes geschrieben."
    except Exception as e: return f"FEHLER: {e}"

def _fuzzy_replace_block(content, old_string, new_string):
    """Whitespace-toleranter Block-Ersatz als Fallback fuer den exakten Match.
    Vergleicht zeilenweise nach .strip() und ersetzt NUR bei EINDEUTIGEM Treffer.
    Gibt (new_content, info) oder (None, grund). Aendert nichts ausserhalb des Blocks.
    """
    needle = old_string.splitlines()
    if not needle:
        return None, "leerer old_string"
    clines = content.splitlines(keepends=True)
    target = [l.strip() for l in needle]
    norm = [l.rstrip("\r\n").strip() for l in clines]
    n = len(target)
    hits = [i for i in range(len(clines) - n + 1) if norm[i:i + n] == target]
    if not hits:
        return None, "kein fuzzy-Treffer"
    if len(hits) > 1:
        return None, f"{len(hits)} fuzzy-Treffer (mehrdeutig)"
    i = hits[0]
    last = clines[i + n - 1]
    trail = "\r\n" if last.endswith("\r\n") else ("\n" if last.endswith("\n") else "")
    repl = new_string
    if trail and not repl.endswith(("\n", "\r\n")):
        repl += trail
    new_content = "".join(clines[:i] + [repl] + clines[i + n:])
    return new_content, f"fuzzy Z.{i + 1}-{i + n}"


def replace(path: str, old_string: str, new_string: str) -> str:
    """Ersetzt Textstelle chirurgisch. Zeigt Diff und fragt nach Bestätigung."""
    try:
        with open(path, "r", encoding="utf-8") as f: content = f.read()
    except Exception as e: return f"FEHLER beim Lesen: {e}"

    count = content.count(old_string)
    if count > 1: return f"FEHLER: {count} Treffer. Sei praeziser."
    if count == 1:
        new_content = content.replace(old_string, new_string)
        _mode = "exakt"
    else:
        # Exakt-Miss -> Whitespace-toleranter Fuzzy-Fallback (nur bei eindeutigem Treffer)
        new_content, _info = _fuzzy_replace_block(content, old_string, new_string)
        if new_content is None:
            return ("FEHLER [type=no_match tool=replace]: 'old_string' nicht gefunden "
                    f"({_info}).\nHINWEIS: Kopiere den Zielblock exakt aus read_file (inkl. "
                    "Einrueckung) oder grenze ihn auf wenige eindeutige Zeilen ein.")
        _mode = _info
    old_lines = content.splitlines(keepends=True)
    new_lines = new_content.splitlines(keepends=True)
    diff_str = _show_diff(old_lines, new_lines, path)
    if diff_str:
        if not _confirm_edit(path, diff_str):
            return "ABGEBROCHEN: Nutzer hat Änderung abgelehnt."
    try:
        with open(path, "w", encoding="utf-8") as f: f.write(new_content)
        return f"OK: 1 Stelle ersetzt ({_mode})."
    except Exception as e: return f"FEHLER beim Schreiben: {e}"

# --- SYSTEM & TOOLS ---

def run_shell(command: str, stream: bool = False, timeout: int = None) -> str:
    """Fuehrt PowerShell-Befehl aus. stream=True gibt Output live im Terminal aus. timeout in Sekunden (default 600)."""
    if timeout is None:
        timeout = _DEFAULT_TIMEOUT
    _cmd_hash = hash(command)
    _now = time.time()
    if _cmd_hash in _shell_cache:
        _ts, _cached_r = _shell_cache[_cmd_hash]
        if _now - _ts < _SHELL_CACHE_TTL:
            return _cached_r
    _rs_start = time.time()
    try:
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", command],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace"
        )
        lines = []
        if stream:
            import sys
            for line in proc.stdout:
                print(line, end="", flush=True)
                lines.append(line)
            proc.wait(timeout=timeout)
        else:
            try:
                out, _ = proc.communicate(timeout=timeout)
                lines = [out]
            except subprocess.TimeoutExpired:
                proc.kill()
                return f"FEHLER: Timeout nach {timeout}s"
        full = "".join(lines).strip()
        _rs_elapsed = time.time() - _rs_start
        result = f"[exit {proc.returncode}]\n{full or '(kein Output)'}\n[Elapsed: {_rs_elapsed:.1f}s]"
        _cleaned = _truncate(_clean_output(result))
        _shell_cache[_cmd_hash] = (time.time(), _cleaned)
        return _cleaned
    except Exception as e:
        return f"FEHLER: {e}"

# --- WEB & SUCHE ---

def _public_http_url_error(url: str) -> str | None:
    """Reject non-HTTP and non-public destinations before a model-controlled fetch."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(str(url))
    except Exception:
        return "ungueltige URL"
    if parsed.scheme.lower() not in {"http", "https"}:
        return "nur http/https ist erlaubt"
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        return "Host fehlt oder URL enthaelt Zugangsdaten"
    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
        }
    except (OSError, ValueError):
        return "Host konnte nicht sicher aufgeloest werden"
    if not addresses:
        return "Host lieferte keine Adresse"
    for address in addresses:
        try:
            if not ipaddress.ip_address(address).is_global:
                return "private, lokale oder reservierte Ziele sind gesperrt"
        except ValueError:
            return "ungueltige Zieladresse"
    return None


def web_fetch(url: str) -> str:
    """Ruft eine Webseite ab und extrahiert den Text."""
    import requests
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin
    try:
        current_url = str(url)
        headers = {'User-Agent': 'Mozilla/5.0'}
        for _ in range(6):
            validation_error = _public_http_url_error(current_url)
            if validation_error:
                return f"FEHLER [type=unsafe_url]: {validation_error}"
            r = requests.get(
                current_url,
                headers=headers,
                timeout=(5, 15),
                allow_redirects=False,
                stream=True,
            )
            if r.is_redirect or r.is_permanent_redirect:
                location = r.headers.get("location")
                r.close()
                if not location:
                    return "FEHLER [type=unsafe_url]: Redirect ohne Ziel"
                current_url = urljoin(current_url, location)
                continue
            break
        else:
            return "FEHLER [type=unsafe_url]: Zu viele Redirects"
        r.raise_for_status()
        content_length = r.headers.get("content-length")
        if content_length and int(content_length) > 2_000_000:
            r.close()
            return "FEHLER [type=response_too_large]: Antwort groesser als 2 MB"
        payload = bytearray()
        for chunk in r.iter_content(chunk_size=65536):
            payload.extend(chunk)
            if len(payload) > 2_000_000:
                r.close()
                return "FEHLER [type=response_too_large]: Antwort groesser als 2 MB"
        encoding = r.encoding or "utf-8"
        r.close()
        soup = BeautifulSoup(payload.decode(encoding, errors="replace"), 'html.parser')
        for s in soup(["script", "style"]): s.decompose()
        text = soup.get_text(separator=' ', strip=True)
        return _truncate(text)
    except Exception as e: return f"FEHLER beim Web-Fetch: {e}"

def google_search(query: str) -> str:
    """Sucht im Web via DuckDuckGo (Gemini CLI Ersatz) mit robustem Wikipedia Fallback."""
    from duckduckgo_search import DDGS
    results = []
    try:
        with DDGS() as ddgs:
            results = [f"{r['title']}: {r['body']} ({r['href']})" for r in ddgs.text(query, max_results=5)]
        
        # Filtere offensichtliche Captcha/Blocker-Ergebnisse von DuckDuckGo aus
        valid_results = []
        for r in results:
            # We check for specific automated traffic block phrases rather than just "bot"
            # Avoiding generic "bot" check to allow strings like "robotics" or "robot"
            blocked_phrases = ["automated traffic", "unusual traffic", "captcha", "bot detection", "access denied", "blocked"]
            if "Microsoft Support" not in r and not any(phrase in r.lower() for phrase in blocked_phrases):
                valid_results.append(r)
        
        if valid_results:
            return "\n\n".join(valid_results)
    except Exception:
        pass

    # Fallback auf Wikipedia
    try:
        import requests
        import re
        headers = {"User-Agent": "AstroResearch/2.0 (https://github.com/Dtunder; thunderdonnrr@gmail.com)"}
        
        # Bereinige die Query für Wikipedia (entferne komplexe Operatoren)
        clean_query = re.sub(r'\b(AND|OR|NOT)\b', '', query, flags=re.IGNORECASE)
        clean_query = re.sub(r'["\']', '', clean_query)
        clean_query = ' '.join(clean_query.split())
        
        # 1. Suche in englischer Wikipedia
        url = "https://en.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "list": "search",
            "srsearch": clean_query,
            "format": "json",
            "srlimit": 5
        }
        r = requests.get(url, params=params, headers=headers, timeout=8)
        wiki_items = []
        if r.status_code == 200:
            data = r.json()
            search_results = data.get("query", {}).get("search", [])
            for item in search_results:
                title = item.get("title")
                snippet = item.get("snippet")
                clean_snippet = re.sub(r'<[^>]+>', '', snippet)
                page_id = item.get("pageid")
                href = f"https://en.wikipedia.org/?curid={page_id}"
                wiki_items.append(f"{title}: {clean_snippet} ({href})")
        
        # 2. Suche in deutscher Wikipedia falls englische Ergebnisse spärlich sind
        if len(wiki_items) < 3:
            url_de = "https://de.wikipedia.org/w/api.php"
            r_de = requests.get(url_de, params=params, headers=headers, timeout=8)
            if r_de.status_code == 200:
                data_de = r_de.json()
                search_results_de = data_de.get("query", {}).get("search", [])
                for item in search_results_de:
                    title = item.get("title")
                    snippet = item.get("snippet")
                    clean_snippet = re.sub(r'<[^>]+>', '', snippet)
                    page_id = item.get("pageid")
                    href = f"https://de.wikipedia.org/?curid={page_id}"
                    wiki_items.append(f"{title} (DE): {clean_snippet} ({href})")
                    
        if wiki_items:
            return "[Wikipedia Fallback-Ergebnisse]\n\n" + "\n\n".join(wiki_items)
            
    except Exception as e:
        return f"FEHLER bei Suche und Wikipedia-Fallback: {e}"
        
    return "Keine Ergebnisse."

# --- ORCHESTRIERUNG ---

def update_topic(title: str, summary: str, strategic_intent: str = None) -> str:
    """Aktualisiert Kapitel-Status im UI."""
    try:
        import __main__
        if hasattr(__main__, 'ui'):
            __main__.ui.show_topic(title, summary, strategic_intent)
            return "Topic aktualisiert."
    except: pass
    return "OK"

def read_many_files(include: list, exclude: list = None, recursive: bool = True) -> str:
    """Liest mehrere Dateien via Glob-Pattern und gibt alle Inhalte konkateniert zurück.
    Portiert von Gemini CLI ReadManyFilesTool."""
    import fnmatch
    exclude = exclude or []
    DEFAULT_EXCLUDES = ["node_modules/**", ".git/**", "__pycache__/**", "*.pyc", "dist/**", "build/**", ".venv/**"]
    all_excludes = DEFAULT_EXCLUDES + exclude
    cwd = os.getcwd()
    matched = set()
    for pattern in include:
        try:
            found = glob.glob(os.path.join(cwd, pattern), recursive=recursive)
            for f in found:
                if os.path.isfile(f):
                    rel = os.path.relpath(f, cwd).replace("\\", "/")
                    skip = any(fnmatch.fnmatch(rel, ex.rstrip("/**") + "*") or fnmatch.fnmatch(rel, ex) for ex in all_excludes)
                    if not skip:
                        matched.add(f)
        except Exception:
            pass
    if not matched:
        return "Keine Dateien gefunden."
    parts = []
    skipped = []
    for fpath in sorted(matched):
        rel = os.path.relpath(fpath, cwd).replace("\\", "/")
        access_error = _path_access_error(fpath, write=False)
        if access_error:
            skipped.append(f"{rel} (geschuetzter Pfad)")
            continue
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            if len(content) > 50000:
                content = content[:50000] + "\n[... gekürzt ...]"
            parts.append(f"--- {fpath} ---\n\n{content}\n\n")
        except Exception as e:
            skipped.append(f"{rel} ({e})")
    result = "".join(parts)
    if skipped:
        result += f"\n\nÜbersprungen: {', '.join(skipped)}"
    return _truncate(result)


# Session-Todo-Liste (in-memory, wird bei /clear resettet)
_todos: list = []

def write_todos(todos: list) -> str:
    """Setzt die komplette Todo-Liste. Portiert von Gemini CLI WriteTodosTool.
    todos: Liste von {description: str, status: pending|in_progress|completed|cancelled|blocked}"""
    global _todos
    VALID_STATUSES = {"pending", "in_progress", "completed", "cancelled", "blocked"}
    if not isinstance(todos, list):
        return "FEHLER: todos muss eine Liste sein."
    in_progress = sum(1 for t in todos if t.get("status") == "in_progress")
    if in_progress > 1:
        return "FEHLER: Nur eine Aufgabe kann gleichzeitig 'in_progress' sein."
    for t in todos:
        if not isinstance(t, dict) or not t.get("description", "").strip():
            return "FEHLER: Jedes Todo braucht eine 'description'."
        if t.get("status") not in VALID_STATUSES:
            return f"FEHLER: Ungültiger Status '{t.get('status')}'. Erlaubt: {', '.join(VALID_STATUSES)}"
    _todos = todos
    if not todos:
        return "Todo-Liste geleert."
    lines = [f"{i+1}. [{t['status']}] {t['description']}" for i, t in enumerate(todos)]
    return "Todo-Liste aktualisiert:\n" + "\n".join(lines)


def get_todos() -> str:
    """Zeigt die aktuelle Todo-Liste."""
    if not _todos:
        return "Todo-Liste ist leer."
    lines = [f"{i+1}. [{t['status']}] {t['description']}" for i, t in enumerate(_todos)]
    return "\n".join(lines)


def list_background_processes() -> str:
    """Listet alle Hintergrundprozesse der aktuellen Session.
    Portiert von Gemini CLI ListBackgroundProcessesTool."""
    try:
        import __main__
        client = getattr(__main__, 'client', None)
        if client and hasattr(client, 'process_mgr'):
            tasks = client.process_mgr.list_tasks()
            if not tasks:
                return "Keine Hintergrundprozesse aktiv."
            lines = [f"- [PID {t.get('id','?')}] {t.get('status','?').upper()}: `{t.get('command','?')}`" for t in tasks]
            return "\n".join(lines)
    except Exception:
        pass
    return "Keine Hintergrundprozesse gefunden."


def read_background_output(pid: int, lines: int = 100) -> str:
    """Liest den Output-Log eines Hintergrundprozesses.
    Portiert von Gemini CLI ReadBackgroundOutputTool."""
    try:
        import __main__
        client = getattr(__main__, 'client', None)
        if client and hasattr(client, 'process_mgr'):
            output = ""
            for chunk in client.process_mgr.watch_task_output(pid):
                output += chunk
                if len(output) > 64 * 1024:
                    break
            if not output:
                return f"Kein Output für Prozess {pid}."
            tail = output.strip().split("\n")
            return "\n".join(tail[-lines:])
    except Exception as e:
        return f"FEHLER beim Lesen von Prozess {pid}: {e}"
    return f"Prozess {pid} nicht gefunden."


def ask_user(question: str) -> str:
    """Fragt Nutzer nach Information (Interaktiv)."""
    return f"FRAGE: {question}"

def delegate_to_subagent(agent_name: str, prompt: str) -> str:
    """Delegiert an einen Spezial-Agenten (Investigator, Generalist, Architect)."""
    try:
        from sonu_client import SonuClient
        import terminal_ui
        
        class HeadlessUI(terminal_ui.TerminalUI):
            def __init__(self): super().__init__(); self.yolo=True; self.log=[]
            def display_response(self, text): self.log.append(text)
            def show_tool_call(self, n, a): self.log.append(f"Tool: {n}")
            def confirm_action(self, n, a): return True

        client = SonuClient()
        ui = HeadlessUI()
        ui.log.append(f"=== SUB-AGENT: {agent_name} ===")
        ans = client.run_agent_turn(prompt, ui, max_steps=15)
        return f"--- SUB-AGENT LOG ---\n" + "\n".join(ui.log) + f"\n\n--- FINALES ERGEBNIS ---\n{ans}"
    except Exception as e: return f"FEHLER: {e}"

def run_python(code: str) -> str:
    """Führt Python-Code aus und gibt stdout/stderr zurück. Ideal für Berechnungen, Datenanalyse und schnelle Tests."""
    import sys
    import io
    import traceback
    old_stdout, old_stderr = sys.stdout, sys.stderr
    sys.stdout = io.StringIO()
    sys.stderr = io.StringIO()
    try:
        exec(compile(code, "<sonu>", "exec"), {})
        out = sys.stdout.getvalue()
        err = sys.stderr.getvalue()
        result = out
        if err:
            result += f"\n[stderr]\n{err}"
        return _truncate(result.strip()) if result.strip() else "(kein Output)"
    except Exception:
        err = sys.stderr.getvalue()
        tb = traceback.format_exc()
        return f"FEHLER:\n{err}\n{tb}"
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr


def edit_many(edits_json: str) -> str:
    """Wendet mehrere chirurgische Edits auf verschiedene Dateien in einer Aktion an.
    edits_json: JSON-Array von {path, old_string, new_string} Objekten.
    Alle Edits werden zuerst validiert, dann erst angewendet (atomic).
    """
    import json as _json
    try:
        edits = _json.loads(edits_json)
    except Exception as e:
        return f"FEHLER: Ungültiges JSON: {e}"

    if not isinstance(edits, list) or not edits:
        return "FEHLER: edits_json muss ein nicht-leeres Array sein."

    # Validierungsphase
    validated = []
    for i, edit in enumerate(edits):
        path = edit.get("path", "")
        old_str = edit.get("old_string", "")
        new_str = edit.get("new_string", "")
        if not path:
            return f"FEHLER: Edit #{i+1} hat keinen 'path'."
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            return f"FEHLER: Datei '{path}' nicht lesbar: {e}"
        count = content.count(old_str)
        if count > 1:
            return f"FEHLER: Edit #{i+1} '{path}': {count} Treffer. Sei präziser."
        if count == 1:
            new_content = content.replace(old_str, new_str)
            mode = "exakt"
        else:
            new_content, _info = _fuzzy_replace_block(content, old_str, new_str)
            if new_content is None:
                return f"FEHLER: Edit #{i+1} '{path}': 'old_string' nicht gefunden ({_info})."
            mode = _info
        validated.append((path, content, new_content, mode))

    # Diff-Preview
    import difflib
    diff_lines = []
    for path, content, new_content, mode in validated:
        old_lines = content.splitlines(keepends=True)
        new_lines = new_content.splitlines(keepends=True)
        diff = list(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{path}", tofile=f"b/{path}", lineterm=""))
        diff_lines.extend(diff[:30])

    if diff_lines:
        colored = []
        for line in diff_lines:
            if line.startswith("+") and not line.startswith("+++"):
                colored.append(f"\033[32m{line}\033[0m")
            elif line.startswith("-") and not line.startswith("---"):
                colored.append(f"\033[31m{line}\033[0m")
            elif line.startswith("@@"):
                colored.append(f"\033[36m{line}\033[0m")
            else:
                colored.append(line)
        print(f"\n\033[1mBatch-Edit: {len(validated)} Dateien\033[0m")
        print("\n".join(colored))
        import __main__
        ui = getattr(__main__, "ui", None)
        if not (ui and getattr(ui, "yolo", False)):
            try:
                ans = input(f"\n  Apply all {len(validated)} edits? [y/N]: ").strip().lower()
                if ans not in ("y", "yes", "j", "ja"):
                    return "ABGEBROCHEN: Nutzer hat Batch-Edit abgelehnt."
            except (EOFError, KeyboardInterrupt):
                return "ABGEBROCHEN."

    # Anwenden
    results = []
    for path, content, new_content, mode in validated:
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content)
            results.append(f"OK: {path} ({mode})")
        except Exception as e:
            results.append(f"FEHLER {path}: {e}")
    return "\n".join(results)


def consolidate_file_ops(ops_json: str) -> str:
    """Führt mehrere Dateioperationen (read, grep, exists, list) in einem Aufruf aus.
    ops_json: JSON-Array von Objekten wie {op: 'read', path: 'file.py'}.
    """
    try:
        ops = json.loads(ops_json)
    except Exception as e:
        return f"FEHLER: Ungültiges JSON: {e}"
    
    if not isinstance(ops, list):
        return "FEHLER: ops_json muss ein Array sein."
        
    results = []
    for i, op_info in enumerate(ops):
        op = op_info.get("op")
        path = op_info.get("path", ".")
        try:
            if op == "read":
                res = read_file(path, op_info.get("start_line"), op_info.get("end_line"))
            elif op == "grep":
                res = grep_search(op_info.get("pattern", ""), path, op_info.get("context", 0))
            elif op == "exists":
                res = "EXISTIERT" if os.path.exists(path) else "NICHT GEFUNDEN"
            elif op == "list":
                res = list_dir(path)
            else:
                res = f"Unbekannte Operation: {op}"
        except Exception as e:
            res = f"FEHLER: {e}"
        results.append(f"OP #{i+1} [{op}] auf {path}:\n{res}")
    return "\n\n".join(results)


def patch_file(path: str, patch: str) -> str:
    """Wendet einen unified-diff Patch auf eine Datei an. Patch-Format: --- a/file +++ b/file @@ ... @@"""
    try:
        import difflib
        with open(path, "r", encoding="utf-8") as f:
            original = f.readlines()

        # Parse unified diff
        result_lines = list(original)
        patch_lines = patch.splitlines(keepends=True)
        hunks = []
        i = 0
        while i < len(patch_lines):
            line = patch_lines[i]
            if line.startswith("@@"):
                # parse @@ -start,count +start,count @@
                import re
                m = re.search(r"-(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))?", line)
                if m:
                    old_start = int(m.group(1)) - 1
                    old_count = int(m.group(2)) if m.group(2) else 1
                    hunks.append({"old_start": old_start, "old_count": old_count, "lines": []})
            elif hunks and (line.startswith("+") or line.startswith("-") or line.startswith(" ")):
                hunks[-1]["lines"].append(line)
            i += 1

        if not hunks:
            return "FEHLER: Kein gültiger unified-diff Hunk gefunden."

        # Apply hunks in reverse order to preserve line numbers
        for hunk in reversed(hunks):
            old_start = hunk["old_start"]
            removes = [l[1:] for l in hunk["lines"] if l.startswith("-")]
            adds = [l[1:] for l in hunk["lines"] if l.startswith("+")]
            old_count = len(removes)
            result_lines[old_start:old_start + old_count] = adds

        with open(path, "w", encoding="utf-8") as f:
            f.writelines(result_lines)
        return f"OK: Patch auf {path} angewendet ({len(hunks)} Hunk(s))."
    except Exception as e:
        return f"FEHLER beim Patchen: {e}"


# --- ERWEITERTER DATEI-SUPPORT ---

def read_pdf(path: str, pages: str = None) -> str:
    """Liest Text aus einer PDF-Datei. pages z.B. '1-5' oder '3'."""
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            total = len(pdf.pages)
            if pages:
                parts = pages.split("-")
                start = int(parts[0]) - 1
                end = int(parts[1]) if len(parts) > 1 else int(parts[0])
                page_range = pdf.pages[start:end]
            else:
                page_range = pdf.pages[:20]  # max 20 pages default
            text_parts = []
            for i, page in enumerate(page_range):
                t = page.extract_text() or ""
                text_parts.append(f"--- Seite {i+1} ---\n{t}")
            result = "\n\n".join(text_parts)
            if not pages and total > 20:
                result += f"\n\n[{total - 20} weitere Seiten. Nutze pages='1-{total}' für den Rest.]"
            return _truncate(result) if result.strip() else "(Kein Text extrahierbar)"
    except ImportError:
        return "FEHLER: pdfplumber nicht installiert. Führe aus: pip install pdfplumber"
    except Exception as e:
        return f"FEHLER beim Lesen der PDF: {e}"


def read_image(path: str, question: str = "Was ist auf diesem Bild zu sehen?") -> str:
    """Analysiert ein Bild via Gemini Vision. Kann Screenshots, Diagramme, UI-Mockups beschreiben."""
    try:
        with open(path, "rb") as f:
            img_bytes = f.read()
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                    "gif": "image/gif", "webp": "image/webp"}
        mime = mime_map.get(ext, "image/png")

        from google import genai as _genai
        from google.genai import types as _types
        import __main__
        client_obj = getattr(__main__, "client", None)
        api_key = None
        if client_obj:
            api_key = client_obj.keys[client_obj.active_index] if client_obj.keys else client_obj.api_key
        if not api_key:
            from dotenv import dotenv_values
            env = dotenv_values(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
            api_key = env.get("GEMINI_API_KEY") or (env.get("GEMINI_KEY_POOL", "").split(",")[0].strip())
        if not api_key:
            return "FEHLER: Kein Gemini API-Key gefunden."

        vision_client = _genai.Client(api_key=api_key)
        response = vision_client.models.generate_content(
            model="gemini-3.5-flash",
            contents=[question, _types.Part.from_bytes(data=img_bytes, mime_type=mime)]
        )
        return _truncate(response.text or "(Keine Antwort)")
    except Exception as e:
        return f"FEHLER bei Bildanalyse: {e}"


def notebook_read(path: str) -> str:
    """Liest ein Jupyter Notebook (.ipynb) und gibt alle Zellen mit Outputs zurück."""
    try:
        import json as _json
        with open(path, "r", encoding="utf-8") as f:
            nb = _json.load(f)
        cells = nb.get("cells", [])
        parts = []
        for i, cell in enumerate(cells):
            cell_type = cell.get("cell_type", "unknown")
            source = "".join(cell.get("source", []))
            header = f"## Cell {i+1} [{cell_type}]"
            parts.append(f"{header}\n{source}")
            if cell_type == "code":
                outputs = cell.get("outputs", [])
                out_texts = []
                for o in outputs:
                    if "text" in o:
                        out_texts.append("".join(o["text"]))
                    elif "data" in o and "text/plain" in o["data"]:
                        out_texts.append("".join(o["data"]["text/plain"]))
                if out_texts:
                    parts.append("Output:\n" + "\n".join(out_texts))
        return _truncate("\n\n".join(parts)) if parts else "(Notebook leer)"
    except Exception as e:
        return f"FEHLER beim Lesen des Notebooks: {e}"


def calculate(expression: str) -> str:
    """Wertet einen mathematischen Ausdruck lokal aus (kein API-Call)."""
    import math as _math
    _BLOCKED = ("import", "open", "exec", "eval", "os", "sys", "subprocess",
                "__", "globals", "locals", "getattr", "setattr")
    for b in _BLOCKED:
        if b in expression:
            return f"FEHLER: '{b}' ist nicht erlaubt."
    try:
        safe_ns = {k: getattr(_math, k) for k in dir(_math) if not k.startswith("_")}
        safe_ns["abs"] = abs
        result = eval(expression, {"__builtins__": {}}, safe_ns)  # noqa: S307
        return f"{expression} = {result}"
    except Exception as e:
        return f"FEHLER: {e}"


def search_knowledge_base(query: str, top_k: int = 3) -> str:
    """Sucht in der lokalen Wissensbasis (Research-Dateien, Skills) via BM25. Kein API-Call."""
    try:
        from knowledge_search import get_kb
        results = get_kb().search(query, top_k=top_k)
        if not results:
            return "Keine Treffer in der lokalen Wissensbasis."
        lines = []
        for r in results:
            lines.append(f"[{r['file']} | Score {r['score']}]\n{r['snippet']}")
        return "\n\n".join(lines)
    except Exception as e:
        return f"FEHLER bei Wissenssuche: {e}"


def _vault_root() -> str:
    return os.environ.get("ANTIGRAVITY_VAULT", r"G:\Meine Ablage\Antigravity")


def vault_context(project_id: str, query: str = None, full: bool = False) -> str:
    """Holt kuratierten Projekt-Kontext aus dem Antigravity-Obsidian-Vault.

    Ruft den vault-eigenen jit_context.py: kuratierter Slice (oder mit query ein
    semantischer Slice fuer genau diese Aufgabe) statt ganze Notiz/Crawl -> quota-sparsam.
    """
    import subprocess
    root = _vault_root()
    script = os.path.join(root, "_system", "jit_context.py")
    if not os.path.exists(script):
        return f"FEHLER: Vault-Script nicht gefunden ({script}). ANTIGRAVITY_VAULT setzen?"
    args = ["python", script, project_id]
    if query:
        args += ["--query", query]
    if full:
        args.append("--full")
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=90, cwd=root)
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        # jit_context gibt bei STALE (rc=3) den Body trotzdem auf stdout -> nutzbar,
        # Staleness/Hinweise nur anhaengen. Hard-Fehler nur wenn gar kein Body kam.
        if out:
            return _truncate(out + (f"\n\n[Hinweis: {err}]" if err else ""))
        if r.returncode != 0:
            return f"FEHLER vault_context (rc={r.returncode}): {err or 'kein Output'}"
        return out
    except Exception as e:
        return f"FEHLER vault_context: {e}"


def vault_index() -> str:
    """Listet bekannte Vault-Projekt-IDs + Status aus 00_AI_INDEX.json (Discovery fuer vault_context)."""
    import json as _json
    idx = os.path.join(_vault_root(), "00_AI_INDEX.json")
    if not os.path.exists(idx):
        return f"FEHLER: {idx} fehlt (erst `python _system/build_index.py` laufen lassen)."
    try:
        with open(idx, encoding="utf-8") as f:
            projects = _json.load(f).get("projects", {})
        lines = [f"- {pid}  [{p.get('status', '?')}]  updated={p.get('updated', '?')}"
                 for pid, p in projects.items()]
        return "\n".join(lines) or "Keine Projekte im Index."
    except Exception as e:
        return f"FEHLER vault_index: {e}"


def diff_texts(text_a: str, text_b: str, label_a: str = "A", label_b: str = "B") -> str:
    """Vergleicht zwei Texte lokal (unified diff). Kein API-Call."""
    import difflib as _dl
    lines = list(_dl.unified_diff(
        text_a.splitlines(keepends=True),
        text_b.splitlines(keepends=True),
        fromfile=label_a, tofile=label_b, lineterm=""
    ))
    if not lines:
        return "(Keine Unterschiede)"
    return _truncate("".join(lines))


# --- GOOGLE JULES INTEGRATION ---

def _ensure_jules_tarball() -> str:
    """Stellt sicher, dass das Jules Tarball im Windows Temp-Verzeichnis liegt."""
    import shutil
    target_dir = r"C:\Users\user\AppData\Local\Temp\jules_tmp"
    target_path = os.path.join(target_dir, "jules_external_v0.1.42_windows_amd64.tar.gz")
    backup_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jules.tar.gz")
    if not os.path.exists(target_path):
        try:
            os.makedirs(target_dir, exist_ok=True)
            if os.path.exists(backup_path):
                shutil.copy2(backup_path, target_path)
                return "OK: Tarball-Backup kopiert."
            else:
                return "WARNUNG: jules.tar.gz Backup-Datei nicht in sonu-cli-advanced gefunden!"
        except Exception as e:
            return f"FEHLER beim Kopieren des Tarballs: {e}"
    return "OK: Tarball bereits vorhanden."

def jules_remote_list() -> str:
    """Listet alle aktiven remote Google Jules Sessions ab. Repariert Tarball automatisch."""
    _ensure_jules_tarball()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    jules_exe = os.path.join(base_dir, "jules.exe")
    if os.path.exists(jules_exe):
        cmd = f'"{jules_exe}" remote list'
    else:
        cmd = "jules remote list"
    return run_shell(cmd)

def jules_remote_pull(session_id: str) -> str:
    """Zieht den Patch einer Jules-Session und wendet ihn lokal an. Repariert Tarball automatisch."""
    _ensure_jules_tarball()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    jules_exe = os.path.join(base_dir, "jules.exe")
    if os.path.exists(jules_exe):
        cmd = f'"{jules_exe}" remote pull --session {session_id} --apply'
    else:
        cmd = f"jules remote pull --session {session_id} --apply"
    return run_shell(cmd)

def delegate_to_jules(prompt: str) -> str:
    """Delegiert eine Aufgabe headless an Google Jules im Hintergrund."""
    _ensure_jules_tarball()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    delegator_script = os.path.join(base_dir, "jules_delegator.py")
    cmd = f'python "{delegator_script}" "{prompt}"'
    
    import __main__
    client = getattr(__main__, 'client', None)
    if client and hasattr(client, 'process_mgr'):
        pid = client.process_mgr.start_task(cmd)
        return f"OK: Jules-Session im Hintergrund gestartet (Task-ID {pid})."
    else:
        try:
            proc = subprocess.Popen(
                ["python", delegator_script, prompt],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace"
            )
            return f"OK: Jules-Session gestartet (PID {proc.pid})."
        except Exception as e:
            return f"FEHLER beim Starten von Jules: {e}"


# --- SUPERCHARGER TOOLS PACK (AUTOMATION & OBSERVE) ---

def git_status() -> str:
    """Gibt den aktuellen Git-Status aus. Hilft bei der Workspace-Beobachtung."""
    return run_shell("git status")

def git_diff() -> str:
    """Show unstaged changes while omitting credential-bearing paths."""
    try:
        names = subprocess.run(
            ["git", "diff", "--name-only", "-z"],
            capture_output=True,
            timeout=30,
        )
        if names.returncode != 0:
            return _truncate((names.stderr or b"").decode("utf-8", errors="replace"))
        candidates = [
            value.decode("utf-8", errors="replace")
            for value in names.stdout.split(b"\0")
            if value
        ]
        safe_paths = []
        protected_paths = []
        for value in candidates:
            if _path_access_error(value, write=False):
                protected_paths.append(value)
            else:
                safe_paths.append(value)
        output = ""
        if safe_paths:
            diff = subprocess.run(
                ["git", "diff", "--no-ext-diff", "--", *safe_paths],
                capture_output=True,
                text=True,
                timeout=30,
                encoding="utf-8",
                errors="replace",
                shell=False,
            )
            output = (diff.stdout or "") + (diff.stderr or "")
        if protected_paths:
            output += (
                "\n[Geschuetzte Diff-Pfade ausgelassen: "
                + ", ".join(Path(value).name for value in protected_paths)
                + "]"
            )
        return _truncate(output.strip() or "Keine uncommitteten Aenderungen.")
    except Exception as error:
        return f"FEHLER beim Lesen des Git-Diffs: {error}"

def git_commit(message: str) -> str:
    """Commit only changes the human already staged; never stage the worktree."""
    try:
        staged = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            capture_output=True,
            timeout=30,
        )
        if staged.returncode == 0:
            return "ABGEBROCHEN: Keine bereits gestagten Aenderungen vorhanden."
        if staged.returncode != 1:
            return "FEHLER: Gestagten Git-Stand konnte nicht geprueft werden."
        completed = subprocess.run(
            ["git", "commit", "-m", str(message)],
            capture_output=True,
            text=True,
            timeout=120,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
        output = ((completed.stdout or "") + (completed.stderr or "")).strip()
        return _truncate(f"[exit {completed.returncode}]\n{output or '(kein Output)'}")
    except Exception as error:
        return f"FEHLER beim Commit: {error}"

def git_log(count: int = 5) -> str:
    """Gibt die letzten n Commits aus (Git-Historie)."""
    return run_shell(f"git log -n {count}")

def get_git_branch_and_commits() -> str:
    """Gibt den aktuellen Git-Branch und die letzten Commits zurück."""
    branch = run_shell("git rev-parse --abbrev-ref HEAD")
    commits = run_shell("git log -n 5 --oneline")
    return f"Branch: {branch}\nCommits:\n{commits}"

def get_system_metrics() -> str:
    """Gibt CPU-, Speicher- und Festplattenauslastung des Systems zurück."""
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=0.5)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage('.')
        return (
            f"CPU-Auslastung: {cpu}%\n"
            f"Arbeitsspeicher: {mem.percent}% (Frei: {mem.available // (1024**2)} MB von {mem.total // (1024**2)} MB)\n"
            f"Festplatte: {disk.percent}% frei (Frei: {disk.free // (1024**3)} GB von {disk.total // (1024**3)} GB)"
        )
    except ImportError:
        return "WARNUNG: 'psutil' nicht installiert. Nutze standard systeminfo...\n" + run_shell("systeminfo | findstr /B /C:\"OS Name\" /C:\"Total Physical Memory\"")

def port_scanner(host: str, ports_list: str = "80,443,3000,5000,8000,8080") -> str:
    """Scannt einen Host auf offene Ports. Nützlich für Netzwerk-Debugging (HFT/APIs)."""
    import socket
    ports = [int(p.strip()) for p in ports_list.split(",") if p.strip().isdigit()]
    open_ports = []
    for port in ports:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    open_ports.append(port)
        except Exception:
            pass
    if open_ports:
        return f"Offene Ports auf {host}: {', '.join(map(str, open_ports))}"
    return f"Keine der angegebenen Ports ({ports_list}) auf {host} sind offen."

def regex_replace(path: str, pattern: str, replacement: str) -> str:
    """Ersetzt Textstellen in einer Datei basierend auf einem regulären Ausdruck."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        new_content, count = re.subn(pattern, replacement, content)
        if count == 0:
            return f"Keine Treffer für das Pattern '{pattern}' gefunden."
        
        old_lines = content.splitlines(keepends=True)
        new_lines = new_content.splitlines(keepends=True)
        diff_str = _show_diff(old_lines, new_lines, path)
        if diff_str:
            if not _confirm_edit(path, diff_str):
                return "ABGEBROCHEN: Nutzer hat Änderung abgelehnt."
        
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_content)
        return f"OK: {count} Ersetzung(en) vorgenommen."
    except Exception as e:
        return f"FEHLER bei regex_replace: {e}"

def env_set(key: str, value: str) -> str:
    """Setzt oder aktualisiert einen Wert in der lokalen .env-Datei."""
    try:
        env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        lines = []
        found = False
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        
        for i, line in enumerate(lines):
            if line.strip().startswith(f"{key}="):
                lines[i] = f"{key}={value}\n"
                found = True
                break
        
        if not found:
            lines.append(f"{key}={value}\n")
            
        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(lines)
        return f"OK: {key} wurde in .env gesetzt."
    except Exception as e:
        return f"FEHLER beim Setzen von {key}: {e}"

def env_get(key: str) -> str:
    """Liest einen Wert aus der lokalen .env-Datei aus."""
    try:
        env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        if not os.path.exists(env_path):
            return "FEHLER: Keine .env-Datei vorhanden."
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith(f"{key}="):
                    return line.strip().split("=", 1)[1]
        return f"'{key}' wurde in .env nicht gefunden."
    except Exception as e:
        return f"FEHLER beim Lesen von {key}: {e}"

def analyze_python_imports(path: str) -> str:
    """Analysiert eine Python-Datei und listet alle importierten Module auf (Static Analysis)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        import ast
        tree = ast.parse(content, filename=path)
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                imports.append(f"{node.module or ''}.*")
        return f"Importierte Module in {os.path.basename(path)}:\n" + "\n".join(sorted(set(imports)))
    except Exception as e:
        return f"FEHLER bei der Import-Analyse: {e}"

def find_large_files(max_size_kb: int = 1000, path: str = ".") -> str:
    """Findet alle Dateien im Workspace, die größer als max_size_kb sind, um Context-Spam zu verhindern."""
    large_files = []
    max_bytes = max_size_kb * 1024
    skip = {".git", "__pycache__", "node_modules", "venv"}
    try:
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in skip]
            for fname in files:
                fpath = os.path.join(root, fname)
                if _path_access_error(fpath, write=False):
                    continue
                try:
                    size = os.path.getsize(fpath)
                    if size > max_bytes:
                        large_files.append(f"{fpath} ({size // 1024} KB)")
                except Exception:
                    pass
        if large_files:
            return "Gefundene große Dateien:\n" + "\n".join(large_files[:50])
        return "Keine großen Dateien im angegebenen Bereich gefunden."
    except Exception as e:
        return f"FEHLER bei find_large_files: {e}"


# --- CYBERNETIC & MECHATRONIC PACK (SIMULATION & DATA) ---

def pid_controller_simulate(kp: float, ki: float, kd: float, setpoint: float = 100.0, steps: int = 50) -> str:
    """Simuliert einen PID-Regler-Regelkreis und gibt den Verlauf als Text zurück."""
    current_value = 0.0
    integral = 0.0
    previous_error = 0.0
    history = []
    
    for step in range(steps):
        error = setpoint - current_value
        integral += error
        derivative = error - previous_error
        
        output = (kp * error) + (ki * integral) + (kd * derivative)
        
        # Simuliere eine einfache physikalische Trägheit (PT1-Glied Annäherung)
        current_value += (output - current_value) * 0.15
        previous_error = error
        
        history.append(f"Schritt {step:02d}: Istwert = {current_value:6.2f} (Stellgröße = {output:6.2f})")
    
    return f"PID Simulation (Kp={kp}, Ki={ki}, Kd={kd}, Setpoint={setpoint}):\n" + "\n".join(history[:30]) + (f"\n... +{steps-30} Schritte ausgeblendet" if steps > 30 else "")

def kalman_filter_simulate(measurements_list: str, process_variance: float = 1e-5, measurement_variance: float = 1e-1) -> str:
    """Simuliert einen 1D-Kalman-Filter für verrauschte Messdaten (HFT/Sensor-Filtering)."""
    try:
        measurements = [float(x.strip()) for x in measurements_list.split(",") if x.strip()]
    except Exception:
        return "FEHLER: measurements_list muss eine kommaseparierte Liste von Zahlen sein."
        
    posteri_estimate = measurements[0] if measurements else 0.0
    posteri_error_estimate = 1.0
    
    filtered = []
    for i, z in enumerate(measurements):
        priori_estimate = posteri_estimate
        priori_error_estimate = posteri_error_estimate + process_variance
        
        blending_factor = priori_error_estimate / (priori_error_estimate + measurement_variance)
        posteri_estimate = priori_estimate + blending_factor * (z - priori_estimate)
        posteri_error_estimate = (1 - blending_factor) * priori_error_estimate
        
        filtered.append(f"Messwert {i:02d}: Roh = {z:7.3f} | Gefiltert = {posteri_estimate:7.3f} (Gain = {blending_factor:.4f})")
        
    return f"Kalman Filter (Q={process_variance}, R={measurement_variance}):\n" + "\n".join(filtered)

def generate_statistics(numbers_list: str) -> str:
    """Berechnet statistische Kennzahlen (Mean, Median, Standardabweichung) für HFT & Analyse."""
    try:
        data = sorted([float(x.strip()) for x in numbers_list.split(",") if x.strip()])
    except Exception:
        return "FEHLER: numbers_list muss eine kommaseparierte Liste von Zahlen sein."
    if not data:
        return "Keine Daten übergeben."
    n = len(data)
    mean = sum(data) / n
    median = data[n // 2] if n % 2 != 0 else (data[n // 2 - 1] + data[n // 2]) / 2
    variance = sum((x - mean) ** 2 for x in data) / max(1, n - 1)
    std_dev = variance ** 0.5
    return (
        f"Statistische Analyse (n = {n}):\n"
        f"  Minimum: {data[0]:.4f}\n"
        f"  Maximum: {data[-1]:.4f}\n"
        f"  Mittelwert (Mean): {mean:.4f}\n"
        f"  Median: {median:.4f}\n"
        f"  Varianz: {variance:.4f}\n"
        f"  Standardabweichung: {std_dev:.4f}"
    )

def prettify_json(path: str) -> str:
    """Formatiert eine JSON-Datei sauber mit Einrückungen (Readable Code)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        formatted = json.dumps(data, indent=4, ensure_ascii=False)
        with open(path, "w", encoding="utf-8") as f:
            f.write(formatted)
        return "OK: JSON-Datei formatiert."
    except Exception as e:
        return f"FEHLER beim Formatieren: {e}"

def minify_json(path: str) -> str:
    """Komprimiert eine JSON-Datei (entfernt Leerzeichen), um Token-Speicherplatz zu sparen."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        minified = json.dumps(data, separators=(',', ':'), ensure_ascii=False)
        with open(path, "w", encoding="utf-8") as f:
            f.write(minified)
        return f"OK: JSON-Datei minifiziert ({len(minified)} Bytes)."
    except Exception as e:
        return f"FEHLER beim Minifizieren: {e}"

def create_tarball(source_dir: str, output_tar: str) -> str:
    """Zippt/Archiviert ein Verzeichnis in eine .tar.gz-Datei (z.B. Backup)."""
    import tarfile
    try:
        with tarfile.open(output_tar, "w:gz") as tar:
            tar.add(source_dir, arcname=os.path.basename(source_dir))
        return f"OK: Archiv erfolgreich erstellt unter {output_tar}."
    except Exception as e:
        return f"FEHLER beim Erstellen des Archivs: {e}"


# --- ANTIGRAVITY COMPATIBILITY PACK ---

def antigravity_plan(goal: str, changes: str, verification: str, review_required: str = "Keine kritischen Warnungen.") -> str:
    """Generiert eine standardisierte 'implementation_plan.md' Datei im Antigravity-Stil."""
    content = (
        f"# Plan: {goal}\n\n"
        f"## User Review Required\n"
        f"> [!IMPORTANT]\n"
        f"> {review_required}\n\n"
        f"## Proposed Changes\n"
        f"{changes}\n\n"
        f"## Verification Plan\n"
        f"{verification}\n"
    )
    try:
        with open("implementation_plan.md", "w", encoding="utf-8") as f:
            f.write(content)
        return "OK: implementation_plan.md erfolgreich erstellt."
    except Exception as e:
        return f"FEHLER beim Erstellen des Plans: {e}"

def antigravity_task(todos_list: str) -> str:
    """Erstellt oder aktualisiert eine checkbare 'task.md' Todo-Liste im Antigravity-Stil."""
    lines = [f"- [ ] {t.strip()}" for t in todos_list.split(",") if t.strip()]
    content = "# Tasks Checklist\n\n" + "\n".join(lines) + "\n"
    try:
        with open("task.md", "w", encoding="utf-8") as f:
            f.write(content)
        return "OK: task.md Checkliste erfolgreich erstellt."
    except Exception as e:
        return f"FEHLER beim Erstellen der Task-Liste: {e}"

def antigravity_walkthrough(accomplished: str, testing_results: str) -> str:
    """Erstellt eine 'walkthrough.md' Datei zur Dokumentation und Verifikation der Änderungen."""
    content = (
        f"# Walkthrough\n\n"
        f"## Accomplished Changes\n"
        f"{accomplished}\n\n"
        f"## Testing & Verification\n"
        f"{testing_results}\n"
    )
    try:
        with open("walkthrough.md", "w", encoding="utf-8") as f:
            f.write(content)
        return "OK: walkthrough.md erfolgreich erstellt."
    except Exception as e:
        return f"FEHLER beim Erstellen des Walkthroughs: {e}"


# --- REGISTRY & SCHEMAS ---

def _schema(props, required): return types.Schema(type=types.Type.OBJECT, properties=props, required=required)
def _str(d): return types.Schema(type=types.Type.STRING, description=d)
def _int(d): return types.Schema(type=types.Type.INTEGER, description=d)

def code_map(path: str = ".", max_files: int = 200) -> str:
    """Repo-Map: kompaktes Symbol-Skelett aller .py unter path (Signaturen, ohne Bodies)."""
    try:
        from repo_map import repo_map as _rm
        return _rm(path or ".", max_files=int(max_files) if max_files else 200)
    except Exception as e:
        return f"FEHLER code_map: {e}"

_SCRATCHPAD = []


def remember(note: str) -> str:
    """Merkt sich eine kurze Erkenntnis/Entscheidung fuer den aktuellen Task (Working-Memory)."""
    try:
        _SCRATCHPAD.append(str(note).strip()[:300])
        return f"OK gemerkt ({len(_SCRATCHPAD)} Notizen)."
    except Exception as e:
        return f"FEHLER: {e}"


def run_tests(path: str = "") -> str:
    """Fuehrt Python-Tests aus (pytest, oder direkt eine .py-Testdatei) und gibt das Ergebnis
    zurueck — zur Verifikation von VERHALTEN, nicht nur Syntax. path optional."""
    import subprocess, sys
    target = (path or "").strip()
    try:
        if target.endswith(".py"):
            cmd = [sys.executable, target]
        else:
            cmd = [sys.executable, "-m", "pytest", "-q"] + ([target] if target else [])
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                           encoding="utf-8", errors="replace")
        out = ((p.stdout or "") + (p.stderr or "")).strip()
        return _truncate(f"[exit {p.returncode}]\n{out or '(kein Output)'}")
    except subprocess.TimeoutExpired:
        return "FEHLER: Test-Timeout nach 300s"
    except Exception as e:
        return f"FEHLER: {e}"


def _mcp_load_config():
    """Laedt MCP-Server aus SONU_MCP_CONFIG (JSON-Liste [{name,command,args}])."""
    import os as _os, json as _json
    p = (_os.environ.get("SONU_MCP_CONFIG", "") or "").strip()
    if not p or not _os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            cfg = _json.load(f)
        return cfg if isinstance(cfg, list) else None
    except Exception:
        return None


def _mcp_find(cfg, server):
    return next((x for x in cfg if x.get("name") == server or x.get("command") == server), None)


def mcp_list() -> str:
    """Listet konfigurierte MCP-Server und ihre verfuegbaren Tools (Model Context Protocol)."""
    import asyncio
    cfg = _mcp_load_config()
    if not cfg:
        return "MCP nicht konfiguriert. Setze SONU_MCP_CONFIG=<pfad.json> mit [{name,command,args}]."
    from mcp_client import MCPClient
    async def _go(s):
        c = MCPClient(s["command"], s.get("args"))
        try:
            if await c.start():
                tools = await c.list_tools()
                names = ", ".join(t.get("name", "?") for t in tools)
                return f"{s.get('name', s['command'])}: {names or '(keine Tools)'}"
            return f"{s.get('name', s['command'])}: Start fehlgeschlagen"
        finally:
            try:
                await c.stop()
            except Exception:
                pass
    out = []
    for s in cfg:
        try:
            out.append(asyncio.run(_go(s)))
        except Exception as e:
            out.append(f"{s.get('name', '?')}: FEHLER {e}")
    return "\n".join(out)


def mcp_call(server: str, tool: str, args_json: str = "{}") -> str:
    """Ruft ein Tool eines MCP-Servers auf. server=Name aus SONU_MCP_CONFIG, tool=Toolname, args_json=JSON-Objekt."""
    import asyncio, json as _json
    cfg = _mcp_load_config()
    if not cfg:
        return "MCP nicht konfiguriert (SONU_MCP_CONFIG)."
    s = _mcp_find(cfg, server)
    if not s:
        return f"FEHLER: MCP-Server '{server}' nicht in SONU_MCP_CONFIG."
    try:
        args = _json.loads(args_json) if args_json else {}
    except Exception as e:
        return f"FEHLER: args_json ungueltig: {e}"
    from mcp_client import MCPClient
    async def _go():
        c = MCPClient(s["command"], s.get("args"))
        try:
            if not await c.start():
                return "FEHLER: MCP-Server-Start fehlgeschlagen."
            res = await c.call_tool(tool, args)
            return _json.dumps(res, ensure_ascii=False)
        finally:
            try:
                await c.stop()
            except Exception:
                pass
    try:
        return _truncate(asyncio.run(_go()))
    except Exception as e:
        return f"FEHLER: {e}"


# Enforced at schema construction and dispatch so no provider path can expose
# credential-bearing environment variables to a model.
_STATIC_DENY_TOOLS = frozenset({"env_get", "env_set"})

_REG = {
    "read_file": {"f": read_file, "s": True, "d": "Liest eine Datei. start_line/end_line angeben, um gezielt einen Bereich zu lesen (vorher grep_search, um die Zeilen zu finden). Ganze grosse Dateien nur lesen, wenn fuer Korrektheit noetig.", "p": {"path": "Pfad", "start_line": "Start (int)", "end_line": "Ende (int)"}, "r": ["path"]},
    "remember": {"f": remember, "s": True, "d": "Working-Memory: merkt sich eine kurze Erkenntnis/Entscheidung fuer den aktuellen Task. Nutze es, sobald du etwas Wichtiges findest (Pfad, Wert, Ursache), das du spaeter brauchst — so vergisst du nicht, was du herausgefunden hast.", "p": {"note": "Kurze Notiz"}, "r": ["note"]},
    "run_tests": {"f": run_tests, "s": False, "d": "Fuehrt Python-Tests aus (pytest, oder direkt eine .py-Testdatei) und gibt das Ergebnis zurueck. Nutze es, um VERHALTEN zu verifizieren (nicht nur Syntax), bevor du 'fertig' sagst. path optional.", "p": {"path": "Testdatei oder Verzeichnis (optional)"}, "r": []},
    "mcp_list": {"f": mcp_list, "s": True, "d": "Listet konfigurierte MCP-Server (Model Context Protocol) und ihre Tools. Erweitert Sonu um beliebige externe Tool-Server (SONU_MCP_CONFIG).", "p": {}, "r": []},
    "mcp_call": {"f": mcp_call, "s": False, "d": "Ruft ein Tool eines MCP-Servers auf (zuerst mcp_list fuer Server-/Toolnamen). args_json = JSON-Objekt der Argumente.", "p": {"server": "Servername", "tool": "Toolname", "args_json": "JSON-Objekt"}, "r": ["server", "tool"]},
    "list_dir": {"f": list_dir, "s": True, "d": "Listet Verzeichnis auf.", "p": {"path": "Pfad"}, "r": []},
    "glob_files": {"f": glob_files, "s": True, "d": "Findet Dateien via Glob-Muster.", "p": {"pattern": "Muster", "path": "Startpfad"}, "r": ["pattern"]},
    "grep_search": {"f": grep_search, "s": True, "d": "Regex-Suche ueber Dateien mit context-Zeilen drumherum. Erster Schritt vor read_file, um relevante Zeilen zu finden. path scopen fuer Tempo.", "p": {"pattern": "Regex", "path": "Pfad", "context": "Anzahl Zeilen (int)"}, "r": ["pattern"]},
    "replace": {"f": replace, "s": False, "d": "Chirurgischer Edit: ersetzt GENAU eine Textstelle. old_string muss eindeutig sein — kopiere ihn VERBATIM aus read_file inkl. Einrueckung. Bei reiner Whitespace-Abweichung greift ein Fuzzy-Fallback (nur bei eindeutigem Treffer). 0 oder mehrere Treffer -> Fehler: praeziser werden. Mehrere Stellen -> edit_many.", "p": {"path": "Pfad", "old_string": "Alt (verbatim, eindeutig)", "new_string": "Neu"}, "r": ["path", "old_string", "new_string"]},
    "write_file": {"f": write_file, "s": False, "d": "Schreibt/ueberschreibt eine Datei KOMPLETT. Nur fuer neue Dateien oder echten Voll-Ersatz — fuer Teilaenderungen IMMER replace/edit_many (sonst Datenverlust-Risiko).", "p": {"path": "Pfad", "content": "Inhalt"}, "r": ["path", "content"]},
    "run_shell": {"f": run_shell, "s": False, "d": "Fuehrt PowerShell-Befehl aus. Fuer lange Befehle mit Live-Output: stream=true setzen.", "p": {"command": "Befehl", "stream": "true fuer Live-Streaming des Outputs"}, "r": ["command"]},
    "code_map": {"f": code_map, "s": True, "d": "Repo-Map: kompaktes Symbol-Skelett (Klassen/Funktions-Signaturen, ohne Bodies) aller .py unter path. Token-sparsame Codebase-Uebersicht statt ganze Dateien zu lesen -- erst code_map, dann gezielt read_file.", "p": {"path": "Wurzelverzeichnis (default .)", "max_files": "Max Dateien (int, default 200)"}, "r": []},
    "web_fetch": {"f": web_fetch, "s": True, "d": "Extrahiert Text von einer URL.", "p": {"url": "URL"}, "r": ["url"]},
    "google_search": {"f": google_search, "s": True, "d": "Web-Suche (DuckDuckGo + Wikipedia-Fallback) fuer Fehlermeldungen, Doku, aktuelle Infos. Fuer eine konkrete URL stattdessen web_fetch.", "p": {"query": "Suchbegriff"}, "r": ["query"]},
    "update_topic": {"f": update_topic, "s": True, "d": "Aktualisiert Kapitel im UI.", "p": {"title": "Titel", "summary": "Inhalt", "strategic_intent": "Ziel"}, "r": ["title", "summary"]},
    "ask_user": {"f": ask_user, "s": False, "d": "Fragt Nutzer nach Feedback.", "p": {"question": "Frage"}, "r": ["question"]},
    "delegate_to_subagent": {"f": delegate_to_subagent, "s": False, "d": "Delegiert eine abgegrenzte Teilaufgabe an einen Spezial-Subagenten: investigator (tiefe Analyse/Suche), generalist (allg. Ausfuehrung), architect (Design/Struktur). Fuer fokussierte oder parallele Teilarbeit.", "p": {"agent_name": "investigator|generalist|architect", "prompt": "Aufgabe"}, "r": ["agent_name", "prompt"]},
    "run_python": {"f": run_python, "s": False, "d": "Führt Python-Code aus. Für Berechnungen, Datenanalyse, schnelle Tests.", "p": {"code": "Python-Code als String"}, "r": ["code"]},
    "patch_file": {"f": patch_file, "s": False, "d": "Wendet unified-diff Patch auf Datei an. Besser als replace bei mehreren Änderungen.", "p": {"path": "Dateipfad", "patch": "unified-diff Patch"}, "r": ["path", "patch"]},
    "edit_many": {"f": edit_many, "s": False, "d": "Batch-Edit: Mehrere chirurgische Edits auf verschiedene Dateien in EINER Aktion. edits_json: JSON-Array von {path, old_string, new_string}. Jeder old_string muss eindeutig sein (verbatim aus read_file, inkl. Einrueckung); bei Whitespace-Abweichung greift Fuzzy-Fallback. Atomar: erst alle validieren, dann alle anwenden — schlaegt EIN Edit fehl, bricht alles ab.", "p": {"edits_json": "JSON-Array von {path, old_string, new_string} Objekten"}, "r": ["edits_json"]},
    "read_pdf": {"f": read_pdf, "s": True, "d": "Liest Text aus einer PDF-Datei. pages z.B. '1-5' oder '3'. Max 20 Seiten ohne pages.", "p": {"path": "Pfad zur PDF-Datei", "pages": "Seitenbereich z.B. '1-5'"}, "r": ["path"]},
    "read_image": {"f": read_image, "s": False, "d": "Analysiert Bild via Gemini Vision: Screenshots, Diagramme, UI-Mockups, Code-Fotos.", "p": {"path": "Pfad zur Bilddatei (jpg/png/gif/webp)", "question": "Was soll analysiert werden?"}, "r": ["path"]},
    "notebook_read": {"f": notebook_read, "s": True, "d": "Liest Jupyter Notebook (.ipynb): alle Zellen und Outputs.", "p": {"path": "Pfad zum .ipynb Notebook"}, "r": ["path"]},
    "read_many_files": {"f": read_many_files, "s": True, "d": "Liest mehrere Dateien via Glob-Pattern gleichzeitig und gibt alle Inhalte konkateniert zurück. Ideal für schnelle Codebase-Übersicht.", "p": {"include": "Liste von Glob-Patterns z.B. ['src/**/*.py', 'README.md']", "exclude": "Optionale Ausschluss-Patterns", "recursive": "Rekursiv suchen (bool, default true)"}, "r": ["include"]},
    "write_todos": {"f": write_todos, "s": True, "d": "Setzt die komplette Todo-Liste für die aktuelle Aufgabe. status: pending|in_progress|completed|cancelled|blocked. Max 1 in_progress.", "p": {"todos": "Liste von {description: str, status: str} Objekten"}, "r": ["todos"]},
    "get_todos": {"f": get_todos, "s": True, "d": "Zeigt die aktuelle Todo-Liste.", "p": {}, "r": []},
    "list_background_processes": {"f": list_background_processes, "s": True, "d": "Listet alle aktiven Hintergrundprozesse der Session.", "p": {}, "r": []},
    "read_background_output": {"f": read_background_output, "s": True, "d": "Liest den Output-Log eines Hintergrundprozesses.", "p": {"pid": "Prozess-ID (int)", "lines": "Anzahl letzter Zeilen (int, default 100)"}, "r": ["pid"]},
    "calculate": {"f": calculate, "s": True, "d": "Wertet mathematischen Ausdruck lokal aus (kein API-Call). Nutzt Python math-Modul. Z.B. 'sqrt(2)*pi' oder 'log(1000, 10)'.", "p": {"expression": "Mathematischer Ausdruck als String"}, "r": ["expression"]},
    "search_knowledge_base": {"f": search_knowledge_base, "s": True, "d": "Sucht in lokaler Wissensbasis (49 Research-Reports + Skills) via BM25. Kein API-Call. Ideal für Mechatronik, HFT, RL, Regelungstechnik.", "p": {"query": "Suchbegriff oder Frage", "top_k": "Anzahl Treffer (int, default 3)"}, "r": ["query"]},
    "vault_index": {"f": vault_index, "s": True, "d": "Listet bekannte Antigravity-Vault-Projekt-IDs + Status aus 00_AI_INDEX.json. Discovery-Schritt VOR vault_context. Kein API-Call.", "p": {}, "r": []},
    "vault_context": {"f": vault_context, "s": True, "d": "Holt kuratierten Projekt-Kontext aus dem Antigravity-Obsidian-Vault (jit_context.py). Kuratierter/semantischer Slice statt ganze Notiz -> quota-sparsam. Erst vault_index fuer die IDs. Kein API-Call.", "p": {"project_id": "Projekt-ID z.B. CRYPTO_HFT, QuantumCFO, Oekolopoly, DeepMindMap, Bewerbung_Tools", "query": "Optionale Aufgabe -> semantischer Slice statt ganzer Span", "full": "true = ganze Notiz statt Slice (bool)"}, "r": ["project_id"]},
    "diff_texts": {"f": diff_texts, "s": True, "d": "Vergleicht zwei Texte lokal (unified diff). Kein API-Call. Für Code-Review, vorher/nachher-Vergleiche.", "p": {"text_a": "Erster Text", "text_b": "Zweiter Text", "label_a": "Label für Text A", "label_b": "Label für Text B"}, "r": ["text_a", "text_b"]},
    "jules_remote_list": {"f": jules_remote_list, "s": True, "d": "Listet alle aktiven remote Google Jules Sessions auf. Repariert Tarball automatisch.", "p": {}, "r": []},
    "jules_remote_pull": {"f": jules_remote_pull, "s": False, "d": "Zieht Patch von Jules-Session und wendet ihn lokal an. Repariert Tarball automatisch.", "p": {"session_id": "Jules-Session ID (18-20 Ziffern)"}, "r": ["session_id"]},
    "delegate_to_jules": {"f": delegate_to_jules, "s": False, "d": "Delegiert Aufgabe an Google Jules im Hintergrund (headless).", "p": {"prompt": "Aufgabe/Task-Beschreibung für Jules"}, "r": ["prompt"]},
    "git_status": {"f": git_status, "s": True, "d": "Gibt den aktuellen Git-Status aus.", "p": {}, "r": []},
    "git_diff": {"f": git_diff, "s": True, "d": "Zeigt alle uncommitteten Änderungen im Workspace (unified diff).", "p": {}, "r": []},
    "git_commit": {"f": git_commit, "s": False, "d": "Führt ein git commit für alle geänderten Dateien aus.", "p": {"message": "Commit-Beschreibung"}, "r": ["message"]},
    "git_log": {"f": git_log, "s": True, "d": "Gibt die letzten n Commits aus (Git-Historie).", "p": {"count": "Anzahl der Commits (int)"}, "r": []},
    "get_git_log": {"f": git_log, "s": True, "d": "Gibt die letzten n Commits aus (Git-Historie).", "p": {"count": "Anzahl der Commits (int)"}, "r": []},
    "get_git_branch_and_commits": {"f": get_git_branch_and_commits, "s": True, "d": "Gibt den aktuellen Git-Branch und die letzten Commits zurück.", "p": {}, "r": []},
    "get_system_metrics": {"f": get_system_metrics, "s": True, "d": "Gibt CPU-, Speicher- und Festplattenauslastung des Systems zurück.", "p": {}, "r": []},
    "port_scanner": {"f": port_scanner, "s": False, "d": "Scannt einen Host auf offene Ports. ports_list z.B. '80,443,3000'.", "p": {"host": "IP oder Domain", "ports_list": "Kommaseparierte Liste von Ports"}, "r": ["host"]},
    "regex_replace": {"f": regex_replace, "s": False, "d": "Ersetzt Textstellen in einer Datei basierend auf einem regulären Ausdruck.", "p": {"path": "Dateipfad", "pattern": "Regex-Suchmuster", "replacement": "Ersetzungstext"}, "r": ["path", "pattern", "replacement"]},
    "env_set": {"f": env_set, "s": False, "d": "Setzt einen Wert in der lokalen .env-Datei.", "p": {"key": "Variablenname", "value": "Wert"}, "r": ["key", "value"]},
    "env_get": {"f": env_get, "s": True, "d": "Liest einen Wert aus der lokalen .env-Datei aus.", "p": {"key": "Variablenname"}, "r": ["key"]},
    "analyze_python_imports": {"f": analyze_python_imports, "s": True, "d": "Analysiert Python-Datei und listet alle importierten Module auf.", "p": {"path": "Dateipfad"}, "r": ["path"]},
    "find_large_files": {"f": find_large_files, "s": True, "d": "Findet große Dateien (> max_size_kb) im Workspace.", "p": {"max_size_kb": "Größenschwelle in KB (int)", "path": "Startpfad"}, "r": []},
    "pid_controller_simulate": {"f": pid_controller_simulate, "s": True, "d": "Simuliert einen PID-Regler-Regelkreis und gibt den Verlauf als Text zurück.", "p": {"kp": "Proportionalbeiwert Kp", "ki": "Integralbeiwert Ki", "kd": "Differenzialbeiwert Kd", "setpoint": "Sollwert (Zahl)", "steps": "Anzahl Simulationsschritte (int)"}, "r": ["kp", "ki", "kd"]},
    "kalman_filter_simulate": {"f": kalman_filter_simulate, "s": True, "d": "Simuliert einen 1D-Kalman-Filter für verrauschte Messdaten.", "p": {"measurements_list": "Kommaseparierte Liste von Messwerten", "process_variance": "Systemrauschen Q", "measurement_variance": "Messrauschen R"}, "r": ["measurements_list"]},
    "generate_statistics": {"f": generate_statistics, "s": True, "d": "Berechnet statistische Kennzahlen (Mean, Median, StdDev) für eine Zahlenreihe.", "p": {"numbers_list": "Kommaseparierte Liste von Zahlen"}, "r": ["numbers_list"]},
    "prettify_json": {"f": prettify_json, "s": False, "d": "Formatiert eine JSON-Datei sauber mit Einrückungen.", "p": {"path": "Dateipfad"}, "r": ["path"]},
    "minify_json": {"f": minify_json, "s": False, "d": "Komprimiert eine JSON-Datei (entfernt Leerzeichen).", "p": {"path": "Dateipfad"}, "r": ["path"]},
    "create_tarball": {"f": create_tarball, "s": False, "d": "Zippt/Archiviert ein Verzeichnis in eine .tar.gz-Datei.", "p": {"source_dir": "Quellverzeichnis", "output_tar": "Ausgabe-Pfad (.tar.gz)"}, "r": ["source_dir", "output_tar"]},
    "antigravity_plan": {"f": antigravity_plan, "s": False, "d": "Generiert eine standardisierte 'implementation_plan.md' Datei im Antigravity-Stil.", "p": {"goal": "Zielbeschreibung", "changes": "Vorgeschlagene Änderungen", "verification": "Test- und Verifikationsschritte", "review_required": "Kritische Warnungen oder offene Fragen"}, "r": ["goal", "changes", "verification"]},
    "antigravity_task": {"f": antigravity_task, "s": False, "d": "Erstellt eine checkbare 'task.md' Todo-Liste im Antigravity-Stil.", "p": {"todos_list": "Kommaseparierte Aufgabenliste"}, "r": ["todos_list"]},
    "antigravity_walkthrough": {"f": antigravity_walkthrough, "s": False, "d": "Erstellt eine 'walkthrough.md' Datei zur Dokumentation und Verifikation.", "p": {"accomplished": "Durchgeführte Änderungen", "testing_results": "Testergebnisse & Verifikation"}, "r": ["accomplished", "testing_results"]},
    "view_ast_skeleton": {"f": view_ast_skeleton, "s": True, "d": "Extrahiert ein AST-Skelett einer Python-Datei (Klassen und Funktionssignaturen).", "p": {"path": "Pfad zur Python-Datei"}, "r": ["path"]},
    "batch_grep_search": {"f": batch_grep_search, "s": True, "d": "Führt mehrere Grep-Suchen gleichzeitig aus. queries: JSON-Liste oder kommaseparierte Strings.", "p": {"path": "Pfad", "queries": "Suchbegriffe (JSON oder CSV)"}, "r": ["path", "queries"]},
    "consolidate_file_ops": {"f": consolidate_file_ops, "s": True, "d": "Führt mehrere Dateioperationen (read, grep, exists, list) in einem Aufruf aus. ops_json: JSON-Array von {op, path, ...} Objekten.", "p": {"ops_json": "JSON-Array von Operationen"}, "r": ["ops_json"]},
}

_DELEGATED_PATH_TOOLS = {
    "patch_file": ("path",),
    "prettify_json": ("path",),
    "regex_replace": ("path",),
    "replace": ("path",),
    "run_tests": ("path",),
    "write_file": ("path",),
}


def _delegated_tool_allowed(name):
    if not _is_delegated_job():
        return True
    raw = os.environ.get("SONU_DELEGATED_ALLOWED_TOOLS", "").strip()
    if not raw:
        return True
    return name in {item.strip() for item in raw.split(",") if item.strip()}


def _delegated_write_paths(name, args):
    if name == "edit_many":
        try:
            edits = json.loads((args or {}).get("edits_json", "[]"))
        except Exception:
            return []
        return [edit.get("path", "") for edit in edits if isinstance(edit, dict)]
    paths = []
    for key in _DELEGATED_PATH_TOOLS.get(name, ()):
        value = (args or {}).get(key, "")
        paths.append(value or os.getcwd())
    return paths


def _delegated_path_allowed(value):
    roots_raw = os.environ.get("SONU_DELEGATED_WRITE_ROOTS", "").strip()
    if not roots_raw:
        return False
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    candidate = candidate.resolve()
    for raw_root in roots_raw.split(os.pathsep):
        if not raw_root:
            continue
        root = Path(raw_root).expanduser().resolve()
        if candidate == root or root in candidate.parents:
            return True
    return False


def _delegated_scope_error(name, args):
    if not _is_delegated_job():
        return None
    for value in _delegated_write_paths(name, args):
        if not _delegated_path_allowed(value):
            return (
                f"FEHLER [type=delegated_scope tool={name}]: "
                f"Schreibziel liegt ausserhalb des freigegebenen Scopes: {value}"
            )
    return None


_READ_PATH_ARGS = {
    "read_file": ("path",),
    "list_dir": ("path",),
    "glob_files": ("path",),
    "grep_search": ("path",),
    "code_map": ("path",),
    "read_pdf": ("path",),
    "read_image": ("path",),
    "notebook_read": ("path",),
    "find_large_files": ("path",),
    "batch_grep_search": ("path",),
    "view_ast_skeleton": ("path",),
    "analyze_python_imports": ("path",),
    "create_tarball": ("source_dir",),
}

_WRITE_PATH_ARGS = {
    "patch_file": ("path",),
    "prettify_json": ("path",),
    "minify_json": ("path",),
    "regex_replace": ("path",),
    "replace": ("path",),
    "write_file": ("path",),
    "create_tarball": ("output_tar",),
}


def _filesystem_scope_error(name, args):
    args = args or {}
    checks = []
    for key in _READ_PATH_ARGS.get(name, ()):
        checks.append((args.get(key, "."), False))
    for key in _WRITE_PATH_ARGS.get(name, ()):
        checks.append((args.get(key, "."), True))

    if name == "run_tests":
        checks.append((args.get("path") or ".", False))
    elif name == "edit_many":
        try:
            edits = json.loads(args.get("edits_json", "[]"))
        except Exception:
            edits = []
        checks.extend((item.get("path", "."), True) for item in edits if isinstance(item, dict))
    elif name == "consolidate_file_ops":
        try:
            operations = json.loads(args.get("ops_json", "[]"))
        except Exception:
            operations = []
        checks.extend((item.get("path", "."), False) for item in operations if isinstance(item, dict))
    elif name == "read_many_files":
        includes = args.get("include", [])
        if isinstance(includes, str):
            try:
                includes = json.loads(includes)
            except Exception:
                includes = [includes]
        checks.extend((pattern, False) for pattern in (includes or []))
    elif name == "glob_files":
        checks.append((Path(str(args.get("path") or ".")) / str(args.get("pattern") or "*"), False))

    for value, write in checks:
        error = _path_access_error(value, write=write)
        if error:
            return error
    return None


def get_tool_object():
    decls = []
    for name, i in _REG.items():
        if name in _STATIC_DENY_TOOLS or not _delegated_tool_allowed(name):
            continue
        props = {k: _int(v) if "(int)" in v else _str(v) for k, v in i["p"].items()}
        decls.append(types.FunctionDeclaration(name=name, description=i["d"], parameters=_schema(props, i["r"])))
    return types.Tool(function_declarations=decls)

def is_safe(name): return _REG.get(name, {}).get("s", False)


def permission_decision(name, args, *, yolo=False):
    """Return the centralized fail-closed harness decision for any provider path."""
    try:
        import harness
        return harness.permissions().check(name, is_safe(name), args or {}, yolo=yolo)
    except Exception:
        return "deny"

def dispatch(name, args):
    if name not in _REG:
        return (f"FEHLER [type=unknown_tool tool={name}]: Unbekanntes Tool.\n"
                "HINWEIS: Nutze nur registrierte Tools; pruefe den exakten Namen.")
    if name in _STATIC_DENY_TOOLS:
        return (
            f"FEHLER [type=static_deny tool={name}]: "
            "Credential-Umgebungen sind nicht per Agent-Tool zugreifbar."
        )
    missing = [key for key in _REG[name]["r"] if key not in (args or {})]
    if missing:
        return (
            f"FEHLER [type=bad_args tool={name}]: "
            f"Fehlende Pflichtargumente: {', '.join(missing)}"
        )
    if not _delegated_tool_allowed(name):
        return (
            f"FEHLER [type=delegated_tool_denied tool={name}]: "
            "Tool ist fuer diesen begrenzten Sonu-Job nicht freigegeben."
        )
    scope_error = _delegated_scope_error(name, args) or _filesystem_scope_error(name, args)
    if scope_error:
        return scope_error
    try:
        # Konvertiere string booleans ("true"/"false") zu echten booleans
        clean = {}
        for k, v in (args or {}).items():
            if isinstance(v, str) and v.lower() in ("true", "false"):
                clean[k] = v.lower() == "true"
            else:
                clean[k] = v
        try:
            import harness
            harness.hooks().pre_tool(name, clean)
        except Exception as hook_error:
            return (
                f"FEHLER [type=pre_tool_hook tool={name}]: "
                f"Sicherheits-Hook hat die Ausfuehrung blockiert: {hook_error}"
            )
        result = _REG[name]["f"](**clean)
        try:
            harness.hooks().post_tool(name, clean, str(result))
        except Exception:
            pass
        # Zentrale Kappung: jedes Tool-Ergebnis deckeln (idempotent zu per-Tool _truncate),
        # damit auch nicht-truncatende Tools die History nicht aufblaehen.
        return _truncate(result) if isinstance(result, str) else result
    except TypeError as e:
        # Meist falsche/fehlende Argumente -> dem Modell konkret zurueckgeben
        return (f"FEHLER [type=bad_args tool={name}]: {e}\n"
                f"HINWEIS: Pruefe die erwarteten Parameter von '{name}' und rufe es mit "
                "korrekten Argumenten erneut auf (keine Wiederholung des gleichen Calls).")
    except FileNotFoundError as e:
        return (f"FEHLER [type=not_found tool={name}]: {e}\n"
                "HINWEIS: Pfad existiert nicht — finde ihn erst via list_dir/glob_files.")
    except PermissionError as e:
        return (f"FEHLER [type=permission tool={name}]: {e}\n"
                "HINWEIS: Datei evtl. gesperrt/geoeffnet; anderen Pfad waehlen oder spaeter erneut.")
    except Exception as e:
        return (f"FEHLER [type=exception tool={name}]: {type(e).__name__}: {e}\n"
                "HINWEIS: Aendere den Ansatz statt denselben Call zu wiederholen.")

def get_openai_tools():
    out = []
    for name, i in _REG.items():
        if name in _STATIC_DENY_TOOLS or not _delegated_tool_allowed(name):
            continue
        props = {k: {"type": "integer" if "(int)" in v else "string", "description": v} for k, v in i["p"].items()}
        out.append({"type": "function", "function": {
            "name": name, "description": i["d"], 
            "parameters": {"type": "object", "properties": props, "required": i["r"]}
        }})
    return out
