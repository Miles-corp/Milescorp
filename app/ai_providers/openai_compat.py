"""Fournisseur « compatible OpenAI » générique (Groq, OpenRouter, xAI, etc.).

Réutilise le protocole et la mécanique de ``RemoteProvider`` (aucune
duplication : sous-classe qui surcharge uniquement la validation et les
messages d'erreur). Règles de sécurité :

- ``base_url`` obligatoirement en **HTTPS**, sans identifiants dans l'URL,
  sans boucle locale ni adresse IP privée/lien-local (protection SSRF de
  base) ; une liste blanche d'hôtes peut restreindre davantage ;
- ``timeout`` borné (1 à 120 secondes) ;
- aucun modèle inventé : l'identifiant doit être fourni par la
  configuration ou l'environnement ;
- aucune clé codée en dur ; la clé n'apparaît jamais dans l'URL, une erreur
  ou un journal ;
- erreurs **publiques** : ni corps de réponse fournisseur, ni détail
  technique, ni secret. La classification publique reste celle de
  ``public_errors.public_provider_error``.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.error
from typing import Iterable
from urllib.parse import urlsplit

from app.ai_providers.base import AIProviderError
from app.ai_providers.remote import MILES_USER_AGENT, RemoteProvider

#: Bornes de délai réseau (secondes).
TIMEOUT_MIN = 1
TIMEOUT_MAX = 120
TIMEOUT_DEFAUT = 30

#: Noms d'hôtes locaux refusés par défaut.
_HOTES_LOCAUX = ("localhost", "localhost.localdomain")
_SUFFIXES_LOCAUX = (".localhost", ".local", ".internal")


def _normaliser_hotes(allowed_hosts: Iterable[str] | str | None) -> tuple[str, ...]:
    if allowed_hosts is None:
        return ()
    if isinstance(allowed_hosts, str):
        brut = allowed_hosts.split(",")
    else:
        brut = list(allowed_hosts)
    hotes: list[str] = []
    for item in brut:
        hote = str(item or "").strip().lower().rstrip(".")
        if hote and hote not in hotes:
            hotes.append(hote)
    return tuple(hotes)


def _hote_autorise(hote: str, allowed_hosts: tuple[str, ...]) -> bool:
    for entree in allowed_hosts:
        if entree == hote:
            return True
        if entree.startswith("*."):
            suffixe = entree[1:]
            if hote.endswith(suffixe) and hote != suffixe[1:]:
                return True
    return False


def _adresse_interdite(adresse: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        adresse.is_private
        or adresse.is_loopback
        or adresse.is_link_local
        or adresse.is_multicast
        or adresse.is_unspecified
        or adresse.is_reserved
        or not adresse.is_global
    )


def verifier_resolution_hote(hote: str, port: int = 443) -> None:
    """Résoudre ``hote`` et refuser toute adresse privée/locale/non publique.

    La résolution est obligatoire, même quand ``allowed_hosts`` est fourni :
    un hôte autorisé peut résoudre vers une adresse interne (SSRF/DNS
    rebinding). Échec de résolution = refus (fail-closed).
    """
    nom = str(hote or "").strip().lower().rstrip(".")
    if not nom:
        raise ValueError("URL de base refusée : hôte absent.")
    try:
        infos = socket.getaddrinfo(nom, int(port or 443), type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise ValueError(
            "URL de base refusée : nom d'hôte impossible à résoudre."
        ) from exc
    if not infos:
        raise ValueError("URL de base refusée : nom d'hôte impossible à résoudre.")
    for info in infos:
        sockaddr = info[4] if len(info) > 4 else ()
        brut = str(sockaddr[0]) if sockaddr else ""
        if brut.startswith("::ffff:"):
            brut = brut[7:]
        try:
            adresse = ipaddress.ip_address(brut.split("%", 1)[0])
        except ValueError as exc:
            raise ValueError(
                "URL de base refusée : adresse résolue invalide."
            ) from exc
        if _adresse_interdite(adresse):
            raise ValueError(
                "URL de base refusée : adresse privée ou non publique interdite."
            )


def valider_base_url(
    base_url: str,
    *,
    allowed_hosts: Iterable[str] | str | None = None,
) -> str:
    """Valider et normaliser une URL de base compatible OpenAI (HTTPS).

    Raises:
        ValueError: URL absente, non HTTPS, mal formée, locale/privée ou
            hors de la liste blanche (message sans secret).
    """
    url = str(base_url or "").strip()
    if not url:
        raise ValueError("URL de base manquante pour le fournisseur compatible OpenAI.")
    if any(ch.isspace() or not ch.isprintable() for ch in url):
        raise ValueError("URL de base invalide (caractères interdits).")
    split = urlsplit(url)
    if split.scheme.lower() != "https":
        raise ValueError("URL de base refusée : HTTPS obligatoire.")
    if split.username is not None or split.password is not None:
        raise ValueError("URL de base refusée : identifiants interdits dans l'URL.")
    if split.query or split.fragment:
        raise ValueError("URL de base refusée : paramètres ou fragment interdits.")
    hote = (split.hostname or "").strip().lower().rstrip(".")
    if not hote:
        raise ValueError("URL de base refusée : hôte absent.")
    try:
        port = split.port or 443
    except ValueError as exc:
        raise ValueError("URL de base refusée : port invalide.") from exc
    if hote in _HOTES_LOCAUX or any(hote.endswith(s) for s in _SUFFIXES_LOCAUX):
        raise ValueError("URL de base refusée : hôte local interdit.")
    try:
        adresse = ipaddress.ip_address(hote)
    except ValueError:
        adresse = None
    if adresse is not None:
        if _adresse_interdite(adresse):
            raise ValueError(
                "URL de base refusée : adresse privée ou non publique interdite."
            )
    else:
        # Résolution DNS obligatoire (y compris avec allowed_hosts).
        verifier_resolution_hote(hote, port)
    hotes_autorises = _normaliser_hotes(allowed_hosts)
    if hotes_autorises and not _hote_autorise(hote, hotes_autorises):
        raise ValueError("URL de base refusée : hôte hors de la liste approuvée.")
    return url.rstrip("/")


def borner_timeout(timeout: int | float | str | None, defaut: int = TIMEOUT_DEFAUT) -> int:
    """Borner le délai réseau entre TIMEOUT_MIN et TIMEOUT_MAX secondes."""
    if timeout is None or (isinstance(timeout, str) and not timeout.strip()):
        valeur = defaut
    else:
        try:
            valeur = int(timeout)
        except (TypeError, ValueError) as exc:
            raise ValueError("Timeout invalide pour le fournisseur compatible OpenAI.") from exc
    return max(TIMEOUT_MIN, min(TIMEOUT_MAX, valeur))


def normaliser_cle(api_key: str | None) -> str | None:
    """Retirer les espaces autour de la clé ; refuser les caractères de contrôle."""
    if api_key is None:
        return None
    cle = str(api_key).strip()
    if not cle:
        return None
    if any(not ch.isprintable() for ch in cle):
        raise ValueError("Cle API invalide pour le fournisseur compatible OpenAI.")
    return cle


def valider_modele(model: str) -> str:
    """Exiger un identifiant de modèle non vide, sans caractère de contrôle."""
    modele = str(model or "").strip()
    if not modele or len(modele) > 200:
        raise ValueError(
            "Modele manquant pour openai_compat : choisissez-le dans la configuration."
        )
    if any(not ch.isprintable() or ch in "\r\n" for ch in modele):
        raise ValueError("Modele invalide pour le fournisseur compatible OpenAI.")
    return modele


class OpenAICompatibleProvider(RemoteProvider):
    """Adaptateur générique pour toute API distante compatible OpenAI."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = TIMEOUT_DEFAUT,
        allowed_hosts: Iterable[str] | str | None = None,
        label: str = "openai_compat",
    ) -> None:
        base = valider_base_url(base_url, allowed_hosts=allowed_hosts)
        modele = valider_modele(model)
        timeout_borne = borner_timeout(timeout)
        cle = normaliser_cle(api_key)
        super().__init__(
            base_url=base,
            model=modele,
            api_key=cle,
            timeout=timeout_borne,
        )
        # Une API générique compatible OpenAI expose toujours /v1/models
        # comme sonde principale (jamais /health en premier).
        self._openai_compat = True
        self._label = str(label or "openai_compat").strip() or "openai_compat"
        self._name = f"{self._label} ({self._base_url})"

    def _libelle(self) -> str:
        return f"Fournisseur {self._label}"

    def _probe_headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": MILES_USER_AGENT,
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _erreur_http(self, code: int, body_text: str) -> AIProviderError:
        """Erreur publique : jamais le corps de réponse ni la clé."""
        libelle = self._libelle()
        if 300 <= code < 400:
            return AIProviderError(
                f"{libelle} : redirection refusée (HTTP {code})."
            )
        if code in (401, 403):
            return AIProviderError(
                f"{libelle} : clé API invalide ou refusée (HTTP {code})."
            )
        if code == 400:
            return AIProviderError(
                f"{libelle} : requête invalide ou refusée (HTTP 400)."
            )
        if code == 404:
            return AIProviderError(
                f"{libelle} : modèle ou endpoint introuvable (HTTP 404)."
            )
        if code == 429:
            return AIProviderError(
                f"{libelle} : limite de débit ou quota atteint (HTTP 429), réessayez plus tard."
            )
        return AIProviderError(f"{libelle} : erreur HTTP {code}.")

    def _erreur_reseau(self, exc: Exception) -> AIProviderError:
        libelle = self._libelle()
        raison = getattr(exc, "reason", None)
        if isinstance(exc, TimeoutError) or isinstance(raison, TimeoutError):
            return AIProviderError(f"{libelle} : délai d'attente dépassé.")
        return AIProviderError(f"Impossible de joindre le {libelle.lower()}.")

    def _erreur_inattendue(self, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"Erreur inattendue avec le {self._libelle().lower()} : {type(exc).__name__}."
        )

    # --- Parsing : messages fixes, jamais le corps ni l'exception ---
    def _erreur_reponse_non_json(self, raw: str, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"{self._libelle()} : réponse invalide (non-JSON)."
        )

    def _erreur_format_reponse(self, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"{self._libelle()} : format de réponse inattendu ou invalide."
        )

    def _erreur_sans_choix(self) -> AIProviderError:
        return AIProviderError(
            f"{self._libelle()} : aucun choix dans la réponse."
        )

    def _erreur_contenu_vide(self) -> AIProviderError:
        return AIProviderError(
            f"{self._libelle()} : réponse vide."
        )


__all__ = [
    "OpenAICompatibleProvider",
    "TIMEOUT_DEFAUT",
    "TIMEOUT_MAX",
    "TIMEOUT_MIN",
    "borner_timeout",
    "normaliser_cle",
    "valider_base_url",
    "valider_modele",
    "verifier_resolution_hote",
]
