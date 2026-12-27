"""Comptage d'usage et contrôle de quota MILES Cloud (fail-closed, SQLite).

Principes :

- l'usage est agrégé par **box / jour / fournisseur** (le mois se calcule par
  somme des jours du mois) : tokens, messages, coût fournisseur en
  micro-centimes ;
- une décision d'autorisation ne prend que quatre codes publics :
  ``ok``, ``quota_exceeded``, ``provider_not_allowed``, ``plan_required`` ;
- **fail-closed** : plan absent/inactif/inconnu, quota global non configuré
  (``None``), erreur SQLite ou lecture impossible → refus ;
- **aucune hausse de palier automatique** : une box conserve le plan approuvé
  en base ; passer à un palier supérieur sans ``approved=True`` ne crée qu'une
  demande en attente, et ``approve_upgrade`` exige une approbation humaine
  explicite (identité ``approved_by``) ;
- les écritures sont atomiques (transaction ``BEGIN IMMEDIATE``) :
  ``authorize_and_reserve`` vérifie le quota et réserve les tokens estimés
  dans la même transaction, puis ``finalize_reservation`` ajuste l'usage réel
  ou ``release_reservation`` annule la réservation en cas d'échec upstream.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from .models import (
    KNOWN_PROVIDERS,
    Plan,
    normalize_plans,
    normalize_provider_name,
)
from .storage import SqliteStore, default_db_path
from .tenants import validate_box_id

#: Codes publics de décision d'autorisation (liste fermée).
CODE_OK = "ok"
CODE_QUOTA_EXCEEDED = "quota_exceeded"
CODE_PROVIDER_NOT_ALLOWED = "provider_not_allowed"
CODE_PLAN_REQUIRED = "plan_required"
DECISION_CODES: tuple[str, ...] = (
    CODE_OK,
    CODE_QUOTA_EXCEEDED,
    CODE_PROVIDER_NOT_ALLOWED,
    CODE_PLAN_REQUIRED,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS miles_cloud_subscriptions (
    box_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    pending_plan_id TEXT,
    pending_requested_at REAL,
    updated_at REAL NOT NULL,
    approved_by TEXT,
    approved_at REAL
);

CREATE TABLE IF NOT EXISTS miles_cloud_usage (
    box_id TEXT NOT NULL,
    day TEXT NOT NULL,
    provider TEXT NOT NULL,
    tokens INTEGER NOT NULL DEFAULT 0 CHECK (tokens >= 0),
    messages INTEGER NOT NULL DEFAULT 0 CHECK (messages >= 0),
    cost_microcents INTEGER NOT NULL DEFAULT 0 CHECK (cost_microcents >= 0),
    PRIMARY KEY (box_id, day, provider)
);

CREATE INDEX IF NOT EXISTS idx_miles_cloud_usage_day
    ON miles_cloud_usage(day);
"""


class MeteringError(ValueError):
    """Erreur publique de comptage/abonnement (sans secret)."""


def _strict_int(value: Any, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} : entier strict attendu.")
    if value < minimum:
        raise ValueError(f"{name} : valeur trop petite.")
    return value


def validate_day(day: Any) -> str:
    """Valider un jour ``AAAA-MM-JJ`` (lève ``ValueError`` sinon)."""
    if (
        not isinstance(day, str)
        or len(day) != 10
        or day[4] != "-"
        or day[7] != "-"
    ):
        raise ValueError("Jour invalide (attendu : AAAA-MM-JJ).")
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Jour invalide (attendu : AAAA-MM-JJ).") from None
    return day


def utc_today(clock: Optional[Callable[[], datetime]] = None) -> str:
    """Jour UTC courant à partir d'une horloge injectable."""
    now = (clock or _default_clock)()
    return _as_utc(now).strftime("%Y-%m-%d")


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(now: Any) -> datetime:
    if not isinstance(now, datetime):
        raise MeteringError("Horloge invalide.")
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


@dataclass(frozen=True)
class AuthorizationDecision:
    """Décision d'autorisation (quatre codes publics seulement)."""

    allowed: bool
    code: str
    detail: str
    box_id: str
    plan_id: Optional[str] = None
    provider: Optional[str] = None
    estimated_tokens: int = 0
    usage_day: int = 0
    usage_month: int = 0
    provider_usage_day: int = 0
    provider_usage_month: int = 0
    remaining_day: Optional[int] = None
    remaining_month: Optional[int] = None
    remaining_provider_day: Optional[int] = None
    remaining_provider_month: Optional[int] = None

    def __post_init__(self) -> None:
        if self.code not in DECISION_CODES:
            raise ValueError("Code de décision inconnu.")
        if self.allowed != (self.code == CODE_OK):
            raise ValueError("Décision incohérente.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class UsageMeter:
    """Abonnements, quotas et usage par box (stockage SQLite configurable)."""

    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        *,
        plans: Any,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._plans: dict[str, Plan] = normalize_plans(plans)
        self._clock = clock or _default_clock
        self._store = SqliteStore(
            db_path if db_path is not None else default_db_path(), schema=SCHEMA
        )

    @property
    def path(self) -> Path:
        return self._store.path

    @property
    def plans(self) -> dict[str, Plan]:
        return dict(self._plans)

    def get_plan(self, plan_id: str) -> Optional[Plan]:
        if not isinstance(plan_id, str):
            return None
        return self._plans.get(plan_id)

    def close(self) -> None:
        self._store.close()

    # ------------------------------------------------------------- horloge
    def _now_dt(self) -> datetime:
        return _as_utc(self._clock())

    def _today(self) -> str:
        return self._now_dt().strftime("%Y-%m-%d")

    def _timestamp(self) -> float:
        return self._now_dt().timestamp()

    def _resolve_day(self, day: Optional[str]) -> str:
        if day is None or (isinstance(day, str) and not day.strip()):
            # Jour absent ou vide : jour courant UTC (horloge injectable).
            return self._today()
        # Les espaces autour d'un jour explicite sont tolérés ; un jour mal
        # formé ou non textuel est refusé.
        return validate_day(day.strip() if isinstance(day, str) else day)

    # ------------------------------------------------------- abonnements
    def assign_plan(
        self,
        box_id: str,
        plan_id: str,
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        """Affecter un plan ; une hausse de palier sans approbation reste en attente.

        - box sans abonnement : affectation initiale immédiate ;
        - même plan ou palier inférieur : affectation immédiate ;
        - palier supérieur avec ``approved=False`` : seule une demande
          ``pending_plan_id`` est enregistrée, le plan actif ne change pas ;
        - palier supérieur avec ``approved=True`` : affectation immédiate.
        """
        box = validate_box_id(box_id)
        if not isinstance(plan_id, str):
            raise MeteringError("Plan invalide.")
        if not isinstance(approved, bool):
            raise ValueError("approved doit être un booléen strict.")
        plan = self._plans.get(plan_id)
        if plan is None or not plan.active:
            raise MeteringError("Plan inconnu ou inactif.")
        now = self._timestamp()
        try:
            with self._store.transaction() as conn:
                row = conn.execute(
                    "SELECT plan_id, pending_plan_id FROM miles_cloud_subscriptions "
                    "WHERE box_id = ?",
                    (box,),
                ).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO miles_cloud_subscriptions "
                        "(box_id, plan_id, pending_plan_id, pending_requested_at, "
                        "updated_at, approved_by, approved_at) "
                        "VALUES (?, ?, NULL, NULL, ?, NULL, NULL)",
                        (box, plan.id, now),
                    )
                    return {
                        "status": "assigned",
                        "box_id": box,
                        "plan_id": plan.id,
                        "pending_plan_id": None,
                    }
                current_id = str(row["plan_id"])
                current_plan = self._plans.get(current_id)
                current_tier = current_plan.tier if current_plan is not None else -1
                if plan.tier > current_tier and not approved:
                    conn.execute(
                        "UPDATE miles_cloud_subscriptions SET pending_plan_id = ?, "
                        "pending_requested_at = ?, updated_at = ? WHERE box_id = ?",
                        (plan.id, now, now, box),
                    )
                    return {
                        "status": "pending_approval",
                        "box_id": box,
                        "plan_id": current_id,
                        "pending_plan_id": plan.id,
                    }
                conn.execute(
                    "UPDATE miles_cloud_subscriptions SET plan_id = ?, "
                    "pending_plan_id = NULL, pending_requested_at = NULL, "
                    "updated_at = ? WHERE box_id = ?",
                    (plan.id, now, box),
                )
                return {
                    "status": "assigned",
                    "box_id": box,
                    "plan_id": plan.id,
                    "pending_plan_id": None,
                }
        except MeteringError:
            raise
        except Exception:
            raise MeteringError("Affectation du plan impossible.") from None

    def request_upgrade(self, box_id: str, target_plan_id: str) -> dict[str, Any]:
        """Enregistrer une demande de hausse de palier (sans l'appliquer)."""
        box = validate_box_id(box_id)
        if not isinstance(target_plan_id, str):
            raise MeteringError("Plan cible invalide.")
        target = self._plans.get(target_plan_id)
        if target is None or not target.active:
            raise MeteringError("Plan cible inconnu ou inactif.")
        now = self._timestamp()
        try:
            with self._store.transaction() as conn:
                row = conn.execute(
                    "SELECT plan_id FROM miles_cloud_subscriptions WHERE box_id = ?",
                    (box,),
                ).fetchone()
                if row is None:
                    raise MeteringError("Aucun abonnement actif pour cette box.")
                current_id = str(row["plan_id"])
                current = self._plans.get(current_id)
                if current is None:
                    raise MeteringError("Plan actuel inconnu.")
                if target.tier <= current.tier:
                    raise MeteringError(
                        "Seule une hausse de palier peut être demandée."
                    )
                conn.execute(
                    "UPDATE miles_cloud_subscriptions SET pending_plan_id = ?, "
                    "pending_requested_at = ?, updated_at = ? WHERE box_id = ?",
                    (target.id, now, now, box),
                )
                return {
                    "status": "pending_approval",
                    "box_id": box,
                    "plan_id": current_id,
                    "pending_plan_id": target.id,
                }
        except MeteringError:
            raise
        except Exception:
            raise MeteringError("Demande de hausse impossible.") from None

    def approve_upgrade(self, box_id: str, approved_by: str) -> dict[str, Any]:
        """Appliquer la hausse en attente avec une approbation humaine explicite."""
        box = validate_box_id(box_id)
        if (
            not isinstance(approved_by, str)
            or not approved_by.strip()
            or len(approved_by) > 80
            or any(not ch.isprintable() for ch in approved_by)
        ):
            raise MeteringError("Approbation humaine requise.")
        approver = approved_by.strip()
        now = self._timestamp()
        try:
            with self._store.transaction() as conn:
                row = conn.execute(
                    "SELECT plan_id, pending_plan_id FROM miles_cloud_subscriptions "
                    "WHERE box_id = ?",
                    (box,),
                ).fetchone()
                if row is None:
                    raise MeteringError("Aucun abonnement actif pour cette box.")
                pending = row["pending_plan_id"]
                if not pending:
                    raise MeteringError("Aucune hausse de palier en attente.")
                target = self._plans.get(str(pending))
                if target is None or not target.active:
                    raise MeteringError("Plan cible indisponible.")
                conn.execute(
                    "UPDATE miles_cloud_subscriptions SET plan_id = ?, "
                    "pending_plan_id = NULL, pending_requested_at = NULL, "
                    "updated_at = ?, approved_by = ?, approved_at = ? WHERE box_id = ?",
                    (target.id, now, approver, now, box),
                )
                return {
                    "status": "approved",
                    "box_id": box,
                    "plan_id": target.id,
                    "approved_by": approver,
                    "approved_at": now,
                }
        except MeteringError:
            raise
        except Exception:
            raise MeteringError("Approbation de la hausse impossible.") from None

    def reject_upgrade(self, box_id: str) -> bool:
        """Refuser/annuler une hausse en attente ; ``True`` s'il y en avait une."""
        box = validate_box_id(box_id)
        now = self._timestamp()
        try:
            with self._store.transaction() as conn:
                row = conn.execute(
                    "SELECT pending_plan_id FROM miles_cloud_subscriptions WHERE box_id = ?",
                    (box,),
                ).fetchone()
                if row is None:
                    raise MeteringError("Aucun abonnement actif pour cette box.")
                if row["pending_plan_id"] is None:
                    return False
                conn.execute(
                    "UPDATE miles_cloud_subscriptions SET pending_plan_id = NULL, "
                    "pending_requested_at = NULL, updated_at = ? WHERE box_id = ?",
                    (now, box),
                )
                return True
        except MeteringError:
            raise
        except Exception:
            raise MeteringError("Annulation de la hausse impossible.") from None

    def get_subscription(self, box_id: str) -> Optional[dict[str, Any]]:
        box = validate_box_id(box_id)
        try:
            row = self._store.query_one(
                "SELECT box_id, plan_id, pending_plan_id, pending_requested_at, "
                "updated_at, approved_by, approved_at FROM miles_cloud_subscriptions "
                "WHERE box_id = ?",
                (box,),
            )
        except Exception:
            raise MeteringError("Lecture de l'abonnement impossible.") from None
        if row is None:
            return None
        return {
            "box_id": str(row["box_id"]),
            "plan_id": str(row["plan_id"]),
            "pending_plan_id": (
                str(row["pending_plan_id"]) if row["pending_plan_id"] else None
            ),
            "pending_requested_at": (
                float(row["pending_requested_at"])
                if row["pending_requested_at"] is not None
                else None
            ),
            "updated_at": float(row["updated_at"]),
            "approved_by": row["approved_by"],
            "approved_at": (
                float(row["approved_at"]) if row["approved_at"] is not None else None
            ),
        }

    def get_active_plan(self, box_id: str) -> Optional[Plan]:
        """Plan actuellement approuvé et actif pour la box (``None`` sinon)."""
        if not isinstance(box_id, str):
            return None
        try:
            with self._store.read() as conn:
                row = conn.execute(
                    "SELECT plan_id FROM miles_cloud_subscriptions WHERE box_id = ?",
                    (box_id,),
                ).fetchone()
        except Exception:
            return None
        if row is None:
            return None
        plan = self._plans.get(str(row["plan_id"]))
        if plan is None or not plan.active:
            return None
        return plan

    # --------------------------------------------------- décision / quota
    def _fail_closed(
        self,
        box_id: str,
        provider: Optional[str],
        estimated: int,
        *,
        code: str = CODE_QUOTA_EXCEEDED,
        detail: str = "usage_unavailable",
        plan_id: Optional[str] = None,
    ) -> AuthorizationDecision:
        return AuthorizationDecision(
            allowed=False,
            code=code,
            detail=detail,
            box_id=box_id,
            plan_id=plan_id,
            provider=provider,
            estimated_tokens=estimated,
        )

    def _evaluate(
        self,
        conn: sqlite3.Connection,
        *,
        box_id: str,
        provider: Optional[str],
        estimated: int,
        day: str,
        requested_plan: Optional[str],
    ) -> AuthorizationDecision:
        row = conn.execute(
            "SELECT plan_id, pending_plan_id FROM miles_cloud_subscriptions WHERE box_id = ?",
            (box_id,),
        ).fetchone()
        if row is None:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PLAN_REQUIRED,
                detail="no_plan",
                box_id=box_id,
                provider=provider,
                estimated_tokens=estimated,
            )
        plan_id = str(row["plan_id"])
        plan = self._plans.get(plan_id)
        if plan is None:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PLAN_REQUIRED,
                detail="plan_unknown",
                box_id=box_id,
                plan_id=plan_id,
                provider=provider,
                estimated_tokens=estimated,
            )
        if not plan.active:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PLAN_REQUIRED,
                detail="plan_inactive",
                box_id=box_id,
                plan_id=plan_id,
                provider=provider,
                estimated_tokens=estimated,
            )
        if requested_plan is not None and requested_plan != plan_id:
            target = self._plans.get(requested_plan)
            if target is None or not target.active:
                detail = "requested_plan_unavailable"
            elif target.tier > plan.tier:
                # Une demande en attente (pending_plan_id) n'est jamais
                # appliquée automatiquement : approbation humaine requise.
                detail = "upgrade_not_approved"
            else:
                detail = "plan_mismatch"
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PLAN_REQUIRED,
                detail=detail,
                box_id=box_id,
                plan_id=plan_id,
                provider=provider,
                estimated_tokens=estimated,
            )
        if not plan.is_cloud:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PLAN_REQUIRED,
                detail="cloud_subscription_required",
                box_id=box_id,
                plan_id=plan_id,
                provider=provider,
                estimated_tokens=estimated,
            )
        provider_name: Optional[str] = None
        if provider is not None:
            provider_name = provider.strip().lower()
            if provider_name not in KNOWN_PROVIDERS:
                return AuthorizationDecision(
                    allowed=False,
                    code=CODE_PROVIDER_NOT_ALLOWED,
                    detail="provider_unknown",
                    box_id=box_id,
                    plan_id=plan_id,
                    provider=provider_name,
                    estimated_tokens=estimated,
                )
        if not plan.allowed_providers:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PROVIDER_NOT_ALLOWED,
                detail="no_provider_allowed",
                box_id=box_id,
                plan_id=plan_id,
                provider=provider_name,
                estimated_tokens=estimated,
            )
        if provider_name is not None and provider_name not in plan.allowed_providers:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_PROVIDER_NOT_ALLOWED,
                detail="provider_not_in_plan",
                box_id=box_id,
                plan_id=plan_id,
                provider=provider_name,
                estimated_tokens=estimated,
            )
        if plan.daily_token_limit is None and plan.monthly_token_limit is None:
            # Fail-closed : aucun quota global configuré = aucun appel cloud.
            return AuthorizationDecision(
                allowed=False,
                code=CODE_QUOTA_EXCEEDED,
                detail="quota_not_configured",
                box_id=box_id,
                plan_id=plan_id,
                provider=provider_name,
                estimated_tokens=estimated,
            )

        month_like = day[:7] + "-%"
        usage_day = int(
            conn.execute(
                "SELECT COALESCE(SUM(tokens), 0) AS tokens FROM miles_cloud_usage "
                "WHERE box_id = ? AND day = ?",
                (box_id, day),
            ).fetchone()["tokens"]
            or 0
        )
        usage_month = int(
            conn.execute(
                "SELECT COALESCE(SUM(tokens), 0) AS tokens FROM miles_cloud_usage "
                "WHERE box_id = ? AND day LIKE ?",
                (box_id, month_like),
            ).fetchone()["tokens"]
            or 0
        )
        provider_day = 0
        provider_month = 0
        if provider_name is not None:
            provider_day = int(
                conn.execute(
                    "SELECT COALESCE(SUM(tokens), 0) AS tokens FROM miles_cloud_usage "
                    "WHERE box_id = ? AND day = ? AND provider = ?",
                    (box_id, day, provider_name),
                ).fetchone()["tokens"]
                or 0
            )
            provider_month = int(
                conn.execute(
                    "SELECT COALESCE(SUM(tokens), 0) AS tokens FROM miles_cloud_usage "
                    "WHERE box_id = ? AND day LIKE ? AND provider = ?",
                    (box_id, month_like, provider_name),
                ).fetchone()["tokens"]
                or 0
            )

        def deny(detail: str, **remaining: Optional[int]) -> AuthorizationDecision:
            return AuthorizationDecision(
                allowed=False,
                code=CODE_QUOTA_EXCEEDED,
                detail=detail,
                box_id=box_id,
                plan_id=plan_id,
                provider=provider_name,
                estimated_tokens=estimated,
                usage_day=usage_day,
                usage_month=usage_month,
                provider_usage_day=provider_day,
                provider_usage_month=provider_month,
                remaining_day=remaining.get("remaining_day"),
                remaining_month=remaining.get("remaining_month"),
                remaining_provider_day=remaining.get("remaining_provider_day"),
                remaining_provider_month=remaining.get("remaining_provider_month"),
            )

        def exceeds(used: int, limit: int) -> bool:
            # Fail-closed : à quota nul ou déjà atteint, même une estimation
            # nulle est refusée ; le quota exact est inclusif.
            return used + estimated > limit or used >= limit

        remaining_day: Optional[int] = None
        if plan.daily_token_limit is not None:
            remaining_day = max(0, plan.daily_token_limit - (usage_day + estimated))
            if exceeds(usage_day, plan.daily_token_limit):
                return deny("quota_day", remaining_day=0)
        remaining_month: Optional[int] = None
        if plan.monthly_token_limit is not None:
            remaining_month = max(0, plan.monthly_token_limit - (usage_month + estimated))
            if exceeds(usage_month, plan.monthly_token_limit):
                return deny(
                    "quota_month",
                    remaining_day=remaining_day,
                    remaining_month=0,
                )
        remaining_p_day: Optional[int] = None
        remaining_p_month: Optional[int] = None
        if provider_name is not None:
            limit_pd = plan.provider_daily_limits.get(provider_name)
            if limit_pd is not None:
                remaining_p_day = max(0, limit_pd - (provider_day + estimated))
                if exceeds(provider_day, limit_pd):
                    return deny(
                        "provider_quota_day",
                        remaining_day=remaining_day,
                        remaining_month=remaining_month,
                        remaining_provider_day=0,
                    )
            limit_pm = plan.provider_monthly_limits.get(provider_name)
            if limit_pm is not None:
                remaining_p_month = max(0, limit_pm - (provider_month + estimated))
                if exceeds(provider_month, limit_pm):
                    return deny(
                        "provider_quota_month",
                        remaining_day=remaining_day,
                        remaining_month=remaining_month,
                        remaining_provider_day=remaining_p_day,
                        remaining_provider_month=0,
                    )
        return AuthorizationDecision(
            allowed=True,
            code=CODE_OK,
            detail="ok",
            box_id=box_id,
            plan_id=plan_id,
            provider=provider_name,
            estimated_tokens=estimated,
            usage_day=usage_day,
            usage_month=usage_month,
            provider_usage_day=provider_day,
            provider_usage_month=provider_month,
            remaining_day=remaining_day,
            remaining_month=remaining_month,
            remaining_provider_day=remaining_p_day,
            remaining_provider_month=remaining_p_month,
        )

    def authorize(
        self,
        box_id: str,
        provider: Optional[str] = None,
        estimated_tokens: int = 0,
        *,
        day: Optional[str] = None,
        requested_plan: Optional[str] = None,
    ) -> AuthorizationDecision:
        """Décision d'autorisation en lecture seule (sans réserver d'usage)."""
        box = validate_box_id(box_id)
        estimated = _strict_int(estimated_tokens, "estimated_tokens")
        if provider is not None and not isinstance(provider, str):
            raise ValueError("provider invalide.")
        if requested_plan is not None and not isinstance(requested_plan, str):
            raise ValueError("requested_plan invalide.")
        resolved_day = self._resolve_day(day)
        try:
            with self._store.read() as conn:
                return self._evaluate(
                    conn,
                    box_id=box,
                    provider=provider,
                    estimated=estimated,
                    day=resolved_day,
                    requested_plan=requested_plan,
                )
        except Exception:
            return self._fail_closed(box, provider, estimated)

    def authorize_and_reserve(
        self,
        box_id: str,
        provider: str,
        estimated_tokens: int,
        *,
        day: Optional[str] = None,
        messages: int = 1,
        requested_plan: Optional[str] = None,
    ) -> AuthorizationDecision:
        """Vérifier le quota et réserver les tokens estimés atomiquement.

        En cas de refus, aucune ligne d'usage n'est écrite. En cas d'erreur
        (SQLite, transaction), la décision est un refus ``quota_exceeded``
        avec le détail ``usage_unavailable`` (fail-closed).
        """
        box = validate_box_id(box_id)
        if not isinstance(provider, str) or not provider.strip():
            raise ValueError("provider requis pour réserver l'usage.")
        estimated = _strict_int(estimated_tokens, "estimated_tokens")
        nb_messages = _strict_int(messages, "messages")
        if requested_plan is not None and not isinstance(requested_plan, str):
            raise ValueError("requested_plan invalide.")
        resolved_day = self._resolve_day(day)
        provider_key = provider.strip().lower()
        try:
            with self._store.transaction() as conn:
                decision = self._evaluate(
                    conn,
                    box_id=box,
                    provider=provider_key,
                    estimated=estimated,
                    day=resolved_day,
                    requested_plan=requested_plan,
                )
                if decision.allowed:
                    conn.execute(
                        "INSERT INTO miles_cloud_usage "
                        "(box_id, day, provider, tokens, messages, cost_microcents) "
                        "VALUES (?, ?, ?, ?, ?, 0) "
                        "ON CONFLICT(box_id, day, provider) DO UPDATE SET "
                        "tokens = tokens + excluded.tokens, "
                        "messages = messages + excluded.messages",
                        (
                            box,
                            resolved_day,
                            decision.provider or provider_key,
                            estimated,
                            nb_messages,
                        ),
                    )
                return decision
        except Exception:
            return self._fail_closed(box, provider_key, estimated)

    # ------------------------------------------------------------ usage
    def record_usage(
        self,
        box_id: str,
        provider: str,
        tokens: int,
        *,
        messages: int = 1,
        cost_microcents: int = 0,
        day: Optional[str] = None,
    ) -> dict[str, Any]:
        """Ajouter un usage (upsert atomique) et retourner le total du jour."""
        box = validate_box_id(box_id)
        provider_key = normalize_provider_name(provider)
        nb_tokens = _strict_int(tokens, "tokens")
        nb_messages = _strict_int(messages, "messages")
        cost = _strict_int(cost_microcents, "cost_microcents")
        resolved_day = self._resolve_day(day)
        try:
            with self._store.transaction() as conn:
                conn.execute(
                    "INSERT INTO miles_cloud_usage "
                    "(box_id, day, provider, tokens, messages, cost_microcents) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(box_id, day, provider) DO UPDATE SET "
                    "tokens = tokens + excluded.tokens, "
                    "messages = messages + excluded.messages, "
                    "cost_microcents = cost_microcents + excluded.cost_microcents",
                    (box, resolved_day, provider_key, nb_tokens, nb_messages, cost),
                )
        except Exception:
            raise MeteringError("Enregistrement de l'usage impossible.") from None
        return self.get_usage(
            box, period="day", day=resolved_day, provider=provider_key
        )

    def finalize_reservation(
        self,
        box_id: str,
        provider: str,
        *,
        reserved_tokens: int,
        actual_tokens: int,
        day: Optional[str] = None,
        cost_microcents: int = 0,
    ) -> dict[str, Any]:
        """Remplacer la réservation par l'usage réel et ajouter le coût (atomique)."""
        box = validate_box_id(box_id)
        provider_key = normalize_provider_name(provider)
        reserved = _strict_int(reserved_tokens, "reserved_tokens")
        actual = _strict_int(actual_tokens, "actual_tokens")
        cost = _strict_int(cost_microcents, "cost_microcents")
        resolved_day = self._resolve_day(day)
        try:
            with self._store.transaction() as conn:
                cursor = conn.execute(
                    "UPDATE miles_cloud_usage SET "
                    "tokens = MAX(0, tokens - ? + ?), "
                    "cost_microcents = cost_microcents + ? "
                    "WHERE box_id = ? AND day = ? AND provider = ?",
                    (reserved, actual, cost, box, resolved_day, provider_key),
                )
                if cursor.rowcount == 0:
                    conn.execute(
                        "INSERT INTO miles_cloud_usage "
                        "(box_id, day, provider, tokens, messages, cost_microcents) "
                        "VALUES (?, ?, ?, ?, 1, ?)",
                        (box, resolved_day, provider_key, actual, cost),
                    )
        except Exception:
            raise MeteringError("Finalisation de l'usage impossible.") from None
        return self.get_usage(
            box, period="day", day=resolved_day, provider=provider_key
        )

    def release_reservation(
        self,
        box_id: str,
        provider: str,
        *,
        reserved_tokens: int,
        day: Optional[str] = None,
        messages: int = 1,
    ) -> dict[str, Any]:
        """Annuler une réservation (échec upstream) dans une transaction."""
        box = validate_box_id(box_id)
        provider_key = normalize_provider_name(provider)
        reserved = _strict_int(reserved_tokens, "reserved_tokens")
        nb_messages = _strict_int(messages, "messages")
        resolved_day = self._resolve_day(day)
        try:
            with self._store.transaction() as conn:
                conn.execute(
                    "UPDATE miles_cloud_usage SET "
                    "tokens = MAX(0, tokens - ?), "
                    "messages = MAX(0, messages - ?) "
                    "WHERE box_id = ? AND day = ? AND provider = ?",
                    (reserved, nb_messages, box, resolved_day, provider_key),
                )
                conn.execute(
                    "DELETE FROM miles_cloud_usage WHERE box_id = ? AND day = ? "
                    "AND provider = ? AND tokens = 0 AND messages = 0 "
                    "AND cost_microcents = 0",
                    (box, resolved_day, provider_key),
                )
        except Exception:
            raise MeteringError("Libération de la réservation impossible.") from None
        return self.get_usage(
            box, period="day", day=resolved_day, provider=provider_key
        )

    def get_usage(
        self,
        box_id: str,
        *,
        period: str = "day",
        day: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> dict[str, Any]:
        """Usage agrégé (tokens, messages, coût) pour un jour ou un mois."""
        box = validate_box_id(box_id)
        if period not in ("day", "month"):
            raise ValueError("Période invalide (attendu : day ou month).")
        resolved_day = self._resolve_day(day)
        provider_key: Optional[str] = None
        if provider is not None:
            provider_key = normalize_provider_name(provider)
        sql = (
            "SELECT COALESCE(SUM(tokens), 0) AS tokens, "
            "COALESCE(SUM(messages), 0) AS messages, "
            "COALESCE(SUM(cost_microcents), 0) AS cost_microcents "
            "FROM miles_cloud_usage WHERE box_id = ? AND day "
        )
        params: list[Any] = [box]
        if period == "day":
            sql += "= ?"
            params.append(resolved_day)
        else:
            sql += "LIKE ?"
            params.append(resolved_day[:7] + "-%")
        if provider_key is not None:
            sql += " AND provider = ?"
            params.append(provider_key)
        try:
            with self._store.read() as conn:
                row = conn.execute(sql, tuple(params)).fetchone()
        except Exception:
            raise MeteringError("Lecture de l'usage impossible.") from None
        return {
            "box_id": box,
            "period": period,
            "day": resolved_day,
            "month": resolved_day[:7],
            "provider": provider_key,
            "tokens": int(row["tokens"] or 0),
            "messages": int(row["messages"] or 0),
            "cost_microcents": int(row["cost_microcents"] or 0),
        }

    def get_usage_by_provider(
        self,
        box_id: str,
        *,
        period: str = "day",
        day: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Usage ventilé par fournisseur pour un jour ou un mois."""
        box = validate_box_id(box_id)
        if period not in ("day", "month"):
            raise ValueError("Période invalide (attendu : day ou month).")
        resolved_day = self._resolve_day(day)
        sql = (
            "SELECT provider, COALESCE(SUM(tokens), 0) AS tokens, "
            "COALESCE(SUM(messages), 0) AS messages, "
            "COALESCE(SUM(cost_microcents), 0) AS cost_microcents "
            "FROM miles_cloud_usage WHERE box_id = ? AND day "
        )
        params: list[Any] = [box]
        if period == "day":
            sql += "= ?"
            params.append(resolved_day)
        else:
            sql += "LIKE ?"
            params.append(resolved_day[:7] + "-%")
        sql += " GROUP BY provider ORDER BY provider ASC"
        try:
            with self._store.read() as conn:
                rows = conn.execute(sql, tuple(params)).fetchall()
        except Exception:
            raise MeteringError("Lecture de l'usage impossible.") from None
        return [
            {
                "provider": str(row["provider"]),
                "tokens": int(row["tokens"] or 0),
                "messages": int(row["messages"] or 0),
                "cost_microcents": int(row["cost_microcents"] or 0),
            }
            for row in rows
        ]


__all__ = [
    "AuthorizationDecision",
    "CODE_OK",
    "CODE_PLAN_REQUIRED",
    "CODE_PROVIDER_NOT_ALLOWED",
    "CODE_QUOTA_EXCEEDED",
    "DECISION_CODES",
    "MeteringError",
    "UsageMeter",
    "utc_today",
    "validate_day",
]
