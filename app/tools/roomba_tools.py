"""Outils MILES pour les aspirateurs Roomba configurés sur la box.

Lecture seule pour l'instant : lister les Roomba connues et lire leur état
local (batterie, mission, bac, réglages) via le MQTT/TLS local. Aucun secret
(mot de passe Roomba, PSK Wi-Fi) n'est renvoyé ou journalisé. Les commandes
physiques (clean, pause, dock) resteront derrière une permission dédiée et
une confirmation humaine avant d'être exposées aux IA.
"""

from __future__ import annotations

import re
from typing import Any

from app.devices import roomba

BLID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

#: Champs d'état utiles et non sensibles exposés au modèle.
SAFE_STATE_KEYS = (
    "batPct",
    "cleanMissionStatus",
    "bin",
    "chargeSources",
    "cleanSchedule",
    "carpetBoost",
    "vacHigh",
    "noAutoPasses",
    "twoPass",
    "openOnly",
    "binPause",
    "name",
    "sku",
    "softwareVer",
    "batteryType",
)
_MAX_TEXT = 400


class RoombaToolError(RuntimeError):
    """Erreur Roomba courte et sûre (jamais de secret)."""


def _clean_value(value: Any, depth: int = 0) -> Any:
    """Tronquer récursivement les chaînes et retirer les clés sensibles."""
    if depth > 4:
        return None
    if isinstance(value, str):
        return value[:_MAX_TEXT]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in list(value.items())[:40]:
            key_text = str(key)[:60]
            lowered = key_text.lower()
            if any(part in lowered for part in ("password", "passwd", "secret", "token", "wlcfg", "netinfo")):
                continue
            safe = _clean_value(item, depth + 1)
            if safe is not None:
                cleaned[key_text] = safe
        return cleaned
    if isinstance(value, (list, tuple)):
        items = [_clean_value(item, depth + 1) for item in list(value)[:40]]
        return [item for item in items if item is not None]
    return None


def _select_roomba(blid: str = "") -> tuple[dict[str, str], dict[str, str]]:
    entries = roomba.list_credential_metadata()
    if not entries:
        raise RoombaToolError("Aucune Roomba configurée sur la box.")
    requested = str(blid or "").strip()
    if requested:
        if not BLID_RE.fullmatch(requested):
            raise RoombaToolError("Identifiant Roomba invalide.")
        match = next((item for item in entries if item.get("blid") == requested), None)
        if match is None:
            raise RoombaToolError("Roomba demandée introuvable.")
        entry = match
    else:
        if len(entries) > 1:
            raise RoombaToolError(
                "Plusieurs Roomba configurées : préciser l'identifiant (voir roomba_list)."
            )
        entry = entries[0]
    stored = roomba.load_credentials(entry["blid"])
    if not stored or not stored.get("password") or not stored.get("ip"):
        raise RoombaToolError("Identifiants locaux incomplets pour cette Roomba.")
    return entry, stored


def roomba_list_handler() -> dict[str, Any]:
    """Lister les Roomba configurées (métadonnées, jamais de mot de passe)."""
    return {"devices": roomba.list_credential_metadata()}


def roomba_state_handler(blid: str = "") -> dict[str, Any]:
    """Lire l'état local d'une Roomba configurée (lecture seule)."""
    entry, stored = _select_roomba(blid)
    try:
        client = roomba.RoombaLocalClient(
            stored["ip"],
            entry["blid"],
            stored["password"],
            timeout=10.0,
        )
        state = client.get_state(timeout=4.0)
    except Exception as exc:  # noqa: BLE001 - message générique sans secret
        raise RoombaToolError("Roomba injoignable ou refus local.") from exc
    if not isinstance(state, dict) or not state:
        raise RoombaToolError("Aucun état reçu de la Roomba.")
    cleaned: dict[str, Any] = {}
    for key in SAFE_STATE_KEYS:
        if key in state:
            value = _clean_value(state[key])
            if value is not None:
                cleaned[key] = value
    sku = str(state.get("sku") or "")
    return {
        "blid": entry["blid"],
        "name": entry.get("name") or str(state.get("name") or ""),
        "model": entry.get("model") or (roomba.model_from_sku(sku) if sku else ""),
        "connected": True,
        "state": cleaned,
    }
