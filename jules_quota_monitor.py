import sqlite3
import datetime
import os
import logging

class QuotaMonitor:
    def __init__(self, db_path=None, threshold_tokens=100000, threshold_usd=5.0):
        if db_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            self.db_path = os.path.join(base_dir, "sonu.db")
        else:
            self.db_path = db_path

        self.threshold_tokens = threshold_tokens
        self.threshold_usd = threshold_usd
        self.logger = logging.getLogger(__name__)

    def _get_connection(self):
        return sqlite3.connect(self.db_path)

    def get_current_consumption(self, since_date=None):
        """
        Gibt den aktuellen Verbrauch (Tokens und geschätzte Kosten) zurück.
        Optional kann ein Datum (als String 'YYYY-MM-DD' oder datetime-Objekt)
        übergeben werden, um nur Daten ab diesem Zeitpunkt zu aggregieren.
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        query = '''
            SELECT
                SUM(prompt_tokens) as total_prompt_tokens,
                SUM(completion_tokens) as total_completion_tokens,
                SUM(estimated_cost_usd) as total_cost_usd
            FROM token_logs
        '''
        params = []

        if since_date:
            if isinstance(since_date, datetime.datetime) or isinstance(since_date, datetime.date):
                since_date_str = since_date.isoformat()
            else:
                since_date_str = str(since_date)
            query += " WHERE timestamp >= ?"
            params.append(since_date_str)

        try:
            cursor.execute(query, params)
            row = cursor.fetchone()

            total_prompt_tokens = row[0] or 0
            total_completion_tokens = row[1] or 0
            total_cost_usd = row[2] or 0.0

            return {
                "total_prompt_tokens": total_prompt_tokens,
                "total_completion_tokens": total_completion_tokens,
                "total_tokens": total_prompt_tokens + total_completion_tokens,
                "total_cost_usd": total_cost_usd
            }
        except Exception as e:
            self.logger.error(f"Fehler bei der Abfrage des Verbrauchs: {e}")
            return {
                "total_prompt_tokens": 0,
                "total_completion_tokens": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0
            }
        finally:
            conn.close()

    def check_quotas(self, since_date=None):
        """
        Prüft den aktuellen Verbrauch gegen die Schwellenwerte und gibt ggf. Warnungen aus.
        Gibt eine Liste von Warnungen (Strings) zurück. Wenn leer, ist alles im grünen Bereich.
        """
        consumption = self.get_current_consumption(since_date)
        warnings = []

        if consumption["total_tokens"] > self.threshold_tokens:
            warnings.append(f"WARNUNG: Token-Limit überschritten! Aktuell: {consumption['total_tokens']} Tokens (Limit: {self.threshold_tokens}).")

        if consumption["total_cost_usd"] > self.threshold_usd:
            warnings.append(f"WARNUNG: Kosten-Limit überschritten! Aktuell: ${consumption['total_cost_usd']:.2f} (Limit: ${self.threshold_usd:.2f}).")

        for warning in warnings:
            print(warning)
            self.logger.warning(warning)

        return warnings
