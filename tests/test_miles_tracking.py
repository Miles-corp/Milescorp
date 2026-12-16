"""Tests du suivi local (persistance, dérivation GitHub/box, notifications)."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import miles_tracking as tracking  # noqa: E402
import miles_web_apps as web  # noqa: E402


def wait_events(api, predicate, timeout: float = 3.0) -> list[dict]:
    end = time.time() + timeout
    events: list[dict] = []
    while time.time() < end:
        events.extend(api.poll())
        if predicate(events):
            return events
        time.sleep(0.02)
    return events


class TrackingPureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="miles-tracking-"))
        self.path = self.tmp / "tracking.json"

    def _entry(self, **kwargs):
        base = tracking.new_entry(
            kind="bundle",
            name="miles-ab-1.1.1.raucb",
            version="1.1.1",
            sha256="a" * 64,
            size=937366757,
            notes="test",
            run_id=501,
        )
        base.update(kwargs)
        return base

    def test_persistance_ajout_mise_a_jour_nettoyage(self) -> None:
        entry = self._entry()
        tracking.add_entry(entry, self.path)
        loaded = tracking.load_tracking(self.path)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["id"], entry["id"])
        self.assertFalse(tracking.is_terminal(loaded[0]))

        items, updated = tracking.update_entry(
            entry["id"], {"status": "rejected", "seen_status": "rejected"}, self.path
        )
        self.assertEqual(updated["status"], "rejected")
        self.assertTrue(tracking.is_terminal(updated))
        self.assertEqual(tracking.active_entries(items), [])

        kept = tracking.clear_finished(self.path)
        self.assertEqual(kept, [])
        self.assertEqual(tracking.load_tracking(self.path), [])

    def test_iso_publiee_est_terminale_bundle_non(self) -> None:
        iso = self._entry(kind="iso", status="published")
        bundle = self._entry(kind="bundle", status="published")
        self.assertTrue(tracking.is_terminal(iso))
        self.assertFalse(tracking.is_terminal(bundle))

    def test_derivation_github(self) -> None:
        entry = self._entry()
        pending = tracking.derive_entry(entry, run_info={"status": "waiting"})
        self.assertEqual(pending["status"], "awaiting_approval")
        approved = tracking.derive_entry(
            entry, run_info={"status": "in_progress", "html_url": "https://x/run/501"}
        )
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["run_url"], "https://x/run/501")
        published = tracking.derive_entry(
            entry, run_info={"status": "completed", "conclusion": "success"}
        )
        self.assertEqual(published["status"], "published")
        rejected = tracking.derive_entry(
            entry, run_info={"status": "completed", "conclusion": "failure"}
        )
        self.assertEqual(rejected["status"], "rejected")

    def test_derivation_box(self) -> None:
        entry = self._entry(status="published", seen_status="published")
        waiting = tracking.derive_entry(entry, box=None, box_configured=False, box_reachable=False)
        self.assertEqual(waiting["status"], "published")
        self.assertIn("suivi box non configuré", waiting["detail"])

        downloading = tracking.derive_entry(
            entry,
            box={"installed": "1.1.0", "available": {"version": "1.1.1"}},
            box_configured=True,
            box_reachable=True,
        )
        self.assertEqual(downloading["status"], "box_downloading")

        installing = tracking.derive_entry(
            entry,
            box={"installed": "1.1.0", "downloaded": {"version": "1.1.1"}, "last_result": {}},
            box_configured=True,
            box_reachable=True,
        )
        self.assertEqual(installing["status"], "box_installing")

        reboot = tracking.derive_entry(
            entry,
            box={
                "installed": "1.1.0",
                "downloaded": {"version": "1.1.1"},
                "pending_reboot": {"version": "1.1.1", "slot": "B"},
                "last_result": {"action": "auto", "outcome": "installed_reboot_planned", "at": "03:00"},
            },
            box_configured=True,
            box_reachable=True,
        )
        self.assertEqual(reboot["status"], "box_reboot_pending")
        self.assertIn("slot B", reboot["detail"])
        self.assertIn("03:00", reboot["detail"])

        installed = tracking.derive_entry(
            entry,
            box={"installed": "1.1.1", "slot": "B"},
            box_configured=True,
            box_reachable=True,
        )
        self.assertEqual(installed["status"], "box_installed")
        self.assertIn("slot B", installed["detail"])

    def test_notification_payload_et_format(self) -> None:
        entry = self._entry(status="published", seen_status="awaiting_approval")
        self.assertTrue(tracking.needs_notification(entry))
        payload = tracking.notification_payload(entry)
        self.assertEqual(payload["kind"], "success")
        formatted = tracking.format_entry(entry)
        self.assertEqual(formatted["status_label"], "Manifeste signé et publié")
        self.assertEqual(formatted["steps"], ["done", "done", "done", "active"])
        self.assertTrue(formatted["active"])

    def test_query_box_status_refuse_url_invalide(self) -> None:
        with self.assertRaises(ValueError):
            tracking.query_box_status("", "tok")
        with self.assertRaises(ValueError):
            tracking.query_box_status("ftp://box", "tok")


class UpdatesWebApiTrackingTest(unittest.TestCase):
    def setUp(self) -> None:
        import shutil

        self.tmp = tempfile.mkdtemp(prefix="miles-web-trk-")
        self.path = Path(self.tmp) / "tracking.json"
        self.patch = mock.patch.object(web.tracking_mod, "TRACKING_PATH", self.path)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _api(self, config: dict | None = None):
        cfg = dict(config or {})
        patches = [
            mock.patch.object(web.updates_mod, "load_config", return_value=cfg),
            mock.patch.object(web.updates_mod, "save_config"),
            mock.patch.object(web.updates_mod, "protect", side_effect=lambda v: "enc:" + v[:4]),
            mock.patch.object(web.updates_mod, "unprotect", return_value="demo-token"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return web.UpdatesWebApi()

    def test_bootstrap_ouvre_suivi_si_demande_active(self) -> None:
        entry = tracking.new_entry(
            kind="bundle",
            name="miles-ab-1.1.1.raucb",
            version="1.1.1",
            sha256="a" * 64,
            size=10,
            notes="",
            run_id=501,
        )
        tracking.add_entry(entry)
        api = self._api({"token_enc": "enc"})
        boot = api.bootstrap()
        self.assertEqual(boot["initial_view"], "suivi")
        self.assertTrue(boot["has_active_tracking"])
        self.assertEqual(boot["tracking"][0]["id"], entry["id"])

    def test_refresh_tracking_notifie_a_la_reouverture_puis_pas_de_doublon(self) -> None:
        entry = tracking.new_entry(
            kind="bundle",
            name="miles-ab-1.1.1.raucb",
            version="1.1.1",
            sha256="a" * 64,
            size=10,
            notes="",
            run_id=501,
        )
        # État vu avant fermeture : en attente d'approbation.
        tracking.add_entry(entry)
        api = self._api({"token_enc": "enc"})
        run = {"status": "completed", "conclusion": "success", "html_url": "https://x/501"}
        with mock.patch.object(web.updates_mod, "get_run", return_value=run), mock.patch.object(
            web.tracking_mod, "send_windows_toast", return_value=True
        ) as toast:
            self.assertTrue(api.refresh_tracking()["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "tracking" for e in evs))
            self.assertTrue(any(e["type"] == "notification" and e["title"] == "Mise à jour publiée" for e in events))
            self.assertTrue(toast.called)
            saved = tracking.load_tracking()
            self.assertEqual(saved[0]["status"], "published")
            self.assertEqual(saved[0]["seen_status"], "published")
            # Deuxième actualisation : aucun nouvel événement de notification.
            api.poll()
            api.refresh_tracking()
            events2 = wait_events(api, lambda evs: any(e["type"] == "tracking" for e in evs))
            self.assertFalse(any(e["type"] == "notification" for e in events2))

    def test_refresh_tracking_utilise_etat_box_configure(self) -> None:
        entry = tracking.new_entry(
            kind="bundle",
            name="miles-ab-1.1.1.raucb",
            version="1.1.1",
            sha256="a" * 64,
            size=10,
            notes="",
            run_id=501,
        )
        tracking.add_entry(entry)
        api = self._api({"token_enc": "enc", "box_url": "http://box:8787", "box_token_enc": "encbox"})
        run = {"status": "completed", "conclusion": "success"}
        box = {
            "installed": "1.1.0",
            "slot": "A",
            "downloaded": {"version": "1.1.1"},
            "pending_reboot": {"version": "1.1.1", "slot": "B"},
            "last_result": {"action": "auto", "at": "03:00", "outcome": "installed_reboot_planned"},
        }
        with mock.patch.object(web.updates_mod, "get_run", return_value=run), mock.patch.object(
            web.tracking_mod, "query_box_status", return_value=box
        ), mock.patch.object(web.tracking_mod, "send_windows_toast", return_value=True):
            api.refresh_tracking()
            events = wait_events(api, lambda evs: any(e["type"] == "tracking" for e in evs))
            tracking_event = [e for e in events if e["type"] == "tracking"][-1]
            self.assertEqual(tracking_event["items"][0]["status"], "box_reboot_pending")
            self.assertIn("slot B", tracking_event["items"][0]["detail"])

    def test_ranger_et_reglages_box(self) -> None:
        entry = tracking.new_entry(
            kind="iso",
            name="miles-test.iso",
            version="1.1.0",
            sha256="b" * 64,
            size=100,
            notes="",
            run_id=7,
        )
        tracking.add_entry(entry)
        api = self._api({"token_enc": "enc"})
        res = api.ranger(entry["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["entry"]["id"], entry["id"])
        self.assertFalse(api.ranger("absent")["ok"])

        bad = api.save_box_settings("ftp://box", "tok")
        self.assertFalse(bad["ok"])
        good = api.save_box_settings("http://miles.local:8787", "boxtoken")
        self.assertTrue(good["ok"])
        self.assertTrue(good["box_configured"])
        self.assertEqual(good["box_url"], "http://miles.local:8787")
        self.assertNotIn("boxtoken", str(good))

    def test_publication_emet_publish_success_et_ajoute_au_suivi(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="miles-web-success-"))
        bundle = tmp / "miles-ab-1.2.0.raucb"
        bundle.write_bytes(b"x")
        cfg = {}
        with mock.patch.object(web.updates_mod, "load_config", return_value=cfg), mock.patch.object(
            web.updates_mod, "save_config"
        ), mock.patch.object(web.updates_mod, "protect", return_value="enc"), mock.patch.object(
            web.updates_mod, "unprotect", return_value="demo-token"
        ), mock.patch.object(web.updates_mod, "sha256_file", lambda p, cb=None: "a" * 64), mock.patch.object(
            web.updates_mod, "ensure_private_repo"
        ), mock.patch.object(web.updates_mod, "ensure_release", return_value={"id": 1}), mock.patch.object(
            web.updates_mod, "upload_asset", lambda t, r, p, cb=None, **kwargs: {"id": 2}
        ), mock.patch.object(web.updates_mod, "request_publication", return_value=777), mock.patch.object(
            web.updates_mod, "pending_approvals", return_value=[]
        ):
            api = web.UpdatesWebApi()
            api._attach(FakeWindow([str(bundle)]))
            api.save_token("demo-token")
            api.choose_bundle()
            api.poll()
            self.assertTrue(api.publish("1.2.0", "notes")["ok"])
            events = wait_events(
                api,
                lambda evs: any(e["type"] == "publish_success" for e in evs)
                and any(e["type"] == "publish_busy" and e["busy"] is False for e in evs),
            )
            success = [e for e in events if e["type"] == "publish_success"][-1]
            self.assertEqual(success["request"]["run_id"], 777)
            self.assertEqual(success["request"]["status"], "awaiting_approval")
            self.assertTrue(success["has_active"])
            saved = tracking.load_tracking()
            self.assertEqual(saved[0]["run_id"], 777)
            self.assertEqual(saved[0]["name"], "miles-ab-1.2.0.raucb")


class FakeWindow:
    def __init__(self, paths: list[str] | None = None) -> None:
        self.paths = paths or []
        self.destroyed = False

    def create_file_dialog(self, *args, **kwargs):
        return self.paths

    def minimize(self) -> None:
        pass

    def maximize(self) -> None:
        pass

    def restore(self) -> None:
        pass

    def destroy(self) -> None:
        self.destroyed = True


class BoxStatusModuleTest(unittest.TestCase):
    def test_lecture_jeton_box(self) -> None:
        from app.interface.companion import ab_status

        tmp = Path(tempfile.mkdtemp(prefix="miles-ab-status-"))
        token_file = tmp / "status.token"
        token_file.write_text("secret-box-token\n", encoding="utf-8")
        self.assertEqual(ab_status.read_status_token(str(token_file)), "secret-box-token")
        self.assertEqual(ab_status.read_status_token(str(tmp / "absent")), "")


if __name__ == "__main__":
    unittest.main()
