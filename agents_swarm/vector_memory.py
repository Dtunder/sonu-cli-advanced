import os
import hashlib
import chromadb
from chromadb.utils import embedding_functions


class VectorMemory:
    def __init__(self, collection_name="sonu_workspace"):
        self.client = chromadb.PersistentClient(
            path=os.path.join(os.path.dirname(__file__), ".chroma_db")
        )
        self.embedding_func = embedding_functions.DefaultEmbeddingFunction()
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_func,
        )
        # Tracks file path -> content hash to avoid re-indexing unchanged files
        self._index_cache: dict = {}

    # ------------------------------------------------------------------ #
    # Indexing                                                             #
    # ------------------------------------------------------------------ #

    def index_workspace(self, root: str, max_file_kb: int = 64):
        """Indexiert Python- und Markdown-Dateien im Workspace rekursiv.
        Überspringt unveränderte Dateien (hash-basiert). Dateien > max_file_kb werden
        in Chunks aufgeteilt."""
        skip_dirs = {".git", "__pycache__", "node_modules", "venv", ".venv",
                     ".chroma_db", "logs", ".sonu"}
        extensions = {".py", ".md", ".txt"}
        added = updated = skipped = 0

        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fname in filenames:
                if not any(fname.endswith(ext) for ext in extensions):
                    continue
                fpath = os.path.join(dirpath, fname)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                except Exception:
                    continue

                if not content.strip():
                    continue

                file_hash = hashlib.md5(content.encode()).hexdigest()
                if self._index_cache.get(fpath) == file_hash:
                    skipped += 1
                    continue

                rel_path = os.path.relpath(fpath, root)
                chunks = self._chunk(content, max_chars=max_file_kb * 1024)
                for i, chunk in enumerate(chunks):
                    doc_id = f"{rel_path}::chunk{i}"
                    meta = {"source": rel_path, "chunk": i, "total_chunks": len(chunks)}
                    try:
                        existing = self.collection.get(ids=[doc_id])
                        if existing["ids"]:
                            self.collection.update(ids=[doc_id], documents=[chunk], metadatas=[meta])
                            updated += 1
                        else:
                            self.collection.add(ids=[doc_id], documents=[chunk], metadatas=[meta])
                            added += 1
                    except Exception:
                        pass

                self._index_cache[fpath] = file_hash

        return {"added": added, "updated": updated, "skipped": skipped}

    def index_research_files(self, directory: str):
        """Legacy: Indexiert Markdown-Dateien aus einem Ordner."""
        if not os.path.isdir(directory):
            return
        for i, filename in enumerate(os.listdir(directory)):
            if not filename.endswith(".md"):
                continue
            path = os.path.join(directory, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()
            except Exception:
                continue
            doc_id = f"research_{i}_{filename}"
            try:
                self.collection.add(
                    ids=[doc_id],
                    documents=[content],
                    metadatas=[{"source": filename}],
                )
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # Query                                                                #
    # ------------------------------------------------------------------ #

    def query(self, query_text: str, n_results: int = 5) -> list[str]:
        """Semantische Suche. Gibt Liste von Text-Snippets zurück."""
        try:
            count = self.collection.count()
            if count == 0:
                return []
            n = min(n_results, count)
            results = self.collection.query(query_texts=[query_text], n_results=n)
            docs = results.get("documents", [[]])[0]
            metas = results.get("metadatas", [[]])[0]
            out = []
            for doc, meta in zip(docs, metas):
                src = meta.get("source", "?")
                chunk = meta.get("chunk", 0)
                total = meta.get("total_chunks", 1)
                header = f"[{src}" + (f" chunk {chunk+1}/{total}" if total > 1 else "") + "]"
                out.append(f"{header}\n{doc[:800]}")
            return out
        except Exception:
            return []

    def query_summary(self, query_text: str, n_results: int = 5) -> str:
        """Gibt einen formatierten String für den System-Prompt zurück."""
        snippets = self.query(query_text, n_results)
        if not snippets:
            return ""
        return "=== RELEVANTER WORKSPACE-KONTEXT ===\n" + "\n\n".join(snippets)

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _chunk(text: str, max_chars: int = 65536) -> list[str]:
        if len(text) <= max_chars:
            return [text]
        lines = text.splitlines(keepends=True)
        chunks, current, size = [], [], 0
        for line in lines:
            if size + len(line) > max_chars and current:
                chunks.append("".join(current))
                current, size = [], 0
            current.append(line)
            size += len(line)
        if current:
            chunks.append("".join(current))
        return chunks


if __name__ == "__main__":
    vm = VectorMemory()
    root = os.path.dirname(os.path.dirname(__file__))
    stats = vm.index_workspace(root)
    print(f"Index: {stats}")
