#!/usr/bin/env python3
"""gemini_batch.py - Gemini Batch-API Helper (~50% guenstiger, async bis 48h).

Fuer NICHT-interaktive Massenarbeit (batch_researcher, generate_100_problems, ghost).
Bewusst NICHT in den Live-Loop verdrahtet und OHNE Live-Call verifiziert -> vor
Produktiveinsatz EINMAL mit echtem Key testen. Nutzt denselben Key-Loader wie SonuClient.

API (gegen google-genai Docs, Stand 06/2026):
  client.batches.create(model=..., src=[{'contents':[...]}, ...]) -> job
  client.batches.get(name=job.name).state.name in JOB_STATE_{PENDING,RUNNING,SUCCEEDED,...}
  Ergebnisse: job.dest.inlined_responses[i].response

Usage:
  from gemini_batch import run
  texts = run(["Prompt A", "Prompt B", ...])          # submit + poll
  # oder getrennt:
  name = submit([...]); texts = poll(name)
"""
import os
import time
from typing import List, Optional


def _client():
    from google import genai
    from sonu_client import SonuClient
    base = os.path.dirname(os.path.abspath(__file__))
    keys = SonuClient.__new__(SonuClient)._load_keys(base)
    if not keys:
        raise RuntimeError("Kein Gemini-Key gefunden (DPAPI/.env).")
    return genai.Client(api_key=keys[0])


def submit(prompts: List[str], model: str = "gemini-3.5-flash") -> str:
    """Reicht eine Liste Prompts als EINEN Batch-Job ein. Gibt job.name zurueck."""
    client = _client()
    from google.genai import types
    reqs = [{"contents": [types.Content(role="user", parts=[types.Part(text=p)])]} for p in prompts]
    job = client.batches.create(model=model, src=reqs)
    return job.name


def poll(job_name: str, interval: int = 30, timeout: int = 6 * 3600) -> List[str]:
    """Pollt bis Endzustand. Gibt die Liste der Antwort-Texte zurueck (oder wirft)."""
    client = _client()
    done = {"JOB_STATE_SUCCEEDED", "JOB_STATE_FAILED", "JOB_STATE_CANCELLED", "JOB_STATE_EXPIRED"}
    start = time.time()
    state = "JOB_STATE_PENDING"
    while True:
        job = client.batches.get(name=job_name)
        state = getattr(job.state, "name", str(job.state))
        if state in done:
            break
        if time.time() - start > timeout:
            raise TimeoutError(f"Batch {job_name} nicht fertig ({state}) nach {timeout}s")
        time.sleep(interval)
    if state != "JOB_STATE_SUCCEEDED":
        raise RuntimeError(f"Batch {job_name} endete als {state}")
    out: List[str] = []
    for r in (getattr(job.dest, "inlined_responses", None) or []):
        try:
            out.append(r.response.candidates[0].content.parts[0].text)
        except Exception:
            out.append("")
    return out


def run(prompts: List[str], model: str = "gemini-3.5-flash", interval: int = 30) -> List[str]:
    """Convenience: submit + poll in einem."""
    return poll(submit(prompts, model), interval=interval)


if __name__ == "__main__":
    import sys
    print("gemini_batch: submit/poll/run Helper. Braucht 1 Live-Test vor Verdrahtung.", file=sys.stderr)
    if len(sys.argv) > 1:
        for t in run(sys.argv[1:]):
            print(t)
            print("-" * 40)
