"""Client HTTP asynchrone pour communiquer avec le fournisseur ESP32.

Utilise httpx pour les requêtes HTTP asynchrones avec :
- Réutilisation des connexions (client partagé)
- Timeout configurable
- Mesure de latence avec horloge monotone
- Validation des réponses JSON
- Gestion des erreurs HTTP et réseau
- Fermeture propre des connexions
"""

import time
import asyncio
import json
import logging
from typing import Any, Dict, Optional

import httpx

from app.config import settings

logger = logging.getLogger("miles.ai_providers.remote")


class ESP32Client:
    """Client HTTP asynchrone pour le fournisseur ESP32.

    Fournit des méthodes pour interroger les routes de l'ESP32 et gérer
    les erreurs de communication de manière robuste.
    """

    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        timeout_seconds: int | None = None,
    ):
        self.host = (settings.ESP32_HOST if host is None else host).strip()
        self.port = port or settings.ESP32_PORT
        self.timeout = timeout_seconds or settings.ESP32_TIMEOUT_SECONDS
        self.base_url = f"http://{self.host}:{self.port}" if self.host else None
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Retourne le client HTTP partagé, en le créant si nécessaire."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout),
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        """Ferme le client HTTP proprement."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
    ) -> tuple[int | None, dict | None, float | None, str | None]:
        """Effectue une requête HTTP vers l'ESP32.

        Returns:
            Tuple (status_code, data_dict, latency_ms, error_message)
        """
        if self.base_url is None:
            return None, None, None, "ESP32_HOST non configuré"
        url = f"{self.base_url}{path}"
        start = time.monotonic()

        try:
            client = await self._get_client()

            if body is not None:
                resp = await client.post(url, json=body)
            else:
                resp = await client.get(url)

            latency_ms = (time.monotonic() - start) * 1000.0

            try:
                data = resp.json()
                if asyncio.iscoroutine(data):
                    data = await data

                if not isinstance(data, dict):
                    data = None
            except (json.JSONDecodeError, ValueError):
                data = None

            error_message = None
            if resp.status_code >= 400:
                error_message = f"HTTP {resp.status_code}"

            return resp.status_code, data, latency_ms, error_message

        except httpx.TimeoutException as exc:
            latency_ms = (time.monotonic() - start) * 1000.0
            return None, None, latency_ms, f"Timeout après {self.timeout}s"
        except httpx.ConnectError as exc:
            latency_ms = (time.monotonic() - start) * 1000.0
            return None, None, latency_ms, f"Connexion refusée : {exc}"
        except httpx.HTTPError as exc:
            latency_ms = (time.monotonic() - start) * 1000.0
            return None, None, latency_ms, f"Erreur HTTP : {exc}"
        except Exception as exc:  # noqa: BLE001
            latency_ms = (time.monotonic() - start) * 1000.0
            return None, None, latency_ms, f"Erreur inattendue : {exc}"

    async def health(self) -> dict:
        """Interroge la route GET /api/health de l'ESP32."""
        status, data, latency, error = await self._request("GET", "/api/health")
        return {
            "online": status is not None and 200 <= status < 300,
            "ip": self.host,
            "port": self.port,
            "latency_ms": latency,
            "last_error": error,
            "firmware_version": data.get("firmware") if data else None,
        }

    async def status(self) -> dict:
        """Interroge la route GET /api/status de l'ESP32."""
        status, data, latency, error = await self._request("GET", "/api/status")
        result: dict = {
            "online": status is not None and 200 <= status < 300,
            "ip": self.host,
            "port": self.port,
            "latency_ms": latency,
            "last_error": error,
            "device_id": data.get("device_id") if data else None,
            "firmware": data.get("firmware") if data else None,
            "chip": data.get("chip") if data else None,
            "chip_cores": data.get("chip_cores") if data else None,
            "chip_revision": data.get("chip_revision") if data else None,
            "wifi_status": data.get("wifi_status") if data else None,
            "ip_address": data.get("ip") if data else None,
            "gateway": data.get("gateway") if data else None,
            "subnet_mask": data.get("subnet_mask") if data else None,
            "mac_address": data.get("mac_address") if data else None,
            "rssi": data.get("rssi") if data else None,
            "wifi_channel": data.get("wifi_channel") if data else None,
            "uptime_ms": data.get("uptime_ms") if data else None,
            "uptime": data.get("uptime") if data else None,
            "connect_time_ms": data.get("connect_time_ms") if data else None,
            "free_heap": data.get("free_heap") if data else None,
            "request_count": data.get("request_count") if data else None,
            "reconnect_count": data.get("reconnect_count") if data else None,
        }
        return result

    async def ping(self) -> dict:
        """Interroge la route GET /api/ping de l'ESP32."""
        status, data, latency, error = await self._request("GET", "/api/ping")
        return {
            "online": status is not None and 200 <= status < 300,
            "latency_ms": latency,
            "error": error,
            "data": data,
        }

    async def echo(self, payload: dict) -> dict:
        """Envoie un message JSON via POST /api/echo et vérifie la réponse."""
        status, data, latency, error = await self._request(
            "POST", "/api/echo", body=payload
        )

        result: dict = {
            "success": status is not None and 200 <= status < 300,
            "latency_ms": latency,
            "sent": payload,
            "received": data.get("echo") if data else None,
            "verified": False,
            "error": error if not (status is not None and 200 <= status < 300) else None,
        }

        if result["success"] and data:
            echo_value = data.get("echo")
            if isinstance(echo_value, str):
                try:
                    echo_value = json.loads(echo_value)
                except json.JSONDecodeError:
                    pass
            if echo_value == payload:
                result["verified"] = True

        return result

    async def telemetry(self) -> dict:
        """Interroge la route GET /api/telemetry de l'ESP32."""
        status, data, latency, error = await self._request("GET", "/api/telemetry")
        # Le firmware peut utiliser 'channel' ou 'wifi_channel' ; on normalise
        wifi_channel = data.get("wifi_channel") if data else None
        if wifi_channel is None:
            wifi_channel = data.get("channel") if data else None
        result: dict = {
            "online": status is not None and 200 <= status < 300,
            "ip": self.host,
            "port": self.port,
            "latency_ms": latency,
            "last_error": error,
            "telemetry": data.get("telemetry") if data else None,
            "counter": data.get("counter") if data else None,
            "wifi_status": data.get("wifi_status") if data else None,
            "rssi": data.get("rssi") if data else None,
            "uptime_ms": data.get("uptime_ms") if data else None,
            "uptime": data.get("uptime") if data else None,
            "free_heap": data.get("free_heap") if data else None,
            "simulated": data.get("simulated") if data else None,
            "wifi_channel": wifi_channel,
        }
        return result


# Instance globale du client ESP32
esp32_client = ESP32Client()
