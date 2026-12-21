"""Tests du client ESP32 avec des réponses HTTP simulées.

Ces tests n'utilisent aucun fournisseur réel ni connexion réseau.
Ils vérifient que le client gère correctement :
- Les réponses valides
- Les erreurs HTTP (400, 404, 500)
- Les erreurs de connexion (timeout, connexion refusée)
- Les réponses JSON invalides
"""

import pytest
from unittest.mock import AsyncMock, patch
from app.services.esp32_client import ESP32Client


class TestESP32ClientHealth:
    """Tests de la méthode health()."""

    @pytest.mark.asyncio
    async def test_health_online(self):
        """Une réponse 200 valide doit marquer le fournisseur comme en ligne."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "status": "ok",
            "wifi_status": "connected",
            "ip": "192.0.2.10",
            "uptime_ms": 120000,
            "uptime": "00:02:00",
            "firmware": "MILES_WIFI_TEST 1.2.1",
        }

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(return_value=mock_response)
            result = await client.health()

        assert result["online"] is True
        assert result["ip"] == "192.0.2.10"
        assert result["firmware_version"] == "MILES_WIFI_TEST 1.2.1"

    @pytest.mark.asyncio
    async def test_health_connection_error(self):
        """Une erreur de connexion doit renvoyer online=False."""
        client = ESP32Client(host="192.0.2.20", port=80, timeout_seconds=3)

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(side_effect=Exception("Connexion refusée"))
            result = await client.health()

        assert result["online"] is False
        assert result["last_error"] is not None

    @pytest.mark.asyncio
    async def test_health_invalid_json(self):
        """Une réponse non-JSON doit être gérée gracieusement."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json.side_effect = ValueError("Pas du JSON")

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(return_value=mock_response)
            result = await client.health()

        assert result["online"] is True  # HTTP 200 = en ligne même si JSON invalide
        assert result["firmware_version"] is None


class TestESP32ClientStatus:
    """Tests de la méthode status()."""

    @pytest.mark.asyncio
    async def test_status_online(self):
        """Une réponse 200 valide doit retourner les détails complets."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "device_id": "02:00:00:00:00:01",
            "firmware": "MILES_WIFI_TEST 1.2.1",
            "chip": "ESP32-D0WD-V3",
            "chip_cores": 2,
            "chip_revision": 3,
            "wifi_status": "connected",
            "ip": "192.0.2.10",
            "gateway": "192.0.2.20",
            "subnet_mask": "255.255.255.0",
            "mac_address": "02:00:00:00:00:01",
            "rssi": -69,
            "wifi_channel": 11,
            "uptime_ms": 86400000,
            "uptime": "1 jour 00:00:00",
            "connect_time_ms": 1200,
            "free_heap": 228220,
            "request_count": 17829,
            "reconnect_count": 2,
        }

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(return_value=mock_response)
            result = await client.status()

        assert result["online"] is True
        assert result["device_id"] == "02:00:00:00:00:01"
        assert result["chip"] == "ESP32-D0WD-V3"
        assert result["chip_cores"] == 2
        assert result["chip_revision"] == 3
        assert result["rssi"] == -69
        assert result["wifi_channel"] == 11
        assert result["free_heap"] == 228220

    @pytest.mark.asyncio
    async def test_status_offline(self):
        """Une erreur de connexion doit marquer le fournisseur comme hors ligne."""
        client = ESP32Client(host="192.0.2.20", port=80, timeout_seconds=3)

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(side_effect=Exception("Connexion refusée"))
            result = await client.status()

        assert result["online"] is False
        assert result["ip"] == "192.0.2.20"
        assert result["device_id"] is None
        assert result["rssi"] is None


class TestESP32ClientPing:
    """Tests de la méthode ping()."""

    @pytest.mark.asyncio
    async def test_ping_success(self):
        """Une réponse 200 doit indiquer un ping réussi."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"ping": "ok", "timestamp_ms": 1234567890}

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(return_value=mock_response)
            result = await client.ping()

        assert result["online"] is True
        assert result["latency_ms"] is not None
        assert result["latency_ms"] > 0


class TestESP32ClientEcho:
    """Tests de la méthode echo()."""

    @pytest.mark.asyncio
    async def test_echo_success(self):
        """Une réponse 200 avec un echo valide doit être vérifiée."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "echo": '{"test":"wifi_diag","value":42}',
            "received_ms": 1234567890,
        }

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.post = AsyncMock(return_value=mock_response)
            result = await client.echo(payload={"test": "wifi_diag", "value": 42})

        assert result["success"] is True
        assert result["verified"] is True
        assert result["received"] == '{"test":"wifi_diag","value":42}'

    @pytest.mark.asyncio
    async def test_echo_invalid_json_body(self):
        """Un corps non-JSON doit être rejeté avec 400."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"error": "JSON invalide"}

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.post = AsyncMock(return_value=mock_response)
            result = await client.echo(payload={"test": "invalid"})

        assert result["success"] is False
        assert result["verified"] is False
        assert result["error"] is not None

    @pytest.mark.asyncio
    async def test_echo_connection_error(self):
        """Une erreur de connexion doit renvoyer success=False."""
        client = ESP32Client(host="192.0.2.20", port=80, timeout_seconds=3)

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.post = AsyncMock(side_effect=Exception("Connexion refusée"))
            result = await client.echo(payload={"test": "wifi_diag", "value": 42})

        assert result["success"] is False
        assert result["verified"] is False
        assert result["error"] is not None


class TestESP32ClientTelemetry:
    """Tests de la méthode telemetry()."""

    @pytest.mark.asyncio
    async def test_telemetry_endpoint(self):
        """Une réponse 200 doit indiquer une télémétrie valide."""
        client = ESP32Client(host="192.0.2.10", port=80, timeout_seconds=3)

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "telemetry": "wifi_diag",
            "counter": 3,
            "wifi_status": "connected",
            "ip": "192.0.2.10",
            "rssi": -69,
            "wifi_channel": 11,
            "uptime_ms": 86400000,
            "free_heap": 228220,
            "simulated": True,
        }

        with patch.object(client, "_get_client", return_value=AsyncMock()) as mock_client:
            mock_client.return_value.get = AsyncMock(return_value=mock_response)
            result = await client.telemetry()

        assert result["online"] is True
        assert result["telemetry"] == "wifi_diag"
        assert result["counter"] == 3
        assert result["wifi_channel"] == 11