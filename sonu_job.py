"""Deterministic Sonu job runner shared by Claude, Antigravity and Codex.

Monitoring is process-local: one worker writes heartbeat/status receipts while
the delegated command runs. Reading status never calls an LLM or provider API.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


JOBS_ROOT = Path(
    os.environ.get("SONU_JOBS_ROOT", str(Path.home() / ".sonu" / "jobs"))
).expanduser()
TERMINAL_STATES = {"succeeded", "failed", "timed_out", "cancelled"}
MAX_LOG_TAIL_CHARS = 8_000
JOB_ID_PLACEHOLDER = "{job_id}"
READ_ONLY_TOOLS = {
    "analyze_python_imports",
    "batch_grep_search",
    "calculate",
    "code_map",
    "consolidate_file_ops",
    "diff_texts",
    "find_large_files",
    "get_git_branch_and_commits",
    "get_git_log",
    "get_system_metrics",
    "get_todos",
    "git_diff",
    "git_log",
    "git_status",
    "glob_files",
    "grep_search",
    "list_background_processes",
    "list_dir",
    "notebook_read",
    "read_background_output",
    "read_file",
    "read_many_files",
    "read_pdf",
    "remember",
    "search_knowledge_base",
    "vault_context",
    "vault_index",
    "view_ast_skeleton",
    "write_todos",
}
WORKSPACE_WRITE_TOOLS = {
    "edit_many",
    "patch_file",
    "prettify_json",
    "regex_replace",
    "replace",
    "run_tests",
    "write_file",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temp, path)


def _read_json(path: Path) -> dict[str, Any]:
    for attempt in range(4):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, PermissionError, json.JSONDecodeError):
            if attempt == 3:
                raise
            # Windows kann waehrend os.replace/AV-Scanning kurz den Zugriff
            # verweigern. Der Backoff bleibt lokal, deterministisch und < 0,1 s.
            time.sleep(0.01 * (2 ** attempt))
    raise AssertionError("unreachable")


def _job_dir(job_id: str) -> Path:
    if not job_id or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in job_id):
        raise ValueError("ungueltige Job-ID")
    return JOBS_ROOT / job_id


def _state_path(job_id: str) -> Path:
    return _job_dir(job_id) / "state.json"


def _new_job_id() -> str:
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"


def _resolve_cwd(value: str) -> str:
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"Arbeitsverzeichnis existiert nicht: {path}")
    return str(path)


def _redact_command(command: list[str]) -> list[str]:
    redacted: list[str] = []
    hide_next = False
    sensitive_flags = {
        "--api-key", "--apikey", "--token", "--secret", "--password",
        "--access-token", "--auth-token",
    }
    for value in command:
        lower = value.lower()
        if hide_next:
            redacted.append("<redacted>")
            hide_next = False
        elif lower in sensitive_flags:
            redacted.append(value)
            hide_next = True
        elif any(lower.startswith(flag + "=") for flag in sensitive_flags):
            redacted.append(value.split("=", 1)[0] + "=<redacted>")
        else:
            redacted.append(value)
    return redacted


def _tail(path: Path, limit: int = MAX_LOG_TAIL_CHARS) -> str:
    if not path.exists():
        return ""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - limit * 2))
        data = handle.read()
    return data.decode("utf-8", errors="replace")[-limit:]


def _pid_exists(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        import psutil
        return psutil.pid_exists(int(pid))
    except Exception:
        return True


def _write_state(job_id: str, **changes: Any) -> dict[str, Any]:
    path = _state_path(job_id)
    state = _read_json(path) if path.exists() else {"id": job_id}
    state.update(changes)
    state["updated_at"] = _utc_now()
    _atomic_json(path, state)
    return state


def _find_idempotent(owner: str, key: str) -> dict[str, Any] | None:
    if not JOBS_ROOT.exists():
        return None
    for path in JOBS_ROOT.glob("*/state.json"):
        try:
            state = _read_json(path)
        except Exception:
            continue
        if state.get("owner") == owner and state.get("idempotency_key") == key:
            return state
    return None


def _spawn_worker(job_id: str) -> int:
    command = [sys.executable, str(Path(__file__).resolve()), "_worker", job_id]
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NO_WINDOW
        )
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen(command, **kwargs)
    pid = process.pid
    # Der Worker ist absichtlich vom kurzlebigen Submit-Prozess entkoppelt. Den
    # lokalen Wrapper sofort freigeben, ohne den weiterlaufenden Worker zu warten.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ResourceWarning)
        del process
    return pid


def _submit(
    *,
    command: list[str],
    cwd: str,
    owner: str,
    name: str,
    timeout: int,
    idempotency_key: str,
    mode: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not command:
        raise ValueError("kein Kommando angegeben")
    if idempotency_key:
        existing = _find_idempotent(owner, idempotency_key)
        if existing:
            return existing

    job_id = _new_job_id()
    directory = _job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=False)
    resolved_command = [
        job_id if value == JOB_ID_PLACEHOLDER else value for value in command
    ]
    request = {
        "id": job_id,
        "mode": mode,
        "command": resolved_command,
        "cwd": _resolve_cwd(cwd),
        "timeout_seconds": max(1, timeout),
        "metadata": metadata or {},
    }
    _atomic_json(directory / "request.json", request)
    state = {
        "id": job_id,
        "name": name or job_id,
        "owner": owner,
        "mode": mode,
        "status": "queued",
        "cwd": request["cwd"],
        "command": _redact_command(resolved_command),
        "created_at": _utc_now(),
        "updated_at": _utc_now(),
        "heartbeat_at": None,
        "worker_pid": None,
        "child_pid": None,
        "exit_code": None,
        "timeout_seconds": request["timeout_seconds"],
        "idempotency_key": idempotency_key or None,
        "monitoring": {
            "mechanism": "local_process_heartbeat",
            "llm_calls": 0,
            "provider_calls": 0,
        },
    }
    _atomic_json(directory / "state.json", state)
    worker_pid = _spawn_worker(job_id)
    return _write_state(job_id, worker_pid=worker_pid)


def _compose_sonu_prompt(args: argparse.Namespace) -> str:
    inputs = "\n".join(f"- {item}" for item in args.input) or "- keine"
    scopes = "\n".join(f"- {item}" for item in args.write_scope) or "- keine"
    checks = "\n".join(f"- {item}" for item in args.verify) or "- passende fokussierte Checks"
    return (
        "DELEGATED SONU JOB CONTRACT\n"
        f"Owner: {args.owner}\n"
        f"Authority: {args.authority}\n"
        f"Mode: {args.agent_mode}\n"
        f"Objective: {args.objective}\n"
        f"Inputs:\n{inputs}\n"
        f"Allowed write scope:\n{scopes}\n"
        f"Constraints: {args.constraints}\n"
        f"Verification:\n{checks}\n"
        f"Done criterion: {args.done}\n"
        "Return only a compact result, changed files, checks, risks and remaining work. "
        "Do not commit, push, deploy, send messages or touch files outside scope."
    )


def _run_sonu_job(job_id: str) -> int:
    request = _read_json(_job_dir(job_id) / "request.json")
    metadata = request.get("metadata", {})
    prompt = metadata["prompt"]
    agent_mode = metadata.get("agent_mode", "read-only")
    allowed_tools = set(READ_ONLY_TOOLS)
    if agent_mode == "workspace-write":
        allowed_tools.update(WORKSPACE_WRITE_TOOLS)
    os.environ["SONU_DELEGATED_ALLOWED_TOOLS"] = ",".join(sorted(allowed_tools))
    write_roots = metadata.get("write_roots", [])
    if write_roots:
        os.environ["SONU_DELEGATED_WRITE_ROOTS"] = os.pathsep.join(write_roots)
    else:
        os.environ.pop("SONU_DELEGATED_WRITE_ROOTS", None)
    os.environ["SONU_DELEGATED_JOB"] = "1"

    from sonu_client import SonuClient
    from terminal_ui import TerminalUI

    class JobUI(TerminalUI):
        def __init__(self, allow_writes: bool):
            super().__init__()
            self.yolo = allow_writes

        def confirm_action(self, name, args):
            return self.yolo

    allow_writes = agent_mode == "workspace-write"
    ui = JobUI(allow_writes=allow_writes)
    import __main__
    __main__.ui = ui
    client = SonuClient()
    preferred_provider = metadata.get("preferred_provider", "openrouter")
    provider_note = ""
    if preferred_provider != "auto":
        switched, provider_note = client.set_provider(preferred_provider)
        if not switched:
            provider_note = f"Provider preference unavailable: {provider_note}"
    execution_path = _job_dir(job_id) / "execution.json"
    _atomic_json(
        execution_path,
        {
            "preferred_provider": preferred_provider,
            "provider": client.provider,
            "model": client.model_name,
            "provider_note": provider_note,
            "started_at": _utc_now(),
        },
    )
    client.yolo = allow_writes
    result = client.run_agent_turn(
        prompt,
        ui,
        max_steps=int(metadata.get("max_steps", 20)),
    )
    if result and not client._last_streamed:
        _safe_stdout(result)
    execution = _read_json(execution_path)
    execution.update(
        {
            "provider": client.provider,
            "model": client.model_name,
            "finished_at": _utc_now(),
        }
    )
    _atomic_json(execution_path, execution)
    return 0 if result else 2


def _stop_process_tree(process: subprocess.Popen[Any]) -> None:
    try:
        import psutil

        parent = psutil.Process(process.pid)
        processes = parent.children(recursive=True)
        processes.append(parent)
        for item in processes:
            try:
                item.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(processes, timeout=5)
        for item in alive:
            try:
                item.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(alive, timeout=5)
        process.wait(timeout=5)
        return
    except Exception:
        pass

    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _worker(job_id: str) -> int:
    directory = _job_dir(job_id)
    request = _read_json(directory / "request.json")
    log_path = directory / "output.log"
    command = request["command"]
    started = time.monotonic()

    _write_state(
        job_id,
        status="running",
        started_at=_utc_now(),
        heartbeat_at=_utc_now(),
        worker_pid=os.getpid(),
    )
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        process = subprocess.Popen(
            command,
            cwd=request["cwd"],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            close_fds=True,
        )
        _write_state(job_id, child_pid=process.pid, heartbeat_at=_utc_now())
        timed_out = False
        cancelled = False
        while process.poll() is None:
            if (directory / "cancel").exists():
                cancelled = True
                _stop_process_tree(process)
                break
            if time.monotonic() - started > request["timeout_seconds"]:
                timed_out = True
                _stop_process_tree(process)
                break
            _write_state(job_id, heartbeat_at=_utc_now())
            time.sleep(2)

    exit_code = process.returncode
    if cancelled:
        status = "cancelled"
    elif timed_out:
        status = "timed_out"
    else:
        status = "succeeded" if exit_code == 0 else "failed"
    result = {
        "id": job_id,
        "status": status,
        "exit_code": exit_code,
        "finished_at": _utc_now(),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "output_tail": _tail(log_path),
        "monitoring_llm_calls": 0,
    }
    execution_path = directory / "execution.json"
    if execution_path.exists():
        try:
            result["execution"] = _read_json(execution_path)
        except Exception:
            pass
    _atomic_json(directory / "result.json", result)
    (directory / "done").touch()
    _write_state(
        job_id,
        status=status,
        exit_code=exit_code,
        finished_at=result["finished_at"],
        elapsed_seconds=result["elapsed_seconds"],
        heartbeat_at=_utc_now(),
        result_path=str(directory / "result.json"),
        log_path=str(log_path),
    )
    return 0


def _public_state(job_id: str) -> dict[str, Any]:
    state = _read_json(_state_path(job_id))
    if state.get("status") in {"queued", "running"} and not _pid_exists(state.get("worker_pid")):
        state = dict(state)
        state["observed_status"] = "worker_not_running"
    result_path = _job_dir(job_id) / "result.json"
    if result_path.exists():
        result = _read_json(result_path)
        state["result"] = {
            "status": result["status"],
            "exit_code": result["exit_code"],
            "elapsed_seconds": result["elapsed_seconds"],
            "output_tail": result["output_tail"],
            "monitoring_llm_calls": result["monitoring_llm_calls"],
        }
        if "execution" in result:
            state["result"]["execution"] = result["execution"]
    return state


def _print(payload: Any, compact: bool = False) -> None:
    _safe_stdout(
        json.dumps(payload, ensure_ascii=False, indent=None if compact else 2)
    )


def _safe_stdout(value: Any) -> None:
    text = str(value)
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    safe = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
    print(safe)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Quota-armer Sonu Job Runner")
    sub = parser.add_subparsers(dest="command_name", required=True)

    submit = sub.add_parser("submit", help="Beliebigen Prozess ohne Shell starten")
    submit.add_argument("--cwd", default=os.getcwd())
    submit.add_argument("--owner", default="manual")
    submit.add_argument("--name", default="")
    submit.add_argument("--timeout", type=int, default=3600)
    submit.add_argument("--idempotency-key", default="")
    submit.add_argument("command", nargs=argparse.REMAINDER)

    agent = sub.add_parser("submit-sonu", help="Begrenzten Sonu-Agent-Job starten")
    agent.add_argument("--cwd", required=True)
    agent.add_argument("--owner", required=True, choices=["claude", "antigravity", "codex", "manual"])
    agent.add_argument("--name", default="")
    agent.add_argument("--objective", required=True)
    agent.add_argument("--authority", required=True, choices=["answer", "review", "diagnose", "change", "build", "fix"])
    agent.add_argument("--agent-mode", choices=["read-only", "workspace-write"], default="read-only")
    agent.add_argument("--input", action="append", default=[])
    agent.add_argument("--write-scope", action="append", default=[])
    agent.add_argument("--constraints", default="Keine Scope-Erweiterung.")
    agent.add_argument("--verify", action="append", default=[])
    agent.add_argument("--done", default="Auftrag erledigt und Checks dokumentiert.")
    agent.add_argument("--max-steps", type=int, default=20)
    agent.add_argument(
        "--provider",
        choices=["auto", "openrouter", "gemini", "groq", "xai", "huggingface", "ollama"],
        default="openrouter",
    )
    agent.add_argument("--timeout", type=int, default=3600)
    agent.add_argument("--idempotency-key", default="")

    status = sub.add_parser("status")
    status.add_argument("job_id")
    status.add_argument("--compact", action="store_true")

    cancel = sub.add_parser("cancel")
    cancel.add_argument("job_id")
    cancel.add_argument("--compact", action="store_true")

    wait = sub.add_parser("wait")
    wait.add_argument("job_id")
    wait.add_argument("--timeout", type=int, default=60)
    wait.add_argument("--compact", action="store_true")

    listing = sub.add_parser("list")
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--compact", action="store_true")

    tail = sub.add_parser("tail")
    tail.add_argument("job_id")
    tail.add_argument("--chars", type=int, default=4_000)

    worker = sub.add_parser("_worker")
    worker.add_argument("job_id")
    sonu = sub.add_parser("_sonu")
    sonu.add_argument("job_id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command_name == "_worker":
        return _worker(args.job_id)
    if args.command_name == "_sonu":
        return _run_sonu_job(args.job_id)
    if args.command_name == "submit":
        command = list(args.command)
        if command and command[0] == "--":
            command = command[1:]
        state = _submit(
            command=command,
            cwd=args.cwd,
            owner=args.owner,
            name=args.name,
            timeout=args.timeout,
            idempotency_key=args.idempotency_key,
            mode="command",
        )
        _print(state, compact=True)
        return 0
    if args.command_name == "submit-sonu":
        if args.agent_mode == "workspace-write":
            if args.authority not in {"change", "build", "fix"}:
                raise SystemExit("workspace-write braucht Authority change|build|fix")
            if not args.write_scope:
                raise SystemExit("workspace-write braucht mindestens einen --write-scope")
        prompt = _compose_sonu_prompt(args)
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "_sonu",
            JOB_ID_PLACEHOLDER,
        ]
        resolved_cwd = Path(args.cwd).expanduser().resolve()
        write_roots = [
            str(
                (Path(scope).expanduser() if Path(scope).is_absolute()
                 else resolved_cwd / scope).resolve()
            )
            for scope in args.write_scope
        ]
        state = _submit(
            command=command,
            cwd=args.cwd,
            owner=args.owner,
            name=args.name,
            timeout=args.timeout,
            idempotency_key=args.idempotency_key,
            mode="sonu",
            metadata={
                "prompt": prompt,
                "agent_mode": args.agent_mode,
                "authority": args.authority,
                "max_steps": max(1, min(args.max_steps, 50)),
                "preferred_provider": args.provider,
                "write_roots": write_roots,
            },
        )
        _print(state, compact=True)
        return 0
    if args.command_name == "status":
        _print(_public_state(args.job_id), compact=args.compact)
        return 0
    if args.command_name == "cancel":
        state = _public_state(args.job_id)
        if state.get("status") not in TERMINAL_STATES:
            (_job_dir(args.job_id) / "cancel").touch()
            _write_state(
                args.job_id,
                cancel_requested_at=_utc_now(),
            )
            state = _public_state(args.job_id)
        _print(state, compact=args.compact)
        return 0
    if args.command_name == "wait":
        deadline = time.monotonic() + max(0, args.timeout)
        while True:
            state = _public_state(args.job_id)
            if state.get("status") in TERMINAL_STATES or time.monotonic() >= deadline:
                _print(state, compact=args.compact)
                return 0 if state.get("status") == "succeeded" else 1
            time.sleep(1)
    if args.command_name == "list":
        states = []
        if JOBS_ROOT.exists():
            paths = sorted(
                JOBS_ROOT.glob("*/state.json"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
            for path in paths[: max(1, args.limit)]:
                try:
                    states.append(_public_state(path.parent.name))
                except Exception:
                    continue
        _print(states, compact=args.compact)
        return 0
    if args.command_name == "tail":
        _safe_stdout(_tail(_job_dir(args.job_id) / "output.log", max(1, args.chars)))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
