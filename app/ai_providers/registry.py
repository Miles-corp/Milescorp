"""Registre des fournisseurs MILES (L2, extensible).

``FABRIQUES`` est la liste blanche historique des fournisseurs distants à
clé et URL par défaut (groq, openai, anthropic, gemini). Y ajouter un
fournisseur = 1 entrée dans ``FABRIQUES`` + 1 module adaptateur implémentant
``AIProvider`` (chat, is_available, name).

``miles_cloud`` (client de la passerelle MILES Cloud côté box, sans clé
fournisseur ni URL par défaut) est géré à part dans ``build_provider`` via
``MILES_CLOUD`` : il n'est **pas** dans ``FABRIQUES``, n'apparaît pas dans
``fournisseurs_soutenus()`` et ``est_soutenu("miles_cloud")`` reste faux.

Aucune seconde architecture parallèle : tout le reste de MILES consomme
``AIProvider``.

Règles :
- **aucun modèle d'identifiant inventé** : ``build_provider`` exige un
  modèle (fourni par la configuration utilisateur), sauf exceptions
  documentées (``openai_compat``, ``miles_cloud`` où la passerelle choisit) ;
- URLs par défaut uniquement pour les protocoles connus (compat OpenAI) ;
- les échecs lèvent ValueError avec un message explicite, sans secret.
"""

from __future__ import annotations

from typing import Any

from app.ai_providers.anthropic import AnthropicProvider
from app.ai_providers.base import AIProvider, AIProviderError
from app.ai_providers.gemini import GeminiProvider, GEMINI_BASE
from app.ai_providers.local import LocalProvider
from app.ai_providers.miles_cloud import MilesCloudProvider
from app.ai_providers.openai_compat import OpenAICompatibleProvider
from app.ai_providers.remote import RemoteProvider

#: Fabric : nom -> (classe, url_base_defaut | None, protocole)
#: protocole : "openai" (compat OpenAI : POST {base}/v1/chat/completions),
#: "anthropic" (native), "gemini" (native).
FABRIQUES: dict[str, dict[str, Any]] = {
    "groq": {
        "classe": RemoteProvider,
        "base": "https://api.groq.com/openai/v1",
        "protocole": "openai",
    },
    "openai": {
        "classe": RemoteProvider,
        "base": "https://api.openai.com/v1",
        "protocole": "openai",
    },
    "anthropic": {
        "classe": AnthropicProvider,
        "base": "https://api.anthropic.com",
        "protocole": "anthropic",
    },
    "gemini": {
        "classe": GeminiProvider,
        "base": GEMINI_BASE,
        "protocole": "gemini",
    },
}


#: Nom du fournisseur générique compatible OpenAI (hors liste blanche UI
#: tant qu'un hôte approuvé/modèle n'est pas configuré explicitement).
GENERIC_OPENAI_COMPAT = "openai_compat"

#: Fournisseur passerelle MILES Cloud côté box (hors ``FABRIQUES`` : pas de
#: clé fournisseur ni d'URL par défaut côté box ; configuration via
#: ``MILES_CLOUD_BASE_URL`` / ``MILES_CLOUD_BOX_ID`` / ``MILES_CLOUD_BOX_TOKEN``).
#: Utilisable dans ``RoutingProvider(clouds={"miles_cloud": ...})``.
MILES_CLOUD = "miles_cloud"


def fournisseurs_soutenus() -> list[str]:
    """Noms de fournisseurs supportés (ordre stable pour l'interface)."""
    return list(FABRIQUES)


def est_soutenu(nom: str) -> bool:
    return (nom or "").strip().lower() in FABRIQUES


def build_openai_compatible(
    *,
    model: str = "",
    base_url: str = "",
    api_key: str | None = None,
    timeout: int = 30,
    allowed_hosts: list[str] | tuple[str, ...] | str | None = None,
    label: str = GENERIC_OPENAI_COMPAT,
) -> OpenAICompatibleProvider:
    """Construire un fournisseur générique compatible OpenAI (Groq, xAI, ...).

    Les valeurs absentes peuvent provenir de la configuration existante
    (environnement puis ``.env``) :
    - ``MILES_OPENAI_COMPAT_BASE_URL`` ;
    - ``MILES_OPENAI_COMPAT_MODEL`` ;
    - ``MILES_OPENAI_COMPAT_API_KEY`` (ou ``MILES_API_KEY_OPENAI_COMPAT``) ;
    - ``MILES_OPENAI_COMPAT_ALLOWED_HOSTS`` (liste séparée par des virgules).

    Aucune valeur par défaut d'hôte ou de modèle n'est inventée : l'URL et
    le modèle doivent être fournis explicitement ou par configuration.
    """
    from app.config import provider_config as cfg

    base = str(base_url or cfg.variable("MILES_OPENAI_COMPAT_BASE_URL") or "").strip()
    modele = str(model or cfg.variable("MILES_OPENAI_COMPAT_MODEL") or "").strip()
    cle = api_key or cfg.variable("MILES_OPENAI_COMPAT_API_KEY") or cfg.variable(
        "MILES_API_KEY_OPENAI_COMPAT"
    )
    cle = str(cle).strip() if cle is not None else None
    hotes = allowed_hosts
    if hotes is None:
        brut = cfg.variable("MILES_OPENAI_COMPAT_ALLOWED_HOSTS")
        hotes = brut if brut else None
    return OpenAICompatibleProvider(
        base_url=base,
        model=modele,
        api_key=cle,
        timeout=timeout,
        allowed_hosts=hotes,
        label=label,
    )


def build_provider(
    nom: str,
    *,
    model: str = "",
    api_key: str | None = None,
    base_url: str | None = None,
    timeout: int = 30,
    allowed_hosts: list[str] | tuple[str, ...] | str | None = None,
) -> AIProvider:
    """Construire le bon adaptateur pour le fournisseur demandé.

    Args:
        nom: identifiant du fournisseur (voir fournisseurs_soutenus()), ou
            ``openai_compat`` pour un endpoint compatible OpenAI générique,
            ou ``miles_cloud`` (hors ``FABRIQUES`` / ``est_soutenu``) pour le
            client de la passerelle MILES Cloud.
        model: **obligatoire** — jamais d'identifiant inventé par MILES ;
            pour ``openai_compat``, peut venir de ``MILES_OPENAI_COMPAT_MODEL``.
        api_key: clé du fournisseur (None = non configuré, l'adaptateur
            refusera proprement plutôt que d'appeler sans identité).
        base_url: surcharge d'URL de base (défaut = URL du protocole).
        timeout: délai en secondes.
        allowed_hosts: liste blanche d'hôtes (fournisseur générique seul).

    Raises:
        ValueError: fournisseur inconnu, modèle manquant ou configuration
            générique invalide (aucun secret dans le message).
    """
    cle = (nom or "").strip().lower()
    if cle == GENERIC_OPENAI_COMPAT:
        return build_openai_compatible(
            model=model,
            base_url=base_url or "",
            api_key=api_key,
            timeout=timeout,
            allowed_hosts=allowed_hosts,
        )
    if cle == MILES_CLOUD:
        # Le modèle est optionnel pour MILES Cloud (la passerelle peut choisir
        # le fournisseur/le modèle) ; le jeton de box arrive via ``api_key``
        # ou ``MILES_CLOUD_BOX_TOKEN``. Aucune clé fournisseur ici.
        return MilesCloudProvider(
            base_url=base_url,
            token=api_key,
            model=model or None,
            timeout=timeout,
        )
    if cle not in FABRIQUES:
        raise ValueError(
            f"Fournisseur inconnu : {nom!r} (supportes : "
            f"{', '.join(FABRIQUES)})"
        )
    modele = str(model or "").strip()
    if not modele:
        raise ValueError(
            f"Modele manquant pour {cle} : choisissez-le avec /model <nom>."
        )
    fabrique = FABRIQUES[cle]
    base = base_url or fabrique["base"]
    return fabrique["classe"](
        base_url=base, model=modele, api_key=api_key, timeout=timeout
    )


__all__ = [
    "AIProvider",
    "AIProviderError",
    "AnthropicProvider",
    "FABRIQUES",
    "GENERIC_OPENAI_COMPAT",
    "GeminiProvider",
    "LocalProvider",
    "MILES_CLOUD",
    "MilesCloudProvider",
    "OpenAICompatibleProvider",
    "RemoteProvider",
    "build_openai_compatible",
    "build_provider",
    "est_soutenu",
    "fournisseurs_soutenus",
]
