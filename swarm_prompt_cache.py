"""
Swarm Prompt Cache — SQLite-backed consensus prompt/response caching.
Allows parallel agents to share results, avoiding redundant API costs.
Includes a pure-Python TF-IDF and Cosine Similarity fuzzy semantic lookup.
"""
import os
import sqlite3
import hashlib
import argparse
import sys
import re
import math
from datetime import datetime
from typing import Optional

# A small list of common English and German stopwords to improve TF-IDF relevance
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "else", "to", "for", "in", "on", "at", "by", "with", "from",
    "is", "are", "was", "were", "be", "been", "have", "has", "had", "do", "does", "did", "of", "that", "this", "these",
    "der", "die", "das", "und", "oder", "aber", "wenn", "dann", "für", "in", "auf", "an", "bei", "von", "mit", "ist",
    "sind", "war", "waren", "haben", "hat", "hatte", "tun", "macht", "machtes"
}

def tokenize(text: str) -> list[str]:
    """Tokenizes text, removing punctuation and common stopwords."""
    words = re.findall(r"\b[a-zA-Z0-9äöüÄÖÜß_]{2,}\b", text.lower())
    return [w for w in words if w not in STOPWORDS]

def compute_tf(tokens: list[str]) -> dict[str, float]:
    """Computes Term Frequency for a list of tokens."""
    if not tokens:
        return {}
    tf = {}
    for t in tokens:
        tf[t] = tf.get(t, 0.0) + 1.0
    for t in tf:
        tf[t] = tf[t] / len(tokens)
    return tf

def cosine_similarity(vec1: dict[str, float], vec2: dict[str, float]) -> float:
    """Computes Cosine Similarity between two sparse vectors."""
    intersection = set(vec1.keys()) & set(vec2.keys())
    if not intersection:
        return 0.0
        
    dot_product = sum(vec1[w] * vec2[w] for w in intersection)
    
    sum1 = sum(v ** 2 for v in vec1.values())
    sum2 = sum(v ** 2 for v in vec2.values())
    
    if sum1 == 0 or sum2 == 0:
        return 0.0
        
    return dot_product / (math.sqrt(sum1) * math.sqrt(sum2))

class SwarmPromptCache:
    def __init__(self, db_path: str = "swarm_prompt_cache.db", similarity_threshold: float = 0.45):
        self.db_path = db_path
        self.similarity_threshold = similarity_threshold
        self._init_db()

    def _get_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        conn = None
        try:
            conn = self._get_connection()
            conn.execute("""
                CREATE TABLE IF NOT EXISTS prompt_cache (
                    prompt_hash TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    response TEXT NOT NULL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS negative_cache (
                    prompt_hash TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    reason TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
        finally:
            if conn:
                conn.close()

    def mark_negative(self, prompt: str, reason: str):
        """Marks a prompt as 'bad' to avoid future redundant failures."""
        prompt_hash = self._compute_hash(prompt)
        conn = None
        try:
            conn = self._get_connection()
            conn.execute(
                "INSERT OR REPLACE INTO negative_cache (prompt_hash, prompt, reason) VALUES (?, ?, ?)",
                (prompt_hash, prompt, reason)
            )
            conn.commit()
        except Exception:
            pass
        finally:
            if conn:
                conn.close()

    def is_negative(self, prompt: str) -> Optional[str]:
        """Checks if prompt is in negative cache (exact or fuzzy)."""
        prompt_hash = self._compute_hash(prompt)
        conn = None
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT reason FROM negative_cache WHERE prompt_hash = ?", (prompt_hash,))
            row = cursor.fetchone()
            if row: return row["reason"]
            
            # Fuzzy negative check
            new_tokens = tokenize(prompt)
            if not new_tokens: return None
            new_tf = compute_tf(new_tokens)
            
            cursor.execute("SELECT prompt, reason FROM negative_cache")
            neg_rows = cursor.fetchall()
            for r in neg_rows:
                sim = cosine_similarity(new_tf, compute_tf(tokenize(r["prompt"])))
                if sim > 0.85: # High threshold for negative cache
                    return r["reason"]
        except Exception:
            pass
        finally:
            if conn:
                conn.close()
        return None

    def _compute_hash(self, prompt: str) -> str:
        cleaned = prompt.strip().encode("utf-8")
        return hashlib.sha256(cleaned).hexdigest()

    def get(self, prompt: str) -> str | None:
        """Retrieves cached response using exact hash lookup first, then fuzzy semantic matching."""
        # 1. Exact match
        exact_res = self.get_exact(prompt)
        if exact_res is not None:
            return exact_res
            
        # 2. Fuzzy Match fallback
        return self.get_fuzzy(prompt)

    def get_exact(self, prompt: str) -> str | None:
        prompt_hash = self._compute_hash(prompt)
        conn = None
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT response FROM prompt_cache WHERE prompt_hash = ?", 
                (prompt_hash,)
            )
            row = cursor.fetchone()
            if row:
                return row["response"]
        except Exception:
            pass
        finally:
            if conn:
                conn.close()
        return None

    def get_fuzzy(self, new_prompt: str) -> str | None:
        """Performs fuzzy matching across all cached prompts using TF-IDF."""
        conn = None
        try:
            new_tokens = tokenize(new_prompt)
            if not new_tokens:
                return None
            new_tf = compute_tf(new_tokens)
            
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT prompt, response FROM prompt_cache")
            rows = cursor.fetchall()
            if not rows:
                return None
                
            # Collect all docs and build DF map
            all_docs = []
            df = {}
            for r in rows:
                tokens = tokenize(r["prompt"])
                all_docs.append((r["prompt"], r["response"], tokens))
                for t in set(tokens):
                    df[t] = df.get(t, 0.0) + 1.0
                    
            num_docs = len(all_docs)
            
            # Helper to calculate TF-IDF vector
            def get_tfidf_vec(tf_dict: dict[str, float]) -> dict[str, float]:
                vec = {}
                for term, tf_val in tf_dict.items():
                    # IDF with standard smoothing
                    doc_freq = df.get(term, 0.0)
                    idf_val = math.log((1.0 + num_docs) / (1.0 + doc_freq)) + 1.0
                    vec[term] = tf_val * idf_val
                return vec
                
            new_tfidf = get_tfidf_vec(new_tf)
            
            best_similarity = 0.0
            best_response = None
            best_prompt = None
            
            for prompt_text, response, doc_tokens in all_docs:
                doc_tf = compute_tf(doc_tokens)
                doc_tfidf = get_tfidf_vec(doc_tf)
                
                sim = cosine_similarity(new_tfidf, doc_tfidf)
                if sim > best_similarity:
                    best_similarity = sim
                    best_response = response
                    best_prompt = prompt_text
                    
            if best_similarity >= self.similarity_threshold:
                print(f"[CACHE HIT FUZZY] Sim: {best_similarity:.2f} | Matched: '{best_prompt}'")
                return best_response
                
        except Exception as e:
            pass
        finally:
            if conn:
                conn.close()
        return None

    def set(self, prompt: str, response: str):
        """Caches the response for a given prompt."""
        prompt_hash = self._compute_hash(prompt)
        conn = None
        try:
            conn = self._get_connection()
            conn.execute(
                """
                INSERT OR REPLACE INTO prompt_cache (prompt_hash, prompt, response, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (prompt_hash, prompt, response, datetime.now().isoformat())
            )
            conn.commit()
        except Exception:
            pass
        finally:
            if conn:
                conn.close()

def run_test():
    print("Running SwarmPromptCache exact and fuzzy self-test...")
    test_db = "test_swarm_fuzzy_cache.db"
    if os.path.exists(test_db):
        try: os.remove(test_db)
        except Exception: pass
        
    cache = SwarmPromptCache(test_db, similarity_threshold=0.40)
    
    prompt_a = "Can you fix the syntax error on line 23 of main.py?"
    response_a = "Syntax error at line 23 was resolved."
    
    cache.set(prompt_a, response_a)
    
    # 1. Exact match test
    res_exact = cache.get(prompt_a)
    if res_exact != response_a:
        print("Exact match failed!")
        return False
        
    # 2. Fuzzy match test with slightly different wording
    prompt_b = "Please resolve the syntax error inside main.py on line 23."
    res_fuzzy = cache.get(prompt_b)
    if res_fuzzy != response_a:
        print(f"Fuzzy match failed! Got: {res_fuzzy}")
        return False
        
    print("SwarmPromptCache FUZZY SELF-TEST PASSED!")
    try: os.remove(test_db)
    except Exception: pass
    return True

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Swarm Prompt Cache SQLite Utility")
    parser.add_argument("--test", action="store_true", help="Run exact match test")
    parser.add_argument("--test-fuzzy", action="store_true", help="Run exact & fuzzy match test suite")
    
    args = parser.parse_args()
    if args.test or args.test_fuzzy:
        sys.exit(0 if run_test() else 1)
    else:
        parser.print_help()
