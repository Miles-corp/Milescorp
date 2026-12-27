"""Coffre local des clés API des fournisseurs IA (chiffrement au repos, stdlib).

Les clés sont stockées chiffrées dans `<data>/provider_keys.json` (0600) avec
une clé maîtresse aléatoire `<data>/provider_keys.key` (0600). Chaque valeur
est chiffrée par un flux SHA-256 à usage unique (nonce aléatoire) et
authentifiée par HMAC-SHA256 (encrypt-then-MAC). Aucune clé n'est jamais
journalisée ni renvoyée par les fonctions publiques de liste.

Ce module est partagé par le Companion (saisie admin) et MILES (construction
du fournisseur à la demande) : les deux processus tournent sous l'utilisateur
`miles` sur la box.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Optional

PROVIDERS = ("groq", "openai", "anthropic", "gemini", "mistral", "openai_compat")
PROVIDER_ALIASES = {"claude": "anthropic"}

DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-20b",
    "gemini": "gemini-2.0-flash",
    "mistral": "mistral-small-latest",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
    # Aucun modèle n'est inventé pour le fournisseur compatible OpenAI
    # générique : l'identifiant doit être fourni explicitement.
    "openai_compat": "",
}

_FORBIDDEN = ('"', "'", "\\", "\n", "\r")


class KeyVaultError(RuntimeError):
    """Erreur de coffre, message sûr (jamais de secret)."""


def data_dir() -> Path:
    raw = os.environ.get("MILES_DATA_DIR", "").strip()
    if raw:
        return Path(raw)
    box = Path("/var/lib/miles-data/miles/data")
    if box.is_dir():
        return box
    return Path(__file__).resolve().parents[2] / "data"


def _paths() -> tuple[Path, Path]:
    base = data_dir()
    return base / "provider_keys.key", base / "provider_keys.json"


def normalize_provider(provider: str) -> str:
    name = str(provider or "").strip().lower()
    name = PROVIDER_ALIASES.get(name, name)
    if name not in PROVIDERS:
        raise KeyVaultError("Fournisseur non soutenu.")
    return name


def validate_key(api_key: str) -> str:
    key = str(api_key or "")
    if (
        not key
        or len(key) > 512
        or any(ch in key for ch in _FORBIDDEN)
        or any(ch.isspace() or not ch.isprintable() for ch in key)
    ):
        raise KeyVaultError("Clé API invalide (vide ou caractères interdits).")
    return key


def _master_key(create: bool = True) -> bytes:
    key_path, _ = _paths()
    try:
        raw = key_path.read_bytes()
        if len(raw) == 32:
            return raw
    except OSError:
        pass
    if not create:
        raise KeyVaultError("Coffre non initialisé.")
    key_path.parent.mkdir(parents=True, exist_ok=True)
    raw = secrets.token_bytes(32)
    try:
        fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
    except FileExistsError:
        return key_path.read_bytes()
    except OSError as exc:
        raise KeyVaultError("Impossible d'initialiser le coffre.") from exc
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return raw


def _subkeys(master: bytes) -> tuple[bytes, bytes]:
    enc = hmac.new(master, b"miles-keyvault-enc-v1", hashlib.sha256).digest()
    mac = hmac.new(master, b"miles-keyvault-mac-v1", hashlib.sha256).digest()
    return enc, mac


def _stream_xor(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    position = 0
    while position < len(data):
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
        chunk = min(32, len(data) - position)
        for i in range(chunk):
            out[position + i] = data[position + i] ^ block[i]
        position += chunk
        counter += 1
    return bytes(out)


def encrypt_value(value: str, master: Optional[bytes] = None) -> str:
    key = master or _master_key(create=True)
    enc_key, mac_key = _subkeys(key)
    nonce = secrets.token_bytes(16)
    plain = str(value).encode("utf-8")
    cipher = _stream_xor(plain, enc_key, nonce)
    tag = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    return "v1:" + base64.b64encode(nonce + cipher + tag).decode("ascii")


def decrypt_value(token: str, master: Optional[bytes] = None) -> str:
    key = master or _master_key(create=False)
    enc_key, mac_key = _subkeys(key)
    if not isinstance(token, str) or not token.startswith("v1:"):
        raise KeyVaultError("Format de coffre invalide.")
    try:
        raw = base64.b64decode(token[3:].encode("ascii"), validate=True)
    except Exception as exc:  # noqa: BLE001
        raise KeyVaultError("Format de coffre invalide.") from exc
    if len(raw) < 16 + 32:
        raise KeyVaultError("Format de coffre invalide.")
    nonce, cipher, tag = raw[:16], raw[16:-32], raw[-32:]
    expected = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise KeyVaultError("Intégrité du coffre invalide.")
    return _stream_xor(cipher, enc_key, nonce).decode("utf-8")


def _read_store() -> dict[str, Any]:
    _, store_path = _paths()
    try:
        data = json.loads(store_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_store(data: dict[str, Any]) -> None:
    _, store_path = _paths()
    store_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = store_path.with_name(store_path.name + ".tmp")
    fd = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, store_path)
    try:
        os.chmod(store_path, 0o600)
    except OSError:
        pass


def set_provider_key(
    provider: str,
    api_key: str,
    model: str = "",
    tested_ok: bool = False,
) -> dict[str, Any]:
    name = normalize_provider(provider)
    key = validate_key(api_key)
    model_clean = str(model or "").strip()[:120]
    if any(ch in model_clean for ch in _FORBIDDEN) or any(
        ch.isspace() or not ch.isprintable() for ch in model_clean
    ):
        raise KeyVaultError("Modèle invalide.")
    if not model_clean:
        model_clean = DEFAULT_MODELS[name]
    master = _master_key(create=True)
    store = _read_store()
    store[name] = {
        "key_enc": encrypt_value(key, master),
        "model": model_clean,
        "updated_at": time.time(),
        "tested_ok": bool(tested_ok),
    }
    _write_store(store)
    return {
        "provider": name,
        "model": model_clean,
        "configured": True,
        "tested_ok": bool(tested_ok),
    }


def delete_provider_key(provider: str) -> bool:
    name = normalize_provider(provider)
    store = _read_store()
    if name not in store:
        return False
    store.pop(name, None)
    _write_store(store)
    return True


def get_provider_key(provider: str) -> Optional[dict[str, Any]]:
    """Réservé au serveur : renvoie la clé en clair et le modèle, ou None."""
    try:
        name = normalize_provider(provider)
    except KeyVaultError:
        return None
    store = _read_store()
    entry = store.get(name)
    if not isinstance(entry, dict) or not entry.get("key_enc"):
        return None
    try:
        key = decrypt_value(str(entry["key_enc"]), _master_key(create=False))
    except KeyVaultError:
        return None
    return {
        "provider": name,
        "api_key": key,
        "model": str(entry.get("model") or DEFAULT_MODELS[name]),
        "updated_at": entry.get("updated_at"),
        "tested_ok": bool(entry.get("tested_ok")),
    }


def list_provider_keys() -> list[dict[str, Any]]:
    """État des clés sans aucun secret (pour l'interface admin)."""
    store = _read_store()
    result = []
    for name in PROVIDERS:
        entry = store.get(name)
        if isinstance(entry, dict) and entry.get("key_enc"):
            result.append(
                {
                    "provider": name,
                    "configured": True,
                    "model": str(entry.get("model") or DEFAULT_MODELS[name]),
                    "updated_at": entry.get("updated_at"),
                    "tested_ok": bool(entry.get("tested_ok")),
                }
            )
        else:
            result.append(
                {
                    "provider": name,
                    "configured": False,
                    "model": DEFAULT_MODELS[name],
                    "updated_at": None,
                    "tested_ok": False,
                }
            )
    return result


def configured_providers() -> list[str]:
    return [item["provider"] for item in list_provider_keys() if item["configured"]]
