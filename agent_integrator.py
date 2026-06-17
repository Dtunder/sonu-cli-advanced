"""
Agent Integrator — Kybernetischer Glue-Layer.

Bindet alle Phase-1-4-Module in den SonuClient-Loop ein:
  pre_llm_call()   → swarm_cache Lookup (vor jedem LLM-Call)
  post_llm_call()  → swarm_cache Store (nach erfolgreichem LLM-Call)
  pre_tool()       → local_linter + graph_context (vor Write/Replace)
  post_tool()      → telemetry_slicer (bei Fehlern in Tool-Results)
  startup()        → HealthMonitor starten
  status()         → aggregierter Status aller Module

Kein Import von sonu_client hier (verhindert Zirkularimport).
"""
import logging
import os
import threading
from typing import Optional

logger = logging.getLogger("sonu.integrator")

# Lazy imports — Module werden erst beim ersten Aufruf geladen
_cache = None
_cache_lock = threading.Lock()


def _get_cache():
    global _cache
    if _cache is not None:
        return _cache
    with _cache_lock:
        if _cache is None:
            try:
                from swarm_prompt_cache import SwarmPromptCache
                db = os.path.join(os.path.dirname(__file__), "logs", "swarm_cache.db")
                os.makedirs(os.path.dirname(db), exist_ok=True)
                _cache = SwarmPromptCache(db_path=db, similarity_threshold=0.50)
                logger.info("[Integrator] SwarmPromptCache initialisiert: %s", db)
            except Exception as e:
                logger.warning("[Integrator] SwarmPromptCache nicht verfügbar: %s", e)
                _cache = _NullCache()
    return _cache


class _NullCache:
    """Fallback wenn swarm_prompt_cache nicht ladbar ist."""
    def get(self, prompt): return None
    def set(self, prompt, response): pass


# ------------------------------------------------------------------ #
# Pre/Post LLM-Call                                                    #
# ------------------------------------------------------------------ #

def pre_llm_call(user_input: str) -> Optional[str]:
    """
    Prüft den SwarmCache vor jedem LLM-Call.
    Inklusive Negative-Cache Check.
    """
    if not isinstance(user_input, str) or not user_input.strip():
        return None
    
    cache = _get_cache()
    
    # Negative Cache Check
    if hasattr(cache, "is_negative"):
        neg_reason = cache.is_negative(user_input)
        if neg_reason:
            logger.warning("[Integrator] NEGATIVE CACHE HIT: %s", neg_reason)
            return f"[Abgelehnt durch Integrator]: {neg_reason}"

    try:
        result = cache.get(user_input)
        if result:
            logger.info("[Integrator] CACHE HIT — %d Chars zurückgegeben.", len(result))
        return result
    except Exception as e:
        logger.debug("[Integrator] Cache-Lookup Fehler: %s", e)
        return None


def post_llm_call(user_input: str, response: str):
    """
    Speichert LLM-Antwort im SwarmCache nach erfolgreichem Call.
    Nur bei String-Inputs (keine Tool-Response-Arrays).
    """
    if not isinstance(user_input, str) or not user_input.strip():
        return
    if not response or not response.strip():
        return
    
    # Verhindere das Cachen von unvollständigen, fehlgeschlagenen oder zu kurzen Berichten
    resp_stripped = response.strip()
    resp_lower = resp_stripped.lower()
    if (resp_stripped.startswith("[Unvollstaendig") or 
        resp_stripped.startswith("[Abgelehnt") or 
        "fehler bei der recherche" in resp_lower or
        "winerror" in resp_lower or
        "socket" in resp_lower or
        len(resp_stripped) < 30):
        logger.debug("[Integrator] Response nicht gecacht (ungültig oder zu kurz).")
        return

    try:
        _get_cache().set(user_input, response)
        logger.debug("[Integrator] Response gecacht (%d chars).", len(response))
    except Exception as e:
        logger.debug("[Integrator] Cache-Store Fehler: %s", e)


# ------------------------------------------------------------------ #
# Pre/Post Tool-Call                                                   #
# ------------------------------------------------------------------ #

# Tools die Code schreiben und Linter-Check rechtfertigen
_WRITE_TOOLS  = {"write_file", "replace", "edit_many", "apply_patch"}
# Tools die Dateilesungen auslösen und Graph-Kontext rechtfertigen
_READ_TOOLS   = {"read_file", "grep_search", "list_directory"}
# Workspace-Root: wird beim ersten Aufruf bestimmt
_workspace_root: Optional[str] = None


def _get_workspace_root() -> str:
    global _workspace_root
    if _workspace_root is None:
        _workspace_root = os.path.dirname(os.path.abspath(__file__))
    return _workspace_root


def pre_tool(tool_name: str, args: dict) -> dict:
    """
    Wird vor jedem Tool-Dispatch aufgerufen.
    Gibt enriched args zurück (z.B. mit Graph-Kontext injiziert).
    Seiteneffekte: lokaler Linter-Check bei Write-Tools.
    """
    enriched = dict(args)

    # Graph-Kontext: bei Read-Tools Dependency-Skelette vorbereiten
    if tool_name in _READ_TOOLS:
        path = _extract_path(args)
        if path and path.endswith(".py") and os.path.isfile(path):
            try:
                from graph_context import build_dependency_context
                dep_ctx = build_dependency_context(path, _get_workspace_root(), max_depth=2)
                if dep_ctx:
                    enriched["__graph_context__"] = dep_ctx
                    logger.info(
                        "[Integrator] Graph-Kontext injiziert (%d chars) für %s",
                        len(dep_ctx), os.path.basename(path)
                    )
            except Exception as e:
                logger.debug("[Integrator] graph_context Fehler: %s", e)

    return enriched


def post_tool(tool_name: str, args: dict, result: str) -> str:
    """
    Wird nach jedem Tool-Dispatch aufgerufen.
    - Linter-Check nach Write-Tools (0-Token-Fix).
    - Telemetry-Slicing bei Fehler-Strings.
    Gibt (potenziell modifizierten) result-String zurück.
    """
    # Linter nach Write-Tools
    if tool_name in _WRITE_TOOLS:
        path = _extract_path(args)
        if path and path.endswith(".py") and os.path.isfile(path):
            try:
                from local_linter import check_syntax, run_formatter_and_fixer
                ok, msg = check_syntax(path)
                if not ok:
                    logger.warning("[Integrator] Syntax-Fehler nach %s: %s — starte Auto-Fix.", tool_name, msg)
                    run_formatter_and_fixer(path)
                    ok2, msg2 = check_syntax(path)
                    if ok2:
                        result = result + "\n[AutoLint OK] Syntax nach Auto-Fix valide."
                    else:
                        result = result + (
                            f"\n[VERIFY-FAIL] Dein Edit an {os.path.basename(path)} erzeugt einen Syntaxfehler: "
                            f"{msg2 or msg}. Auto-Fix hat es NICHT behoben. Lies die betroffene Stelle "
                            f"(read_file) und korrigiere sie jetzt, bevor du weitermachst."
                        )
                else:
                    logger.debug("[Integrator] Syntax OK nach %s.", tool_name)
            except Exception as e:
                logger.debug("[Integrator] local_linter Fehler: %s", e)

    # Telemetry-Slicing bei Traceback-artigen Ergebnissen
    if _looks_like_traceback(result):
        try:
            from telemetry_slicer import slice_traceback
            sliced = slice_traceback(result)
            if sliced and len(sliced) < len(result):
                savings = len(result) - len(sliced)
                logger.info("[Integrator] Traceback komprimiert, %d Zeichen gespart.", savings)
                return sliced
        except Exception as e:
            logger.debug("[Integrator] telemetry_slicer Fehler: %s", e)

    return result


# ------------------------------------------------------------------ #
# Startup / Status                                                     #
# ------------------------------------------------------------------ #

def startup(workspace_root: Optional[str] = None):
    """
    Muss einmalig beim Start von SonuClient aufgerufen werden.
    Startet den HealthMonitor-Thread und setzt den Workspace-Root.
    """
    global _workspace_root
    if workspace_root:
        _workspace_root = workspace_root

    try:
        from health_monitor import get_monitor
        mon = get_monitor()
        logger.info("[Integrator] HealthMonitor gestartet (TID=%s).", mon.ident)
    except Exception as e:
        logger.warning("[Integrator] HealthMonitor-Start fehlgeschlagen: %s", e)

    # Cache pre-warm (leises Init)
    _get_cache()
    logger.info("[Integrator] Startup abgeschlossen. Workspace: %s", _workspace_root)


def get_status() -> str:
    """Aggregierter Status aller integrierten Module."""
    lines = ["=== Sonu Agent Integrator Status ==="]

    # HealthMonitor
    try:
        from health_monitor import get_monitor
        mon = get_monitor()
        lines.append(mon.get_status_line())
    except Exception as e:
        lines.append(f"[Health] Nicht verfügbar: {e}")

    # SwarmCache
    try:
        cache = _get_cache()
        if hasattr(cache, 'db_path'):
            db_size = os.path.getsize(cache.db_path) if os.path.exists(cache.db_path) else 0
            lines.append(f"[Cache] {cache.db_path} ({db_size // 1024}KB)")
        else:
            lines.append("[Cache] NullCache (Fallback aktiv)")
    except Exception as e:
        lines.append(f"[Cache] Fehler: {e}")

    return "\n".join(lines)


# ------------------------------------------------------------------ #
# Interne Hilfsfunktionen                                             #
# ------------------------------------------------------------------ #

def _extract_path(args: dict) -> Optional[str]:
    for key in ("path", "file_path", "filepath", "target", "AbsolutePath", "TargetFile"):
        val = args.get(key)
        if val and isinstance(val, str):
            return val
    return None


def _looks_like_traceback(text: str) -> bool:
    if not isinstance(text, str):
        return False
    return "Traceback (most recent call last)" in text or (
        "Error:" in text and "File \"" in text
    )


# ------------------------------------------------------------------ #
# Self-Test                                                            #
# ------------------------------------------------------------------ #

def run_test():
    import sys
    print("Running agent_integrator.py self-test...")

    startup()

    # Test 1: Cache round-trip
    prompt   = "Was ist die Hauptfunktion von sonu_client.py?"
    response = "Die Klasse SonuClient verwaltet den Gemini-Chat-Loop mit Key-Rotation."
    post_llm_call(prompt, response)
    cached = pre_llm_call(prompt)
    assert cached == response, f"Cache round-trip fehlgeschlagen: {cached}"
    print("[OK] Cache round-trip bestanden.")

    # Test 2: pre_tool mit nicht-Python-Datei (kein Crash)
    result = pre_tool("read_file", {"path": "nonexistent.txt"})
    assert isinstance(result, dict), "pre_tool soll dict zurückgeben"
    print("[OK] pre_tool mit nicht-Python-Datei kein Crash.")

    # Test 3: post_tool mit Traceback-String
    fake_tb = (
        'Traceback (most recent call last):\n'
        '  File "sonu_client.py", line 42, in run_agent_turn\n'
        '    resp = self._send(user_input)\n'
        'KeyError: "model"\n'
    )
    sliced = post_tool("run_shell", {}, fake_tb)
    # Entweder sliced oder original — kein Crash
    assert isinstance(sliced, str), "post_tool soll str zurückgeben"
    print("[OK] post_tool Traceback-Slicing kein Crash.")

    # Test 4: Status-Line
    status = get_status()
    assert "Integrator" in status or "Health" in status, f"Status leer: {status}"
    print("[OK] get_status() liefert Inhalt.")

    print("agent_integrator.py SELF-TEST PASSED!")
    return True


if __name__ == "__main__":
    import argparse
    import sys
    logging.basicConfig(level=logging.INFO)
    p = argparse.ArgumentParser(description="Sonu Agent Integrator")
    p.add_argument("--test",   action="store_true", help="Self-Test")
    p.add_argument("--status", action="store_true", help="Status ausgeben")
    args = p.parse_args()

    if args.test:
        sys.exit(0 if run_test() else 1)
    elif args.status:
        startup()
        print(get_status())
    else:
        p.print_help()
