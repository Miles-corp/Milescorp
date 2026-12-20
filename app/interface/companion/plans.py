"""Forfaits, abonnements et quotas de tokens quotidiens (stockés sur la box).

Modèle retenu (validé avec l'utilisateur) :
- tout vit sur la box : l'admin gère les clés API (coffre `keyvault`) et les
  forfaits ; les comptes choisissent un forfait dans le Companion ;
- un forfait définit une durée (en jours ; 0 = sans expiration pour le gratuit),
  une liste de fournisseurs autorisés et un quota de tokens par jour ;
- les utilisateurs paient en temps : un forfait payant sélectionné par un
  utilisateur reste `pending` jusqu'à activation par un administrateur ;
- quota mesuré en tokens/jour (estimation ~4 caractères par token) ; au-delà,
  blocage clair sans appel IA.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import time
from typing import Any, Optional

from app.config import keyvault
from app.interface.companion import store as store_module

DEFAULT_PLANS: list[dict[str, Any]] = [
    {
        "id": "gratuit",
        "name": "Gratuit",
        "price_cents": 0,
        "duration_days": 0,
        "daily_token_limit": 10_000,
        "providers": ["groq"],
        "is_free": 1,
        "active": 1,
    },
    {
        "id": "essentiel_30j",
        "name": "Essentiel — 30 jours",
        "price_cents": 499,
        "duration_days": 30,
        "daily_token_limit": 100_000,
        "providers": ["groq", "gemini"],
        "is_free": 0,
        "active": 1,
    },
    {
        "id": "pro_30j",
        "name": "Pro — 30 jours",
        "price_cents": 999,
        "duration_days": 30,
        "daily_token_limit": 500_000,
        "providers": ["groq", "gemini", "openai", "anthropic"],
        "is_free": 0,
        "active": 1,
    },
]

PLAN_PROVIDERS = ("groq", "gemini", "openai", "anthropic", "mistral")


def _store():
    return store_module.get_store()


def _now() -> float:
    return time.time()


def _today() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d")


def estimate_tokens(text: str) -> int:
    clean = str(text or "")
    if not clean:
        return 0
    return max(1, math.ceil(len(clean) / 4))


def ensure_default_plans() -> None:
    store = _store()
    for plan in DEFAULT_PLANS:
        exists = store.query_one("SELECT id FROM plans WHERE id = ?", (plan["id"],))
        if exists is None:
            store.execute(
                "INSERT INTO plans (id, name, price_cents, duration_days, daily_token_limit, "
                "providers, is_free, active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    plan["id"],
                    plan["name"],
                    int(plan["price_cents"]),
                    int(plan["duration_days"]),
                    int(plan["daily_token_limit"]),
                    json.dumps(plan["providers"]),
                    int(plan["is_free"]),
                    int(plan["active"]),
                    _now(),
                ),
            )


def _row_to_plan(row: Any) -> dict[str, Any]:
    try:
        providers_list = json.loads(row["providers"] or "[]")
    except (TypeError, ValueError):
        providers_list = []
    if not isinstance(providers_list, list):
        providers_list = []
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "price_cents": int(row["price_cents"]),
        "duration_days": int(row["duration_days"]),
        "daily_token_limit": int(row["daily_token_limit"]),
        "providers": [str(p) for p in providers_list if str(p) in PLAN_PROVIDERS],
        "is_free": bool(row["is_free"]),
        "active": bool(row["active"]),
    }


def list_plans(include_inactive: bool = False) -> list[dict[str, Any]]:
    ensure_default_plans()
    sql = "SELECT * FROM plans"
    if not include_inactive:
        sql += " WHERE active = 1"
    sql += " ORDER BY price_cents ASC, name ASC"
    return [_row_to_plan(row) for row in _store().query(sql)]


def get_plan(plan_id: str) -> Optional[dict[str, Any]]:
    ensure_default_plans()
    row = _store().query_one("SELECT * FROM plans WHERE id = ?", (str(plan_id or ""),))
    return _row_to_plan(row) if row is not None else None


def save_plan(data: dict[str, Any]) -> dict[str, Any]:
    plan_id = str(data.get("id") or "").strip().lower()
    if not plan_id or not all(ch.isalnum() or ch in "_-" for ch in plan_id) or len(plan_id) > 40:
        raise ValueError("Identifiant de forfait invalide.")
    name = str(data.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("Nom de forfait requis.")
    try:
        price = max(0, int(data.get("price_cents") or 0))
        duration = max(0, int(data.get("duration_days") or 0))
        limit = max(100, int(data.get("daily_token_limit") or 10_000))
    except (TypeError, ValueError) as exc:
        raise ValueError("Valeurs numériques invalides.") from exc
    raw_providers = data.get("providers")
    if not isinstance(raw_providers, list) or not raw_providers:
        raise ValueError("Au moins un fournisseur autorisé est requis.")
    providers = []
    for item in raw_providers:
        name_p = str(item).strip().lower()
        if name_p not in PLAN_PROVIDERS:
            raise ValueError("Fournisseur inconnu dans le forfait.")
        if name_p not in providers:
            providers.append(name_p)
    is_free = 1 if bool(data.get("is_free")) or price == 0 else 0
    active = 1 if bool(data.get("active", True)) else 0
    ensure_default_plans()
    store = _store()
    existing = store.query_one("SELECT id FROM plans WHERE id = ?", (plan_id,))
    if existing is None:
        store.execute(
            "INSERT INTO plans (id, name, price_cents, duration_days, daily_token_limit, "
            "providers, is_free, active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (plan_id, name, price, duration, limit, json.dumps(providers), is_free, active, _now()),
        )
    else:
        store.execute(
            "UPDATE plans SET name = ?, price_cents = ?, duration_days = ?, daily_token_limit = ?, "
            "providers = ?, is_free = ?, active = ? WHERE id = ?",
            (name, price, duration, limit, json.dumps(providers), is_free, active, plan_id),
        )
    return get_plan(plan_id) or {}


def deactivate_plan(plan_id: str) -> bool:
    ensure_default_plans()
    store = _store()
    row = store.query_one("SELECT id FROM plans WHERE id = ?", (str(plan_id or ""),))
    if row is None:
        return False
    store.execute("UPDATE plans SET active = 0 WHERE id = ?", (str(plan_id),))
    return True


def _subscription_row(account_id: str) -> Optional[Any]:
    return _store().query_one(
        "SELECT * FROM subscriptions WHERE account_id = ?", (str(account_id or ""),)
    )


def get_subscription(account_id: str) -> Optional[dict[str, Any]]:
    ensure_default_plans()
    row = _subscription_row(account_id)
    if row is None:
        return None
    plan = get_plan(str(row["plan_id"]))
    if plan is None:
        return None
    now = _now()
    status = str(row["status"] or "pending")
    expires_at = row["expires_at"]
    expired = bool(status == "active" and expires_at is not None and float(expires_at) < now)
    return {
        "account_id": str(account_id),
        "plan_id": plan["id"],
        "plan": plan,
        "status": "expired" if expired else status,
        "started_at": row["started_at"],
        "expires_at": expires_at,
        "requested_at": row["requested_at"],
    }


def select_plan(account_id: str, plan_id: str) -> dict[str, Any]:
    plan = get_plan(plan_id)
    if plan is None or not plan["active"]:
        raise ValueError("Forfait introuvable ou inactif.")
    store = _store()
    now = _now()
    if plan["is_free"]:
        store.execute(
            "INSERT INTO subscriptions (account_id, plan_id, status, started_at, expires_at, requested_at) "
            "VALUES (?, ?, 'active', ?, NULL, ?) "
            "ON CONFLICT(account_id) DO UPDATE SET plan_id = excluded.plan_id, status = 'active', "
            "started_at = excluded.started_at, expires_at = NULL, requested_at = excluded.requested_at",
            (str(account_id), plan["id"], now, now),
        )
        return {"status": "active", "plan": plan, "message": "Forfait gratuit activé."}
    store.execute(
        "INSERT INTO subscriptions (account_id, plan_id, status, started_at, expires_at, requested_at) "
        "VALUES (?, ?, 'pending', NULL, NULL, ?) "
        "ON CONFLICT(account_id) DO UPDATE SET plan_id = excluded.plan_id, status = 'pending', "
        "started_at = NULL, expires_at = NULL, requested_at = excluded.requested_at",
        (str(account_id), plan["id"], now),
    )
    return {
        "status": "pending",
        "plan": plan,
        "message": "Demande enregistrée : un administrateur doit l'activer après paiement.",
    }


def admin_assign_plan(account_id: str, plan_id: str, days: Optional[int] = None) -> dict[str, Any]:
    plan = get_plan(plan_id)
    if plan is None:
        raise ValueError("Forfait introuvable.")
    now = _now()
    duration = int(days) if days is not None else int(plan["duration_days"])
    if duration < 0:
        raise ValueError("Durée invalide.")
    expires_at = None if duration == 0 else now + duration * 86400
    _store().execute(
        "INSERT INTO subscriptions (account_id, plan_id, status, started_at, expires_at, requested_at) "
        "VALUES (?, ?, 'active', ?, ?, ?) "
        "ON CONFLICT(account_id) DO UPDATE SET plan_id = excluded.plan_id, status = 'active', "
        "started_at = excluded.started_at, expires_at = excluded.expires_at, requested_at = excluded.requested_at",
        (str(account_id), plan["id"], now, expires_at, now),
    )
    return {"status": "active", "plan": plan, "started_at": now, "expires_at": expires_at}


def get_usage_today(account_id: str) -> dict[str, int]:
    row = _store().query_one(
        "SELECT tokens, messages FROM usage_daily WHERE account_id = ? AND day = ?",
        (str(account_id), _today()),
    )
    if row is None:
        return {"tokens": 0, "messages": 0}
    return {"tokens": int(row["tokens"] or 0), "messages": int(row["messages"] or 0)}


def add_usage(account_id: str, tokens: int, messages: int = 1) -> dict[str, int]:
    day = _today()
    store = _store()
    store.execute(
        "INSERT INTO usage_daily (account_id, day, tokens, messages) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(account_id, day) DO UPDATE SET tokens = tokens + excluded.tokens, "
        "messages = messages + excluded.messages",
        (str(account_id), day, max(0, int(tokens)), max(0, int(messages))),
    )
    return get_usage_today(account_id)


def configured_providers(env_providers: Optional[list[str]] = None) -> list[str]:
    """Fournisseurs réellement disponibles (coffre chiffré + .env éventuel)."""
    available: list[str] = []
    for name in keyvault.configured_providers():
        if name in PLAN_PROVIDERS and name not in available:
            available.append(name)
    for name in env_providers or []:
        clean = str(name or "").strip().lower()
        if clean in PLAN_PROVIDERS and clean not in available:
            available.append(clean)
    return available


def pick_provider(plan: dict[str, Any], available: list[str]) -> Optional[str]:
    for provider in plan.get("providers", []):
        if provider in available:
            return provider
    return None


def plan_summary(account_id: str) -> dict[str, Any]:
    subscription = get_subscription(account_id)
    usage = get_usage_today(account_id)
    plan = subscription["plan"] if subscription else None
    limit = plan["daily_token_limit"] if plan else 0
    return {
        "subscription": subscription,
        "usage": {
            "tokens_today": usage["tokens"],
            "messages_today": usage["messages"],
            "daily_token_limit": limit,
            "remaining": max(0, limit - usage["tokens"]) if plan else 0,
        },
    }
