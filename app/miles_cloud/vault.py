"""Coffre de clés fournisseur pour la passerelle MILES Cloud.

Deux implémentations sans dépendance :

- ``DictVault`` : dictionnaire en mémoire (tests, injection) ;
- ``EnvVault`` : variables d'environnement ``MILES_CLOUD_PROVIDER_KEY_<PROVIDER>``
  (ex. ``MILES_CLOUD_PROVIDER_KEY_GROQ``).

Les clés sont détenues côté passerelle MILES et ne sont **jamais** renvoyées
aux box, incluses dans une réponse, un journal ou un message d'erreur. Les
``repr``/``str`` du coffre n'exposent que les noms des fournisseurs configurés.
"""

from __future__ import annotations

import os
from typing import Any, Mapping, Optional

from .models import CLOUD_PROVIDERS


def _clean_key(value: Any, *, strict: bool) -> Optional[str]:
    """Nettoyer une clé ; renvoie ``None`` si absente ou invalide."""
    if value is None:
        return None
    if not isinstance(value, str):
        if strict:
            raise ValueError("Clé fournisseur invalide.")
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if any(not ch.isprintable() for ch in cleaned):
        if strict:
            raise ValueError("Clé fournisseur invalide.")
        return None
    return cleaned


class ProviderVault:
    """Interface d'un coffre de clés fournisseur (lecture seule)."""

    def get_key(self, provider: str) -> Optional[str]:  # pragma: no cover - interface
        raise NotImplementedError

    def has_key(self, provider: str) -> bool:
        return self.get_key(provider) is not None

    def providers(self) -> tuple[str, ...]:
        """Noms des fournisseurs ayant une clé, sans révéler les valeurs."""
        return tuple(
            name for name in CLOUD_PROVIDERS if self.get_key(name) is not None
        )

    def __repr__(self) -> str:
        return f"{type(self).__name__}(providers={list(self.providers())})"

    __str__ = __repr__


class DictVault(ProviderVault):
    """Coffre en mémoire (copie privée, aucune valeur dans ``repr``)."""

    def __init__(self, keys: Optional[Mapping[str, Optional[str]]] = None) -> None:
        if keys is None:
            keys = {}
        if not isinstance(keys, Mapping):
            raise ValueError("Coffre de clés invalide.")
        cleaned: dict[str, str] = {}
        for raw_name, raw_key in keys.items():
            if not isinstance(raw_name, str):
                raise ValueError("Nom de fournisseur invalide dans le coffre.")
            name = raw_name.strip().lower()
            if name not in CLOUD_PROVIDERS:
                raise ValueError("Fournisseur inconnu dans le coffre.")
            if name in cleaned:
                raise ValueError("Fournisseur en double dans le coffre.")
            key = _clean_key(raw_key, strict=True)
            if key is not None:
                cleaned[name] = key
        self._keys = cleaned

    def get_key(self, provider: str) -> Optional[str]:
        if not isinstance(provider, str):
            return None
        name = provider.strip().lower()
        if name not in CLOUD_PROVIDERS:
            return None
        return self._keys.get(name)


class EnvVault(ProviderVault):
    """Coffre lu dans les variables d'environnement de la passerelle."""

    DEFAULT_PREFIX = "MILES_CLOUD_PROVIDER_KEY_"

    def __init__(
        self,
        env: Optional[Mapping[str, str]] = None,
        *,
        prefix: str = DEFAULT_PREFIX,
    ) -> None:
        if env is not None and not isinstance(env, Mapping):
            raise ValueError("Environnement invalide pour le coffre.")
        if (
            not isinstance(prefix, str)
            or not prefix
            or any(not (ch.isalnum() or ch == "_") for ch in prefix)
        ):
            raise ValueError("Préfixe de coffre invalide.")
        self._env = env if env is not None else os.environ
        self._prefix = prefix

    def var_name(self, provider: str) -> Optional[str]:
        if not isinstance(provider, str):
            return None
        name = provider.strip().lower()
        if name not in CLOUD_PROVIDERS:
            return None
        return f"{self._prefix}{name.upper()}"

    def get_key(self, provider: str) -> Optional[str]:
        var = self.var_name(provider)
        if var is None:
            return None
        try:
            raw = self._env.get(var)
        except Exception:
            return None
        return _clean_key(raw, strict=False)

    def __repr__(self) -> str:
        return (
            f"EnvVault(prefix={self._prefix!r}, providers={list(self.providers())})"
        )

    __str__ = __repr__


__all__ = ["DictVault", "EnvVault", "ProviderVault"]
