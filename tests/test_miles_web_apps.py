"""Tests de l'API locale pywebview (sans ouvrir de fenêtre)."""

from __future__ import annotations

import json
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

import miles_web_apps as web  # noqa: E402


class FakeWindow:
    def __init__(self, paths: list[str] | None = None) -> None:
        self.paths = paths or []
        self.destroyed = False
        self.minimized = False
        self.maximized = False
        self.restored = False
        self.fullscreen = False

    def create_file_dialog(self, *args, **kwargs):
        return self.paths

    def minimize(self) -> None:
        self.minimized = True

    def maximize(self) -> None:
        self.maximized = True

    def restore(self) -> None:
        self.restored = True

    def toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen

    def destroy(self) -> None:
        self.destroyed = True


def wait_events(api, predicate, timeout: float = 3.0) -> list[dict]:
    end = time.time() + timeout
    events: list[dict] = []
    while time.time() < end:
        events.extend(api.poll())
        if predicate(events):
            return events
        time.sleep(0.02)
    return events


PENDING = [
    {
        "run_id": 101,
        "environment_id": 9,
        "environment": "ota-production",
        "title": "Publier",
        "created_at": "2026-12-16T10:00:00Z",
    }
]


class UpdatesWebApiTest(unittest.TestCase):
    def setUp(self) -> None:
        import shutil

        self._tmp = tempfile.mkdtemp(prefix="miles-web-tracking-")
        self._tracking_patch = mock.patch.object(
            web.tracking_mod, "TRACKING_PATH", Path(self._tmp) / "tracking.json"
        )
        self._tracking_patch.start()
        self.addCleanup(self._tracking_patch.stop)
        self.addCleanup(shutil.rmtree, self._tmp, True)

    def _api(self, config: dict) -> "web.UpdatesWebApi":
        patches = [
            mock.patch.object(web.updates_mod, "load_config", return_value=dict(config)),
            mock.patch.object(web.updates_mod, "save_config"),
            mock.patch.object(web.updates_mod, "protect", return_value="enc"),
            mock.patch.object(web.updates_mod, "unprotect", return_value="demo-token"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return web.UpdatesWebApi()

    def test_bootstrap_sans_jeton_puis_enregistrement(self) -> None:
        saved: list[dict] = []
        with mock.patch.object(web.updates_mod, "load_config", return_value={}), mock.patch.object(
            web.updates_mod, "save_config", side_effect=lambda c: saved.append(dict(c))
        ):
            api = web.UpdatesWebApi()
            boot = api.bootstrap()
            self.assertEqual(boot["mode"], "updates")
            self.assertFalse(boot["has_token"])
            self.assertEqual(boot["initial_view"], "settings")
            res = api.save_token("demo-token")
            self.assertTrue(res["ok"])
            self.assertTrue(res["has_token"])
            self.assertTrue(saved and saved[-1]["token_enc"])
            boot2 = api.bootstrap()
            self.assertTrue(boot2["has_token"])
            self.assertEqual(boot2["initial_view"], "publish")

    def test_dossier_refuse_et_bundle_valide(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="miles-web-bundle-"))
        bundle = tmp / "miles-ab-1.2.0.raucb"
        bundle.write_bytes(b"x")
        with mock.patch.object(web.updates_mod, "load_config", return_value={}):
            api = web.UpdatesWebApi()
            api._attach(FakeWindow([str(tmp)]))
            res = api.choose_file()
            self.assertFalse(res["ok"])
            events = api.poll()
            self.assertTrue(any(e["type"] == "file_selected" and not e["valid"] for e in events))
            api._attach(FakeWindow([str(bundle)]))
            res = api.choose_file()
            self.assertTrue(res["ok"])
            events = api.poll()
            self.assertTrue(
                any(
                    e["type"] == "file_selected"
                    and e["kind"] == "bundle"
                    and e["valid"]
                    and e["version"] == "1.2.0"
                    for e in events
                )
            )

    def test_iso_glissee_verifiee_puis_demande_approbation(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="miles-web-iso-unified-"))
        iso_file = tmp / "miles-debian13-autoinstall-20261216-ab7.iso"
        iso_file.write_bytes(b"iso")
        result = {
            "ok": True,
            "name": iso_file.name,
            "path": str(iso_file),
            "size": 2048,
            "sha256": "b" * 64,
            "version": "1.1.0",
            "ab_install": True,
            "checks": {"preseed": True, "payload": True, "rauc": True, "ab_preseed": True},
            "errors": [],
        }
        requested: list[tuple] = []
        outcome = {
            "repo": "Miles-corp/miles-iso-private",
            "tag": "isos",
            "asset": iso_file.name,
            "sha256": "b" * 64,
        }

        def fake_publish(path, sha, repo, token, progress=None, **kwargs):
            if progress:
                progress("iso", 1024, 2048)
                progress("iso", 2048, 2048)
            return outcome

        with mock.patch.object(web.updates_mod, "load_config", return_value={}), mock.patch.object(
            web.updates_mod, "save_config"
        ), mock.patch.object(web.updates_mod, "protect", return_value="enc"), mock.patch.object(
            web.updates_mod, "unprotect", return_value="demo-token"
        ), mock.patch.object(web.iso_mod, "inspect_iso", return_value=result), mock.patch.object(
            web.iso_mod, "publish_iso", side_effect=fake_publish
        ), mock.patch.object(
            web.updates_mod,
            "request_iso_publication",
            side_effect=lambda *args: requested.append(args),
        ), mock.patch.object(web.updates_mod, "pending_approvals", return_value=[]):
            api = web.UpdatesWebApi()
            api._attach(FakeWindow([]))
            api.save_token("demo-token")
            api.poll()
            started = api._handle_dropped_path(str(iso_file))
            self.assertTrue(started.get("started"))
            events = wait_events(api, lambda evs: any(e["type"] == "file_selected" for e in evs))
            selected = [e for e in events if e["type"] == "file_selected"][-1]
            self.assertTrue(selected["valid"])
            self.assertEqual(selected["kind"], "iso")
            self.assertEqual(selected["version"], "1.1.0")
            self.assertTrue(selected["result"]["checks"]["rauc"])
            res = api.publish("1.1.0", "notes iso")
            self.assertTrue(res["ok"])
            events = wait_events(
                api, lambda evs: any(e["type"] == "publish_busy" and e["busy"] is False for e in evs)
            )
            self.assertTrue(requested, events)
            self.assertEqual(requested[0][1], "1.1.0")
            self.assertEqual(requested[0][2], iso_file.name)
            self.assertTrue(any(e["type"] == "publish_progress" and e["value"] == 100 for e in events))

    def test_publication_simulee_emet_progression_et_fin(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="miles-web-pub-"))
        bundle = tmp / "miles-ab-1.2.0.raucb"
        bundle.write_bytes(b"x")
        requests: list[tuple] = []
        with mock.patch.object(web.updates_mod, "load_config", return_value={}), mock.patch.object(
            web.updates_mod, "save_config"
        ), mock.patch.object(web.updates_mod, "protect", return_value="enc"), mock.patch.object(
            web.updates_mod, "unprotect", return_value="demo-token"
        ), mock.patch.object(web.updates_mod, "sha256_file", lambda p, cb=None: "a" * 64), mock.patch.object(
            web.updates_mod, "ensure_private_repo"
        ), mock.patch.object(web.updates_mod, "ensure_release", return_value={"id": 1}), mock.patch.object(
            web.updates_mod, "upload_asset", lambda t, r, p, cb=None, **kwargs: {"id": 2}
        ), mock.patch.object(
            web.updates_mod,
            "request_publication",
            lambda *args: requests.append(args),
        ), mock.patch.object(web.updates_mod, "pending_approvals", return_value=[]):
            api = web.UpdatesWebApi()
            api._attach(FakeWindow([str(bundle)]))
            api.save_token("demo-token")
            api.choose_bundle()
            api.poll()
            res = api.publish("1.2.0", "notes")
            self.assertTrue(res["ok"])
            events = wait_events(
                api,
                lambda evs: any(e["type"] == "publish_busy" and e["busy"] is False for e in evs),
            )
            self.assertTrue(requests and requests[0][1] == "1.2.0")
            self.assertTrue(any(e["type"] == "publish_progress" and e["value"] == 100 for e in events))

    def test_publication_sans_jeton_renvoie_vers_reglages(self) -> None:
        with mock.patch.object(web.updates_mod, "load_config", return_value={}):
            api = web.UpdatesWebApi()
            res = api.publish("1.2.0", "")
            self.assertFalse(res["ok"])
            self.assertEqual(res.get("open_view"), "settings")

    def test_approbations_et_decision(self) -> None:
        decisions: list[tuple] = []
        with mock.patch.object(web.updates_mod, "load_config", return_value={}), mock.patch.object(
            web.updates_mod, "save_config"
        ), mock.patch.object(web.updates_mod, "protect", return_value="enc"), mock.patch.object(
            web.updates_mod, "unprotect", return_value="demo-token"
        ), mock.patch.object(web.updates_mod, "pending_approvals", return_value=PENDING), mock.patch.object(
            web.updates_mod,
            "decide",
            lambda t, rid, env, approve: decisions.append((t, rid, env, approve)),
        ):
            api = web.UpdatesWebApi()
            api.save_token("demo-token")
            api.poll()
            self.assertTrue(api.refresh_pending()["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "pending" for e in evs))
            pending = [e for e in events if e["type"] == "pending"][-1]
            self.assertEqual(pending["items"][0]["run_id"], 101)
            self.assertTrue(pending["first"])
            res = api.decide(True, 101)
            self.assertTrue(res["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "decision_done" for e in evs))
            self.assertEqual(decisions, [("demo-token", 101, 9, True)])
            self.assertTrue(any(e["type"] == "decision_done" and e["ok"] for e in events))

    def test_annuler_envoi(self) -> None:
        with mock.patch.object(web.updates_mod, "load_config", return_value={}):
            api = web.UpdatesWebApi()
            self.assertFalse(api.cancel()["ok"])
            token = web.CancelToken()
            api._publishing = True
            api._can_cancel = True
            api._cancel_token = token
            self.assertTrue(api.cancel()["ok"])
            self.assertTrue(token.cancelled())
            api._can_cancel = False
            res = api.cancel()
            self.assertFalse(res["ok"])
            self.assertIn("Assemblage", res["error"])

    def test_details_et_telechargement_demande(self) -> None:
        import os as _os

        tmp = Path(tempfile.mkdtemp(prefix="miles-web-dl-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, True))
        api = self._api({"token_enc": "enc"})
        api._pending = [
            {
                "run_id": 501,
                "environment_id": 9,
                "environment": "ota-production",
                "title": "Demande ISO",
                "workflow": web.updates_mod.ISO_WORKFLOW_FILE,
                "kind": "iso",
                "can_approve": False,
                "reviewers": ["IopjklAd"],
            }
        ]
        details = {
            "ok": True,
            "run_id": 501,
            "kind": "iso",
            "workflow": web.updates_mod.ISO_WORKFLOW_FILE,
            "title": "Demande ISO",
            "created_at": "2026-12-16T19:17:20Z",
            "created_text": "16/12/2026 20:17",
            "html_url": "",
            "asset_id": 42,
            "asset_name": "miles-test-ab8.iso",
            "size": 1234,
            "size_text": "1.2 Kio",
            "sha256": "c" * 64,
            "checksum_available": True,
            "version": "ab8",
            "tag": "isos",
        }
        with mock.patch.object(web.updates_mod, "request_details", return_value=details):
            self.assertTrue(api.fetch_request_details(501, web.updates_mod.ISO_WORKFLOW_FILE)["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "approval_details" for e in evs))
            self.assertTrue(any(e["type"] == "approval_details" and e["asset_name"] == "miles-test-ab8.iso" for e in events))

        def fake_download(token, asset_id, dest, **kwargs):
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b"x" * 1234)
            return {"path": str(dest), "size": 1234, "sha256": "c" * 64, "sha256_ok": True}

        with mock.patch.dict(_os.environ, {"USERPROFILE": str(tmp)}), mock.patch.object(
            web.updates_mod, "download_release_asset", side_effect=fake_download
        ):
            self.assertTrue(api.download_request(501, web.updates_mod.ISO_WORKFLOW_FILE, sandbox=False)["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "download_done" for e in evs))
            done = [e for e in events if e["type"] == "download_done"][-1]
            self.assertTrue(done["ok"])
            self.assertTrue(done["sha256_ok"])
            self.assertIn("Miles Updates", done["path"])
            self.assertTrue(Path(done["path"]).is_file())
            with mock.patch.object(web.subprocess, "Popen") as popen:
                self.assertTrue(api.open_download_folder(501)["ok"])
                popen.assert_called_once()
            self.assertFalse(api.cancel_download()["ok"])

    def test_approbation_lecture_seule_reste_telechargeable(self) -> None:
        decisions: list[tuple] = []
        pending = [
            {
                "run_id": 303,
                "environment_id": 11,
                "environment": "ota-production",
                "title": "Demande ISO",
                "workflow": web.updates_mod.ISO_WORKFLOW_FILE,
                "can_approve": False,
                "reviewers": ["DripMind", "IopjklAd"],
                "actor": "DripMind",
            }
        ]
        with mock.patch.object(web.updates_mod, "load_config", return_value={}), mock.patch.object(
            web.updates_mod, "save_config"
        ), mock.patch.object(web.updates_mod, "protect", return_value="enc"), mock.patch.object(
            web.updates_mod, "unprotect", return_value="demo-token"
        ), mock.patch.object(web.updates_mod, "pending_approvals", return_value=pending), mock.patch.object(
            web.updates_mod, "decide", side_effect=lambda *args: decisions.append(args)
        ):
            api = web.UpdatesWebApi()
            api.save_token("demo-token")
            api.poll()
            self.assertTrue(api.refresh_pending()["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "pending" for e in evs))
            item = [e for e in events if e["type"] == "pending"][-1]["items"][0]
            self.assertFalse(item["can_approve"])
            self.assertEqual(item["reviewers"], ["DripMind", "IopjklAd"])
            res = api.decide(True, 303)
            self.assertFalse(res["ok"])
            self.assertIn("IopjklAd", res.get("error", ""))
            self.assertEqual(decisions, [])
            self.assertTrue(api.fetch_request_details(303, web.updates_mod.ISO_WORKFLOW_FILE)["ok"])

    def test_verification_compte_jeton(self) -> None:
        api = self._api({"token_enc": "enc"})
        diag = {
            "ok": True,
            "login": "IopjklAd",
            "public_repo": "Miles-corp/Milescorp",
            "private_repo": "Miles-corp/miles-iso-private",
            "public_access": True,
            "private_access": True,
            "private_read": True,
            "iso_release_ok": True,
            "bundle_release_ok": True,
            "error": "",
        }
        with mock.patch.object(web.updates_mod, "token_diagnostics", return_value=diag):
            self.assertTrue(api.check_token()["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "token_info" for e in evs))
        info = [e for e in events if e["type"] == "token_info"][-1]
        self.assertEqual(info["login"], "IopjklAd")
        self.assertTrue(info["has_token"])
        self.assertTrue(info["private_access"])
        self.assertTrue(info["iso_release_ok"])

    def test_parc_de_box_cartes_et_actions(self) -> None:
        api = self._api({"token_enc": "enc"})
        with mock.patch.object(api, "check_boxes", return_value={"ok": True}):
            res = api.save_box(
                "Box Test",
                "http://192.168.1.142:8787/",
                "https://demo.ngrok-free.app",
                "tok-status",
                "tok-control",
                "",
            )
        self.assertTrue(res["ok"])
        bid = res["id"]
        items = api.list_boxes()["items"]
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["local_url"], "http://192.168.1.142:8787")
        self.assertTrue(item["status_token_saved"])
        self.assertTrue(item["control_token_saved"])
        self.assertNotIn("tok-status", str(item))
        self.assertNotIn("tok-control", str(item))

        status = {
            "configured": True,
            "installed": "1.1.0",
            "slot": "A",
            "available": None,
            "downloaded": None,
            "pending_reboot": None,
            "checked_at": None,
            "last_result": None,
        }
        with mock.patch.object(web.tracking_mod, "query_box_status", return_value=status) as query:
            api.check_boxes()
            events = wait_events(api, lambda evs: any(e["type"] == "boxes" for e in evs))
        self.assertTrue(query.called)
        self.assertEqual(query.call_args[0][0], "http://192.168.1.142:8787")
        self.assertEqual(query.call_args[0][1], "demo-token")
        ev = [e for e in events if e["type"] == "boxes"][-1]
        self.assertTrue(ev["items"][0]["online"])
        self.assertEqual(ev["items"][0]["status"]["slot"], "A")

        with mock.patch.object(web.webbrowser, "open") as opened:
            self.assertTrue(api.open_box(bid, True)["ok"])
        opened.assert_called_with("https://demo.ngrok-free.app")

        class FakeBoxResponse:
            def read(self):
                return b'{"ok":true,"action":"ota_check"}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.object(web.urllib.request, "urlopen", return_value=FakeBoxResponse()) as call, \
                mock.patch.object(api, "check_boxes", return_value={"ok": True}):
            res = api.box_action(bid, "ota_check")
            self.assertTrue(res["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "box_action_result" for e in evs))
        self.assertIn("action", call.call_args[0][0].full_url)
        self.assertEqual(call.call_args[0][0].get_header("X-miles-box-control"), "demo-token")
        done = [e for e in events if e["type"] == "box_action_result"][-1]
        self.assertTrue(done["ok"])
        self.assertEqual(done["message"], "Action demandée à la box.")

        class FakeBoxUpToDate:
            def read(self):
                return '{"ok":true,"action":"ota_check","message":"Version déjà à jour (1.2.0)."}'.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.object(web.urllib.request, "urlopen", return_value=FakeBoxUpToDate()), \
                mock.patch.object(api, "check_boxes", return_value={"ok": True}):
            self.assertTrue(api.box_action(bid, "ota_check")["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "box_action_result" for e in evs))
        done = [e for e in events if e["type"] == "box_action_result"][-1]
        self.assertEqual(done["message"], "Version déjà à jour (1.2.0).")

        with mock.patch.object(api, "check_boxes", return_value={"ok": True}):
            res2 = api.save_box("Sans controle", "http://192.168.1.142:8787", "", "", "", "")
            self.assertTrue(res2["ok"])
            self.assertFalse(api.box_action(res2["id"], "reboot")["ok"])
            self.assertTrue(api.box_action(bid, "inconnue")["ok"] is False)

        self.assertTrue(api.delete_box(bid)["ok"])
        self.assertEqual(len(api.list_boxes()["items"]), 1)

    def test_mise_a_jour_logiciel(self) -> None:
        api = self._api({"token_enc": "enc"})
        self.assertFalse(api.install_app_update("https://evil.example/x.zip", "a" * 64, "9.9.9")["ok"])
        self.assertFalse(api.install_app_update(web.APP_UPDATE_URL_PREFIX + "x.zip", "bad", "9.9.9")["ok"])
        # DETACHED_PROCESS (0x8) faisait quitter powershell.exe sans executer le script.
        self.assertEqual(web.HIDDEN_PROCESS_FLAGS & 0x00000008, 0)
        script = web.build_update_script(
            target_pid=123,
            staging=r"C:\staging",
            dest=r"C:\dest",
            python_exe=r"C:\Python\pythonw.exe",
            launch_script=r"C:\dest\miles_updates_console.py",
            log_path=r"C:\log\apply-update.log",
        )
        self.assertIn("Wait-Process -Id $targetPid -Timeout 45", script)
        self.assertIn("Copy-Item -Path (Join-Path $staging '*') -Destination $dest -Recurse -Force", script)
        self.assertIn("Start-Process -FilePath 'C:\\Python\\pythonw.exe'", script)
        self.assertIn("apply-update.log", script)

        class FakeResponse:
            def __init__(self, payload: bytes) -> None:
                self.payload = payload

            def read(self, _n=-1):
                return self.payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        manifest = {
            "version": "9.9.9",
            "url": web.APP_UPDATE_URL_PREFIX + "MilesUpdatesApp.zip",
            "sha256": "d" * 64,
            "notes": "Nouveautés",
            "size": 1000,
        }
        with mock.patch.object(
            web.urllib.request, "urlopen", return_value=FakeResponse(json.dumps(manifest).encode())
        ):
            self.assertTrue(api.check_app_update()["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "app_update" for e in evs))
            upd = [e for e in events if e["type"] == "app_update"][-1]
            self.assertTrue(upd["available"])
            self.assertEqual(upd["latest"], "9.9.9")
            self.assertEqual(upd["current"], web.APP_VERSION)

    def test_force_update_installe_puis_redemarre(self) -> None:
        calls: list[tuple[str, str | None]] = []

        class FakeResp:
            def __init__(self, payload: dict) -> None:
                self.payload = json.dumps(payload).encode("utf-8")

            def read(self) -> bytes:
                return self.payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        responses = [
            FakeResp({"ok": True, "action": "ota_install", "started": True}),
            FakeResp({"installed": "1.1.0", "pending_reboot": {"version": "1.2.0", "slot": "B"}, "last_result": {}}),
            FakeResp({"ok": True, "action": "reboot"}),
        ]

        def fake_urlopen(request, timeout=0):
            calls.append((request.full_url, request.get_header("X-miles-box-control")))
            return responses.pop(0)

        api = web.UpdatesWebApi()
        with mock.patch.object(web.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(web.time, "sleep", lambda _s: None):
            ok, message, _data = api._force_box_update(
                ["http://192.168.1.142:8787"], "ctl-token", "status-token"
            )
        self.assertTrue(ok)
        self.assertIn("redémarrage demandé", message)
        self.assertEqual(len(calls), 3)
        self.assertTrue(calls[0][0].endswith("/api/companion/box/action"))
        self.assertEqual(calls[0][1], "ctl-token")
        self.assertTrue(calls[1][0].endswith("/api/companion/ab-status"))
        self.assertTrue(calls[2][0].endswith("/api/companion/box/action"))
        self.assertEqual(calls[2][1], "ctl-token")

    def test_redemarrage_rapide_si_installation_courte(self) -> None:
        class FakeResp:
            def __init__(self, payload: dict) -> None:
                self.payload = json.dumps(payload).encode("utf-8")

            def read(self) -> bytes:
                return self.payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        responses = [
            FakeResp({"installed": "1.1.0", "pending_reboot": {"version": "1.2.0", "slot": "B"}, "last_result": {}}),
            FakeResp({"ok": True, "action": "reboot"}),
        ]
        calls: list[str] = []

        def fake_urlopen(request, timeout=0):
            calls.append(request.full_url)
            return responses.pop(0)

        api = web.UpdatesWebApi()
        with mock.patch.object(web.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(web.time, "sleep", lambda _s: None), \
                mock.patch.object(web.time, "time", lambda: 1000.0), \
                mock.patch.object(web.tracking_mod, "send_windows_toast", return_value=True) as notify:
            result = api._maybe_quick_reboot(
                "http://192.168.1.142:8787", "ctl", "status", "1.2.0", "Miles Box"
            )
        self.assertTrue(result)
        self.assertTrue(notify.called)
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0].endswith("/api/companion/ab-status"))
        self.assertTrue(calls[1].endswith("/api/companion/box/action"))

    def test_auto_push_apres_approbation(self) -> None:
        api = self._api(
            {
                "token_enc": "enc",
                "boxes": [
                    {
                        "id": "box-1",
                        "name": "Miles Box",
                        "local_url": "http://192.168.1.142:8787",
                        "remote_url": "",
                        "status_token_enc": "enc",
                        "control_token_enc": "enc",
                    }
                ],
            }
        )
        seen: list[str] = []

        class FakeResp:
            def read(self) -> bytes:
                return b'{"ok":true}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=0):
            seen.append(request.full_url)
            return FakeResp()

        with mock.patch.object(web.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(web.tracking_mod, "send_windows_toast", return_value=True) as notify:
            pushed = api._auto_push_update_to_boxes("1.2.0")
        self.assertEqual(pushed, 1)
        self.assertTrue(notify.called)
        self.assertTrue(seen and seen[0].endswith("/api/companion/box/action"))

    def test_notification_mise_a_jour_disponible_sur_box(self) -> None:
        api = self._api({"token_enc": "enc"})
        with mock.patch.object(api, "check_boxes", return_value={"ok": True}):
            res = api.save_box(
                "Box Maison",
                "http://192.168.1.142:8787",
                "",
                "tok-status",
                "tok-control",
                "",
            )
        self.assertTrue(res["ok"])
        status = {
            "configured": True,
            "installed": "1.2.0",
            "slot": "A",
            "available": {"version": "1.2.1"},
            "downloaded": None,
            "pending_reboot": None,
            "checked_at": None,
            "last_result": None,
        }
        with mock.patch.object(web.tracking_mod, "query_box_status", return_value=status), \
                mock.patch.object(web.tracking_mod, "send_windows_toast", return_value=True) as notify:
            api.check_boxes()
            events = wait_events(api, lambda evs: any(e["type"] == "boxes" for e in evs))
        self.assertTrue(notify.called)
        self.assertTrue(any(e["type"] == "toast" and e["title"] == "Mise à jour disponible" for e in events))
        title, message = notify.call_args[0]
        self.assertEqual(title, "Mise à jour disponible")
        self.assertIn("1.2.1", message)

    def test_controles_fenetre(self) -> None:
        api = web.UpdatesWebApi()
        api._attach(FakeWindow())
        self.assertTrue(api.window_minimize())
        self.assertTrue(api.window_toggle_maximize())
        self.assertFalse(api.window_toggle_maximize())
        self.assertTrue(api.window_toggle_fullscreen())
        self.assertTrue(api._window.fullscreen)
        self.assertTrue(api.window_close())
        self.assertTrue(api._window.destroyed)


class IsoWebApiTest(unittest.TestCase):
    def test_analyse_et_envoi_simules(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="miles-web-iso-"))
        iso_file = tmp / "miles-test.iso"
        iso_file.write_bytes(b"iso")
        result = {
            "ok": True,
            "name": "miles-test.iso",
            "path": str(iso_file),
            "size": 2048,
            "sha256": "b" * 64,
            "version": "1.1.0",
            "ab_install": True,
            "checks": {"preseed": True, "payload": True, "rauc": True, "ab_preseed": True},
            "errors": [],
        }
        published: list[tuple] = []
        outcome = {
            "repo": "Miles-corp/miles-iso-private",
            "tag": "isos",
            "asset": "miles-test.iso",
            "sha256": "b" * 64,
        }

        def fake_publish(path, sha, repo, token, progress):
            progress("iso", 50, 100)
            progress("iso", 100, 100)
            published.append((str(path), repo, token))
            return outcome

        with mock.patch.object(web.iso_mod, "load_config", return_value={}), mock.patch.object(
            web.iso_mod, "save_config"
        ), mock.patch.object(web.iso_mod, "inspect_iso", return_value=result), mock.patch.object(
            web.iso_mod, "publish_iso", side_effect=fake_publish
        ):
            api = web.IsoWebApi()
            api._attach(FakeWindow([str(iso_file)]))
            boot = api.bootstrap()
            self.assertEqual(boot["mode"], "iso")
            self.assertEqual(boot["initial_view"], "settings")
            saved = api.save_settings("Miles-corp/miles-iso-private", "iso-token")
            self.assertTrue(saved["ok"])
            self.assertTrue(saved["has_token"])
            api.poll()
            self.assertTrue(api.choose_iso().get("started"))
            events = wait_events(api, lambda evs: any(e["type"] == "iso_result" for e in evs))
            self.assertTrue(any(e["type"] == "iso_result" and e["result"]["ok"] for e in events))
            self.assertTrue(api.send_iso()["ok"])
            events = wait_events(api, lambda evs: any(e["type"] == "iso_sent" for e in evs))
            self.assertTrue(any(e["type"] == "iso_progress" and e["value"] == 100 for e in events))
            self.assertEqual(published, [(str(iso_file), "Miles-corp/miles-iso-private", "iso-token")])

    def test_dossier_refuse(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="miles-web-iso-dir-"))
        with mock.patch.object(web.iso_mod, "load_config", return_value={}):
            api = web.IsoWebApi()
            api._attach(FakeWindow([str(tmp)]))
            res = api.choose_iso()
            self.assertFalse(res["ok"])
            events = api.poll()
            self.assertTrue(any(e["type"] == "toast" and e["kind"] == "warn" for e in events))


class WebUiFilesTest(unittest.TestCase):
    def test_fichiers_interface_presents(self) -> None:
        for name in ("index.html", "styles.css", "app.js"):
            path = TOOLS / "webui" / name
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 1000)
        html = (TOOLS / "webui" / "index.html").read_text(encoding="utf-8")
        # Fenêtre native Windows : plus de barre personnalisée ni de drag global.
        self.assertNotIn("pywebview-drag-region", html)
        self.assertIn("../assets/miles-logo-128.png", html)
        # Un seul logo dans l'interface ; aucune vidéo d'intro chargée (stabilité WebView2).
        self.assertNotIn("titlebar-logo", html)
        self.assertNotIn("miles-intro.mp4", html)
        self.assertNotIn("intro-overlay", html)
        # Écran de confirmation, Ranger, onglet Suivi et réglages box.
        self.assertIn("publish-success", html)
        self.assertIn("ranger-btn", html)
        self.assertIn('data-view="suivi"', html)
        self.assertIn("box-url-input", html)
        self.assertIn("tracking-list", html)
        # Détails d'approbation + téléchargement/sandbox et mises à jour du logiciel.
        self.assertIn("approval-download-btn", html)
        self.assertIn("approval-sandbox-btn", html)
        self.assertIn("app-update-install-btn", html)
        self.assertIn("approval-details-card", html)
        js = (TOOLS / "webui" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("startIntro", js)
        self.assertNotIn("miles-intro", js)
        self.assertIn("onRanger", js)
        self.assertIn("refresh_tracking", js)
        self.assertIn("save_box_settings", js)
        self.assertIn("onApprovalDownload", js)
        self.assertIn("onInstallAppUpdate", js)
        self.assertIn("approval-approve-note", html)
        self.assertIn("check_token", js)
        self.assertIn("applyTokenInfo", js)
        self.assertIn("onOpenRequestOnGitHub", js)
        # Parc de box : cartes, URLs locale/ngrok, actions de contrôle.
        self.assertIn('data-view="boxes"', html)
        self.assertIn("boxes-list", html)
        self.assertIn("box-form-card", html)
        self.assertIn("renderBoxes", js)
        self.assertIn("onBoxesListClick", js)
        self.assertIn("save_box", js)
        self.assertIn("box_action", js)
        self.assertIn("startBoxesAutoRefresh", js)
        self.assertIn("35000", js)
        self.assertIn("window_toggle_fullscreen", js)
        self.assertIn("force_update", js)
        self.assertIn("Approuver et pousser", js)
        self.assertIn("rollback", js)
        self.assertIn("Revenir au slot précédent", js)
        self.assertIn("boxes-select-all", html)
        self.assertIn("boxes-batch-force", html)
        self.assertIn("selectedBoxIds", js)
        py = (TOOLS / "miles_web_apps.py").read_text(encoding="utf-8")
        self.assertIn("frameless=False", py)
        self.assertIn("easy_drag=False", py)
        # Onglet dédié Mise à jour (mise à jour directe sans renvoyer de zip).
        self.assertIn('data-view="maj"', html)
        self.assertIn("app-update-chip", html)
        self.assertIn("nav-maj-badge", js)
        self.assertIn("Mise à jour du logiciel", js)
        self.assertIn("renderAppUpdateUI", js)
        self.assertIn("Deployments", html)
        self.assertIn("poll_timeout", js)


if __name__ == "__main__":
    unittest.main()
