"""Sonu Selftest — Ein-Befehl-Health-Check der Laufzeit-Konfiguration.
Read-only, keine Secrets im Output (nur Vorhandensein). Run: python sonu_selftest.py
Prueft: Provider-Keys, neue Feature-Flags, Routing, Ollama-Floor, MCP-Config,
Tool-Registry, System-Prompt (inkl. Performance-Overlay).
"""
import os
import sys
import time
from sonu_version import __version__

_OK, _WARN, _FAIL = "  OK  ", " WARN ", " FAIL "
_problems = []
_warnings = []


def line(state, msg):
    print(state + msg)
    if state == _FAIL:
        _problems.append(msg)
    elif state == _WARN:
        _warnings.append(msg)


def _present(name):
    return bool((os.getenv(name) or "").strip())


def _probe_models(url, key, header="Authorization"):
    """Read-only Provider-Probe; gibt weder Key noch Response-Body aus."""
    import json
    import urllib.error
    import urllib.request

    value = f"Bearer {key}" if header == "Authorization" else key
    req = urllib.request.Request(
        url,
        headers={
            header: value,
            "Accept": "application/json",
            "User-Agent": f"Sonu-CLI/{__version__} health-check",
        },
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            payload = json.load(response)
            rows = payload.get("data", payload.get("models", []))
            ids = {
                item.get("id") or item.get("name")
                for item in rows
                if isinstance(item, dict)
            }
            return response.status, int((time.monotonic() - started) * 1000), ids
    except urllib.error.HTTPError as exc:
        return exc.code, int((time.monotonic() - started) * 1000), set()
    except Exception:
        return 0, int((time.monotonic() - started) * 1000), set()


def main():
    _problems.clear()
    _warnings.clear()
    # .env laden wie Sonu (override=True)
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)
    except Exception as e:
        line(_WARN, f".env nicht geladen: {e}")

    disabled_providers = {
        item.strip().lower()
        for item in os.getenv("SONU_DISABLED_PROVIDERS", "").split(",")
        if item.strip()
    }

    print("\n=== Provider-Keys (nur Vorhandensein) ===")
    try:
        from cooldown_store import load_keys_for_pool
        n_keys = len(load_keys_for_pool(os.path.dirname(os.path.abspath(__file__))))
        line(_OK if n_keys > 0 else _FAIL, f"Gemini-Key-Pool: {n_keys} Keys geladen")
    except Exception as e:
        line(_WARN, f"Gemini-Key-Pool nicht pruefbar: {e}")
    provider_keys = (
        ("groq", "GROQ_API_KEY"),
        ("openrouter", "OPENROUTER_API_KEY"),
        ("xai", "XAI_API_KEY"),
        ("huggingface", "HF_TOKEN"),
    )
    for provider_name, key_name in provider_keys:
        if provider_name in disabled_providers:
            line(_OK, f"{key_name}: Provider explizit deaktiviert")
        else:
            line(
                _OK if _present(key_name) else _WARN,
                f"{key_name}: {'gesetzt' if _present(key_name) else 'fehlt (Fallback eingeschraenkt)'}",
            )

    if "--live" in sys.argv:
        print("\n=== Live Provider Readiness (keine Generation) ===")
        from cooldown_store import CooldownStore, load_keys_for_pool
        from providers import PROVIDERS

        gemini_keys = load_keys_for_pool(os.path.dirname(os.path.abspath(__file__)))
        gemini_results = [
            _probe_models(
                "https://generativelanguage.googleapis.com/v1beta/models",
                key,
                header="x-goog-api-key",
            )
            for key in gemini_keys
        ]
        gemini_ok = sum(status == 200 for status, _, _ in gemini_results)
        cooldown_store = CooldownStore(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "keys_cooldown.json"),
            gemini_keys,
        )
        quarantined_auth = sum(
            status == 403
            and (cooldown_store.key_entry(index) or {}).get("kind") == "auth"
            for index, (status, _, _) in enumerate(gemini_results)
        )
        unexpected_failures = len(gemini_results) - gemini_ok - quarantined_auth
        status_counts = {}
        available_gemini_models = set()
        for status, _, model_ids in gemini_results:
            status_counts[status] = status_counts.get(status, 0) + 1
            if status == 200:
                available_gemini_models.update(
                    model_id.removeprefix("models/")
                    for model_id in model_ids
                    if model_id
                )
        line(
            _OK if gemini_ok and unexpected_failures == 0 else _WARN,
            f"Gemini-Key-Pool live: {gemini_ok} authentifiziert, {quarantined_auth} Auth-quarantänisiert; "
            f"HTTP-Status {dict(sorted(status_counts.items()))}",
        )
        required_gemini_models = {
            os.getenv("GEMINI_MODEL") or "gemini-3.5-flash",
            os.getenv("ROUTE_MODEL_SIMPLE", "gemini-2.5-flash"),
            os.getenv("ROUTE_MODEL_COMPLEX", "gemini-3.5-flash"),
        }
        missing_gemini_models = sorted(required_gemini_models - available_gemini_models)
        line(
            _FAIL if missing_gemini_models else _OK,
            "Gemini-Routingmodelle vorhanden"
            if not missing_gemini_models
            else f"Gemini-Routingmodelle fehlen: {', '.join(missing_gemini_models)}",
        )

        endpoints = {
            "groq": "https://api.groq.com/openai/v1/models",
            "openrouter": "https://openrouter.ai/api/v1/models",
            "xai": "https://api.x.ai/v1/models",
            "huggingface": "https://router.huggingface.co/v1/models",
        }
        for provider_name, url in endpoints.items():
            if provider_name in disabled_providers:
                line(_OK, f"{provider_name}: explizit aus automatischem Routing genommen")
                continue
            config = PROVIDERS[provider_name]
            key = os.getenv(config["env_var"], "")
            if not key:
                continue
            status, latency_ms, model_ids = _probe_models(url, key)
            required_models = {config["default_model"]}
            if provider_name == "openrouter":
                required_models.add("moonshotai/kimi-k3")
            missing_models = sorted(required_models - model_ids)
            if status == 200 and not missing_models:
                state = _OK
                detail = f"bereit, {latency_ms}ms, Pflichtmodelle vorhanden"
            elif status == 200:
                state = _FAIL
                detail = f"HTTP 200, aber Pflichtmodelle fehlen: {', '.join(missing_models)}"
            else:
                state = _WARN
                detail = f"nicht nutzbar (HTTP {status or 'Netzwerkfehler'}, {latency_ms}ms)"
            line(state, f"{provider_name}: {detail}")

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
        line(_OK, "SONU_MCP_CONFIG nicht gesetzt (optionale MCP-Erweiterung aus)")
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

    if _problems:
        summary = f"{len(_problems)} PROBLEM(E): " + "; ".join(_problems)
    elif _warnings:
        summary = f"LAUFFAEHIG MIT {len(_warnings)} WARNUNG(EN)"
    else:
        summary = "ALLES GRUEN"
    print("\n" + summary)
    raise SystemExit(1 if _problems else 0)


if __name__ == "__main__":
    main()
