#!/usr/bin/env python3
"""secure_keys.py - Windows-DPAPI Key-Store fuer Gemini-Keys.

Verschluesselt die Keys (CurrentUser-DPAPI) in einen Store, sodass sie NICHT mehr im
Klartext in der .env liegen muessen. Druckt NIE Key-Werte. Pure ctypes, keine Extra-Deps.

CLI:
  python secure_keys.py store [--env PATH] [--from-file PATH]
       # Keys -> verschluesselter Store. Quelle: --from-file, sonst GEMINI_KEY_POOL/
       # GEMINI_API_KEY aus der .env, sonst (Fallback) die in GEMINI_KEY_FILE
       # referenzierte Datei (z.B. nach 'purge-env', wenn die .env entkernt ist).
  python secure_keys.py count                # Anzahl Keys im Store (kein Wert)
API (fuer Agents):
  from secure_keys import load_keys           # -> list[str] aus dem Store (Fallback [])
"""
import ctypes, ctypes.wintypes as wt, os, re, sys, json

STORE = os.path.join(os.path.expanduser("~"), ".claude", "secrets", "gemini_keys.dpapi")


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _mkblob(data):
    buf = ctypes.create_string_buffer(bytes(data), len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _protect(data: bytes) -> bytes:
    src, _keep = _mkblob(data)
    out = _BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _unprotect(data: bytes) -> bytes:
    src, _keep = _mkblob(data)
    out = _BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def load_keys():
    """Entschluesselt den Store -> list[str]. Leere Liste wenn kein Store/Fehler (Fallback)."""
    try:
        with open(STORE, "rb") as f:
            return json.loads(_unprotect(f.read()).decode("utf-8"))
    except Exception:
        return []


def _keys_from_env(env_path):
    vals = {}
    try:
        from dotenv import dotenv_values
        vals = dotenv_values(env_path)
    except Exception:
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for ln in f:
                    ln = ln.strip()
                    if "=" in ln and not ln.startswith("#"):
                        k, v = ln.split("=", 1)
                        vals[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass
    keys = []
    for name in ("GEMINI_KEY_POOL", "GEMINI_API_KEY"):
        for part in str((vals or {}).get(name, "")).split(","):
            part = part.strip().strip('"').strip("'")
            if part:
                keys.append(part)
    return list(dict.fromkeys(keys))


def _keys_from_file(path):
    keys = []
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            for ln in f:
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    keys.append(ln.strip('"').strip("'"))
    except Exception:
        pass
    return list(dict.fromkeys(keys))


def _env_value(env_path, name):
    try:
        from dotenv import dotenv_values
        return str((dotenv_values(env_path) or {}).get(name, "")).strip().strip('"').strip("'")
    except Exception:
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for ln in f:
                    ln = ln.strip()
                    if ln.startswith(name) and "=" in ln:
                        return ln.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "store":
        env = r"C:\Users\user\sonu-cli-advanced\.env"
        if "--env" in argv:
            env = argv[argv.index("--env") + 1]
        keys = []
        if "--from-file" in argv:
            keys = _keys_from_file(argv[argv.index("--from-file") + 1])
        if not keys:
            keys = _keys_from_env(env)
        if not keys:
            # Fallback: GEMINI_KEY_FILE aus der .env (nach 'purge-env' liegen die
            # Keys nur noch dort, nicht mehr inline als GEMINI_KEY_POOL).
            kf = _env_value(env, "GEMINI_KEY_FILE")
            if kf:
                if not os.path.isabs(kf):
                    kf = os.path.join(os.path.dirname(env), kf)
                keys = _keys_from_file(kf)
        if not keys:
            print("NO_KEYS (weder --from-file noch GEMINI_KEY_POOL/-FILE in der .env)", file=sys.stderr)
            return 1
        os.makedirs(os.path.dirname(STORE), exist_ok=True)
        with open(STORE, "wb") as f:
            f.write(_protect(json.dumps(keys).encode("utf-8")))
        print(f"[gespeichert: {len(keys)} Keys -> {STORE}]")
        return 0
    if cmd == "count":
        print(f"store keys: {len(load_keys())}")
        return 0
    if cmd == "purge-env":
        import shutil
        from datetime import datetime
        env = r"C:\Users\user\sonu-cli-advanced\.env"
        if "--env" in argv:
            env = argv[argv.index("--env") + 1]
        if not load_keys():
            print("ABBRUCH: Store leer - erst 'store' ausfuehren.", file=sys.stderr)
            return 1
        if not os.path.exists(env):
            print(f"NO_ENV: {env}", file=sys.stderr)
            return 1
        with open(env, "r", encoding="utf-8") as f:
            lines = f.readlines()
        out, changed = [], 0
        for ln in lines:
            m = re.match(r"^(\s*(?:GEMINI_KEY_POOL|GEMINI_API_KEY)\s*=).*$", ln.rstrip("\n"))
            if m:
                out.append(m.group(1) + "\n")
                changed += 1
            else:
                out.append(ln)
        if changed == 0:
            print("[keine GEMINI_KEY_POOL/GEMINI_API_KEY-Zeile gefunden]")
            return 0
        bak = env + ".bak.purge." + datetime.now().strftime("%Y%m%d%H%M%S")
        shutil.copy2(env, bak)
        with open(env, "w", encoding="utf-8") as f:
            f.writelines(out)
        print(f"[.env entkernt: {changed} Key-Zeile(n) geleert; Keys nur noch im DPAPI-Store. Backup: {bak}]")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
