"""Adaptateur MILES → MILES_API matérielle locale (capteurs ESP32).

Côté MILES, l'IA ne connaît jamais l'adresse de l'ESP32 : elle interroge
uniquement l'API locale MILES_API (`http://127.0.0.1:18471` par défaut,
surchargeable par `MILES_HARDWARE_API_URL`, boucle locale strictement exigée).

Outils exposés (lecture seule, LOW) :
- `hardware_status` : état du connecteur ESP32 ;
- `list_sensors` : inventaire des capteurs ;
- `read_distance`, `read_motion`, `read_button` : dernière mesure du capteur
  correspondant (recherché par type dans l'inventaire) ;
- `sensor_history` : historique borné d'un capteur ;
- `actuator_status` : diagnostics des actionneurs (LED, infrarouge).

Aucun outil de commande d'actionneur n'est enregistré à ce stade : les
commandes exigeront authentification, permissions dédiées et confirmation
humaine. Les données sont restituées telles que l'API les expose (origine
réelle/simulée, validité, fraîcheur) sans jamais fabriquer de mesure.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:18471"
DEFAULT_TIMEOUT = 5.0
MAX_RESPONSE_BYTES = 256 * 1024
MAX_HISTORY_LIMIT = 200
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class HardwareApiError(RuntimeError):
    """Erreur de l'API matérielle, message court et sûr."""


def _base_url() -> str:
    raw = os.environ.get("MILES_HARDWARE_API_URL", DEFAULT_BASE_URL).strip()
    return _validate_base_url(raw)


def _validate_base_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        raise HardwareApiError("URL MILES_API invalide (http attendu sur la boucle locale).")
    host = (parsed.hostname or "").lower()
    loopback = host in LOOPBACK_HOSTS
    if not loopback:
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = False
    if not loopback or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HardwareApiError("MILES_API doit rester sur la boucle locale.")
    if parsed.path not in ("", "/"):
        raise HardwareApiError("URL MILES_API invalide.")
    return url.rstrip("/")


def _get_json(path: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
    base = _base_url()
    if not path.startswith("/") or ".." in path or "//" in path:
        raise HardwareApiError("Chemin MILES_API invalide.")
    request = urllib.request.Request(
        base + path,
        headers={"Accept": "application/json", "User-Agent": "MILES/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HardwareApiError("Ressource MILES_API introuvable.") from exc
        raise HardwareApiError(f"MILES_API a répondu HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HardwareApiError("MILES_API matérielle injoignable sur la box.") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise HardwareApiError("Réponse MILES_API trop volumineuse.")
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except ValueError as exc:
        raise HardwareApiError("Réponse MILES_API illisible (JSON attendu).") from exc
    return payload


def _sensor_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("sensors", "items", "data", "results"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
        else:
            items = []
    else:
        items = []
    return [item for item in items if isinstance(item, dict)]


def _sensor_id(sensor: dict[str, Any]) -> str:
    for key in ("id", "sensor_id", "name", "identifier"):
        value = sensor.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value).strip()
    return ""


def _sensor_type(sensor: dict[str, Any]) -> str:
    for key in ("type", "sensor_type", "kind", "category", "name", "id"):
        value = sensor.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return ""


def _find_sensor(keywords: tuple[str, ...]) -> str:
    sensors = _sensor_list(_get_json("/api/v1/sensors"))
    for sensor in sensors:
        haystack = " ".join(str(sensor.get(k) or "") for k in ("id", "sensor_id", "name", "type", "kind")).lower()
        if any(keyword in haystack for keyword in keywords):
            sid = _sensor_id(sensor)
            if sid:
                return sid
    raise HardwareApiError("Capteur correspondant introuvable dans MILES_API.")


def _last_for_keywords(keywords: tuple[str, ...]) -> Any:
    sensor_id = _find_sensor(keywords)
    quoted = urllib.parse.quote(sensor_id, safe="")
    return _get_json(f"/api/v1/sensors/{quoted}/last")


# --- Handlers enregistrés dans le registre d'outils -------------------------


def hardware_status_handler() -> Any:
    """État du connecteur ESP32 (joignabilité, version de contrat, erreurs)."""
    return _get_json("/api/v1/sensors/connector/status")


def list_sensors_handler() -> Any:
    """Inventaire des capteurs exposés par MILES_API."""
    return _get_json("/api/v1/sensors")


def read_distance_handler() -> Any:
    """Dernière mesure de distance (capteur type VL53L3CX / distance / ToF)."""
    return _last_for_keywords(("vl53", "distance", "tof", "laser"))


def read_motion_handler() -> Any:
    """Dernière mesure du capteur de mouvement PIR."""
    return _last_for_keywords(("pir", "motion", "mouvement", "presence", "présence"))


def read_button_handler() -> Any:
    """Dernière mesure du bouton poussoir physique."""
    return _last_for_keywords(("button", "bouton", "push"))


def actuator_status_handler() -> Any:
    """Diagnostics des actionneurs (LED, émetteur infrarouge)."""
    return _get_json("/api/v1/sensors/connector/actuators")


def sensor_history_handler(sensor_id: str, limit: int = 20) -> Any:
    """Historique borné d'un capteur (identifiant fourni par `list_sensors`)."""
    clean_id = str(sensor_id or "").strip()
    if not clean_id or len(clean_id) > 80 or any(ch in clean_id for ch in "/\\?#\n\r\t "):
        raise HardwareApiError("Identifiant de capteur invalide.")
    try:
        clean_limit = max(1, min(MAX_HISTORY_LIMIT, int(limit)))
    except (TypeError, ValueError) as exc:
        raise HardwareApiError("Limite d'historique invalide.") from exc
    quoted = urllib.parse.quote(clean_id, safe="")
    return _get_json(f"/api/v1/sensors/{quoted}/history?limit={clean_limit}")
