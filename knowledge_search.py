"""
knowledge_search.py — BM25-Suche ueber lokale Research-Dateien.
Pure Python stdlib only: math, re, json, pathlib.
No external packages required.
"""
import math
import re
import json
from pathlib import Path

_BASE = Path(__file__).parent
# Also search in the canonical sonu-cli-advanced directory if different
_SONU_DIR = Path(r"C:\Users\user\sonu-cli-advanced")
_SEARCH_DIRS = [
    _BASE / "recherche_ergebnisse",
    _BASE / "skills",
    _SONU_DIR / "recherche_ergebnisse",
]
_EXTRA_FILES_CANDIDATES = [
    _BASE / "SONU.md",
    _SONU_DIR / "SONU.md",
]
_CACHE_FILE = _BASE / "_kb_index.json"

_TOKENIZE_RE = re.compile(r"[a-zA-ZäöüÄÖÜß]+", re.UNICODE)


def _tokenize(text: str) -> list:
    return [t.lower() for t in _TOKENIZE_RE.findall(text)]


def _compute_fingerprint(files: list) -> str:
    """Build a fingerprint from file mtimes + sizes to detect staleness."""
    parts = []
    for p in sorted(files):
        try:
            st = Path(p).stat()
            parts.append(f"{p}:{st.st_mtime:.0f}:{st.st_size}")
        except OSError:
            pass
    return "|".join(parts)


def _collect_files() -> list:
    paths = []
    seen = set()
    for d in _SEARCH_DIRS:
        if d.exists():
            for p in d.glob("*.md"):
                s = str(p.resolve())
                if s not in seen:
                    seen.add(s)
                    paths.append(s)
    for f in _EXTRA_FILES_CANDIDATES:
        s = str(f.resolve()) if f.exists() else None
        if s and s not in seen and f.exists():
            seen.add(s)
            paths.append(s)
    return paths


class KnowledgeBase:
    """BM25 index over local .md files."""

    K1 = 1.5
    B = 0.75

    def __init__(self):
        self._index = None  # {term: {doc_id: freq}}
        self._docs = []     # list of {path, text, tokens}
        self._idf = {}
        self._avgdl = 0.0

    # --- Public API ---

    def search(self, query: str, top_k: int = 3) -> list:
        """
        Returns list of dicts: {file, score, snippet}
        """
        self._ensure_index()
        q_terms = _tokenize(query)
        if not q_terms or not self._docs:
            return []

        scores = {}
        for term in q_terms:
            if term not in self._index:
                continue
            idf = self._idf.get(term, 0.0)
            for doc_id, freq in self._index[term].items():
                dl = len(self._docs[doc_id]["tokens"])
                avgdl = self._avgdl if self._avgdl > 0 else 1.0
                denom = freq + self.K1 * (1 - self.B + self.B * dl / avgdl)
                score = idf * (freq * (self.K1 + 1)) / denom
                scores[doc_id] = scores.get(doc_id, 0.0) + score

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
        results = []
        for doc_id, score in ranked:
            doc = self._docs[doc_id]
            snippet = self._snippet(doc["text"], q_terms)
            results.append({
                "file": Path(doc["path"]).name,
                "path": doc["path"],
                "score": round(score, 3),
                "snippet": snippet,
            })
        return results

    def rebuild(self) -> str:
        """Force-rebuild the index and save cache."""
        self._index = None
        self._docs = []
        self._idf = {}
        self._build()
        return f"Index rebuilt: {len(self._docs)} Dokumente, {len(self._idf)} Terme."

    def stats(self) -> str:
        self._ensure_index()
        return (
            f"Dokumente: {len(self._docs)} | "
            f"Terme: {len(self._idf)} | "
            f"Avg-Dokumentlaenge: {self._avgdl:.0f} Token"
        )

    # --- Internal ---

    def _ensure_index(self):
        if self._index is not None:
            return
        files = _collect_files()
        fp = _compute_fingerprint(files)
        if self._try_load_cache(fp):
            return
        self._build(files, fp)

    def _snippet(self, text: str, terms: list, window: int = 200) -> str:
        """Extract a short snippet around the first term match."""
        low = text.lower()
        best_pos = len(text)
        for t in terms:
            idx = low.find(t)
            if 0 <= idx < best_pos:
                best_pos = idx
        if best_pos == len(text):
            best_pos = 0
        start = max(0, best_pos - 40)
        end = min(len(text), start + window)
        raw = text[start:end].replace("\n", " ").strip()
        if start > 0:
            raw = "..." + raw
        if end < len(text):
            raw = raw + "..."
        return raw

    def _build(self, files=None, fingerprint=None):
        if files is None:
            files = _collect_files()
        if fingerprint is None:
            fingerprint = _compute_fingerprint(files)

        self._docs = []
        self._index = {}

        for path in files:
            try:
                text = Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            tokens = _tokenize(text)
            self._docs.append({"path": path, "text": text, "tokens": tokens})

        if not self._docs:
            self._avgdl = 1.0
            self._idf = {}
            return

        self._avgdl = sum(len(d["tokens"]) for d in self._docs) / len(self._docs)

        # Build inverted index: term -> {doc_id: freq}
        for doc_id, doc in enumerate(self._docs):
            freq_map = {}
            for tok in doc["tokens"]:
                freq_map[tok] = freq_map.get(tok, 0) + 1
            for tok, freq in freq_map.items():
                if tok not in self._index:
                    self._index[tok] = {}
                self._index[tok][doc_id] = freq

        # Compute IDF
        n = len(self._docs)
        for term, postings in self._index.items():
            df = len(postings)
            self._idf[term] = math.log((n - df + 0.5) / (df + 0.5) + 1)

        self._save_cache(fingerprint)

    def _save_cache(self, fingerprint: str):
        try:
            index_serial = {
                term: {str(k): v for k, v in postings.items()}
                for term, postings in self._index.items()
            }
            docs_serial = [
                {"path": d["path"], "token_count": len(d["tokens"])}
                for d in self._docs
            ]
            payload = {
                "fingerprint": fingerprint,
                "avgdl": self._avgdl,
                "idf": self._idf,
                "index": index_serial,
                "docs": docs_serial,
            }
            _CACHE_FILE.write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
        except Exception:
            pass  # cache is best-effort

    def _try_load_cache(self, fingerprint: str) -> bool:
        if not _CACHE_FILE.exists():
            return False
        try:
            payload = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            if payload.get("fingerprint") != fingerprint:
                return False
            self._avgdl = payload["avgdl"]
            self._idf = payload["idf"]
            raw_index = payload["index"]
            self._index = {
                term: {int(k): v for k, v in postings.items()}
                for term, postings in raw_index.items()
            }
            loaded_docs = []
            for d in payload["docs"]:
                try:
                    text = Path(d["path"]).read_text(encoding="utf-8", errors="replace")
                    tokens_stub = ["x"] * d["token_count"]
                except OSError:
                    text = ""
                    tokens_stub = []
                loaded_docs.append({
                    "path": d["path"],
                    "text": text,
                    "tokens": tokens_stub,
                })
            self._docs = loaded_docs
            return True
        except Exception:
            return False


# Module-level singleton
_kb_instance = None


def get_kb() -> KnowledgeBase:
    global _kb_instance
    if _kb_instance is None:
        _kb_instance = KnowledgeBase()
    return _kb_instance
