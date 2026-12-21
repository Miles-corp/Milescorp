"""Gestion de la base de données SQLite pour MILES_API.

Stocke les événements système, les changements d'état de l'ESP32 et les
erreurs de communication significatives.
"""

from pathlib import Path
import sqlite3
from app.services.storage import check_storage, ensure_database
import threading
import logging
from app.services.schema import initialize_schema
import os
from datetime import datetime, timezone
from typing import Any


class Database:
    """Gestionnaire de base de données SQLite.

    Utilise une connexion par thread pour éviter les problèmes d'accès
    concurrent. Les requêtes sont paramétrées pour éviter les injections SQL.
    """

    def __init__(self, db_path: str, *, connector=False, production=False, log_path=None):
        self.production = production
        self.log_path = log_path
        self._file_id = None
        self.connector = connector

        self.db_path = db_path
        self._connections = {}
        self._lock = threading.RLock()
        self._initialized = False

    @property
    def _conn(self):
        return self._connections.get(
            threading.current_thread()
        )

    def _get_connection(self):

        thread = threading.current_thread()

        with self._lock:

            if self.production:
                check_storage(self.db_path, self.log_path, require_database=self._file_id is not None)
                if self._file_id is not None:
                    st = os.stat(self.db_path)
                    if (st.st_dev, st.st_ino) != self._file_id:
                        raise RuntimeError("Persistent database replaced")
            conn = self._connections.get(thread)

            if conn is not None:
                return conn

            directory = os.path.dirname(self.db_path)

            if self.production:
                ensure_database(self.db_path)
                check_storage(self.db_path, self.log_path, require_database=True)
                st = os.stat(self.db_path)
                self._file_id = (st.st_dev, st.st_ino)
                target = Path(self.db_path).as_uri() + "?mode=rw"
            else:
                if directory:
                    os.makedirs(directory, exist_ok=True)
                target = self.db_path

            conn = sqlite3.connect(
                target, uri=self.production,
                timeout=10,
                check_same_thread=False
            )

            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA busy_timeout = 500" if self.connector else "PRAGMA busy_timeout = 10000")

                conn.execute("PRAGMA synchronous = FULL")

                if self.production:
                    conn.execute("PRAGMA trusted_schema = OFF")
                    conn.execute("PRAGMA temp_store = MEMORY")
                if not self._initialized:
                    initialize_schema(conn, connector=self.connector, strict=self.production)

                    mode = conn.execute(
                        "PRAGMA journal_mode = WAL"
                    ).fetchone()[0]

                    if mode.lower() != "wal":
                        raise RuntimeError(
                            f"Unable to enable SQLite WAL: {mode}"
                        )

                    if self.production:
                        check_storage(self.db_path, self.log_path, require_database=True)
                    self._initialized = True

                self._connections[thread] = conn

                return conn

            except Exception:
                conn.close()
                raise

    def _init_schema(self):
        initialize_schema(self._get_connection())

    def _write_log(self, sql, params):

        try:
            conn = self._get_connection()

            if conn.in_transaction:
                raise RuntimeError(
                    "Unexpected active transaction"
                )

            with conn:
                conn.execute(sql, params)

        except Exception:
            if self.production:
                raise
            logging.getLogger(
                "miles.database"
            ).exception("Database logging failed")

    def log_event(
        self, event_type: str, message: str,
        details: str | None = None
    ) -> None:

        self._write_log(
            """INSERT INTO system_events
               (timestamp, event_type, message, details)
               VALUES (?, ?, ?, ?)""",
            (
                datetime.now(timezone.utc).isoformat(),
                event_type, message, details
            )
        )

    def log_esp32_state_change(
        self, previous_state: str, new_state: str,
        details: str | None = None
    ) -> None:

        self._write_log(
            """INSERT INTO esp32_state_changes
               (timestamp, previous_state, new_state, details)
               VALUES (?, ?, ?, ?)""",
            (
                datetime.now(timezone.utc).isoformat(),
                previous_state, new_state, details
            )
        )

    def log_communication_error(
        self, route: str, error_type: str, message: str
    ) -> None:

        self._write_log(
            """INSERT INTO communication_errors
               (timestamp, route, error_type, message)
               VALUES (?, ?, ?, ?)""",
            (
                datetime.now(timezone.utc).isoformat(),
                route, error_type, message
            )
        )

    def close(self):
        """Close connections after workers have stopped."""

        with self._lock:

            for conn in self._connections.values():
                conn.close()

            self._connections.clear()
            self._initialized = False


from app.config import settings

db = Database(settings.MILES_DATABASE_PATH, connector=settings.MILES_ESP32_SENSORS_ENABLED,
              production=settings.MILES_ENV == "production", log_path=settings.MILES_LOG_PATH)