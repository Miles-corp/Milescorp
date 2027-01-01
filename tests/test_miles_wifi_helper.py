"""Tests unitaires du helper Wi-Fi privilégié (aucun réseau réel modifié).

Le helper est importé via importlib depuis son fichier sans extension.
``subprocess.run`` est simulé : aucune commande nmcli réelle n'est exécutée.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HELPER_PATH = (
    Path(__file__).resolve().parents[1]
    / "hardware"
    / "packages"
    / "usb-installer"
    / "miles-wifi-helper"
)


def _load_helper() -> types.ModuleType:
    """Importer le helper même sur Windows (où pwd/grp n'existent pas)."""
    temporary_stubs: list[str] = []
    for name in ("grp", "pwd"):
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)
            temporary_stubs.append(name)
    try:
        loader = importlib.machinery.SourceFileLoader(
            "miles_wifi_helper_under_test", str(HELPER_PATH)
        )
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module
    finally:
        for name in temporary_stubs:
            sys.modules.pop(name, None)


helper = _load_helper()


class _Reply:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeNmcli:
    """Simule ``subprocess.run`` pour les commandes nmcli du helper."""

    def __init__(self, *, home_ssid: str = "Maison-2.4G") -> None:
        self.calls: list[list[str]] = []
        self.home_ssid = home_ssid
        self.current = helper.PROFILE_NAME
        self.current_ssid = home_ssid
        self.fail_roomba_up = False
        self.fail_home_up = False
        self.noop_roomba_up = False
        self.up_error = "activation impossible"
        self.fail_status_after_up = False

    def _read_setup_ssid(self) -> str:
        path = Path(helper.ROOMBA_PROFILE_PATH)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return ""
        for line in lines:
            if line.startswith("ssid="):
                return line.split("=", 1)[1]
        return ""

    def __call__(self, command: list[str], **kwargs: object) -> _Reply:
        argv = [str(item) for item in command]
        self.calls.append(argv)
        args = argv[1:]  # retire /usr/bin/nmcli
        if not args:
            return _Reply(1, "", "commande vide")
        if args[:4] == ["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]:
            state = "connected" if self.current else "disconnected"
            return _Reply(0, f"wlan0:wifi:{state}:{self.current}\n")
        if args[:3] == ["-t", "-f", "IN-USE,SSID"]:
            if not self.current:
                return _Reply(0, "")
            return _Reply(0, f"*:{self.current_ssid}\n")
        if args[:2] == ["-g", "IP4.ADDRESS"]:
            if self.current == helper.ROOMBA_PROFILE_ID:
                return _Reply(0, "192.168.10.20/24\n")
            return _Reply(0, "192.168.1.10/24\n")
        if args[:2] == ["--wait", "45"] and args[2:5] == ["connection", "up", "uuid"]:
            uuid = args[5] if len(args) > 5 else ""
            if uuid == helper.ROOMBA_PROFILE_UUID:
                if self.fail_roomba_up:
                    return _Reply(1, "", self.up_error)
                if self.noop_roomba_up:
                    return _Reply(0, "", "")
                ssid = self._read_setup_ssid()
                if not ssid:
                    return _Reply(1, "", "profil Roomba absent")
                self.current = helper.ROOMBA_PROFILE_ID
                self.current_ssid = ssid
                return _Reply(0, "", "")
            if uuid == helper.PROFILE_UUID:
                if self.fail_home_up:
                    return _Reply(1, "", "réseau maison indisponible")
                self.current = helper.PROFILE_NAME
                self.current_ssid = self.home_ssid
                return _Reply(0, "", "")
            return _Reply(1, "", "uuid inconnu")
        if args[:2] == ["connection", "down"] and len(args) >= 4 and args[2] == "uuid":
            if args[3] == helper.ROOMBA_PROFILE_UUID and self.current == helper.ROOMBA_PROFILE_ID:
                self.current = ""
                self.current_ssid = ""
            return _Reply(0, "", "")
        if args[:2] == ["connection", "delete"] and len(args) >= 4 and args[2] == "uuid":
            if args[3] == helper.ROOMBA_PROFILE_UUID and self.current == helper.ROOMBA_PROFILE_ID:
                self.current = ""
                self.current_ssid = ""
            return _Reply(0, "", "")
        if args[:2] == ["connection", "reload"]:
            return _Reply(0, "", "")
        if args[:2] == ["connection", "modify"]:
            return _Reply(0, "", "")
        if args[:2] == ["device", "connect"]:
            return _Reply(0, "", "")
        return _Reply(0, "", "")

    def argv_joined(self) -> list[str]:
        return [" ".join(command) for command in self.calls]


class HelperTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.nm_dir = Path(self.tmp.name)
        self.profile_path = self.nm_dir / "miles-roomba-setup.nmconnection"
        self.profile_tmp = self.nm_dir / ".miles-roomba-setup.tmp"
        for target, value in (
            ("NM_DIR", str(self.nm_dir)),
            ("ROOMBA_PROFILE_PATH", str(self.profile_path)),
            ("ROOMBA_PROFILE_TMP", str(self.profile_tmp)),
        ):
            patcher = mock.patch.object(helper, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        safe = mock.patch.object(helper, "ensure_roomba_nm_dir_safe", lambda: None)
        safe.start()
        self.addCleanup(safe.stop)

    def patch_nmcli(self, fake: FakeNmcli) -> None:
        patcher = mock.patch.object(helper.subprocess, "run", side_effect=fake)
        patcher.start()
        self.addCleanup(patcher.stop)


class HelperValidationTest(HelperTestBase):
    def test_validation_ssid_roomba(self) -> None:
        for valid in ("Roomba-ABCD", "iRobot-1234", "Roomba-3117440C10925780"):
            self.assertEqual(helper.clean_setup_ap_ssid(valid), valid)
        invalid_values = (
            None,
            123,
            "",
            "Maison-2.4G",
            "roomba-ABCD",
            "Roomba-",
            "Roomba-abc",  # 3 caractères seulement
            "Roomba-" + "A" * 33,  # > 32 caractères
            "Roomba-abc def",
            "Roomba-AB/CD",
            "Roomba-ABCD\n",
        )
        for invalid in invalid_values:
            with self.assertRaises(helper.BadRequest):
                helper.clean_setup_ap_ssid(invalid)

    def test_refus_ssid_invalide_avant_tout_nmcli(self) -> None:
        fake = FakeNmcli()
        self.patch_nmcli(fake)
        with self.assertRaises(helper.BadRequest):
            helper.setup_ap_enter("Maison-2.4G")
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "setup_ap_enter", "ssid": "Roomba-AB"})
        self.assertEqual(fake.calls, [])
        self.assertFalse(self.profile_path.exists())

    def test_champs_dispatch_stricts(self) -> None:
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "setup_ap_enter", "ssid": "Roomba-ABCD", "psk": "x"})
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "setup_ap_enter", "ssid": "Roomba-ABCD", "extra": 1})
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "setup_ap_leave", "ssid": "Roomba-ABCD"})
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "setup_ap_enter"})


class HelperKeyfileTest(HelperTestBase):
    def test_keyfile_ouvert_sans_psk_et_permissions(self) -> None:
        real_open = os.open
        with mock.patch.object(helper.os, "open", wraps=real_open) as open_mock:
            helper.write_roomba_profile("Roomba-ABCD1234")
        path = Path(helper.ROOMBA_PROFILE_PATH)
        self.assertTrue(path.exists())
        self.assertFalse(Path(helper.ROOMBA_PROFILE_TMP).exists())
        text = path.read_text(encoding="utf-8")
        self.assertIn("[connection]\n", text)
        self.assertIn("id=" + helper.ROOMBA_PROFILE_ID + "\n", text)
        self.assertIn("uuid=" + helper.ROOMBA_PROFILE_UUID + "\n", text)
        self.assertIn("type=wifi\n", text)
        self.assertIn("autoconnect=false\n", text)
        self.assertIn("[wifi]\n", text)
        self.assertIn("mode=infrastructure\n", text)
        self.assertIn("ssid=Roomba-ABCD1234\n", text)
        self.assertIn("[ipv4]\n", text)
        self.assertIn("method=auto\n", text)
        lowered = text.lower()
        self.assertNotIn("psk", lowered)
        self.assertNotIn("[wifi-security]", lowered)
        self.assertNotIn("key-mgmt", lowered)
        self.assertNotIn("password", lowered)
        self.assertTrue(
            any(
                len(call.args) >= 3 and call.args[2] == 0o600
                for call in open_mock.call_args_list
            )
        )
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_keyfile_ssid_echappe(self) -> None:
        # Le SSID est validé par regex, mais l'écriture keyfile reste sûre.
        helper.write_roomba_profile("Roomba-ABCD1234")
        content = Path(helper.ROOMBA_PROFILE_PATH).read_text(encoding="utf-8")
        self.assertNotIn("\\n", content)


class HelperSetupApTest(HelperTestBase):
    def test_enter_succes_sans_ssid_dans_argv(self) -> None:
        fake = FakeNmcli()
        self.patch_nmcli(fake)
        result = helper.setup_ap_enter("Roomba-ABCD1234")
        self.assertEqual(result["wifi"]["state"], "connected")
        self.assertEqual(result["wifi"]["ssid"], "Roomba-ABCD1234")
        self.assertEqual(result["wifi"]["connection"], helper.ROOMBA_PROFILE_ID)
        self.assertTrue(self.profile_path.exists())
        joined = fake.argv_joined()
        self.assertTrue(all("Roomba-ABCD1234" not in line for line in joined))
        self.assertTrue(any("connection reload" in line for line in joined))
        self.assertTrue(
            any(
                f"--wait 45 connection up uuid {helper.ROOMBA_PROFILE_UUID}" in line
                for line in joined
            )
        )
        self.assertFalse(any("autoconnect" in line for line in joined))
        # Aucun argument utilisateur (SSID) : seuls les UUID fixes sont passés.
        self.assertFalse(any("--wait 45 connection up uuid " + helper.PROFILE_UUID in line for line in joined))

    def test_enter_echec_nettoie_profil_et_relaye(self) -> None:
        fake = FakeNmcli()
        fake.fail_roomba_up = True
        fake.up_error = "Error: timeout activation (détail)"
        self.patch_nmcli(fake)
        with self.assertRaises(helper.CommandFailed) as ctx:
            helper.setup_ap_enter("Roomba-ABCD1234")
        self.assertIn("timeout", str(ctx.exception))
        self.assertFalse(self.profile_path.exists())
        self.assertFalse(self.profile_tmp.exists())
        joined = fake.argv_joined()
        self.assertTrue(
            any(f"connection delete uuid {helper.ROOMBA_PROFILE_UUID}" in line for line in joined)
        )

    def test_enter_echec_verification_nettoie_profil(self) -> None:
        fake = FakeNmcli()
        fake.noop_roomba_up = True
        self.patch_nmcli(fake)
        with self.assertRaises(helper.CommandFailed):
            helper.setup_ap_enter("Roomba-ABCD1234")
        self.assertFalse(self.profile_path.exists())
        self.assertFalse(self.profile_tmp.exists())
        joined = fake.argv_joined()
        self.assertTrue(
            any(f"connection delete uuid {helper.ROOMBA_PROFILE_UUID}" in line for line in joined)
        )
        self.assertTrue(any("connection reload" in line for line in joined))

    def test_leave_retour_maison_sans_toucher_autoconnect_et_idempotent(self) -> None:
        fake = FakeNmcli(home_ssid="Maison-2.4G")
        self.patch_nmcli(fake)
        helper.setup_ap_enter("Roomba-ABCD1234")
        self.assertEqual(fake.current, helper.ROOMBA_PROFILE_ID)
        self.assertTrue(self.profile_path.exists())

        result = helper.setup_ap_leave()
        self.assertEqual(result["wifi"]["state"], "connected")
        self.assertEqual(result["wifi"]["ssid"], "Maison-2.4G")
        self.assertEqual(result["wifi"]["connection"], helper.PROFILE_NAME)
        self.assertEqual(fake.current, helper.PROFILE_NAME)
        self.assertFalse(self.profile_path.exists())
        joined = fake.argv_joined()
        self.assertFalse(
            any(f"connection down uuid {helper.PROFILE_UUID}" in line for line in joined)
        )
        self.assertFalse(any("autoconnect" in line for line in joined))
        home_up_calls = [
            line for line in joined
            if f"connection up uuid {helper.PROFILE_UUID}" in line
        ]
        self.assertEqual(len(home_up_calls), 1)
        calls_after_first_leave = len(fake.calls)

        # Deuxième appel : idempotent, déjà sur le réseau maison, aucun échec.
        second = helper.setup_ap_leave()
        self.assertEqual(second["wifi"]["ssid"], "Maison-2.4G")
        self.assertEqual(second["wifi"]["connection"], helper.PROFILE_NAME)
        self.assertFalse(self.profile_path.exists())
        joined_second = fake.argv_joined()[calls_after_first_leave:]
        self.assertFalse(
            any(f"connection up uuid {helper.PROFILE_UUID}" in line for line in joined_second)
        )
        self.assertFalse(any("autoconnect" in line for line in joined_second))

    def test_leave_sans_profil_existant_et_sans_echange(self) -> None:
        fake = FakeNmcli()
        self.patch_nmcli(fake)
        result = helper.setup_ap_leave()
        self.assertEqual(result["wifi"]["ssid"], "Maison-2.4G")
        self.assertFalse(self.profile_path.exists())
        joined = fake.argv_joined()
        self.assertTrue(
            any(f"connection delete uuid {helper.ROOMBA_PROFILE_UUID}" in line for line in joined)
        )
        self.assertFalse(any("autoconnect" in line for line in joined))

    def test_leave_echec_retour_maison(self) -> None:
        fake = FakeNmcli()
        self.patch_nmcli(fake)
        helper.setup_ap_enter("Roomba-ABCD1234")
        fake.fail_home_up = True
        with self.assertRaises(helper.CommandFailed) as ctx:
            helper.setup_ap_leave()
        self.assertIn("maison", str(ctx.exception).lower())
        self.assertFalse(self.profile_path.exists())


class HelperDispatchTest(HelperTestBase):
    def test_dispatch_enter_leave(self) -> None:
        with mock.patch.object(helper, "setup_ap_enter", return_value={"wifi": {"ok": 1}}) as enter:
            result = helper.dispatch({"cmd": "setup_ap_enter", "ssid": "Roomba-ABCD"})
            self.assertEqual(result, {"status": {"wifi": {"ok": 1}}})
            enter.assert_called_once_with("Roomba-ABCD")
        with mock.patch.object(helper, "setup_ap_leave", return_value={"wifi": {"ok": 2}}) as leave:
            result = helper.dispatch({"cmd": "setup_ap_leave"})
            self.assertEqual(result, {"status": {"wifi": {"ok": 2}}})
            leave.assert_called_once_with()

    def test_dispatch_verbes_existants_inchanges(self) -> None:
        with mock.patch.object(helper, "status", return_value={"wifi": None, "ethernet": None}) as status_fn:
            self.assertEqual(
                helper.dispatch({"cmd": "status"}),
                {"status": {"wifi": None, "ethernet": None}},
            )
            status_fn.assert_called_once_with()
        with mock.patch.object(helper, "scan", return_value=[{"ssid": "x"}]) as scan_fn:
            self.assertEqual(helper.dispatch({"cmd": "scan"}), {"networks": [{"ssid": "x"}]})
            scan_fn.assert_called_once_with()
        with mock.patch.object(helper, "connect", return_value={"wifi": None}) as connect_fn:
            result = helper.dispatch(
                {
                    "cmd": "connect",
                    "ssid": "Maison",
                    "psk": "FakeSecret-123",
                    "key_mgmt": "wpa-psk",
                    "hidden": False,
                }
            )
            self.assertEqual(result, {"status": {"wifi": None}})
            connect_fn.assert_called_once_with("Maison", "FakeSecret-123", "wpa-psk", False)
        with mock.patch.object(helper, "disconnect", return_value={"wifi": None}) as disconnect_fn:
            self.assertEqual(helper.dispatch({"cmd": "disconnect"}), {"status": {"wifi": None}})
            disconnect_fn.assert_called_once_with()
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "commande_inconnue"})
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "status", "extra": 1})
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "connect", "ssid": "Maison", "psk": "x", "extra": 1})
        with self.assertRaises(helper.BadRequest):
            helper.dispatch({"cmd": "disconnect", "extra": 1})

    def test_redaction_erreur_sans_psk(self) -> None:
        secret = "FakeSecret-123"
        self.assertEqual(helper.redact("échec " + secret, secret), "échec ***")
        self.assertNotIn(secret, helper.redact("échec " + secret, secret))


if __name__ == "__main__":
    unittest.main()
