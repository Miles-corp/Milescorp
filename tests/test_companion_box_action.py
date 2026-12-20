"""Tests du canal de contrôle borné box (ab_status + contrôleur A/B)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.interface.companion import ab_status

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "hardware" / "packages" / "usb-installer" / "miles-ab-controller"
LOADER = importlib.machinery.SourceFileLoader("miles_ab_controller", str(MODULE_PATH))
SPEC = importlib.util.spec_from_loader("miles_ab_controller", LOADER)
assert SPEC
controller = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(controller)


class _FakeSocket:
    def __init__(self, reply: dict) -> None:
        self.reply = (json.dumps(reply) + "\n").encode("utf-8")
        self.sent = b""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def settimeout(self, value):
        pass

    def connect(self, path):
        self.path = path

    def sendall(self, data):
        self.sent = data

    def recv(self, _n):
        chunk, self.reply = self.reply, b""
        return chunk


class BoxActionChannelTest(unittest.TestCase):
    def test_jeton_controle_lu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "control.token"
            path.write_text("jeton-controle-123\n", encoding="utf-8")
            self.assertEqual(ab_status.read_control_token(str(path)), "jeton-controle-123")
            self.assertEqual(ab_status.read_control_token(str(Path(tmp) / "absent")), "")

    def test_commande_controleur_inconnue_refusee(self) -> None:
        with self.assertRaises(ab_status.BoxStatusError):
            ab_status.call_controller("shell")

    def test_call_controller_envoie_le_verbe_et_nettoie(self) -> None:
        fake = _FakeSocket({"ok": True, "cmd": "auto_now", "installed": "1.1.0", "pending": {"version": "1.2.0"}})
        with mock.patch.object(ab_status.socket, "AF_UNIX", 1, create=True), \
                mock.patch.object(ab_status.socket, "socket", return_value=fake):
            result = ab_status.call_controller("auto_now", timeout=5)
        self.assertEqual(json.loads(fake.sent.decode("utf-8")), {"cmd": "auto_now"})
        self.assertEqual(result["installed"], "1.1.0")
        self.assertNotIn("ok", result)
        self.assertNotIn("cmd", result)

    def test_call_controller_refus_controleur(self) -> None:
        fake = _FakeSocket({"ok": False, "error": "slot actif inconnu ; installation refusée"})
        with mock.patch.object(ab_status.socket, "AF_UNIX", 1, create=True), \
                mock.patch.object(ab_status.socket, "socket", return_value=fake):
            with self.assertRaises(ab_status.BoxStatusError) as ctx:
                ab_status.call_controller("auto_now")
        self.assertIn("slot actif inconnu", str(ctx.exception))

    def test_dispatch_controleur_nouveaux_verbes(self) -> None:
        with mock.patch.object(controller, "auto_once_locked", return_value={"installed": "1.1.0"}):
            self.assertEqual(controller.dispatch({"cmd": "auto_now"})["installed"], "1.1.0")
        with mock.patch.object(controller, "reboot_now", return_value={"scheduled": True}):
            self.assertTrue(controller.dispatch({"cmd": "reboot_now"})["scheduled"])
        with mock.patch.object(controller, "rollback", return_value={"rollback": {"scheduled": True}}):
            self.assertTrue(controller.dispatch({"cmd": "rollback"})["rollback"]["scheduled"])
        with mock.patch.object(controller, "restart_services", return_value={"scheduled": True}):
            self.assertTrue(controller.dispatch({"cmd": "restart_services"})["scheduled"])
        self.assertIn("rollback", ab_status.ALLOWED_COMMANDS)
        with self.assertRaises(controller.BadRequest):
            controller.dispatch({"cmd": "shell"})

    def test_reboot_now_et_restart_services(self) -> None:
        class _Result:
            returncode = 0

        with mock.patch.object(controller.subprocess, "run", return_value=_Result()) as run:
            self.assertTrue(controller.reboot_now()["scheduled"])
            self.assertIn("--on-active=5s", run.call_args[0][0])
        with mock.patch.object(controller.subprocess, "run", return_value=_Result()) as run, \
                mock.patch.object(controller.os.path, "exists", return_value=False):
            result = controller.restart_services()
            self.assertTrue(result["scheduled"])
            self.assertIn("miles-companion.service", result["units"])
            self.assertIn("--on-active=2s", run.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
