import sqlite3
import hashlib
import json
from datetime import datetime, date
import logging

logger = logging.getLogger(__name__)


class DuplicateHandler:
    """Prevent duplicates by tracking sync history"""

    def __init__(self, db_path="sync_state.db"):
        self.db_path = db_path
        self._init_db()

    # ================================================================
    # UTIL
    # ================================================================

    def _clean(self, value):
        """Ensure ONLY JSON-safe / SQLite-safe values"""

        if isinstance(value, (datetime, date)):
            return value.isoformat()

        if isinstance(value, dict):
            return {k: self._clean(v) for k, v in value.items()}

        if isinstance(value, list):
            return [self._clean(v) for v in value]

        return value

    def _now(self):
        """Safe timestamp for DB"""
        return datetime.now().isoformat()

    # ================================================================
    # INIT DB
    # ================================================================

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS synced_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_system TEXT NOT NULL,
                source_doctype TEXT NOT NULL,
                source_record_id TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                target_system TEXT NOT NULL,
                target_model TEXT NOT NULL,
                target_record_id INTEGER,
                last_sync TEXT,
                sync_status TEXT,
                UNIQUE(source_system, source_doctype, source_record_id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sync_state (
                doctype TEXT PRIMARY KEY,
                last_sync_time TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sync_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sync_direction TEXT,
                entity_type TEXT,
                record_id TEXT,
                action TEXT,
                status TEXT,
                error_message TEXT,
                details TEXT,
                timestamp TEXT
            )
        ''')

        conn.commit()
        conn.close()
        logger.info("Duplicate handler database initialized")

    # ================================================================
    # HASHING
    # ================================================================

    def get_record_hash(self, data):
        data = self._clean(data)
        data_string = json.dumps(data, sort_keys=True, default=str)
        return hashlib.md5(data_string.encode()).hexdigest()

    # ================================================================
    # SYNC CHECK
    # ================================================================

    def is_already_synced(self, source_system, doctype, record_id, current_hash):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            SELECT source_hash FROM synced_records 
            WHERE source_system = ? AND source_doctype = ? AND source_record_id = ?
        ''', (source_system, doctype, record_id))

        result = cursor.fetchone()
        conn.close()

        if not result:
            return False

        return result[0] == current_hash

    # ================================================================
    # MARK SYNCED
    # ================================================================

    def mark_synced(self, source_system, doctype, record_id, data,
                    target_system, target_model, target_id=None, status="success"):

        data = self._clean(data)
        record_hash = self.get_record_hash(data)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT OR REPLACE INTO synced_records 
            (source_system, source_doctype, source_record_id, source_hash,
             target_system, target_model, target_record_id, last_sync, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            source_system,
            doctype,
            record_id,
            record_hash,
            target_system,
            target_model,
            target_id,
            self._now(),
            status
        ))

        conn.commit()
        conn.close()

        logger.debug(f"Marked synced: {source_system}:{doctype}:{record_id}")

    # ================================================================
    # LAST SYNC TIME
    # ================================================================

    def get_last_sync_time(self, doctype):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute(
            'SELECT last_sync_time FROM sync_state WHERE doctype = ?',
            (doctype,)
        )

        result = cursor.fetchone()
        conn.close()

        if result and result[0]:
            return datetime.fromisoformat(result[0])

        return None

    def update_last_sync_time(self, doctype, sync_time=None):
        sync_time = sync_time or self._now()

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT OR REPLACE INTO sync_state (doctype, last_sync_time)
            VALUES (?, ?)
        ''', (doctype, sync_time if isinstance(sync_time, str) else sync_time.isoformat()))

        conn.commit()
        conn.close()

    # ================================================================
    # HISTORY LOG
    # ================================================================

    def log_history(self, sync_direction, entity_type, record_id,
                    action, status, error_message=None, details=None):

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO sync_history 
            (sync_direction, entity_type, record_id, action, status,
             error_message, details, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            sync_direction,
            entity_type,
            record_id,
            action,
            status,
            error_message,
            json.dumps(self._clean(details)) if details else None,
            self._now()
        ))

        conn.commit()
        conn.close()

    # ================================================================
    # LOOKUP
    # ================================================================

    def find_target_id(self, source_system, doctype, record_id):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            SELECT target_record_id FROM synced_records 
            WHERE source_system = ? AND source_doctype = ? AND source_record_id = ?
        ''', (source_system, doctype, record_id))

        result = cursor.fetchone()
        conn.close()

        return result[0] if result else None