"""Identité des box pour MILES Cloud : jetons secrets hachés SHA-256.

Chaque box reçoit un ``box_id`` et un jeton secret aléatoire **remis une seule
fois** à l'émission (ou à la rotation). Seul le hachage SHA-256 du jeton est
stocké en base ; le jeton en clair n'est jamais persisté, journalisé ni
réaffiché. La vérification utilise ``hmac.compare_digest`` (temps constant) et
échoue de façon fermée (box inconnue, jeton vide, box révoquée).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from .storage import SqliteStore, default_db_path

#: Format strict d'un identifiant de box (1 à 64 caractères sûrs).
BOX_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

#: Préfixe lisible des jetons (le hachage couvre le jeton complet).
TOKEN_PREFIX = "mc_"

#: Hachage factice de même longueur pour les box inconnues (temps constant).
_DUMMY_HASH = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS miles_cloud_tenants (
    box_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    rotated_at REAL,
    revoked_at REAL
);
"""


class TenantError(ValueError):
    """Erreur publique d'identité de box (sans jeton ni hachage)."""


def validate_box_id(box_id: Any) -> str:
    """Valider un identifiant de box (lève ``ValueError`` sinon)."""
    if not isinstance(box_id, str) or not BOX_ID_PATTERN.fullmatch(box_id):
        raise ValueError("Identifiant de box invalide.")
    return box_id


def generate_token() -> str:
    """Générer un jeton secret aléatoire à forte entropie."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hachage SHA-256 hexadécimal d'un jeton (jamais l'inverse)."""
    if not isinstance(token, str) or not token:
        raise ValueError("Jeton invalide.")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class IssuedCredential:
    """Jeton remis une seule fois ; ``repr`` masque le jeton."""

    box_id: str
    token: str = field(repr=False)
    created_at: float


class TenantStore:
    """Stockage SQLite des identités de box (fichier configurable)."""

    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._clock = clock
        self._store = SqliteStore(
            db_path if db_path is not None else default_db_path(), schema=SCHEMA
        )

    @property
    def path(self) -> Path:
        return self._store.path

    def _now(self) -> float:
        return float(self._clock())

    def issue(self, box_id: str) -> IssuedCredential:
        """Émettre une nouvelle identité ; le jeton n'est retourné qu'ici."""
        box = validate_box_id(box_id)
        token = generate_token()
        token_hash = hash_token(token)
        now = self._now()
        try:
            with self._store.transaction() as conn:
                existing = conn.execute(
                    "SELECT box_id FROM miles_cloud_tenants WHERE box_id = ?", (box,)
                ).fetchone()
                if existing is not None:
                    raise TenantError("Identifiant de box déjà enregistré.")
                conn.execute(
                    "INSERT INTO miles_cloud_tenants "
                    "(box_id, token_hash, created_at) VALUES (?, ?, ?)",
                    (box, token_hash, now),
                )
        except TenantError:
            raise
        except Exception:
            raise TenantError("Émission du jeton impossible.") from None
        return IssuedCredential(box_id=box, token=token, created_at=now)

    def verify(self, box_id: Any, token: Any) -> bool:
        """Vérifier un couple box/jeton en temps constant (fail-closed)."""
        if not isinstance(box_id, str) or not BOX_ID_PATTERN.fullmatch(box_id):
            return False
        if not isinstance(token, str) or not token:
            return False
        try:
            computed = hashlib.sha256(token.encode("utf-8")).hexdigest()
        except Exception:
            return False
        row = None
        try:
            with self._store.read() as conn:
                row = conn.execute(
                    "SELECT token_hash, revoked_at FROM miles_cloud_tenants WHERE box_id = ?",
                    (box_id,),
                ).fetchone()
        except Exception:
            return False
        stored = _DUMMY_HASH
        if row is not None and isinstance(row["token_hash"], str):
            stored = row["token_hash"]
        match = hmac.compare_digest(stored, computed)
        if row is None or row["revoked_at"] is not None:
            return False
        return bool(match)

    def rotate(self, box_id: str) -> IssuedCredential:
        """Remplacer le jeton d'une box active ; l'ancien jeton devient invalide."""
        box = validate_box_id(box_id)
        token = generate_token()
        token_hash = hash_token(token)
        now = self._now()
        try:
            with self._store.transaction() as conn:
                row = conn.execute(
                    "SELECT revoked_at FROM miles_cloud_tenants WHERE box_id = ?",
                    (box,),
                ).fetchone()
                if row is None:
                    raise TenantError("Box inconnue.")
                if row["revoked_at"] is not None:
                    raise TenantError("Box révoquée : rotation refusée.")
                conn.execute(
                    "UPDATE miles_cloud_tenants SET token_hash = ?, rotated_at = ? "
                    "WHERE box_id = ?",
                    (token_hash, now, box),
                )
        except TenantError:
            raise
        except Exception:
            raise TenantError("Rotation du jeton impossible.") from None
        return IssuedCredential(box_id=box, token=token, created_at=now)

    def revoke(self, box_id: str) -> bool:
        """Révoquer une box (idempotent) ; ``True`` si elle était active."""
        box = validate_box_id(box_id)
        now = self._now()
        try:
            with self._store.transaction() as conn:
                cursor = conn.execute(
                    "UPDATE miles_cloud_tenants SET revoked_at = ? "
                    "WHERE box_id = ? AND revoked_at IS NULL",
                    (now, box),
                )
                return cursor.rowcount > 0
        except Exception:
            raise TenantError("Révocation impossible.") from None

    def get(self, box_id: str) -> Optional[dict[str, Any]]:
        """Métadonnées publiques d'une box (jamais le jeton ni son hachage)."""
        box = validate_box_id(box_id)
        try:
            row = self._store.query_one(
                "SELECT box_id, created_at, rotated_at, revoked_at "
                "FROM miles_cloud_tenants WHERE box_id = ?",
                (box,),
            )
        except Exception:
            raise TenantError("Lecture de l'identité impossible.") from None
        return self._row_to_public(row) if row is not None else None

    def list_tenants(self) -> list[dict[str, Any]]:
        """Métadonnées publiques de toutes les box (sans secret)."""
        try:
            rows = self._store.query(
                "SELECT box_id, created_at, rotated_at, revoked_at "
                "FROM miles_cloud_tenants ORDER BY box_id ASC"
            )
        except Exception:
            raise TenantError("Lecture des identités impossible.") from None
        return [self._row_to_public(row) for row in rows]

    @staticmethod
    def _row_to_public(row: Any) -> dict[str, Any]:
        return {
            "box_id": str(row["box_id"]),
            "created_at": float(row["created_at"]),
            "rotated_at": (
                float(row["rotated_at"]) if row["rotated_at"] is not None else None
            ),
            "revoked_at": (
                float(row["revoked_at"]) if row["revoked_at"] is not None else None
            ),
            "active": row["revoked_at"] is None,
        }

    def close(self) -> None:
        self._store.close()


__all__ = [
    "BOX_ID_PATTERN",
    "IssuedCredential",
    "TenantError",
    "TenantStore",
    "TOKEN_PREFIX",
    "generate_token",
    "hash_token",
    "validate_box_id",
]
