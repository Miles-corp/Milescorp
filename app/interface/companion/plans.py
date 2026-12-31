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
        # L'IA locale (Ollama, sans cle) repond aux taches simples ; un
        # fournisseur cloud configure reste possible en secours.
        "providers": ["local", "groq"],
        "is_free": 1,
        "active": 1,
    },
    {
        "id": "essentiel_30j",
        "name": "Essentiel - 30 jours",
        "price_cents": 499,
        "duration_days": 30,
        "daily_token_limit": 100_000,
        "providers": ["groq", "gemini", "local"],
        "is_free": 0,
        "active": 1,
    },
    {
        "id": "pro_30j",
        "name": "Pro - 30 jours",
        "price_cents": 999,
        "duration_days": 30,
        "daily_token_limit": 500_000,
        "providers": ["groq", "gemini", "openai", "anthropic", "local"],
        "is_free": 0,
        "active": 1,
    },
]

PLAN_PROVIDERS = (
    "local",
    "groq",
    "gemini",
    "openai",
    "anthropic",
    "mistral",
    "openai_compat",
)

#: Borne supérieure raisonnable des quotas et valeurs numériques de forfait.
MAX_QUOTA = 10_000_000


def _entier_strict(valeur: Any, message: str = "Valeur numérique invalide.") -> int:
    """Entier strict (pas bool), dans l'intervalle 0..MAX_QUOTA."""
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        raise ValueError(message)
    if valeur < 0 or valeur > MAX_QUOTA:
        raise ValueError(message)
    return valeur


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
    migrated = store.query_one(
        "SELECT name FROM schema_migrations WHERE name = ?", ("plans_local_v1",)
    )
    for plan in DEFAULT_PLANS:
        row = store.query_one(
            "SELECT providers FROM plans WHERE id = ?", (plan["id"],)
        )
        if row is None:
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
            continue
        if migrated is not None:
            # Migration deja appliquee : respecter les choix de l'admin.
            continue
        # Migration unique des forfaits par defaut existants : l'IA locale
        # (sans cle) doit etre disponible. Gratuit : locale prioritaire ;
        # payants : locale en repli si aucune cle cloud n'est configuree.
        try:
            current = json.loads(row["providers"] or "[]")
        except (TypeError, ValueError):
            current = []
        if not isinstance(current, list):
            current = []
        current = [str(item).strip().lower() for item in current if str(item).strip()]
        if "local" not in current:
            if plan["id"] == "gratuit":
                current = ["local"] + current
            else:
                current = current + ["local"]
            store.execute(
                "UPDATE plans SET providers = ? WHERE id = ?",
                (json.dumps(current), plan["id"]),
            )
    if migrated is None:
        store.execute(
            "INSERT OR IGNORE INTO schema_migrations (name, applied_at) VALUES (?, ?)",
            ("plans_local_v1", _now()),
        )


def _parser_limites_fournisseurs(raw: Any) -> dict[str, int]:
    """Décoder un JSON de limites par fournisseur (objet nom -> entier >= 0)."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return {}
    if not isinstance(raw, dict):
        return {}
    limites: dict[str, int] = {}
    for cle, valeur in raw.items():
        nom = str(cle or "").strip().lower()
        if nom not in PLAN_PROVIDERS:
            continue
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            continue
        if valeur < 0 or valeur > MAX_QUOTA:
            continue
        limites[nom] = valeur
    return limites


def _row_to_plan(row: Any) -> dict[str, Any]:
    try:
        providers_list = json.loads(row["providers"] or "[]")
    except (TypeError, ValueError):
        providers_list = []
    if not isinstance(providers_list, list):
        providers_list = []
    try:
        brut_limites = row["provider_daily_limits"]
    except (IndexError, KeyError, TypeError):
        brut_limites = "{}"
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "price_cents": int(row["price_cents"]),
        "duration_days": int(row["duration_days"]),
        "daily_token_limit": int(row["daily_token_limit"]),
        "providers": [str(p) for p in providers_list if str(p) in PLAN_PROVIDERS],
        "provider_daily_limits": _parser_limites_fournisseurs(brut_limites),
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
    raw_price = data.get("price_cents")
    raw_duration = data.get("duration_days")
    raw_limit = data.get("daily_token_limit")
    price = _entier_strict(
        0 if raw_price is None else raw_price, "Valeurs numériques invalides."
    )
    duration = _entier_strict(
        0 if raw_duration is None else raw_duration, "Valeurs numériques invalides."
    )
    if raw_limit is None:
        limit = 10_000
    else:
        limit = _entier_strict(raw_limit, "Valeurs numériques invalides.")
        if limit == 0:
            limit = 10_000
    limit = max(100, limit)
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
    raw_limites = data.get("provider_daily_limits")
    ensure_default_plans()
    store = _store()
    existing = store.query_one("SELECT * FROM plans WHERE id = ?", (plan_id,))
    if raw_limites is None:
        limites = (
            _row_to_plan(existing).get("provider_daily_limits", {})
            if existing is not None
            else {}
        )
    else:
        if not isinstance(raw_limites, dict):
            raise ValueError("Limites par fournisseur invalides (objet attendu).")
        limites = {}
        for cle, valeur in raw_limites.items():
            nom_p = str(cle or "").strip().lower()
            if nom_p not in PLAN_PROVIDERS:
                raise ValueError("Fournisseur inconnu dans les limites.")
            if isinstance(valeur, bool) or not isinstance(valeur, int):
                raise ValueError("Limite par fournisseur invalide (entier strict attendu).")
            if valeur < 0:
                raise ValueError("Limite par fournisseur négative interdite.")
            if valeur > MAX_QUOTA:
                raise ValueError("Limite par fournisseur trop élevée.")
            limites[nom_p] = valeur
    is_free = 1 if bool(data.get("is_free")) or price == 0 else 0
    active = 1 if bool(data.get("active", True)) else 0
    if existing is None:
        store.execute(
            "INSERT INTO plans (id, name, price_cents, duration_days, daily_token_limit, "
            "providers, provider_daily_limits, is_free, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plan_id, name, price, duration, limit, json.dumps(providers),
                json.dumps(limites), is_free, active, _now(),
            ),
        )
    else:
        store.execute(
            "UPDATE plans SET name = ?, price_cents = ?, duration_days = ?, daily_token_limit = ?, "
            "providers = ?, provider_daily_limits = ?, is_free = ?, active = ? WHERE id = ?",
            (
                name, price, duration, limit, json.dumps(providers),
                json.dumps(limites), is_free, active, plan_id,
            ),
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


def ensure_free_subscription(account_id: str) -> Optional[dict[str, Any]]:
    """Attribuer le forfait gratuit a un compte qui n'a encore aucun forfait.

    Ne touche jamais a un forfait existant (pending, expire ou payant) : seul
    l'absence totale de ligne ``subscriptions`` declenche l'attribution.
    Retourne l'abonnement cree, ou None si rien n'a ete fait.
    """
    if _subscription_row(account_id) is not None:
        return None
    plan = get_plan("gratuit")
    if plan is None or not plan["active"]:
        return None
    select_plan(account_id, "gratuit")
    return get_subscription(account_id)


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


def add_usage(
    account_id: str,
    tokens: int,
    messages: int = 1,
    provider: Optional[str] = None,
) -> dict[str, int]:
    """Ajouter l'usage du jour (total et, si fourni, par fournisseur).

    Les deux écritures (global + fournisseur) sont faites dans la même
    transaction : un seul commit, ou aucun en cas d'échec.
    """
    day = _today()
    store = _store()
    jetons = max(0, int(tokens))
    nb_messages = max(0, int(messages))
    nom_fournisseur = str(provider or "").strip().lower()
    with store.lock():
        conn = store.transaction()
        try:
            conn.execute(
                "INSERT INTO usage_daily (account_id, day, tokens, messages) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(account_id, day) DO UPDATE SET tokens = tokens + excluded.tokens, "
                "messages = messages + excluded.messages",
                (str(account_id), day, jetons, nb_messages),
            )
            if nom_fournisseur:
                conn.execute(
                    "INSERT INTO usage_provider_daily "
                    "(account_id, day, provider, tokens, messages) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(account_id, day, provider) DO UPDATE SET "
                    "tokens = tokens + excluded.tokens, messages = messages + excluded.messages",
                    (str(account_id), day, nom_fournisseur, jetons, nb_messages),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_usage_today(account_id)


def _valider_jour(day: Optional[str]) -> str:
    """Valider un jour AAAA-MM-JJ (jour courant par défaut)."""
    if day is None or (isinstance(day, str) and not day.strip()):
        return _today()
    texte = str(day).strip()
    if len(texte) != 10 or texte[4] != "-" or texte[7] != "-":
        raise ValueError("Jour invalide (attendu : AAAA-MM-JJ).")
    try:
        dt.datetime.strptime(texte, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Jour invalide (attendu : AAAA-MM-JJ).") from exc
    return texte


def _like_periode(period: str, day: str) -> str:
    if period == "month":
        return day[:7] + "-%"
    if period == "day":
        return day
    raise ValueError("Période invalide (attendu : day ou month).")


def get_usage_by_provider(
    account_id: str,
    *,
    period: str = "day",
    day: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Usage de tokens par fournisseur pour un jour ou un mois (jour courant par défaut)."""
    jour = _valider_jour(day)
    motif = _like_periode(period, jour)
    if period == "day":
        rows = _store().query(
            "SELECT provider, tokens, messages FROM usage_provider_daily "
            "WHERE account_id = ? AND day = ? ORDER BY tokens DESC, provider ASC",
            (str(account_id), motif),
        )
    else:
        rows = _store().query(
            "SELECT provider, SUM(tokens) AS tokens, SUM(messages) AS messages "
            "FROM usage_provider_daily WHERE account_id = ? AND day LIKE ? "
            "GROUP BY provider ORDER BY tokens DESC, provider ASC",
            (str(account_id), motif),
        )
    return [
        {
            "provider": str(row["provider"]),
            "tokens": int(row["tokens"] or 0),
            "messages": int(row["messages"] or 0),
        }
        for row in rows
    ]


def get_provider_usage(
    account_id: str,
    provider: str,
    *,
    period: str = "day",
    day: Optional[str] = None,
) -> dict[str, int]:
    """Usage d'un fournisseur précis sur la période (0 si absent)."""
    nom = str(provider or "").strip().lower()
    for item in get_usage_by_provider(account_id, period=period, day=day):
        if item["provider"] == nom:
            return {"tokens": item["tokens"], "messages": item["messages"]}
    return {"tokens": 0, "messages": 0}


def quota_restant(usage_tokens: int, daily_limit: int) -> int:
    """Tokens restants sur le quota quotidien (0 au minimum)."""
    return max(0, int(daily_limit) - max(0, int(usage_tokens)))


def verifier_quota(
    plan: dict[str, Any],
    *,
    tokens_utilises: int,
    estimation: int = 0,
    fournisseur: Optional[str] = None,
    tokens_fournisseur: int = 0,
    limites_fournisseurs: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Vérifier le quota d'un forfait (fonction pure, sans accès base).

    Contrôle le plafond quotidien global ``daily_token_limit``, l'autorisation
    du fournisseur par le plan et, si ``limites_fournisseurs`` (ou le champ
    optionnel ``provider_daily_limits`` du plan) définit un plafond pour ce
    fournisseur, son quota quotidien propre.
    """
    utilise = max(0, int(tokens_utilises))
    estimation_n = max(0, int(estimation))
    limite = max(0, int(plan.get("daily_token_limit") or 0))
    resultat: dict[str, Any] = {
        "autorise": True,
        "raison": None,
        "tokens_utilises": utilise,
        "estimation": estimation_n,
        "limite": limite,
        "restant": quota_restant(utilise + estimation_n, limite),
        "fournisseur": None,
        "limite_fournisseur": None,
        "restant_fournisseur": None,
    }
    # L'autorisation du fournisseur par le forfait passe AVANT le quota
    # global : un fournisseur interdit (403 provider_not_allowed) ne doit
    # pas être masqué par un 429 quota dépassé.
    autorises = [str(p) for p in (plan.get("providers") or [])]
    nom: Optional[str] = None
    if fournisseur:
        nom = str(fournisseur).strip().lower()
        resultat["fournisseur"] = nom
        # Fail-closed : un forfait sans fournisseur autorisé n'autorise rien.
        if not autorises or nom not in autorises:
            resultat["autorise"] = False
            resultat["raison"] = "fournisseur_non_autorise"
            return resultat
    elif not autorises:
        resultat["autorise"] = False
        resultat["raison"] = "fournisseur_non_autorise"
        return resultat
    if utilise + estimation_n > limite:
        resultat["autorise"] = False
        resultat["raison"] = "quota_jour"
        return resultat
    if nom is not None:
        limites = limites_fournisseurs
        if limites is None:
            limites = plan.get("provider_daily_limits")
        if isinstance(limites, dict) and nom in limites:
            limite_f = max(0, int(limites[nom]))
            utilise_f = max(0, int(tokens_fournisseur))
            resultat["limite_fournisseur"] = limite_f
            resultat["restant_fournisseur"] = quota_restant(
                utilise_f + estimation_n, limite_f
            )
            if utilise_f + estimation_n > limite_f:
                resultat["autorise"] = False
                resultat["raison"] = "quota_fournisseur"
                return resultat
    return resultat


def verifier_quota_compte(
    account_id: str,
    *,
    estimation: int = 0,
    fournisseur: Optional[str] = None,
    limites_fournisseurs: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Vérifier le quota du forfait actif d'un compte (usage du jour inclus)."""
    subscription = get_subscription(account_id)
    if not subscription or subscription["status"] != "active":
        return {
            "autorise": False,
            "raison": "abonnement_inactif",
            "plan": None,
            "tokens_utilises": 0,
            "estimation": max(0, int(estimation)),
            "limite": 0,
            "restant": 0,
        }
    plan = subscription["plan"]
    usage = get_usage_today(account_id)
    tokens_fournisseur = 0
    if fournisseur:
        tokens_fournisseur = get_provider_usage(
            account_id, fournisseur, period="day"
        )["tokens"]
    resultat = verifier_quota(
        plan,
        tokens_utilises=usage["tokens"],
        estimation=estimation,
        fournisseur=fournisseur,
        tokens_fournisseur=tokens_fournisseur,
        limites_fournisseurs=limites_fournisseurs,
    )
    resultat["plan"] = plan["id"]
    return resultat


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
            "provider_daily_limits": (
                dict(plan.get("provider_daily_limits") or {}) if plan else {}
            ),
            "par_fournisseur": get_usage_by_provider(account_id, period="day"),
        },
    }
