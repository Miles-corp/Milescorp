"""Configuration sans équipement, sans accès réseau."""
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.config import Settings, settings
from app.services.esp32_client import ESP32Client


@pytest.fixture
def isolated(monkeypatch):
    for field in Settings.model_fields:
        monkeypatch.delenv(field, raising=False)


def test_empty_default_and_template(isolated):
    template = Path(__file__).resolve().parents[1] / ".env.example"
    for source in (None, template):
        config = Settings(_env_file=source)
        assert not config.ESP32_HOST
        assert not config.MILES_ESP32_SENSORS_ENABLED
        assert not config.MILES_ESP32_DEVICE_ID


@pytest.mark.parametrize("kwargs", [{}, {"ESP32_HOST": ""}, {"ESP32_HOST": "   "}])
def test_real_connector_requires_target(isolated, kwargs):
    with pytest.raises(ValidationError, match="Configure ESP32_HOST explicitly"):
        Settings(_env_file=None, MILES_ESP32_SENSORS_ENABLED=True, **kwargs)


def test_explicit_target(isolated):
    config = Settings(_env_file=None, ESP32_HOST="127.0.0.1",
                      MILES_ESP32_DEVICE_ID="02:00:00:00:00:01",
                      MILES_ESP32_SENSORS_ENABLED=True)
    assert config.ESP32_HOST == "127.0.0.1"


@pytest.mark.asyncio
async def test_unconfigured_client_is_offline(monkeypatch):
    monkeypatch.setattr(settings, "ESP32_HOST", "")
    client = ESP32Client()
    transport = AsyncMock(side_effect=AssertionError("unexpected network"))
    monkeypatch.setattr(client, "_get_client", transport)
    for result in (await client.health(), await client.status(), await client.ping(),
                   await client.telemetry(), await client.echo({})):
        assert not result.get("online") and not result.get("success")
        assert "ESP32_HOST" in (result.get("error") or result.get("last_error"))
    transport.assert_not_awaited()
