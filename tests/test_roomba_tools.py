"""Tests des outils MILES Roomba (lecture seule, aucun robot réel)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.devices import roomba
from app.tools import roomba_tools
from app.tools.builtin import READ_ONLY_TOOLS, build_default_registry


class _FakeClient:
    instances: list["_FakeClient"] = []
    state: dict = {}

    def __init__(self, host: str, blid: str, password: str, *, timeout: float = 10.0) -> None:
        self.host = host
        self.blid = blid
        self.password = password
        self.timeout = timeout
        _FakeClient.instances.append(self)

    def get_state(self, timeout: float = 4.0) -> dict:
        return dict(_FakeClient.state)


class RoombaToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "roomba.json"
        self._previous = os.environ.get("MILES_ROOMBA_CREDENTIALS")
        os.environ["MILES_ROOMBA_CREDENTIALS"] = str(self.path)
        _FakeClient.instances = []
        _FakeClient.state = {}
        self.addCleanup(self._cleanup)

    def _cleanup(self) -> None:
        if self._previous is None:
            os.environ.pop("MILES_ROOMBA_CREDENTIALS", None)
        else:
            os.environ["MILES_ROOMBA_CREDENTIALS"] = self._previous
        self._tmp.cleanup()

    def _save(self, blid: str, ip: str = "192.168.1.42", password: str = "mot-de-passe-test") -> None:
        roomba.save_credentials(blid, password, ip=ip, path=self.path)

    def test_liste_sans_mot_de_passe(self) -> None:
        self._save("BLID42")
        result = roomba_tools.roomba_list_handler()
        dumped = json.dumps(result)
        self.assertEqual([item["blid"] for item in result["devices"]], ["BLID42"])
        self.assertNotIn("mot-de-passe-test", dumped)
        self.assertNotIn("password", dumped)

    def test_etat_filtre_et_sans_secret(self) -> None:
        self._save("BLID42")
        _FakeClient.state = {
            "batPct": 87,
            "cleanMissionStatus": {"phase": "charge", "cycle": "none"},
            "bin": {"present": True},
            "sku": "R675020",
            "name": "Nono",
            "wlcfg": {"ssid": "Maison"},
            "password": "secret-interne",
        }
        with mock.patch.object(roomba, "RoombaLocalClient", _FakeClient):
            result = roomba_tools.roomba_state_handler()
        client = _FakeClient.instances[-1]
        self.assertEqual(client.host, "192.168.1.42")
        self.assertEqual(client.password, "mot-de-passe-test")
        self.assertEqual(result["blid"], "BLID42")
        self.assertEqual(result["model"], "Roomba 675")
        self.assertEqual(result["state"]["batPct"], 87)
        self.assertIn("cleanMissionStatus", result["state"])
        self.assertNotIn("wlcfg", result["state"])
        self.assertNotIn("password", result["state"])
        dumped = json.dumps(result)
        self.assertNotIn("mot-de-passe-test", dumped)
        self.assertNotIn("secret-interne", dumped)
        self.assertNotIn("Maison", dumped)

    def test_plusieurs_roombas_exigent_blid(self) -> None:
        self._save("BLID1", ip="192.168.1.41")
        self._save("BLID2", ip="192.168.1.42")
        with self.assertRaises(roomba_tools.RoombaToolError):
            roomba_tools.roomba_state_handler()
        with self.assertRaises(roomba_tools.RoombaToolError):
            roomba_tools.roomba_state_handler("../mauvais")
        with mock.patch.object(roomba, "RoombaLocalClient", _FakeClient):
            _FakeClient.state = {"batPct": 50}
            result = roomba_tools.roomba_state_handler("BLID2")
        self.assertEqual(result["blid"], "BLID2")

    def test_aucune_roomba_et_client_en_echec(self) -> None:
        with self.assertRaises(roomba_tools.RoombaToolError):
            roomba_tools.roomba_state_handler()
        self._save("BLID42")
        with mock.patch.object(roomba, "RoombaLocalClient", side_effect=OSError("refus")):
            with self.assertRaises(roomba_tools.RoombaToolError):
                roomba_tools.roomba_state_handler()
        with mock.patch.object(roomba, "RoombaLocalClient", _FakeClient):
            _FakeClient.state = {}
            with self.assertRaises(roomba_tools.RoombaToolError):
                roomba_tools.roomba_state_handler()

    def test_outils_enregistres_en_lecture_seule(self) -> None:
        registry = build_default_registry()
        for tool_id in ("roomba_list", "roomba_state"):
            tool = registry.get_tool(tool_id)
            self.assertIsNotNone(tool, tool_id)
            self.assertEqual(tool.risk_level, "LOW")
            self.assertTrue(tool.read_only)
            self.assertIn("lecture_systeme", tool.required_permissions)
            self.assertIn(tool_id, READ_ONLY_TOOLS)
        self.assertIsNone(registry.get_tool("roomba_command"))


if __name__ == "__main__":
    unittest.main()
