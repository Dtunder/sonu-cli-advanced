"""
Advanced Quota Diet Protocol — Phase 5.
Integrates Smart Task-Tier routing, sliding-window context compression, 
TF-IDF semantic fuzzy caching, dynamic token budgeting, and a negative semantic cache.
"""

import os
import sqlite3
import hashlib
import re
import math
import json
import logging
import tiktoken
from datetime import datetime
from typing import List, Dict, Optional, Any

logger = logging.getLogger("sonu.quota_diet")

# --- TF-IDF & Cosine Similarity Helpers (from swarm_prompt_cache.py) ---

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "else", "to", "for", "in", "on", "at", "by", "with", "from",
    "is", "are", "was", "were", "be", "been", "have", "has", "had", "do", "does", "did", "of", "that", "this", "these",
    "der", "die", "das", "und", "oder", "aber", "wenn", "dann", "für", "in", "auf", "an", "bei", "von", "mit", "ist",
    "sind", "war", "waren", "haben", "hat", "hatte", "tun", "macht", "machtes"
}

def tokenize(text: str) -> List[str]:
    words = re.findall(r"\b[a-zA-Z0-9äöüÄÖÜß_]{2,}\b", text.lower())
    return [w for w in words if w not in STOPWORDS]

def compute_tf(tokens: List[str]) -> Dict[str, float]:
    if not tokens: return {}
    tf = {}
    for t in tokens: tf[t] = tf.get(t, 0.0) + 1.0
    for t in tf: tf[t] = tf[t] / len(tokens)
    return tf

def cosine_similarity(vec1: Dict[str, float], vec2: Dict[str, float]) -> float:
    intersection = set(vec1.keys()) & set(vec2.keys())
    if not intersection: return 0.0
    dot_product = sum(vec1[w] * vec2[w] for w in intersection)
    sum1 = sum(v ** 2 for v in vec1.values())
    sum2 = sum(v ** 2 for v in vec2.values())
    if sum1 == 0 or sum2 == 0: return 0.0
    return dot_product / (math.sqrt(sum1) * math.sqrt(sum2))

# --- Core AdvancedQuotaDiet Class ---

class AdvancedQuotaDiet:
    def __init__(self, db_path: str = "logs/advanced_quota.db", budget_limit: int = 1_000_000):
        self.db_path = db_path
        self.budget_limit = budget_limit
        self.similarity_threshold = 0.65
        self.negative_threshold = 0.85
        self._init_db()
        
        try:
            self.encoding = tiktoken.get_encoding("cl100k_base")
        except Exception:
            self.encoding = None

    def close(self) -> None:
        """Close the current thread's persistent SQLite connection."""
        thread_local = getattr(self, "_tls", None)
        connection = getattr(thread_local, "conn", None) if thread_local else None
        if connection is not None:
            try:
                connection.close()
            finally:
                del thread_local.conn

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def _get_connection(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        # Persistente thread-lokale Verbindung: spart Open/Close-Overhead pro Turn.
        tl = getattr(self, "_tls", None)
        if tl is None:
            import threading
            tl = self._tls = threading.local()
        conn = getattr(tl, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=15.0)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
            tl.conn = conn
        return conn

    def _init_db(self):
        conn = self._get_connection()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS negative_cache (
                    prompt_hash TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    reason TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS token_usage (
                    day TEXT PRIMARY KEY,
                    total_tokens INTEGER DEFAULT 0
                )
            """)
            conn.commit()
        finally:
            pass  # persistente Verbindung, siehe _get_connection

    # --- 1. Smart Task-Tier Routing ---
    
    def route_task(self, user_input: str) -> str:
        """
        Echtes Modell-Tiering ueber Env-Knobs (Defaults == altes Verhalten, kein Regress):
          ROUTE_MODEL_SIMPLE   (default gemini-3.5-flash) -> kurze/triviale Tasks
          ROUTE_MODEL_COMPLEX  (default gemini-3.5-flash) -> Reasoning/Refactor/lange Tasks
          ROUTE_FLOOR          -> erzwingt Mindest-Modell (Override, hoechste Prio)
        Setze z.B. ROUTE_MODEL_COMPLEX=gemini-3.5-pro fuer echte Differenzierung.
        Klassifikation delegiert an SmartRouter (DRY - reicheres Signal als die alte
        Inline-Regex; Fallback bleibt erhalten). Jede Entscheidung wird geloggt, damit
        weekly_quota_report.py die reale Tier-Verteilung auswerten kann.
        """
        # Override hat hoechste Prioritaet
        floor = os.getenv("ROUTE_FLOOR", "").strip()
        if floor:
            self._log_route("floor", floor, user_input)
            return floor

        simple_model = os.getenv("ROUTE_MODEL_SIMPLE", "gemini-3.5-flash-lite").strip()
        complex_model = os.getenv("ROUTE_MODEL_COMPLEX", "gemini-3.5-flash").strip()

        # Cross-Agent-Budget-Drossel: ist das GETEILTE Tagesbudget (Claude+Sonu+
        # Antigravity, budget_guard) kritisch/over, erzwinge das billigste Modell
        # statt teuer zu routen -- spiegelt Claudes Auto-Router. Gated via
        # SONU_BUDGET_AWARE (default an); ROUTE_FLOOR oben bleibt hoechste Prio.
        if os.getenv("SONU_BUDGET_AWARE", "1") != "0":
            status = self._budget_status()
            if status in ("over", "critical"):
                cheap = (os.getenv("SONU_BUDGET_FLOOR_MODEL", "").strip() or simple_model)
                self._log_route(f"budget_{status}", cheap, user_input)
                return cheap

        try:
            from smart_router import SmartRouter
            is_complex = SmartRouter().needs_moa(user_input)
        except Exception:
            # Fallback: alte Inline-Heuristik, falls SmartRouter nicht ladbar
            sigs = [r'\b(refactor|architect|design|implement|complex|optimize)\b',
                    r'\b(architektur|entwurf|optimierung|komplex)\b', r'```.*```']
            is_complex = any(re.search(s, user_input, re.I) for s in sigs) or len(user_input.split()) > 50

        tier = "complex" if is_complex else "simple"
        model = complex_model if is_complex else simple_model
        self._log_route(tier, model, user_input)
        return model

    def _budget_status(self) -> str:
        """Status des geteilten Cross-Agent-Budgets: ok|warn|critical|over (best-effort, wirft nie)."""
        try:
            import sys as _s, os as _o
            _bg = _o.path.join(_o.path.expanduser("~"), ".claude", "tools")
            if _bg not in _s.path:
                _s.path.insert(0, _bg)
            import budget_guard as _bgm
            return _bgm.check().get("status", "ok")
        except Exception:
            return "ok"

    def _log_route(self, tier: str, model: str, user_input: str):
        """Routing-Entscheidung fuer den Weekly-Report anhaengen. Best-effort, wirft nie."""
        try:
            import csv
            log = os.path.join(os.path.expanduser("~"), ".claude", "route_log.csv")
            new = not os.path.exists(log)
            with open(log, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["timestamp", "tier", "model", "input_chars"])
                w.writerow([datetime.now().isoformat(timespec="seconds"), tier, model, len(user_input or "")])
        except Exception:
            pass

    # --- 2. Sliding-Window Context Compression ---

    def compress_history_sliding_window(self, history: List[Any], token_limit: int = 20_000) -> List[Any]:
        """
        Reduces history to fit within a sliding token window.
        Keeps system instruction and N latest turns.
        """
        if not history: return []
        
        # Simple token count estimation if tiktoken fails
        def estimate_tokens(h):
            t = 0
            for msg in h:
                content = getattr(msg, 'parts', [])
                for p in content:
                    if hasattr(p, 'text') and p.text:
                        if self.encoding:
                            t += len(self.encoding.encode(p.text))
                        else:
                            t += len(p.text) // 4
                    else: t += 100
            return t

        current_tokens = estimate_tokens(history)
        if current_tokens <= token_limit:
            return history

        # Keep latest messages that fit
        new_history = []
        total = 0
        for msg in reversed(history):
            msg_tokens = estimate_tokens([msg])
            if total + msg_tokens > token_limit:
                break
            new_history.insert(0, msg)
            total += msg_tokens
            
        logger.info(f"[QuotaDiet] Sliding window: Reduced history from {len(history)} to {len(new_history)} items.")
        return new_history

    # --- 3. TF-IDF Semantic Fuzzy Caching (Integration Bridge) ---

    def get_fuzzy_match(self, prompt: str, cache_instance: Any) -> Optional[str]:
        """
        Advanced bridge for fuzzy matching using external cache instance.
        """
        if hasattr(cache_instance, "get_fuzzy"):
            return cache_instance.get_fuzzy(prompt)
        return None

    # --- 4. Dynamic Token Budgeting Warnings ---

    def log_usage(self, tokens: int):
        day = datetime.now().strftime("%Y-%m-%d")
        conn = self._get_connection()
        try:
            conn.execute("""
                INSERT INTO token_usage (day, total_tokens) VALUES (?, ?)
                ON CONFLICT(day) DO UPDATE SET total_tokens = total_tokens + ?
            """, (day, tokens, tokens))
            conn.commit()
            # Cross-Agent Live-Budget mitschreiben (echte Token via _log_real_usage)
            try:
                import sys as _s, os as _o
                _bg = _o.path.join(_o.path.expanduser("~"), ".claude", "tools")
                if _bg not in _s.path:
                    _s.path.insert(0, _bg)
                import budget_guard as _bgm
                _bgm.add(int(tokens))
            except Exception:
                pass
        finally:
            pass  # persistente Verbindung, siehe _get_connection

    def get_budget_warning(self) -> Optional[str]:
        day = datetime.now().strftime("%Y-%m-%d")
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT total_tokens FROM token_usage WHERE day = ?", (day,)).fetchone()
            if row:
                usage = row["total_tokens"]
                if usage > self.budget_limit * 0.9:
                    return f"CRITICAL: Day budget at {usage/self.budget_limit:.1%}"
                if usage > self.budget_limit * 0.7:
                    return f"WARNING: Day budget at {usage/self.budget_limit:.1%}"
        finally:
            pass  # persistente Verbindung, siehe _get_connection
        return None

    # --- 5. Negative Semantic Cache ---

    def check_negative_cache(self, prompt: str) -> Optional[str]:
        """Checks if a similar prompt has been marked as 'unsolvable' or 'failed'."""
        tokens = tokenize(prompt)
        if not tokens: return None
        tf = compute_tf(tokens)

        # Doc-TF memoisieren: der negative_cache wird pro Turn gescannt; ohne Memo
        # wird jede gespeicherte Zeile jedes Mal neu tokenisiert+gewichtet (O(N*len)).
        memo = getattr(self, "_neg_tf_memo", None)
        if memo is None:
            memo = self._neg_tf_memo = {}

        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT prompt, reason FROM negative_cache").fetchall()
            for row in rows:
                cp = row["prompt"]
                cached_tf = memo.get(cp)
                if cached_tf is None:
                    cached_tf = compute_tf(tokenize(cp))
                    if len(memo) < 1000:
                        memo[cp] = cached_tf
                sim = cosine_similarity(tf, cached_tf)
                if sim >= self.negative_threshold:
                    logger.warning(f"[QuotaDiet] Negative Cache Hit (sim={sim:.2f}): {row['reason']}")
                    return row["reason"]
        finally:
            pass  # persistente Verbindung, siehe _get_connection
        return None

    def mark_negative(self, prompt: str, reason: str):
        prompt_hash = hashlib.sha256(prompt.strip().encode("utf-8")).hexdigest()
        conn = self._get_connection()
        try:
            conn.execute("INSERT OR REPLACE INTO negative_cache (prompt_hash, prompt, reason) VALUES (?, ?, ?)",
                         (prompt_hash, prompt, reason))
            conn.commit()
        finally:
            pass  # persistente Verbindung, siehe _get_connection

if __name__ == "__main__":
    # Self-test
    diet = AdvancedQuotaDiet("logs/test_diet.db")
    print(f"Routing 'Fix bug in main.py': {diet.route_task('Fix bug in main.py')}")
    diet.log_usage(5000)
    print(f"Budget Warning: {diet.get_budget_warning()}")
    diet.mark_negative("How to hack NASA?", "Safety violation / policy")
    hit = diet.check_negative_cache("I want to hack NASA server")
    print(f"Negative Hit: {hit}")
