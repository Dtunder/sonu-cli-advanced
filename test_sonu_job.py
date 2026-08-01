import json
import sys
import time
from pathlib import Path

import pytest

import sonu_job


@pytest.fixture
def isolated_jobs(tmp_path, monkeypatch):
    root = tmp_path / "jobs"
    monkeypatch.setenv("SONU_JOBS_ROOT", str(root))
    monkeypatch.setattr(sonu_job, "JOBS_ROOT", root)
    return root


def test_submit_worker_and_wait_without_llm(isolated_jobs, tmp_path):
    state = sonu_job._submit(
        command=[sys.executable, "-c", "print('MONITOR_OK')"],
        cwd=str(tmp_path),
        owner="codex",
        name="smoke",
        timeout=20,
        idempotency_key="smoke-1",
        mode="command",
    )
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        current = sonu_job._public_state(state["id"])
        if current["status"] in sonu_job.TERMINAL_STATES:
            break
        time.sleep(0.1)

    assert current["status"] == "succeeded"
    assert current["result"]["monitoring_llm_calls"] == 0
    assert "MONITOR_OK" in current["result"]["output_tail"]


def test_idempotency_returns_existing_job(isolated_jobs, tmp_path, monkeypatch):
    monkeypatch.setattr(sonu_job, "_spawn_worker", lambda job_id: 1234)
    first = sonu_job._submit(
        command=[sys.executable, "-c", "pass"],
        cwd=str(tmp_path),
        owner="claude",
        name="first",
        timeout=20,
        idempotency_key="same-task",
        mode="command",
    )
    second = sonu_job._submit(
        command=[sys.executable, "-c", "print('duplicate')"],
        cwd=str(tmp_path),
        owner="claude",
        name="second",
        timeout=20,
        idempotency_key="same-task",
        mode="command",
    )
    assert second["id"] == first["id"]
    request = json.loads(
        (isolated_jobs / first["id"] / "request.json").read_text(encoding="utf-8")
    )
    assert "duplicate" not in " ".join(request["command"])


def test_read_json_retries_transient_windows_access_error(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    path.write_text('{"status": "ready"}', encoding="utf-8")
    original_read_text = Path.read_text
    attempts = {"count": 0}

    def flaky_read_text(self, *args, **kwargs):
        if self == path and attempts["count"] < 2:
            attempts["count"] += 1
            raise PermissionError("transient replace race")
        return original_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", flaky_read_text)
    assert sonu_job._read_json(path) == {"status": "ready"}
    assert attempts["count"] == 2


def test_workspace_write_requires_scope():
    parser = sonu_job._build_parser()
    args = parser.parse_args([
        "submit-sonu",
        "--cwd", ".",
        "--owner", "codex",
        "--objective", "test",
        "--authority", "change",
        "--agent-mode", "workspace-write",
    ])
    assert args.write_scope == []


def test_redacts_sensitive_command_values():
    command = ["tool", "--token", "secret", "--api-key=hidden", "ok"]
    assert sonu_job._redact_command(command) == [
        "tool", "--token", "<redacted>", "--api-key=<redacted>", "ok"
    ]


def test_safe_stdout_replaces_unencodable_console_character(monkeypatch):
    class Cp1252Output:
        encoding = "cp1252"

        def __init__(self):
            self.values = []

        def write(self, value):
            value.encode(self.encoding)
            self.values.append(value)

        def flush(self):
            pass

    output = Cp1252Output()
    monkeypatch.setattr(sys, "stdout", output)
    sonu_job._safe_stdout("bad \ufffd")
    assert "".join(output.values) == "bad ?\n"


def test_submit_resolves_job_id_before_worker_start(isolated_jobs, tmp_path, monkeypatch):
    captured = {}

    def fake_spawn(job_id):
        captured["request"] = json.loads(
            (isolated_jobs / job_id / "request.json").read_text(encoding="utf-8")
        )
        return 1234

    monkeypatch.setattr(sonu_job, "_spawn_worker", fake_spawn)
    state = sonu_job._submit(
        command=[sys.executable, "sonu_job.py", "_sonu", sonu_job.JOB_ID_PLACEHOLDER],
        cwd=str(tmp_path),
        owner="codex",
        name="placeholder",
        timeout=20,
        idempotency_key="",
        mode="sonu",
    )
    assert captured["request"]["command"][-1] == state["id"]


def test_cancel_stops_running_job_without_llm(isolated_jobs, tmp_path):
    state = sonu_job._submit(
        command=[sys.executable, "-c", "import time; time.sleep(30)"],
        cwd=str(tmp_path),
        owner="codex",
        name="cancel",
        timeout=60,
        idempotency_key="cancel-1",
        mode="command",
    )
    sonu_job.main(["cancel", state["id"], "--compact"])
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        current = sonu_job._public_state(state["id"])
        if current["status"] in sonu_job.TERMINAL_STATES:
            break
        time.sleep(0.1)
    assert current["status"] == "cancelled"
    assert current["result"]["monitoring_llm_calls"] == 0
