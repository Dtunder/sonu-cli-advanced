
import asyncio
import functools
import os
import glob
import re

# Annahme: Die originalen synchronen Funktionen sind in einem 'sync_tools' Modul verfügbar
# Für diese initiale Implementierung werden sie hier simuliert oder direkt aufgerufen.

async def run_in_executor(func, *args, **kwargs):
    """
    Führt eine synchrone Funktion in einem Thread-Pool-Executor aus, um sie nicht-blockierend zu machen.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, functools.partial(func, *args, **kwargs))

# --- Asynchrone Wrapper für Dateisystem-Operationen ---

async def async_read_file(path: str, start_line: int = None, end_line: int = None) -> str:
    """
    Asynchroner Wrapper für read_file.
    """
    # Hier würde der Aufruf der originalen synchronen read_file Funktion erfolgen
    # Für die Demonstration rufen wir eine simulierte synchrone Funktion auf.
    def _sync_read_file(p, s, e):
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                if s is not None or e is not None:
                    lines = f.readlines()
                    start = (s - 1) if s else 0
                    end = e if e else len(lines)
                    content = "".join(lines[start:end])
                    return content if content else "(Kein Inhalt im Bereich)"
                content = f.read()
            return content if content else "(Datei leer)"
        except Exception as ex:
            return f"FEHLER beim Lesen von '{p}': {ex}"

    return await run_in_executor(_sync_read_file, path, start_line, end_line)

async def async_grep_search(pattern: str, path: str = ".", context: int = 0) -> str:
    """
    Asynchroner Wrapper für grep_search.
    """
    def _sync_grep_search(patt, p, ctx):
        # Dies ist eine vereinfachte synchrone Version für die Demonstration
        # Die echte grep_search Logik aus tools.py wäre hier integriert.
        matches = []
        try:
            regex = re.compile(patt, re.IGNORECASE)
        except re.error as e:
            return f"Ungueltiger Regex: {e}"
        
        for root, _, files in os.walk(p):
            for fname in files:
                fpath = os.path.join(root, fname)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        lines = f.readlines()
                    for i, line in enumerate(lines):
                        if regex.search(line):
                            s, e = max(0, i - ctx), min(len(lines), i + ctx + 1)
                            block = [f"{j+1:4}: {'>> ' if j==i else '   '}{lines[j].strip()[:200]}" for j in range(s, e)]
                            matches.append(f"--- {fpath} ---\n" + "\n".join(block))
                            if len(matches) >= 5:
                                return "\n\n".join(matches) + "\n[Limit erreicht]"
                except Exception:
                    continue
        return "\n\n".join(matches) if matches else "Keine Treffer."

    return await run_in_executor(_sync_grep_search, pattern, path, context)

async def async_find_files(pattern: str, path: str = ".") -> str:
    """
    Asynchroner Wrapper für find_files.
    """
    def _sync_find_files(patt, p):
        try:
            files = glob.glob(os.path.join(p, patt), recursive=True)
            if not files:
                return "Keine Treffer."
            files.sort(key=lambda x: os.path.getmtime(x) if os.path.isfile(x) else 0, reverse=True)
            return "\n".join(files[:10]) # Begrenzt für Demonstration
        except Exception as ex:
            return f"FEHLER: {ex}"

    return await run_in_executor(_sync_find_files, pattern, path)

# Beispiel-Nutzung (nicht Teil der Datei, nur zur Demonstration)
if __name__ == "__main__":
    async def main():
        # Erstelle eine Dummy-Datei für den Test
        with open("temp_async_test.txt", "w") as f:
            f.write("Hello World\nThis is a test\nAnother line")

        print("--- Async Read File ---")
        content = await async_read_file("temp_async_test.txt")
        print(content)

        print("\n--- Async Grep Search ---")
        matches = await async_grep_search("test", ".", context=1)
        print(matches)

        print("\n--- Async Find Files ---")
        found_files = await async_find_files("*.txt")
        print(found_files)

        os.remove("temp_async_test.txt")

    asyncio.run(main())
