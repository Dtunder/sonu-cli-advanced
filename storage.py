import datetime
import logging
import os
import re
import sqlite3
import uuid

_SECRET_RE = re.compile(
    r'(?:AIza|sk-|xai-|gsk_|hf_)[A-Za-z0-9_\-\.]{8,}',
    re.IGNORECASE,
)

def _redact(text: str) -> str:
    return _SECRET_RE.sub("<api-key-redacted>", text)

class StorageManager:
    def __init__(self, filename=None, db_filename=None, budget_db_filename=None):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        
        # Isolation fuer Multi-Instanz-Szenarien
        instance_id = os.getenv("SONU_INSTANCE_ID")
        if instance_id:
            default_log = f"sonu_{instance_id}_log.md"
            default_db = f"sonu_{instance_id}.db"
        else:
            default_log = "sonu_log.md"
            default_db = "sonu.db"
            
        self.filename = filename if filename else os.path.join(base_dir, default_log)
        self.db_filename = db_filename if db_filename else os.path.join(base_dir, default_db)
        default_budget_db = os.path.join(os.path.expanduser("~"), ".sonu", "k3_budget.db")
        self.budget_db_filename = (
            budget_db_filename
            or os.getenv("SONU_K3_BUDGET_DB")
            or default_budget_db
        )
        self._interaction_count_cached = None
        self._last_response: str = ""
        self._init_db()
        self._init_budget_db()

    def _init_db(self):
        """Initialisiert die SQLite-Datenbank und erstellt Tabellen, falls nötig."""
        try:
            conn = sqlite3.connect(self.db_filename, timeout=30.0)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS token_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    provider TEXT,
                    model TEXT,
                    prompt_tokens INTEGER,
                    completion_tokens INTEGER,
                    latency_ms REAL,
                    estimated_cost_usd REAL
                )
            ''')
            conn.commit()
            conn.close()
        except Exception as e:
            logging.error("StorageManager: Datenbank-Initialisierung fehlgeschlagen: %s", e)

    def _init_budget_db(self):
        """Create the one shared, cross-instance K3 reservation ledger."""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.budget_db_filename)), exist_ok=True)
            conn = sqlite3.connect(self.budget_db_filename, timeout=30.0)
            cursor = conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS k3_budget_reservations (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    model TEXT NOT NULL,
                    amount_usd REAL NOT NULL,
                    status TEXT NOT NULL
                )
            ''')
            conn.commit()
            conn.close()
        except Exception as e:
            raise RuntimeError(f"K3-Budget-Ledger konnte nicht initialisiert werden: {e}") from e

    @property
    def interaction_count(self):
        """Bestimmt die Anzahl der bereits geloggten Interaktionen (lazy)."""
        if self._interaction_count_cached is not None:
            return self._interaction_count_cached
            
        if not os.path.exists(self.filename):
            return 0
            
        try:
            # Schnelles Zählen: Wir lesen nur die letzten 100KB oder nutzen eine Heuristik,
            # um nicht die ganze Datei (die MB groß sein kann) in den RAM zu laden.
            count = 0
            with open(self.filename, "rb") as f:
                # Wir zählen einfach das Vorkommen von b"## " im Binärmodus, das ist schneller.
                for line in f:
                    if line.startswith(b"## "):
                        count += 1
            self._interaction_count_cached = count
            return count
        except Exception:
            return 0

    def log_interaction(self, question, answer):
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"## {timestamp}\n\n"
        log_entry += f"**Frage:**\n{_redact(question.strip())}\n\n"
        log_entry += f"**Antwort:**\n{_redact(answer.strip())}\n\n"
        log_entry += "---\n\n"
        
        try:
            with open(self.filename, "a", encoding="utf-8") as f:
                f.write(log_entry)
            if self._interaction_count_cached is not None:
                self._interaction_count_cached += 1
        except Exception as e:
            raise IOError(f"Fehler beim Schreiben des Logs in '{self.filename}': {str(e)}")

    def get_log_path(self):
        return os.path.abspath(self.filename)

    def get_last_response(self) -> str:
        return self._last_response

    def set_last_response(self, text: str):
        self._last_response = text or ""

    # Preise in USD per 1M Tokens (Input / Output)
    _PRICES = {
        "gemini-3.5-flash":       (0.10,   0.40),
        "gemini-3.5-flash-lite":  (0.07,   0.30),
        "gemini-2.5-flash":       (0.075,  0.30),
        "gemini-2.0-flash":       (0.10,   0.40),
        "llama-3.3-70b-versatile":(0.59,   0.79),
        "grok-2":                 (2.00,   10.0),
        "gpt-4o-mini":            (0.15,   0.60),
        "moonshotai/kimi-k3":     (3.00,  15.00),
    }

    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        if "kimi-k3" in model.lower():
            in_price = float(os.getenv("SONU_K3_INPUT_USD_PER_M", "3.00"))
            out_price = float(os.getenv("SONU_K3_OUTPUT_USD_PER_M", "15.00"))
        else:
            in_price, out_price = self._PRICES.get(model, (1.0, 1.0))
        return (prompt_tokens * in_price + completion_tokens * out_price) / 1_000_000

    def total_cost_since(self, since_iso: str) -> float:
        try:
            conn = sqlite3.connect(self.db_filename, timeout=10.0)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COALESCE(SUM(estimated_cost_usd), 0) FROM token_logs WHERE timestamp >= ?",
                (since_iso,),
            )
            value = float(cursor.fetchone()[0] or 0.0)
            conn.close()
            return value
        except Exception:
            return 0.0

    def enforce_k3_budget(
        self,
        prompt_tokens: int,
        max_output_tokens: int,
        *,
        spent_this_turn: float = 0.0,
    ) -> tuple[str, float]:
        """Atomically reserve projected K3 spend in the shared cross-instance ledger."""
        projected = self.estimate_cost(
            "moonshotai/kimi-k3", prompt_tokens, max_output_tokens
        )
        turn_cap = float(os.getenv("SONU_K3_MAX_TURN_USD", "2.00"))
        daily_cap = float(os.getenv("SONU_K3_DAILY_USD", "5.00"))
        if spent_this_turn + projected > turn_cap:
            raise RuntimeError(
                f"K3-Kostenlimit pro Turn ueberschritten: projiziert "
                f"${spent_this_turn + projected:.4f} > ${turn_cap:.4f}."
            )
        now = datetime.datetime.now()
        today = now.replace(
            hour=0, minute=0, second=0, microsecond=0
        ).isoformat()
        stale_before = (now - datetime.timedelta(minutes=15)).isoformat()
        reservation_id = uuid.uuid4().hex
        conn = sqlite3.connect(self.budget_db_filename, timeout=30.0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM k3_budget_reservations WHERE status = 'pending' AND timestamp < ?",
                (stale_before,),
            )
            cursor.execute(
                "SELECT COALESCE(SUM(amount_usd), 0) FROM k3_budget_reservations "
                "WHERE model = ? AND timestamp >= ? AND status IN ('pending', 'settled')",
                ("moonshotai/kimi-k3", today),
            )
            daily_spend = float(cursor.fetchone()[0] or 0.0)
            if daily_spend + projected > daily_cap:
                conn.rollback()
                raise RuntimeError(
                    f"K3-Tageslimit ueberschritten: projiziert "
                    f"${daily_spend + projected:.4f} > ${daily_cap:.4f}."
                )
            cursor.execute(
                "INSERT INTO k3_budget_reservations "
                "(id, timestamp, model, amount_usd, status) VALUES (?, ?, ?, ?, 'pending')",
                (reservation_id, now.isoformat(), "moonshotai/kimi-k3", projected),
            )
            conn.commit()
            return reservation_id, projected
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def settle_k3_budget(self, reservation_id: str, actual_cost_usd: float = None) -> None:
        if not reservation_id:
            return
        conn = sqlite3.connect(self.budget_db_filename, timeout=30.0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if actual_cost_usd is None:
                conn.execute(
                    "UPDATE k3_budget_reservations SET status = 'settled' WHERE id = ?",
                    (reservation_id,),
                )
            else:
                conn.execute(
                    "UPDATE k3_budget_reservations SET amount_usd = ?, status = 'settled' WHERE id = ?",
                    (max(0.0, float(actual_cost_usd)), reservation_id),
                )
            conn.commit()
        finally:
            conn.close()

    def release_k3_budget(self, reservation_id: str) -> None:
        if not reservation_id:
            return
        conn = sqlite3.connect(self.budget_db_filename, timeout=30.0)
        try:
            conn.execute(
                "DELETE FROM k3_budget_reservations WHERE id = ? AND status = 'pending'",
                (reservation_id,),
            )
            conn.commit()
        finally:
            conn.close()

    def get_session_stats(self, since_iso: str = None) -> dict:
        """Gibt Token-Statistiken seit `since_iso` zurück (oder alles wenn None)."""
        try:
            conn = sqlite3.connect(self.db_filename, timeout=10.0)
            cursor = conn.cursor()
            if since_iso:
                cursor.execute(
                    "SELECT provider, model, SUM(prompt_tokens), SUM(completion_tokens), SUM(estimated_cost_usd), AVG(latency_ms), COUNT(*) "
                    "FROM token_logs WHERE timestamp >= ? GROUP BY provider, model",
                    (since_iso,)
                )
            else:
                cursor.execute(
                    "SELECT provider, model, SUM(prompt_tokens), SUM(completion_tokens), SUM(estimated_cost_usd), AVG(latency_ms), COUNT(*) "
                    "FROM token_logs GROUP BY provider, model"
                )
            rows = cursor.fetchall()
            conn.close()
            return rows
        except Exception:
            return []

    def log_token_usage(self, provider, model, prompt_tokens, completion_tokens, latency_ms, estimated_cost_usd=None):
        timestamp = datetime.datetime.now().isoformat()
        if estimated_cost_usd is None:
            estimated_cost_usd = self.estimate_cost(model, prompt_tokens, completion_tokens)
        try:
            conn = sqlite3.connect(self.db_filename, timeout=30.0)
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO token_logs (timestamp, provider, model, prompt_tokens, completion_tokens, latency_ms, estimated_cost_usd)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (timestamp, provider, model, prompt_tokens, completion_tokens, latency_ms, estimated_cost_usd))
            conn.commit()
            conn.close()
        except Exception as e:
            logging.warning("StorageManager: Token-Log fehlgeschlagen: %s", e)
