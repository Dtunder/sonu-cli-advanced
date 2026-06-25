import os
import sys
import time
import subprocess
import json
import logging
import urllib.request
import urllib.error
from typing import List, Dict, Any

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("MultiJules")

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    console = Console()
except ImportError:
    class MockConsole:
        def print(self, *args, **kwargs):
            print(*args)
    console = MockConsole()

class MultiJulesCoordinator:
    """
    Framework to divide a complex coding task into multiple subtasks,
    delegate them to parallel Jules sessions, and consolidate the results.
    """
    def __init__(self, delegator_path: str = None):
        self.script_dir = os.path.dirname(os.path.abspath(__file__))
        self.delegator_path = delegator_path or os.path.join(self.script_dir, "jules_delegator.py")
        if not os.path.exists(self.delegator_path):
            log.warning(f"jules_delegator.py not found at {self.delegator_path}. Delegation will fail if not available.")

    def split_task_mock(self, complex_task: str, num_subtasks: int = 2) -> List[str]:
        """
        Fallback mock implementation to split a complex task.
        """
        log.info(f"Using mock task splitter to create {num_subtasks} subtasks...")
        subtasks = []
        for i in range(1, num_subtasks + 1):
            subtasks.append(f"Part {i} of complex task: {complex_task}. Ensure you only do part {i}.")
        return subtasks

    def split_task(self, complex_task: str) -> List[str]:
        """
        Attempts to use Gemini API to intelligently split the task.
        Falls back to mock splitting if API key is missing or request fails.
        """
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            log.info("No GEMINI_API_KEY found in environment. Falling back to mock task splitting.")
            return self.split_task_mock(complex_task)

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
        prompt = (
            f"You are an AI task coordinator for an autonomous coding agent framework. "
            f"Split the following complex task into 2 to 4 distinct, independent subtasks "
            f"that can be executed in parallel. "
            f"Return ONLY a valid JSON array of strings, where each string is a clear, "
            f"actionable prompt for a coding agent. Do not include markdown blocks or any other text.\n\n"
            f"Task: {complex_task}"
        )

        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}]
        }).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

        try:
            log.info("Requesting task decomposition from Gemini API...")
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                data = json.loads(body)
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()

                # Strip markdown code blocks if the LLM included them
                if text.startswith("```json"):
                    text = text[7:]
                if text.startswith("```"):
                    text = text[3:]
                if text.endswith("```"):
                    text = text[:-3]

                subtasks = json.loads(text.strip())
                if isinstance(subtasks, list) and len(subtasks) > 0:
                    log.info(f"Successfully split task into {len(subtasks)} subtasks via LLM.")
                    return subtasks
                else:
                    log.warning("LLM returned valid JSON, but not a list of strings.")
        except Exception as e:
            log.error(f"Failed to split task via LLM: {e}")

        return self.split_task_mock(complex_task)

    def delegate_subtasks(self, subtasks: List[str]) -> List[Dict[str, Any]]:
        """
        Spawns a jules_delegator.py session for each subtask.
        """
        launched_tasks = []
        log_dir = os.path.join(self.script_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)

        for i, task_prompt in enumerate(subtasks, start=1):
            log.info(f"Spawning Jules session for subtask {i}: {task_prompt[:60]}...")
            cmd = [sys.executable, self.delegator_path, task_prompt]
            log_file_path = os.path.join(log_dir, f"multi_jules_task_{i}_{int(time.time())}.log")

            try:
                log_file = open(log_file_path, "w", encoding="utf-8")
                proc = subprocess.Popen(
                    cmd,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    cwd=self.script_dir
                )
                launched_tasks.append({
                    "id": i,
                    "prompt": task_prompt,
                    "proc": proc,
                    "log_file": log_file_path,
                    "status": "RUNNING"
                })
                log.info(f"Subtask {i} started with PID {proc.pid}")

                # Stagger starts to avoid rate limiting
                time.sleep(3)
            except Exception as e:
                log.error(f"Failed to start subtask {i}: {e}")

        return launched_tasks

    def wait_and_consolidate(self, launched_tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Waits for all spawned sessions to complete and consolidates the results.
        """
        if not launched_tasks:
            log.warning("No tasks were launched to consolidate.")
            return {"total": 0, "success": 0, "failed": 0, "details": []}

        log.info("Waiting for all Jules sessions to complete. This may take a while...")
        total_tasks = len(launched_tasks)
        completed_tasks = 0

        while completed_tasks < total_tasks:
            completed_tasks = 0
            for task in launched_tasks:
                if task["status"] == "RUNNING":
                    retcode = task["proc"].poll()
                    if retcode is not None:
                        task["status"] = "SUCCESS" if retcode == 0 else "FAILED"
                        task["retcode"] = retcode
                        log.info(f"Subtask {task['id']} completed with status: {task['status']} (Code: {retcode})")

                if task["status"] != "RUNNING":
                    completed_tasks += 1

            if completed_tasks < total_tasks:
                time.sleep(15) # Poll every 15 seconds

        log.info("All subtasks have finished. Consolidating results...")

        results = {
            "total": total_tasks,
            "success": sum(1 for t in launched_tasks if t["status"] == "SUCCESS"),
            "failed": sum(1 for t in launched_tasks if t["status"] == "FAILED"),
            "details": launched_tasks
        }

        # Prototype consolidation logic: just report the statuses.
        # Future enhancement: LLM checks all changes, resolves git conflicts if any,
        # and verifies the overall code integration.
        return results

    def run_complex_task(self, complex_task: str, subtasks: List[str] = None) -> Dict[str, Any]:
        if hasattr(console, "print"):
            console.print(Panel.fit("[bold cyan]🤖 Multi-Jules Task Coordinator[/bold cyan]", style="blue"))

        if not subtasks:
            subtasks = self.split_task(complex_task)

        if hasattr(console, "print"):
            table = Table(title="Subtasks to Delegate", show_header=True)
            table.add_column("ID", justify="center")
            table.add_column("Prompt")
            for i, st in enumerate(subtasks, start=1):
                table.add_row(str(i), st)
            console.print(table)

        tasks = self.delegate_subtasks(subtasks)
        results = self.wait_and_consolidate(tasks)

        if hasattr(console, "print"):
            console.print(f"\n[bold green]Consolidation Complete![/bold green]")
            console.print(f"Success: {results['success']}/{results['total']}")
            if results['failed'] > 0:
                console.print(f"[bold red]Failed: {results['failed']}[/bold red]")

        return results

def main():
    if len(sys.argv) < 2:
        print("Usage: python multi_jules_coordinator.py '<complex_task_description>'")
        print("       python multi_jules_coordinator.py --test-mock")
        sys.exit(1)

    arg = sys.argv[1]
    coordinator = MultiJulesCoordinator()

    if arg == "--test-mock":
        log.info("Running a test mock of task splitting...")
        subtasks = coordinator.split_task_mock("Implement a fully functional web server with database backend and caching.")
        for i, s in enumerate(subtasks):
            print(f"{i+1}: {s}")
        sys.exit(0)

    coordinator.run_complex_task(arg)

if __name__ == "__main__":
    main()
