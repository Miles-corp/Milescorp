"""Persistance locale du site Miles Companion (SQLite, bibliothèque standard).

Le site est servi par la box : aucune base distante, aucun ORM, aucune
dépendance. Toutes les écritures passent par ce module, sous un verrou unique.

Choix assumés :

- **un seul fichier** (`data/companion.db`) : sauvegarde et effacement simples ;
- **WAL** : lectures pendant écriture, sans bloquer l'interface ;
- **clés étrangères** activées : la suppression d'un compte emporte ses
  sessions et préférences ;
- **aucun secret en clair** : les mots de passe sont hachés dans `auth.py`,
  les sessions ne sont stockées que sous forme de hachage.

Le chemin est configurable par ``COMPANION_DB`` (isolation des tests,
sauvegarde manuelle). Le dossier `data/` est déjà ignoré par Git.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable, Optional

ROOT = Path(__file__).resolve().parent
#: Base à la racine du dépôt, à côté des autres bases locales (`data/`),
#: comme annoncé dans l'interface et dans la documentation.
DEFAULT_DB = ROOT.parents[2] / "data" / "companion.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    password_hash TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    last_login_at REAL
);

CREATE TABLE IF NOT EXISTS sessions (
    id_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    ip_hash TEXT,
    ua_hash TEXT
);

CREATE TABLE IF NOT EXISTS preferences (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    dev_mode INTEGER NOT NULL DEFAULT 0,
    locale TEXT NOT NULL DEFAULT 'fr',
    theme TEXT NOT NULL DEFAULT 'auto'
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    account_id TEXT,
    username TEXT,
    event TEXT NOT NULL,
    target TEXT,
    outcome TEXT NOT NULL,
    detail TEXT
);

-- Routines : schéma historique conservé pour les bases existantes ; les
-- colonnes du planificateur (frequency, etc.) sont ajoutées par
-- routines.ensure_schema(). `enabled` vaut 0 par défaut : une routine n'est
-- jamais active sans création/activation explicite (les anciennes bases où
-- la colonne avait DEFAULT 1 sont désactivées par la migration).
CREATE TABLE IF NOT EXISTS routines (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    objective TEXT NOT NULL,
    created_by TEXT REFERENCES accounts(id) ON DELETE SET NULL,
    created_at REAL NOT NULL,
    last_run_at REAL,
    enabled INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS confirmation_tokens (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    action_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    used_at REAL
);

CREATE TABLE IF NOT EXISTS login_attempts (
    key TEXT PRIMARY KEY,
    count INTEGER NOT NULL,
    first_at REAL NOT NULL,
    locked_until REAL
);

CREATE TABLE IF NOT EXISTS paired_devices (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    ip_hash TEXT,
    ua_hash TEXT
);

-- La table `boxes` (adresse saisie) a été remplacée par l'appairage par QR
-- code ; elle n'a jamais contenu de ligne en dehors du développement.
DROP TABLE IF EXISTS boxes;

CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL DEFAULT 0,
    duration_days INTEGER NOT NULL DEFAULT 0,
    daily_token_limit INTEGER NOT NULL DEFAULT 10000,
    providers TEXT NOT NULL DEFAULT '["groq"]',
    provider_daily_limits TEXT NOT NULL DEFAULT '{}',
    is_free INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS subscriptions (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    plan_id TEXT NOT NULL REFERENCES plans(id),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pending')),
    started_at REAL,
    expires_at REAL,
    requested_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_daily (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    tokens INTEGER NOT NULL DEFAULT 0,
    messages INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, day)
);

CREATE TABLE IF NOT EXISTS usage_provider_daily (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    provider TEXT NOT NULL,
    tokens INTEGER NOT NULL DEFAULT 0,
    messages INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, day, provider)
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    name TEXT PRIMARY KEY,
    applied_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_at ON audit(at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_account ON sessions(account_id);
CREATE INDEX IF NOT EXISTS idx_tokens_account ON confirmation_tokens(account_id);
"""


def _migrer_schema(conn: sqlite3.Connection) -> None:
    """Migrations idempotentes des bases existantes (colonnes ajoutées)."""
    colonnes = {
        str(row[1]) for row in conn.execute("PRAGMA table_info(plans)").fetchall()
    }
    if "provider_daily_limits" not in colonnes:
        conn.execute(
            "ALTER TABLE plans ADD COLUMN provider_daily_limits "
            "TEXT NOT NULL DEFAULT '{}'"
        )


def db_path() -> Path:
    """Chemin de la base, surchargeable pour les tests."""
    override = os.environ.get("COMPANION_DB", "").strip()
    return Path(override) if override else DEFAULT_DB


class Store:
    """Connexion unique partagée, protégée par un verrou réentrant."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        _migrer_schema(self._conn)
        self._conn.commit()

    # ------------------------------------------------------------- outils
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur

    def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        with self._lock:
            self._conn.executemany(sql, rows)
            self._conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, tuple(params)))

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def transaction(self) -> "sqlite3.Connection":
        """Connexion pour une transaction explicite (`BEGIN IMMEDIATE`).

        L'appelant garde le verrou pendant toute la transaction : c'est ce qui
        rend la limite « deux admins » fiable même sous deux requêtes
        simultanées.
        """
        return self._conn

    def lock(self) -> threading.RLock:
        return self._lock

    def close(self) -> None:
        with self._lock:
            self._conn.close()


_STORE: Optional[Store] = None
_STORE_LOCK = threading.Lock()


def get_store() -> Store:
    """Instance partagée, créée à la première utilisation."""
    global _STORE
    with _STORE_LOCK:
        if _STORE is None:
            _STORE = Store()
        return _STORE


def reset_store() -> None:
    """Fermer et oublier l'instance (tests, changement de chemin)."""
    global _STORE
    with _STORE_LOCK:
        if _STORE is not None:
            _STORE.close()
        _STORE = None


def init_store(path: Optional[Path] = None) -> Store:
    """Créer une instance explicite (tests) et la rendre partagée."""
    global _STORE
    with _STORE_LOCK:
        if _STORE is not None:
            _STORE.close()
        _STORE = Store(path)
        return _STORE
