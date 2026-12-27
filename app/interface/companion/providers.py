"""État et connexion rapide des fournisseurs IA, côté site.

Trois règles :

1. **Aucune clé ne sort de la box.** Ce module ne renvoie qu'un booléen
   « configuré », le modèle et le fournisseur actif. La longueur de la clé
   (`provider_config.statut()` la renvoyait) n'est jamais exposée.
2. **Une seule liste de fournisseurs** : celle que MILES sait réellement
   construire (`app.ai_providers.registry.fournisseurs_soutenus`) plus
   `openai_compat` (fournisseur générique compatible OpenAI, configuré via
   son URL HTTPS, son modèle et sa clé) et le moteur local Ollama. Mistral
   et « claude » du vieux catalogue `--setup` ne sont pas proposés tant
   qu'ils ne sont pas soutenus par la fabrique.
3. **Le test est explicite** : il n'est lancé que sur action de
   l'utilisateur, avec un délai court, et ne renvoie qu'un booléen et une
   raison courte — jamais de clé, jamais d'URL contenant la clé.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from app.config import provider_config
from app.ai_providers.registry import build_provider, fournisseurs_soutenus

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]

#: Libellés affichés. Une seule source pour l'interface et le serveur.
LABELS: dict[str, str] = {
    "groq": "Groq",
    "openai": "OpenAI",
    "anthropic": "Claude (Anthropic)",
    "gemini": "Gemini",
    "openai_compat": "Compatible OpenAI",
    "local": "Ollama (local)",
}

#: Fournisseurs supplémentaires proposés dans le Companion sans être ajoutés
#: à ``fournisseurs_soutenus()`` (liste blanche historique du registre).
EXTRA_PROVIDERS = ("openai_compat",)

#: Fournisseurs qui exigent une clé. `local` n'en exige pas.
KEYLESS = {"local"}


def _catalogue_ids() -> list[str]:
    """Identifiants proposés par le catalogue Companion (hors ``local``)."""
    ids = list(fournisseurs_soutenus())
    for extra in EXTRA_PROVIDERS:
        if extra not in ids:
            ids.append(extra)
    return ids


def est_dans_catalogue(provider: str) -> bool:
    """Le fournisseur fait-il partie du catalogue Companion (hors local) ?"""
    return (provider or "").strip().lower() in _catalogue_ids()


def _env_file() -> str:
    return os.environ.get("MILES_ENV_FILE", str(REPO_ROOT / ".env"))


def _env_value(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    path = Path(_env_file())
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, raw = line.split("=", 1)
            if key.strip() == name:
                return raw.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def mode_actif() -> str:
    return (_env_value("MILES_PROVIDER") or "remote").lower()


def fournisseur_actif() -> Optional[str]:
    if mode_actif() == "local":
        return "local"
    return (_env_value("MILES_REMOTE_PROVIDER") or "").lower() or None


def _model_for(provider: str) -> str:
    if provider == "local":
        return _env_value("MILES_LOCAL_MODEL") or ""
    vault = _vault_entries().get(provider)
    if vault and vault.get("model"):
        return str(vault["model"])
    if provider == "openai_compat":
        return (
            provider_config.variable("MILES_OPENAI_COMPAT_MODEL", env_path=_env_file())
            or provider_config.variable("MILES_MODEL_OPENAI_COMPAT", env_path=_env_file())
            or ""
        )
    return _env_value("MILES_MODEL_%s" % provider.upper())


def _raw_base_url() -> str:
    """URL de base configurée pour openai_compat (jamais renvoyée telle quelle)."""
    return (
        provider_config.variable("MILES_OPENAI_COMPAT_BASE_URL", env_path=_env_file())
        or ""
    ).strip()


def _safe_base_url() -> str:
    """URL de base validée (HTTPS, sans identifiants), sinon chaîne vide."""
    raw = _raw_base_url()
    if not raw:
        return ""
    try:
        return provider_config.valider_base_url(raw)
    except ValueError:
        return ""


def _vault_entries() -> dict[str, dict[str, Any]]:
    try:
        from app.config import keyvault

        return {item["provider"]: item for item in keyvault.list_provider_keys() if item.get("configured")}
    except Exception:  # noqa: BLE001
        return {}


def _configured(provider: str) -> bool:
    if provider in KEYLESS:
        return True
    if provider in _vault_entries():
        return True
    if provider == "openai_compat":
        return bool(provider_config.cle_pour(provider, env_path=_env_file()))
    return bool(_env_value("MILES_API_KEY_%s" % provider.upper()) or (
        os.environ.get("MILES_API_KEY_%s" % provider.upper()) or ""
    ).strip())


def catalog() -> list[dict[str, Any]]:
    """Liste des fournisseurs réellement proposables, sans aucun secret."""
    active = fournisseur_actif()
    mode = mode_actif()
    items = []
    for provider in _catalogue_ids() + ["local"]:
        configured = _configured(provider)
        entry: dict[str, Any] = {
            "id": provider,
            "label": LABELS.get(provider, provider.title()),
            "requires_key": provider not in KEYLESS,
            "configured": configured,
            "active": (provider == active) if provider != "local" else (mode == "local"),
            "model": _model_for(provider),
            "key_state": (
                "non requise"
                if provider in KEYLESS
                else ("configurée" if configured else "absente")
            ),
            "mode": "local" if provider in KEYLESS else "distant",
        }
        if provider == "openai_compat":
            # URL validée uniquement (aucun identifiant, aucune clé).
            entry["base_url"] = _safe_base_url()
        items.append(entry)
    return items


def status() -> dict[str, Any]:
    """État compact du fournisseur actif (aucune clé, aucune longueur)."""
    mode = mode_actif()
    active = fournisseur_actif()
    model = _model_for(active) if active else ""
    return {
        "mode": mode,
        "provider": active,
        "provider_label": LABELS.get(active or "", active or "non configuré"),
        "model": model or "inconnu",
        "configured": bool(active and _configured(active)),
        "keyless": active in KEYLESS if active else False,
        "restart_required": False,
    }


def activate(provider: str) -> dict[str, Any]:
    """Activer un fournisseur déjà configuré ; aucun redémarrage implicite."""
    provider = (provider or "").strip().lower()
    if provider not in LABELS or provider not in (_catalogue_ids() + ["local"]):
        raise ValueError("Fournisseur non soutenu.")
    if provider == "local":
        from app.config.setup import write_env

        env_path = _env_file()
        existing = ""
        try:
            existing = Path(env_path).read_text(encoding="utf-8")
        except OSError:
            pass
        write_env(env_path, {"MILES_PROVIDER": "local"}, existing)
        return {
            "provider": provider,
            "restart_required": True,
            "message": "Fournisseur local activé dans .env ; redémarrez miles.py.",
        }
    key = key_for(provider)
    if not key:
        raise ValueError(
            "Clé absente pour %s : connectez-la d'abord sur la page locale."
            % LABELS.get(provider, provider)
        )
    model = _model_for(provider) or None
    if provider == "openai_compat":
        if not model:
            raise ValueError(
                "Modèle manquant pour Compatible OpenAI (MILES_OPENAI_COMPAT_MODEL)."
            )
        raw_base = _raw_base_url()
        if not raw_base:
            raise ValueError(
                "URL de base manquante pour Compatible OpenAI "
                "(MILES_OPENAI_COMPAT_BASE_URL)."
            )
        result = provider_config.activate(
            provider,
            env_path=_env_file(),
            api_key=key,
            model=model,
            base_url=raw_base,
        )
    else:
        result = provider_config.activate(
            provider,
            env_path=_env_file(),
            api_key=key,
            model=model,
        )
    return {
        "provider": provider,
        "model": result.get("modele"),
        "restart_required": True,
        "message": "Fournisseur activé dans .env ; redémarrez miles.py.",
    }


def test(provider: str) -> dict[str, Any]:
    """Sonde explicite de disponibilité, sans exposer la clé."""
    provider = (provider or "").strip().lower()
    if provider not in LABELS or provider not in (_catalogue_ids() + ["local"]):
        raise ValueError("Fournisseur non soutenu.")
    if provider != "local" and not _configured(provider):
        return {
            "provider": provider,
            "available": False,
            "reason": "aucune clé configurée",
        }
    model = _model_for(provider)
    if not model:
        return {
            "provider": provider,
            "available": False,
            "reason": "aucun modèle configuré",
        }
    try:
        if provider == "local":
            from app.ai_providers.local import LocalProvider

            adapter = LocalProvider(
                base_url=_env_value("MILES_LOCAL_BASE_URL") or "http://localhost:11434",
                model=model,
                timeout=5,
            )
        elif provider == "openai_compat":
            raw_base = _raw_base_url()
            if not raw_base:
                return {
                    "provider": provider,
                    "available": False,
                    "reason": "URL de base manquante",
                }
            adapter = build_provider(
                provider,
                model=model,
                api_key=key_for(provider),
                base_url=raw_base,
                timeout=5,
            )
        else:
            adapter = build_provider(
                provider,
                model=model,
                api_key=key_for(provider),
                base_url=_env_value("MILES_REMOTE_BASE_URL") or None,
                timeout=5,
            )
        available = bool(adapter.is_available())
    except Exception as exc:  # noqa: BLE001 - le message ne contient pas la clé
        return {
            "provider": provider,
            "available": False,
            "reason": "échec de la sonde (%s)" % type(exc).__name__,
        }
    return {
        "provider": provider,
        "available": available,
        "reason": "joignable" if available else "injoignable ou refusé",
    }


def key_for(provider: str) -> Optional[str]:
    """Réservé au serveur : jamais renvoyé par une route ni journalisé."""
    provider = (provider or "").strip().lower()
    if provider == "local" or provider not in _catalogue_ids():
        return None
    try:
        from app.config import keyvault

        vault = keyvault.get_provider_key(provider)
        if vault and vault.get("api_key"):
            return str(vault["api_key"])
    except Exception:  # noqa: BLE001
        pass
    return provider_config.cle_pour(provider, env_path=_env_file())


def test_credentials(
    provider: str,
    api_key: str,
    model: str = "",
    base_url: str = "",
) -> dict[str, Any]:
    """Tester une clé fournie par l'admin sans jamais la renvoyer ni la stocker."""
    from app.config import keyvault

    try:
        name = keyvault.normalize_provider(provider)
        clean_key = keyvault.validate_key(api_key)
    except keyvault.KeyVaultError as exc:
        return {"provider": str(provider or ""), "available": False, "reason": str(exc)}
    if name not in _catalogue_ids():
        return {"provider": name, "available": False, "reason": "fournisseur non soutenu"}
    clean_model = str(model or "").strip()[:120] or keyvault.DEFAULT_MODELS.get(name, "")
    if not clean_model:
        return {"provider": name, "available": False, "reason": "modèle manquant"}
    clean_base: Optional[str] = None
    if name == "openai_compat":
        brut = str(base_url or "").strip() or _raw_base_url()
        if not brut:
            return {"provider": name, "available": False, "reason": "URL de base manquante"}
        try:
            clean_base = provider_config.valider_base_url(brut)
        except ValueError as exc:
            # Message générique : jamais l'URL (qui pourrait porter un secret).
            return {"provider": name, "available": False, "reason": str(exc)}
    try:
        args: dict[str, Any] = {
            "model": clean_model,
            "api_key": clean_key,
            "timeout": 8,
        }
        if clean_base is not None:
            args["base_url"] = clean_base
        adapter = build_provider(name, **args)
        available = bool(adapter.is_available())
    except Exception as exc:  # noqa: BLE001
        return {
            "provider": name,
            "available": False,
            "reason": "échec de la sonde (%s)" % type(exc).__name__,
        }
    return {
        "provider": name,
        "model": clean_model,
        "available": available,
        "reason": "joignable" if available else "clé refusée ou service injoignable",
    }


def configured_base_url(provider: str = "openai_compat") -> str:
    """URL de base validée de openai_compat (HTTPS, sans identifiants), ou ""."""
    if (provider or "").strip().lower() != "openai_compat":
        return ""
    return _safe_base_url()


# TODO(companion-ui) : le build statique `dist/` n'est pas régénéré ici (pas de
# source frontend versionnée) ; le champ `base_url` de openai_compat est exposé
# par GET /providers et configurable via la page locale /setup ou l'API admin
# `admin/providers/key` (saisie directe boucle locale uniquement).
def save_base_url(provider: str, base_url: str) -> dict[str, Any]:
    """Enregistrer l'URL de base de openai_compat (HTTPS, sans identifiants)."""
    provider = (provider or "").strip().lower()
    if provider != "openai_compat":
        raise ValueError("URL de base réservée au fournisseur Compatible OpenAI.")
    normalized = provider_config.valider_base_url(base_url)
    provider_config.set_base_url(provider, normalized, env_path=_env_file())
    return {"provider": provider, "base_url_configured": True}


def snapshot_env() -> tuple[str, str | None]:
    """Instantane du .env avant une écriture multi-étapes (rollback)."""
    return provider_config.snapshot_env(_env_file())


def rollback_env(snapshot: tuple[str, str | None]) -> bool:
    """Restaurer un instantane du .env ; False si la restauration échoue."""
    try:
        provider_config.restore_env(snapshot)
        return True
    except OSError:
        return False


def save_key(
    provider: str,
    api_key: str,
    model: str = "",
    base_url: str = "",
) -> dict[str, Any]:
    """Écrire une clé sur la box, de façon atomique, sans la renvoyer.

    Appelé uniquement par la page locale ``/setup`` (boucle locale), jamais
    par une route JSON de l'interface distante.
    """
    provider = (provider or "").strip().lower()
    if provider == "local" or provider not in _catalogue_ids():
        raise ValueError("Fournisseur non soutenu.")
    env_path = _env_file()
    if provider == "openai_compat":
        clean_key = provider_config.valider_cle(api_key)
        requested_model = str(model or "").strip()
        chosen_model = requested_model or _model_for(provider) or ""
        if not chosen_model:
            raise ValueError(
                "Modèle requis pour Compatible OpenAI (MILES_OPENAI_COMPAT_MODEL)."
            )
        chosen_model = provider_config.valider_modele(chosen_model)
        requested_base = str(base_url or "").strip()
        chosen_base = requested_base or _raw_base_url()
        if not chosen_base:
            raise ValueError(
                "URL de base requise pour Compatible OpenAI "
                "(MILES_OPENAI_COMPAT_BASE_URL)."
            )
        normalized_base = provider_config.valider_base_url(chosen_base)
        # Toutes les entrées sont validées ci-dessus ; une seule écriture
        # atomique du .env évite toute configuration partielle.
        action = provider_config.configurer(
            provider,
            api_key=clean_key,
            model=chosen_model,
            base_url=normalized_base,
            env_path=env_path,
        ) or "nouvelle"
        return {
            "provider": provider,
            "action": action,
            "model": chosen_model,
            "base_url_configured": True,
            "restart_required": True,
        }
    clean_key = provider_config.valider_cle(api_key)
    raw_model = str(model or "")
    clean_model = provider_config.valider_modele(raw_model) if raw_model else ""
    champs: dict[str, Any] = {"api_key": clean_key, "env_path": env_path}
    if clean_model:
        champs["model"] = clean_model
    action = provider_config.configurer(provider, **champs) or "nouvelle"
    return {
        "provider": provider,
        "action": action,
        "model": clean_model or provider_config.modele_fournisseur(provider, env_path=env_path) or "",
        "restart_required": True,
    }
