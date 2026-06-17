"""Sonu Selftest — Ein-Befehl-Health-Check der Laufzeit-Konfiguration.
Read-only, keine Secrets im Output (nur Vorhandensein). Run: python sonu_selftest.py
Prueft: Provider-Keys, neue Feature-Flags, Routing, Ollama-Floor, MCP-Config,
Tool-Registry, System-Prompt (inkl. Performance-Overlay).
"""
import os

_OK, _WARN, _FAIL = "  OK  ", " WARN ", " FAIL "
_problems = []


def line(state, msg):
    print(state + msg)
    if state == _FAIL:
        _problems.append(msg)


def _present(name):
    return bool((os.getenv(name) or "").strip())


def main():
    # .env laden wie Sonu (override=True)
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)
    except Exception as e:
        line(_WARN, f".env nicht geladen: {e}")

    print("\n=== Provider-Keys (nur Vorhandensein) ===")
    try:
        from cooldown_store import load_keys_for_pool
        n_keys = len(load_keys_for_pool(os.path.dirname(os.path.abspath(__file__))))
        line(_OK if n_keys > 0 else _FAIL, f"Gemini-Key-Pool: {n_keys} Keys geladen")
    except Exception as e:
        line(_WARN, f"Gemini-Key-Pool nicht pruefbar: {e}")
    for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "XAI_API_KEY", "HUGGINGFACE_API_KEY", "OPENAI_API_KEY"):
        line(_OK if _present(k) else _WARN, f"{k}: {'gesetzt' if _present(k) else 'fehlt (Fallback eingeschraenkt)'}")

    print("\n=== Feature-Flags / Routing ===")
    for k, default in (("SONU_PERFORMANCE", "0"), ("SONU_PARALLEL_TOOLS", "0"),
                       ("SONU_AUTO_PLAN", "0"), ("SONU_GOAL_ANCHOR", "1"),
                       ("SONU_REFLECT", "1"), ("SONU_STRONG_SYNTH", "1")):
        line(_OK, f"{k} = {os.getenv(k, default)}")
    rs, rc = os.getenv("ROUTE_MODEL_SIMPLE", "?"), os.getenv("ROUTE_MODEL_COMPLEX", "?")
    line(_WARN if rs == rc else _OK, f"ROUTE_MODEL_SIMPLE={rs} | COMPLEX={rc}"
         + ("  (identisch -> Routing wirkungslos!)" if rs == rc else ""))

    print("\n=== Ollama-Floor ===")
    try:
        import urllib.request, json
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            models = [m["name"] for m in json.load(r).get("models", [])]
        floor = os.getenv("OLLAMA_FALLBACK_MODEL", "llama3.2:3b")
        line(_OK if floor in models else _FAIL,
             f"Ollama up, {len(models)} Modelle; Floor '{floor}': {'da' if floor in models else 'FEHLT'}")
    except Exception as e:
        line(_WARN, f"Ollama nicht erreichbar ({e}) — Offline-Fallback aus")

    print("\n=== MCP ===")
    mcfg = (os.getenv("SONU_MCP_CONFIG", "") or "").strip()
    if not mcfg:
        line(_WARN, "SONU_MCP_CONFIG nicht gesetzt (MCP aus)")
    elif not os.path.isfile(mcfg):
        line(_FAIL, f"SONU_MCP_CONFIG zeigt auf nicht-existente Datei: {mcfg}")
    else:
        try:
            import json
            with open(mcfg, encoding="utf-8") as f:
                cfg = json.load(f)
            line(_OK if isinstance(cfg, list) else _FAIL,
                 f"MCP-Config valide: {len(cfg)} Server" if isinstance(cfg, list) else "MCP-Config ist keine Liste")
        except Exception as e:
            line(_FAIL, f"MCP-Config ungueltig: {e}")

    print("\n=== Tool-Registry & System-Prompt ===")
    try:
        import tools
        tools.get_tool_object()
        line(_OK, f"Tool-Registry baut: {len(tools._REG)} Tools")
    except Exception as e:
        line(_FAIL, f"Tool-Registry-Fehler: {e}")
    try:
        import sonu_client
        si = sonu_client.SYSTEM_INSTRUCTION
        perf = "Betriebsmodus: PERFORMANCE" in si
        line(_OK, f"System-Prompt geladen ({len(si)} chars), Performance-Overlay: {'AN' if perf else 'aus'}")
    except Exception as e:
        line(_FAIL, f"System-Prompt-Fehler: {e}")

    print("\n" + ("ALLES GRUEN" if not _problems else f"{len(_problems)} PROBLEM(E): " + "; ".join(_problems)))
    raise SystemExit(1 if _problems else 0)


if __name__ == "__main__":
    main()
