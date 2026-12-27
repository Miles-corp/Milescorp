"""Base SQLite minimale et sans dépendance pour MILES Cloud.

Chaque module (tenants, metering) possède son propre jeu de tables mais peut
partager le même fichier SQLite. Les écritures passent par des transactions
explicites ``BEGIN IMMEDIATE`` protégées par un verrou local ; plusieurs
instances/processus sur le même fichier sont sérialisés par SQLite
(``busy_timeout``). Le chemin est configurable (paramètre ou variable
d'environnement ``MILES_CLOUD_DB``).
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

#: Base par défaut à la racine du dépôt (dossier ``data/`` ignoré par Git).
DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "miles_cloud.db"

#: Variable d'environnement de surcharge du chemin de base.
ENV_DB = "MILES_CLOUD_DB"

#: Délai d'attente SQLite (secondes) avant erreur « database is locked ».
BUSY_TIMEOUT_SECONDS = 30.0


def default_db_path() -> Path:
    """Chemin de la base MILES Cloud (surchargeable par ``MILES_CLOUD_DB``)."""
    override = os.environ.get(ENV_DB, "").strip()
    return Path(override) if override else DEFAULT_DB


class SqliteStore:
    """Connexion SQLite unique protégée par un verrou réentrant."""

    def __init__(self, db_path: Optional[Path | str] = None, *, schema: str = "") -> None:
        self.path = Path(db_path) if db_path is not None else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.path),
            timeout=BUSY_TIMEOUT_SECONDS,
            isolation_level=None,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(f"PRAGMA busy_timeout={int(BUSY_TIMEOUT_SECONDS * 1000)}")
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            # Le mode WAL est une optimisation ; la base reste utilisable.
            pass
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._closed = False
        with self._lock:
            if schema:
                self._conn.executescript(schema)

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        """Exécuter une écriture autocommit (hors transaction explicite)."""
        with self._lock:
            return self._conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, tuple(params)))

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Accès lecture cohérent avec le verrou local (sans transaction)."""
        with self._lock:
            yield self._conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Transaction exclusive ``BEGIN IMMEDIATE`` avec rollback sur erreur."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True
