"""Tests du contrôleur de mise à jour A/B (fonctions sans privilège)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "hardware" / "packages" / "usb-installer" / "miles-ab-controller"
LOADER = importlib.machinery.SourceFileLoader("miles_ab_controller", str(MODULE_PATH))
SPEC = importlib.util.spec_from_loader("miles_ab_controller", LOADER)
assert SPEC
controller = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(controller)

GOOD = {
    "kind": "system-ab",
    "compatible": "miles-x86_64-ab-v1",
    "version": "1.2.0",
    "sha256": "a" * 64,
    "size": 1024,
    "bundle_url": "https://github.com/Miles-corp/Milescorp/releases/download/updates/miles-ab-1.2.0.raucb",
    "notes": "test",
}


class ManifestTest(unittest.TestCase):
    def test_manifeste_valide_accepte(self) -> None:
        result = controller.validate_manifest(dict(GOOD), "1.1.0")
        self.assertEqual(result["version"], "1.2.0")

    def test_version_identique_ou_inferieure_refusee(self) -> None:
        for installed in ("1.2.0", "1.3.0"):
            with self.assertRaises(controller.BadRequest):
                controller.validate_manifest(dict(GOOD), installed)

    def test_mauvaise_compatibilite_refusee(self) -> None:
        bad = dict(GOOD, compatible="autre-machine")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(bad, "1.1.0")

    def test_empreinte_invalide_refusee(self) -> None:
        bad = dict(GOOD, sha256="xyz")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(bad, "1.1.0")

    def test_url_non_https_refusee(self) -> None:
        bad = dict(GOOD, bundle_url="http://github.com/x.raucb")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(bad, "1.1.0")

    def test_hote_non_autorise_refuse(self) -> None:
        with self.assertRaises(controller.BadRequest):
            controller.check_url("https://example.com/bundle.raucb")

    def test_identifiants_dans_url_refuses(self) -> None:
        with self.assertRaises(controller.BadRequest):
            controller.check_url("https://user:pass@github.com/x")

    def test_version_tuple(self) -> None:
        self.assertEqual(controller.version_tuple("1.2.3"), (1, 2, 3))
        with self.assertRaises(controller.BadRequest):
            controller.version_tuple("1.2")

    def test_installed_version_lit_le_fichier(self) -> None:
        with mock.patch.object(Path, "read_text", return_value="2.0.0\n"):
            self.assertEqual(controller.installed_version(), "2.0.0")

    def test_installed_version_invalide_retourne_zero(self) -> None:
        with mock.patch.object(Path, "read_text", return_value="n'importe quoi"):
            self.assertEqual(controller.installed_version(), "0.0.0")


    def test_http_loopback_refuse_par_defaut(self) -> None:
        controller.ALLOW_LOOPBACK = False
        with self.assertRaises(controller.BadRequest):
            controller.check_url("http://127.0.0.1:8089/bundle.raucb")

    def test_http_loopback_accepte_en_mode_essai(self) -> None:
        controller.ALLOW_LOOPBACK = True
        try:
            controller.check_url("http://127.0.0.1:8089/bundle.raucb")
        finally:
            controller.ALLOW_LOOPBACK = False

    def test_loopback_ne_blanchit_pas_un_hote_externe(self) -> None:
        controller.ALLOW_LOOPBACK = True
        try:
            with self.assertRaises(controller.BadRequest):
                controller.check_url("http://example.com/bundle.raucb")
        finally:
            controller.ALLOW_LOOPBACK = False

    def test_manifeste_source_privee_accepte(self) -> None:
        data = dict(GOOD)
        data.pop("bundle_url")
        data.update(
            bundle_repo="Miles-corp/miles-iso-private",
            bundle_tag="bundles",
            bundle_asset="miles-ab-1.2.0.raucb",
        )
        result = controller.validate_manifest(data, "1.1.0")
        self.assertEqual(result["source"], "github")
        self.assertEqual(result["bundle_repo"], "Miles-corp/miles-iso-private")

    def test_manifeste_source_privee_invalide_refusee(self) -> None:
        data = dict(GOOD)
        data.pop("bundle_url")
        data.update(bundle_repo="../public", bundle_asset="x.raucb")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(data, "1.1.0")

    def test_config_auto_et_heure_redemarrage(self) -> None:
        fake = {
            "manifest_url": "https://github.com/Miles-corp/Milescorp/releases/download/updates/ab-latest.json",
            "compatible": "miles-x86_64-ab-v1",
            "auto_update": True,
            "auto_reboot_hour": "03:00",
        }
        with mock.patch.object(controller, "read_json", return_value=fake):
            cfg = controller.config()
        self.assertTrue(cfg["auto_update"])
        self.assertEqual(cfg["auto_reboot_hour"], "03:00")
        self.assertEqual(cfg["github_token_file"], controller.DEFAULT_TOKEN_FILE)

    def test_config_heure_invalide_retombe_sur_defaut(self) -> None:
        fake = {
            "manifest_url": "https://github.com/Miles-corp/Milescorp/releases/download/updates/ab-latest.json",
            "auto_reboot_hour": "25:99",
        }
        with mock.patch.object(controller, "read_json", return_value=fake):
            cfg = controller.config()
        self.assertEqual(cfg["auto_reboot_hour"], "03:00")

    def test_valid_repo_refuse_traversee_et_suffixe_git(self) -> None:
        self.assertTrue(controller.valid_repo("Miles-corp/miles-iso-private"))
        for bad in ("../public", "a/..", "a/b.git", "a/b/", "a", ".a/b", "a/.b", "a/b c"):
            self.assertFalse(controller.valid_repo(bad), bad)


class RollbackTest(unittest.TestCase):
    def test_rollback_bascule_sur_autre_slot_sain(self) -> None:
        class _Result:
            returncode = 0

        store = {"pending": {"version": "1.2.0", "slot": "B"}}
        calls: list[list[str]] = []

        def fake_run(args, **kwargs):
            calls.append(list(args))
            return _Result()

        slots = [
            {"bootname": "A", "state": "booted", "boot_status": "good"},
            {"bootname": "B", "state": "active", "boot_status": "good"},
        ]
        with mock.patch.object(controller, "booted_slot", return_value="A"), \
                mock.patch.object(controller, "rauc_slots", return_value=slots), \
                mock.patch.object(controller, "installed_version", return_value="1.2.0"), \
                mock.patch.object(controller, "read_state", side_effect=lambda: dict(store)), \
                mock.patch.object(controller, "write_state", side_effect=lambda s: store.update(s)), \
                mock.patch.object(controller.subprocess, "run", side_effect=fake_run):
            result = controller.rollback()
        self.assertTrue(result["rollback"]["scheduled"])
        self.assertEqual(result["rollback"]["to"], "B")
        self.assertIsNone(store["pending"])
        self.assertEqual(store["last_result"]["action"], "rollback")
        self.assertIn(["/usr/bin/rauc", "status", "mark-active", "other"], calls)
        self.assertTrue(any("--on-active=5s" in " ".join(c) for c in calls))

    def test_rollback_refuse_slot_precedent_non_valide(self) -> None:
        slots = [
            {"bootname": "A", "state": "booted", "boot_status": "good"},
            {"bootname": "B", "state": "inactive", "boot_status": "bad"},
        ]
        with mock.patch.object(controller, "booted_slot", return_value="A"), \
                mock.patch.object(controller, "rauc_slots", return_value=slots):
            with self.assertRaises(controller.CommandFailed):
                controller.rollback()

    def test_rollback_refuse_slot_actif_inconnu(self) -> None:
        with mock.patch.object(controller, "booted_slot", return_value="?"):
            with self.assertRaises(controller.CommandFailed):
                controller.rollback()

    def test_dispatch_rollback(self) -> None:
        with mock.patch.object(controller, "rollback", return_value={"rollback": {"scheduled": True}}):
            self.assertTrue(controller.dispatch({"cmd": "rollback"})["rollback"]["scheduled"])


class GrubTemplateTest(unittest.TestCase):
    def test_modele_grub_selectionne_le_slot_par_grubenv(self) -> None:
        template = (ROOT / "hardware" / "packages" / "usb-installer" / "miles-ab-grub.cfg").read_text(
            encoding="utf-8"
        )
        for marker in ("@@EFI_UUID@@", "@@ROOT_A_UUID@@", "@@ROOT_B_UUID@@", "@@KERNEL_A@@", "@@INITRD_A@@", "@@KERNEL_B@@", "@@INITRD_B@@"):
            self.assertIn(marker, template)
        self.assertNotIn("@@KERNEL@@", template)
        self.assertNotIn("@@INITRD@@", template)
        self.assertIn("load_env", template)
        self.assertIn("save_env", template)
        self.assertIn("set default=\"MILES slot B\"", template)
        self.assertIn('search --no-floppy --fs-uuid --set=miles_efi @@EFI_UUID@@', template)
        self.assertIn("rauc.slot=B", template)
        self.assertNotIn("(hd0,gpt", template)
        # GRUB découpe un $ORDER non quoté dans la boucle for ; load_env et
        # save_env utilisent un chemin explicite gardé par $miles_efi, et
        # save_env ne réécrit jamais ORDER (sinon un échec de lecture écraserait
        # ORDER=B A par le repli A B).
        self.assertIn("insmod loadenv", template)
        self.assertIn("for SLOT in $ORDER; do", template)
        self.assertIn("load_env --file ($miles_efi)/EFI/MILES/grub/grubenv", template)
        self.assertIn("save_env --file ($miles_efi)/EFI/MILES/grub/grubenv A_TRY A_OK B_TRY B_OK", template)
        self.assertNotIn("save_env A_TRY A_OK B_TRY B_OK ORDER", template)
        self.assertIn('set ORDER="A B"', template)
        self.assertIn('if [ -n "$miles_efi" ]; then', template)

    def test_setup_installe_le_rafraichisseur_et_rend_efi_uuid(self) -> None:
        setup = (ROOT / "hardware" / "packages" / "usb-installer" / "miles-ab-setup").read_text(
            encoding="utf-8"
        )
        self.assertIn("miles-ab-grub-refresh", setup)
        self.assertIn("@@EFI_UUID@@", setup)
        refresh = (ROOT / "hardware" / "packages" / "usb-installer" / "miles-ab-grub-refresh").read_text(
            encoding="utf-8"
        )
        self.assertIn("@@EFI_UUID@@", refresh)
        self.assertIn("grub-script-check", refresh)
        # Noyaux detectes par slot (A et B peuvent differer apres OTA).
        self.assertIn("slot_boot_names", refresh)
        self.assertIn("@@KERNEL_A@@", refresh)
        self.assertIn("@@KERNEL_B@@", refresh)
        self.assertIn("mount -o ro", refresh)
        self.assertNotIn("@@KERNEL@@", refresh)
        self.assertIn("@@KERNEL_A@@", setup)
        self.assertIn("@@KERNEL_B@@", setup)


class DummyLock:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class AutoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = {
            "manifest_url": "https://github.com/Miles-corp/Milescorp/releases/download/updates/ab-latest.json",
            "allow_loopback": False,
            "auto_update": True,
            "auto_reboot_hour": "03:00",
            "github_token_file": controller.DEFAULT_TOKEN_FILE,
        }
        self.manifest = {
            "version": "1.2.0",
            "sha256": "a" * 64,
            "size": 1024,
            "notes": "test",
            "created_at": "2026-12-15",
            "source": "github",
            "bundle_repo": "Miles-corp/miles-iso-private",
            "bundle_tag": "bundles",
            "bundle_asset": "miles-ab-1.2.0.raucb",
        }

    def test_auto_desactive(self) -> None:
        cfg = dict(self.cfg, auto_update=False)
        with mock.patch.object(controller, "config", return_value=cfg), mock.patch.object(
            controller, "fetch_manifest", side_effect=AssertionError("ne doit pas verifier")
        ):
            self.assertEqual(controller.auto_once(), 0)

    def test_auto_pending_deja_installe_efface_pending(self) -> None:
        store = {
            "pending": {"version": "1.2.0", "slot": "B"},
            "downloaded": {"version": "1.2.0", "path": "/x"},
        }
        with mock.patch.object(controller, "config", return_value=self.cfg), mock.patch.object(
            controller, "Lock", DummyLock
        ), mock.patch.object(controller, "read_state", side_effect=lambda: dict(store)), mock.patch.object(
            controller, "write_state", side_effect=lambda s: store.update(s)
        ), mock.patch.object(controller, "installed_version", return_value="1.2.0"), mock.patch.object(
            controller, "fetch_manifest", side_effect=controller.BadRequest("aucune version plus récente")
        ):
            self.assertEqual(controller.auto_once(), 0)
        self.assertIsNone(store["pending"])
        self.assertIsNone(store["downloaded"])
        self.assertEqual(store["last_result"]["outcome"], "updated")

    def test_auto_pending_sans_timer_replanifie(self) -> None:
        store = {"pending": {"version": "1.2.0", "slot": "B"}}
        with mock.patch.object(controller, "config", return_value=self.cfg), mock.patch.object(
            controller, "Lock", DummyLock
        ), mock.patch.object(controller, "read_state", side_effect=lambda: dict(store)), mock.patch.object(
            controller, "installed_version", return_value="1.1.0"
        ), mock.patch.object(controller, "reboot_timer_active", return_value=False), mock.patch.object(
            controller, "schedule_at"
        ) as schedule:
            self.assertEqual(controller.auto_once(), 0)
        schedule.assert_called_once_with("03:00")

    def test_auto_pending_timer_actif_attend(self) -> None:
        store = {"pending": {"version": "1.2.0", "slot": "B"}}
        with mock.patch.object(controller, "config", return_value=self.cfg), mock.patch.object(
            controller, "Lock", DummyLock
        ), mock.patch.object(controller, "read_state", side_effect=lambda: dict(store)), mock.patch.object(
            controller, "installed_version", return_value="1.1.0"
        ), mock.patch.object(controller, "reboot_timer_active", return_value=True), mock.patch.object(
            controller, "schedule_at", side_effect=AssertionError("ne doit pas replanifier")
        ):
            self.assertEqual(controller.auto_once(), 0)

    def test_auto_flux_complet_installe_et_planifie(self) -> None:
        store: dict = {}

        def read_state() -> dict:
            return dict(store)

        def write_state(state: dict) -> None:
            store.clear()
            store.update(state)

        def fake_apply() -> None:
            current = dict(store)
            current["pending"] = {"version": "1.2.0", "slot": "B"}
            write_state(current)

        with mock.patch.object(controller, "config", return_value=self.cfg), mock.patch.object(
            controller, "Lock", DummyLock
        ), mock.patch.object(controller, "read_state", side_effect=read_state), mock.patch.object(
            controller, "write_state", side_effect=write_state
        ), mock.patch.object(controller, "fetch_manifest", return_value=self.manifest), mock.patch.object(
            controller, "download_bundle"
        ) as download, mock.patch.object(controller, "apply", side_effect=fake_apply), mock.patch.object(
            controller, "schedule_at"
        ) as schedule:
            self.assertEqual(controller.auto_once(), 0)
        download.assert_called_once_with(self.manifest)
        schedule.assert_called_once_with("03:00")
        self.assertEqual(store["pending"]["version"], "1.2.0")
        self.assertEqual(store["last_result"]["outcome"], "installed_reboot_planned")

    def test_auto_echec_planification_laisse_pending_pour_reessai(self) -> None:
        store: dict = {}

        def read_state() -> dict:
            return dict(store)

        def write_state(state: dict) -> None:
            store.clear()
            store.update(state)

        def fake_apply() -> None:
            current = dict(store)
            current["pending"] = {"version": "1.2.0", "slot": "B"}
            write_state(current)

        with mock.patch.object(controller, "config", return_value=self.cfg), mock.patch.object(
            controller, "Lock", DummyLock
        ), mock.patch.object(controller, "read_state", side_effect=read_state), mock.patch.object(
            controller, "write_state", side_effect=write_state
        ), mock.patch.object(controller, "fetch_manifest", return_value=self.manifest), mock.patch.object(
            controller, "download_bundle"
        ), mock.patch.object(controller, "apply", side_effect=fake_apply), mock.patch.object(
            controller, "schedule_at", side_effect=controller.CommandFailed("refus")
        ):
            self.assertEqual(controller.auto_once(), 1)
        self.assertEqual(store["pending"]["version"], "1.2.0")
        self.assertEqual(store["last_result"]["outcome"], "reboot_schedule_failed")

    def test_check_deja_a_jour_renvoie_un_succes(self) -> None:
        store: dict = {"available": {"version": "1.2.0"}}
        with mock.patch.object(controller, "read_state", side_effect=lambda: dict(store)), \
                mock.patch.object(controller, "write_state", side_effect=lambda s: store.update(s)), \
                mock.patch.object(controller, "fetch_manifest", side_effect=controller.BadRequest("version déjà à jour")), \
                mock.patch.object(controller, "installed_version", return_value="1.2.0"), \
                mock.patch.object(controller, "booted_slot", return_value="B"):
            result = controller.check()
        self.assertIsNone(result["available"])
        self.assertEqual(result["last_result"]["outcome"], "up_to_date")
        self.assertEqual(result["last_result"]["message"], "Version déjà à jour (1.2.0).")

    def test_auto_deja_a_jour_renseigne_le_message(self) -> None:
        store: dict = {}
        with mock.patch.object(controller, "config", return_value=self.cfg), \
                mock.patch.object(controller, "Lock", DummyLock), \
                mock.patch.object(controller, "read_state", side_effect=lambda: dict(store)), \
                mock.patch.object(controller, "write_state", side_effect=lambda s: store.update(s)), \
                mock.patch.object(controller, "fetch_manifest", side_effect=controller.BadRequest("version déjà à jour")), \
                mock.patch.object(controller, "installed_version", return_value="1.2.0"):
            self.assertEqual(controller.auto_once(), 0)
        self.assertEqual(store["last_result"]["outcome"], "up_to_date")
        self.assertEqual(store["last_result"]["message"], "Version déjà à jour (1.2.0).")


class BootedSlotTest(unittest.TestCase):
    def test_slot_depuis_cmdline_rauc(self) -> None:
        with mock.patch.object(Path, "read_text", return_value="root=PARTLABEL=MILES_ROOT_A rauc.slot=A rw\n"):
            self.assertEqual(controller.booted_slot(), "A")

    def test_slot_repli_findmnt_partlabel(self) -> None:
        with mock.patch.object(Path, "read_text", return_value="BOOT_IMAGE=/boot/vmlinuz root=UUID=abc ro\n"), \
                mock.patch.object(controller, "_root_device", return_value="/dev/nvme0n1p4"), \
                mock.patch.object(controller.os.path, "exists", side_effect=lambda p: str(p).endswith("MILES_ROOT_A")), \
                mock.patch.object(controller.os.path, "realpath", side_effect=lambda p: "/dev/nvme0n1p4" if ("MILES_ROOT_A" in str(p) or str(p) == "/dev/nvme0n1p4") else "/dev/autre"):
            self.assertEqual(controller.booted_slot(), "A")

    def test_apply_refuse_si_slot_inconnu(self) -> None:
        state = {
            "available": {"version": "1.2.0"},
            "downloaded": {"version": "1.2.0", "path": controller.bundle_path("1.2.0")},
        }
        with mock.patch.object(controller, "read_state", return_value=state), \
                mock.patch.object(controller, "rauc_info", return_value=(controller.COMPATIBLE, "1.2.0")), \
                mock.patch.object(controller, "booted_slot", return_value="?"), \
                mock.patch.object(controller.os.path, "isfile", return_value=True), \
                mock.patch.object(controller, "bundle_path", return_value=state["downloaded"]["path"]), \
                mock.patch.object(controller.subprocess, "run", side_effect=AssertionError("rauc install interdit")):
            with self.assertRaises(controller.CommandFailed):
                controller.apply()

    def test_apply_regenere_grub_apres_installation_rauc(self) -> None:
        state = {
            "available": {"version": "1.2.0"},
            "downloaded": {"version": "1.2.0", "path": controller.bundle_path("1.2.0")},
        }
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(controller, "read_state", return_value=state), \
                mock.patch.object(controller, "rauc_info", return_value=(controller.COMPATIBLE, "1.2.0")), \
                mock.patch.object(controller, "booted_slot", return_value="A"), \
                mock.patch.object(controller.os.path, "isfile", return_value=True), \
                mock.patch.object(controller, "bundle_path", return_value=state["downloaded"]["path"]), \
                mock.patch.object(controller, "write_state"), \
                mock.patch.object(controller.subprocess, "run", side_effect=fake_run):
            controller.apply()
        self.assertIn(["/usr/bin/rauc", "install", state["downloaded"]["path"]], calls)
        self.assertIn(["/usr/local/libexec/miles-ab-grub-refresh"], calls)
        self.assertIn(["/usr/bin/rauc", "status", "mark-active", "other"], calls)
        self.assertLess(calls.index(["/usr/bin/rauc", "install", state["downloaded"]["path"]]),
                        calls.index(["/usr/local/libexec/miles-ab-grub-refresh"]))
        self.assertLess(calls.index(["/usr/local/libexec/miles-ab-grub-refresh"]),
                        calls.index(["/usr/bin/rauc", "status", "mark-active", "other"]))

    def test_service_controleur_peut_ecrire_grub_cfg(self) -> None:
        service = (ROOT / "hardware/packages/usb-installer/miles-ab-controller.service").read_text(encoding="utf-8")
        self.assertIn("/boot/efi/EFI/MILES/grub", service)


if __name__ == "__main__":
    unittest.main()
