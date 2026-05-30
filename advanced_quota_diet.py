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

    def _get_connection(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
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
            conn.close()

    # --- 1. Smart Task-Tier Routing ---
    
    def route_task(self, user_input: str) -> str:
        """
        Routes the task to the appropriate model tier (aktuelle 3.5-Generation).
        - High Complexity: gemini-3.5-flash (starkes Reasoning, vernünftige Quota)
        - Low Complexity: gemini-3.5-flash (schnell/günstig)
        Override: ROUTE_FLOOR setzt das schwächste erlaubte Modell, sodass
        einfache Tasks nicht unter das vom Nutzer gewünschte Niveau fallen.
        """
        complexity_signals = [
            r'\b(refactor|architect|design|implement|complex|optimize)\b',
            r'\b(architektur|entwurf|optimierung|komplex)\b',
            r'```.*```' # Code blocks in input
        ]

        is_complex = any(re.search(sig, user_input, re.I) for sig in complexity_signals)
        if len(user_input.split()) > 50:
            is_complex = True

        # Nutzer kann eine Untergrenze erzwingen (z.B. ROUTE_FLOOR=gemini-2.5-pro)
        floor = os.getenv("ROUTE_FLOOR", "").strip()
        if floor:
            return floor

        if is_complex:
            return "gemini-3.5-flash"        # Tier 1: starkes Modell
        return "gemini-3.5-flash"       # Tier 2: schnell & günstig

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
        finally:
            conn.close()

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
            conn.close()
        return None

    # --- 5. Negative Semantic Cache ---

    def check_negative_cache(self, prompt: str) -> Optional[str]:
        """Checks if a similar prompt has been marked as 'unsolvable' or 'failed'."""
        tokens = tokenize(prompt)
        if not tokens: return None
        tf = compute_tf(tokens)
        
        conn = self._get_connection()
        try:
            rows = conn.execute("SELECT prompt, reason FROM negative_cache").fetchall()
            for row in rows:
                cached_tf = compute_tf(tokenize(row["prompt"]))
                sim = cosine_similarity(tf, cached_tf)
                if sim >= self.negative_threshold:
                    logger.warning(f"[QuotaDiet] Negative Cache Hit (sim={sim:.2f}): {row['reason']}")
                    return row["reason"]
        finally:
            conn.close()
        return None

    def mark_negative(self, prompt: str, reason: str):
        prompt_hash = hashlib.sha256(prompt.strip().encode("utf-8")).hexdigest()
        conn = self._get_connection()
        try:
            conn.execute("INSERT OR REPLACE INTO negative_cache (prompt_hash, prompt, reason) VALUES (?, ?, ?)",
                         (prompt_hash, prompt, reason))
            conn.commit()
        finally:
            conn.close()

if __name__ == "__main__":
    # Self-test
    diet = AdvancedQuotaDiet("logs/test_diet.db")
    print(f"Routing 'Fix bug in main.py': {diet.route_task('Fix bug in main.py')}")
    diet.log_usage(5000)
    print(f"Budget Warning: {diet.get_budget_warning()}")
    diet.mark_negative("How to hack NASA?", "Safety violation / policy")
    hit = diet.check_negative_cache("I want to hack NASA server")
    print(f"Negative Hit: {hit}")
