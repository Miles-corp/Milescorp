"""Tests de l'adaptateur MILES_API matérielle (sans réseau réel)."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from app.tools import miles_hardware
from app.tools.builtin import READ_ONLY_TOOLS, build_default_registry


class _FakeResponse:
    def __init__(self, payload: object) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self, _limit: int = -1) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class MilesHardwareTest(unittest.TestCase):
    def test_url_loopback_seulement(self) -> None:
        self.assertEqual(
            miles_hardware._validate_base_url("http://127.0.0.1:18471"),
            "http://127.0.0.1:18471",
        )
        self.assertEqual(
            miles_hardware._validate_base_url("http://localhost:18471/"),
            "http://localhost:18471",
        )
        for bad in (
            "http://192.168.1.142:18471",
            "http://example.com:18471",
            "http://user:pass@127.0.0.1:18471",
            "http://127.0.0.1:18471/api?x=1",
            "ftp://127.0.0.1:18471",
        ):
            with self.assertRaises(miles_hardware.HardwareApiError):
                miles_hardware._validate_base_url(bad)

    def test_env_base_url(self) -> None:
        with mock.patch.dict(os.environ, {"MILES_HARDWARE_API_URL": "http://127.0.0.1:9999"}):
            with mock.patch.object(miles_hardware.urllib.request, "urlopen", return_value=_FakeResponse({"status": "ok"})) as call:
                result = miles_hardware.hardware_status_handler()
        self.assertEqual(result, {"status": "ok"})
        self.assertEqual(call.call_args[0][0].full_url, "http://127.0.0.1:9999/api/v1/sensors/connector/status")

    def test_inventaire_et_lecture_capteurs(self) -> None:
        sensors = {
            "sensors": [
                {"id": "vl53_1", "type": "distance", "unit": "mm"},
                {"id": "pir_1", "type": "pir"},
                {"id": "btn_1", "type": "button"},
            ]
        }

        def fake_urlopen(request, timeout=0):
            url = request.full_url
            if url.endswith("/api/v1/sensors"):
                return _FakeResponse(sensors)
            if "/api/v1/sensors/vl53_1/last" in url:
                return _FakeResponse({"sensor_id": "vl53_1", "value": 420, "unit": "mm", "valid": True})
            if "/api/v1/sensors/pir_1/last" in url:
                return _FakeResponse({"sensor_id": "pir_1", "value": 1})
            if "/api/v1/sensors/btn_1/last" in url:
                return _FakeResponse({"sensor_id": "btn_1", "value": 0})
            return _FakeResponse({"unexpected": url})

        with mock.patch.object(miles_hardware.urllib.request, "urlopen", side_effect=fake_urlopen):
            self.assertEqual(miles_hardware.list_sensors_handler(), sensors)
            self.assertEqual(miles_hardware.read_distance_handler()["value"], 420)
            self.assertEqual(miles_hardware.read_motion_handler()["value"], 1)
            self.assertEqual(miles_hardware.read_button_handler()["value"], 0)

    def test_capteur_absent_et_historique_borne(self) -> None:
        with mock.patch.object(miles_hardware.urllib.request, "urlopen", return_value=_FakeResponse([])):
            with self.assertRaises(miles_hardware.HardwareApiError):
                miles_hardware.read_distance_handler()
        with mock.patch.object(miles_hardware.urllib.request, "urlopen", return_value=_FakeResponse({"history": []})) as call:
            miles_hardware.sensor_history_handler("vl53_1", 999)
        self.assertIn("/api/v1/sensors/vl53_1/history?limit=200", call.call_args[0][0].full_url)
        with self.assertRaises(miles_hardware.HardwareApiError):
            miles_hardware.sensor_history_handler("../secret", 10)

    def test_outils_enregistres_en_lecture_seule(self) -> None:
        registry = build_default_registry()
        for tool_id in (
            "hardware_status",
            "list_sensors",
            "read_distance",
            "read_motion",
            "read_button",
            "actuator_status",
            "sensor_history",
        ):
            tool = registry.get_tool(tool_id)
            self.assertIsNotNone(tool, tool_id)
            self.assertEqual(tool.risk_level, "LOW")
            self.assertTrue(tool.read_only)
            self.assertIn("lecture_systeme", tool.required_permissions)
            self.assertIn(tool_id, READ_ONLY_TOOLS)
        # Aucun outil de commande d'actionneur n'est enregistré à ce stade.
        for forbidden in ("led_control", "ir_control", "camera_capture", "audio_capture"):
            self.assertIsNone(registry.get_tool(forbidden))


if __name__ == "__main__":
    unittest.main()
