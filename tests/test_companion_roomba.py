"""Tests des routes Companion de mise en service Roomba (adaptateurs simulés)."""

from __future__ import annotations

import json
import os
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from app.devices import roomba, roomba_setup as rs
from app.interface.companion import audit, auth, roomba_api
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer

HOME_SSID = "Maison-2.4G"
HOME_PSK = "FakeWifiPass-123!"
STORED_LOCAL_PASSWORD = ":1:1700000000:StoredFakePass01"


class BlockingTransport:
    """Enveloppe le transport simulé et bloque pendant provision_wifi."""

    def __init__(self, inner: rs.SimulatedSetupTransport, started: threading.Event, release: threading.Event) -> None:
        self.inner = inner
        self.started = started
        self.release = release

    def discover_setup_robot(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.discover_setup_robot(*args, **kwargs)

    def exchange_password(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.exchange_password(*args, **kwargs)

    def provision_wifi(self, *args: Any, **kwargs: Any) -> Any:
        self.started.set()
        if not self.release.wait(5.0):
            raise RuntimeError("verrou de test non libéré")
        return self.inner.provision_wifi(*args, **kwargs)

    def verify_local(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.verify_local(*args, **kwargs)


class RoombaRoutesTest(CompanionStoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.admin = auth.create_account(
            "admin1", "mot-de-passe-admin1", role="admin", store=self.store
        )
        self.user = auth.create_account("user1", "mot-de-passe-user1", store=self.store)
        self._previous_creds = os.environ.get("MILES_ROOMBA_CREDENTIALS")
        self.cred_path = self.tmp / "roomba.json"
        os.environ["MILES_ROOMBA_CREDENTIALS"] = str(self.cred_path)
        self.world = rs.SimulatedWorld(home_ssid=HOME_SSID, setup_ap_visible=False)
        self.env = rs.build_simulated_setup(self.world)
        roomba_api.reset_state()
        roomba_api.set_adapters_factory(lambda: self.env.adapters)
        self.server = CompanionTestServer()
        self.addCleanup(self.server.close)

    def tearDown(self) -> None:
        roomba_api.reset_state()
        if self._previous_creds is None:
            os.environ.pop("MILES_ROOMBA_CREDENTIALS", None)
        else:
            os.environ["MILES_ROOMBA_CREDENTIALS"] = self._previous_creds
        super().tearDown()

    # -- helpers -----------------------------------------------------------

    def _use_world(
        self,
        world: rs.SimulatedWorld,
        stored: dict[str, dict[str, str]] | None = None,
    ) -> None:
        self.world = world
        self.env = rs.build_simulated_setup(world, stored_credentials=stored)

    def _login(self, username: str) -> str:
        result = self.server.login(username, "mot-de-passe-" + username)
        self.assertEqual(result["status"], 200, result["body"])
        return str(result["csrf"])

    def _onboarding_body(self, **overrides: Any) -> dict[str, Any]:
        body: dict[str, Any] = {
            "confirm": True,
            "ssid": HOME_SSID,
            "psk": HOME_PSK,
            "password_encoding": "auto",
        }
        body.update(overrides)
        return body

    def _wait_job(self, job_id: str, timeout: float = 5.0) -> tuple[dict[str, Any], dict[str, Any]]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.server.request("/api/companion/roomba/onboarding", method="GET")
            self.assertEqual(result["status"], 200, result["body"])
            job = (result["json"] or {}).get("job")
            if isinstance(job, dict) and job.get("id") == job_id and job.get("state") != "running":
                return job, result
            time.sleep(0.01)
        self.fail(f"job {job_id} non terminé dans le délai")

    def _audit_snapshot(self) -> tuple[list[dict[str, Any]], str]:
        events = audit.list_events(limit=200, store=self.store)
        path = Path(os.environ["COMPANION_AUDIT_LOG"])
        raw = path.read_text(encoding="utf-8") if path.exists() else ""
        return events, raw

    def _assert_no_secret(self, *secrets: str, text: str = "") -> None:
        for secret in secrets:
            self.assertNotIn(secret, text)

    # -- accès / CSRF / validation ----------------------------------------

    def test_acces_non_admin_refuse_403(self) -> None:
        csrf = self._login("user1")
        cases = [
            ("GET", "/api/companion/roomba/status", None),
            ("GET", "/api/companion/roomba/onboarding", None),
            ("POST", "/api/companion/roomba/scan", None),
            ("POST", "/api/companion/roomba/plan", {"ssid": HOME_SSID}),
            ("POST", "/api/companion/roomba/onboarding", self._onboarding_body()),
        ]
        for method, path, body in cases:
            result = self.server.request(
                path,
                method=method,
                body=body,
                csrf=csrf if method == "POST" else None,
            )
            self.assertEqual(result["status"], 403, (path, result["body"]))
            self._assert_no_secret(HOME_PSK, text=result["body"])
        self.assertEqual(self.world.scanner_calls, 0)
        self.assertEqual(self.world.wifi_enter_calls, 0)
        self.assertEqual(self.world.wifi_restore_calls, 0)

    def test_csrf_requis_pour_post(self) -> None:
        csrf = self._login("admin1")
        for path, body in (
            ("/api/companion/roomba/scan", None),
            ("/api/companion/roomba/plan", {"ssid": HOME_SSID}),
            ("/api/companion/roomba/onboarding", self._onboarding_body()),
        ):
            without = self.server.request(path, method="POST", body=body)
            self.assertEqual(without["status"], 403, (path, without["body"]))
            wrong = self.server.request(path, method="POST", body=body, csrf="mauvais-jeton")
            self.assertEqual(wrong["status"], 403, (path, wrong["body"]))
        self.assertEqual(self.world.scanner_calls, 0)
        self.assertEqual(self.world.wifi_enter_calls, 0)
        job = self.server.request("/api/companion/roomba/onboarding", method="GET")
        self.assertEqual(job["status"], 200, job["body"])
        self.assertIsNone(job["json"]["job"])

    def test_validation_entree_stricte_400(self) -> None:
        csrf = self._login("admin1")
        invalid_onboarding = [
            {"ssid": HOME_SSID, "psk": HOME_PSK},  # confirm manquant
            self._onboarding_body(confirm=False),
            self._onboarding_body(confirm="true"),
            self._onboarding_body(ssid=""),
            self._onboarding_body(ssid="x" * 33),
            self._onboarding_body(ssid=123),
            self._onboarding_body(psk=""),
            self._onboarding_body(psk="court"),
            self._onboarding_body(psk=123),
            self._onboarding_body(password_encoding="rot13"),
            self._onboarding_body(target_blid="a b"),
            self._onboarding_body(target_blid="x" * 65),
            self._onboarding_body(extra=1),
        ]
        for body in invalid_onboarding:
            result = self.server.request(
                "/api/companion/roomba/onboarding", method="POST", body=body, csrf=csrf
            )
            self.assertEqual(result["status"], 400, (body, result["body"]))
            self._assert_no_secret(HOME_PSK, text=result["body"])
        invalid_plan = [
            {"ssid": 123},
            {"ssid": "x" * 33},
            {"ssid": "Mauvais\nSSID"},
            {"target_blid": "a b"},
            {"target_blid": 42},
            {"psk": HOME_PSK},
            {"extra": 1},
        ]
        for body in invalid_plan:
            result = self.server.request(
                "/api/companion/roomba/plan", method="POST", body=body, csrf=csrf
            )
            self.assertEqual(result["status"], 400, (body, result["body"]))
            self._assert_no_secret(HOME_PSK, text=result["body"])
        job = self.server.request("/api/companion/roomba/onboarding", method="GET")
        self.assertIsNone(job["json"]["job"])
        self.assertEqual(self.world.wifi_enter_calls, 0)
        self.assertEqual(self.world.provision_calls, 0)

    # -- status / scan / plan ---------------------------------------------

    def test_scan_status_et_plan_sans_secret_avec_adaptateurs_simules(self) -> None:
        world = rs.SimulatedWorld(
            home_ssid=HOME_SSID,
            setup_ap_visible=False,
            robot_on_home=True,
            robot_password=STORED_LOCAL_PASSWORD,
        )
        stored = {
            world.robot.blid: {
                "blid": world.robot.blid,
                "password": STORED_LOCAL_PASSWORD,
                "ip": "192.168.1.99",
            }
        }
        self._use_world(world, stored)
        roomba.save_credentials(
            world.robot.blid,
            STORED_LOCAL_PASSWORD,
            ip="192.168.1.42",
            path=self.cred_path,
        )
        csrf = self._login("admin1")

        recorded_timeouts: list[float] = []
        env = self.env

        class RecordingScanner:
            def scan(self, *, timeout: float = 8.0) -> Any:
                recorded_timeouts.append(timeout)
                return env.scanner.scan(timeout=timeout)

        roomba_api.set_adapters_factory(
            lambda: rs.RoombaAdapters(
                scanner=RecordingScanner(),
                wifi=env.wifi,
                transport=env.transport,
                store=env.store,
            )
        )
        # Borne dure du timeout de scan.
        self.assertLessEqual(roomba_api.SCAN_TIMEOUT_MAX, 15.0)
        direct = roomba_api.run_scan(timeout=999)
        self.assertTrue(direct["ok"])
        self.assertLessEqual(recorded_timeouts[-1], 15.0)

        scan = self.server.request("/api/companion/roomba/scan", method="POST", csrf=csrf)
        self.assertEqual(scan["status"], 200, scan["body"])
        payload = scan["json"]
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["devices"][0]["blid"], world.robot.blid)
        self.assertEqual(payload["devices"][0]["model"], "Roomba 960")
        self._assert_no_secret(HOME_PSK, STORED_LOCAL_PASSWORD, text=scan["body"])

        status = self.server.request("/api/companion/roomba/status", method="GET")
        self.assertEqual(status["status"], 200, status["body"])
        status_json = status["json"]
        self.assertEqual(len(status_json["devices"]), 1)
        self.assertIsNone(status_json["job"])
        self.assertIsNotNone(status_json["last_scan_at"])
        self.assertEqual(len(status_json["credentials"]), 1)
        cred = status_json["credentials"][0]
        self.assertEqual(
            set(cred),
            {"blid", "name", "model", "ip"},
        )
        self.assertEqual(cred["blid"], world.robot.blid)
        self.assertEqual(cred["name"], "Roomba simulation")
        self.assertEqual(cred["model"], "Roomba 960")
        self.assertEqual(cred["ip"], "192.168.1.42")
        self.assertNotIn("password", status_json["credentials"][0])
        self._assert_no_secret(HOME_PSK, STORED_LOCAL_PASSWORD, text=status["body"])

        plan = self.server.request(
            "/api/companion/roomba/plan",
            method="POST",
            body={"ssid": HOME_SSID, "target_blid": world.robot.blid},
            csrf=csrf,
        )
        self.assertEqual(plan["status"], 200, plan["body"])
        plan_json = plan["json"]
        self.assertEqual(plan_json["state"], "done")
        self.assertTrue(plan_json["ok"])
        self.assertTrue(plan_json["dry_run"])
        self.assertFalse(plan_json["provisioned"])
        self._assert_no_secret(HOME_PSK, STORED_LOCAL_PASSWORD, text=plan["body"])
        self.assertEqual(env.world.wifi_enter_calls, 0)
        self.assertEqual(env.store.save_calls, 0)

        events, raw_audit = self._audit_snapshot()
        names = [event["event"] for event in events]
        self.assertIn("roomba.scan", names)
        self.assertIn("roomba.plan", names)
        audit_text = json.dumps(events, ensure_ascii=False) + raw_audit
        self._assert_no_secret(HOME_PSK, STORED_LOCAL_PASSWORD, text=audit_text)
        self.assertNotIn(HOME_SSID, audit_text)

    def test_plan_sans_corps_et_aucune_bascule(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, setup_ap_visible=True)
        self._use_world(world)
        csrf = self._login("admin1")
        plan = self.server.request(
            "/api/companion/roomba/plan", method="POST", csrf=csrf
        )
        self.assertEqual(plan["status"], 200, plan["body"])
        payload = plan["json"]
        self.assertEqual(payload["state"], "dry_run")
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["next_step"], "enter_setup_ap")
        self.assertIn("provision_wifi", payload["planned_steps"])
        self.assertTrue(payload["action_required"])
        self._assert_no_secret(HOME_PSK, text=plan["body"])
        self.assertEqual(self.world.wifi_enter_calls, 0)
        self.assertEqual(self.world.wifi_restore_calls, 0)
        self.assertEqual(self.world.exchange_calls, 0)
        self.assertEqual(self.world.provision_calls, 0)
        self.assertEqual(self.env.store.save_calls, 0)

    # -- onboarding en arrière-plan ---------------------------------------

    def test_job_onboarding_simule_reussi_et_expurgation(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, setup_ap_visible=True)
        self._use_world(world)
        csrf = self._login("admin1")
        started = self.server.request(
            "/api/companion/roomba/onboarding",
            method="POST",
            body=self._onboarding_body(),
            csrf=csrf,
        )
        self.assertEqual(started["status"], 202, started["body"])
        payload = started["json"]
        self.assertEqual(set(payload), {"job_id", "state"})
        self.assertEqual(payload["state"], "running")
        self.assertTrue(isinstance(payload["job_id"], str) and payload["job_id"])
        self._assert_no_secret(HOME_PSK, text=started["body"])

        job, job_response = self._wait_job(payload["job_id"])
        self.assertEqual(job["state"], "done")
        self.assertTrue(job["ok"])
        self.assertEqual(job["progress"], 100)
        self.assertEqual(job["reason_code"], "")
        self.assertEqual(job["report"]["state"], "done")
        self.assertTrue(job["report"]["ok"])
        self.assertTrue(job["report"]["dry_run"] is False)
        self.assertTrue(job["report"]["provisioned"])
        self.assertEqual(job["device"]["ip"], world.robot.home_ip)
        for step in ("lan_scan", "enter_setup_ap", "provision_wifi", "restore_home", "done"):
            self.assertIn(step, job["steps"])

        stored = self.env.store.load(world.robot.blid)
        self.assertIsNotNone(stored)
        assert stored is not None
        local_password = stored["password"]
        self.assertRegex(local_password, r"^:1:\d+:[A-Za-z0-9]{16}$")
        self.assertEqual(world.current_network, HOME_SSID)
        self.assertEqual(world.provision_calls, 1)

        status = self.server.request("/api/companion/roomba/status", method="GET")
        self.assertEqual(status["status"], 200, status["body"])
        summary = status["json"]["job"]
        self.assertEqual(set(summary), {"id", "state", "progress", "message"})
        self.assertEqual(summary["id"], payload["job_id"])
        self.assertEqual(summary["state"], "done")
        self.assertEqual(summary["progress"], 100)
        self.assertTrue(summary["message"])

        all_output = started["body"] + job_response["body"] + status["body"]
        self._assert_no_secret(HOME_PSK, local_password, text=all_output)
        self._assert_no_secret(HOME_PSK, local_password, text=job_response["body"])

        events, raw_audit = self._audit_snapshot()
        names = [event["event"] for event in events]
        self.assertIn("roomba.onboarding.start", names)
        self.assertIn("roomba.onboarding.done", names)
        done = next(event for event in events if event["event"] == "roomba.onboarding.done")
        self.assertEqual(done["outcome"], "done")
        audit_text = json.dumps(events, ensure_ascii=False) + raw_audit
        self._assert_no_secret(HOME_PSK, local_password, text=audit_text)
        self.assertNotIn(HOME_SSID, audit_text)

    def test_job_onboarding_simule_echec_et_expurgation(self) -> None:
        world = rs.SimulatedWorld(
            home_ssid=HOME_SSID,
            setup_ap_visible=True,
            provision_failure=True,
        )
        self._use_world(world)
        csrf = self._login("admin1")
        started = self.server.request(
            "/api/companion/roomba/onboarding",
            method="POST",
            body=self._onboarding_body(),
            csrf=csrf,
        )
        self.assertEqual(started["status"], 202, started["body"])
        job_id = started["json"]["job_id"]
        job, job_response = self._wait_job(job_id)
        self.assertEqual(job["state"], "failed")
        self.assertFalse(job["ok"])
        self.assertEqual(job["progress"], 100)
        self.assertEqual(job["reason_code"], "provision_failed")
        self.assertEqual(job["report"]["state"], "failed")
        self.assertIn("failed", job["steps"])
        self.assertEqual(world.current_network, HOME_SSID)
        self.assertEqual(world.wifi_restore_calls, 1)
        stored = self.env.store.load(world.robot.blid)
        self.assertIsNotNone(stored)
        assert stored is not None
        local_password = stored["password"]
        self._assert_no_secret(HOME_PSK, local_password, text=started["body"] + job_response["body"])

        events, raw_audit = self._audit_snapshot()
        done = [event for event in events if event["event"] == "roomba.onboarding.done"]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["outcome"], "failed")
        audit_text = json.dumps(events, ensure_ascii=False) + raw_audit
        self._assert_no_secret(HOME_PSK, local_password, text=audit_text)
        self.assertNotIn(HOME_SSID, audit_text)

    def test_echec_fabrique_adaptateurs_reste_generique(self) -> None:
        def broken_factory() -> Any:
            raise RuntimeError("panne " + HOME_PSK)

        roomba_api.set_adapters_factory(broken_factory)
        csrf = self._login("admin1")
        started = self.server.request(
            "/api/companion/roomba/onboarding",
            method="POST",
            body=self._onboarding_body(),
            csrf=csrf,
        )
        self.assertEqual(started["status"], 202, started["body"])
        job, response = self._wait_job(started["json"]["job_id"])
        self.assertEqual(job["state"], "failed")
        self.assertEqual(job["reason_code"], "internal_error")
        self.assertFalse(job["ok"])
        self._assert_no_secret(HOME_PSK, text=response["body"])
        events, raw_audit = self._audit_snapshot()
        audit_text = json.dumps(events, ensure_ascii=False) + raw_audit
        self._assert_no_secret(HOME_PSK, text=audit_text)

    def test_conflit_409_si_job_en_cours_et_status_non_bloquant(self) -> None:
        world = rs.SimulatedWorld(home_ssid=HOME_SSID, setup_ap_visible=True)
        self._use_world(world)
        started_event = threading.Event()
        release_event = threading.Event()
        self.addCleanup(release_event.set)
        env = self.env
        blocking_adapters = rs.RoombaAdapters(
            scanner=env.scanner,
            wifi=env.wifi,
            transport=BlockingTransport(env.transport, started_event, release_event),
            store=env.store,
        )
        roomba_api.set_adapters_factory(lambda: blocking_adapters)
        csrf = self._login("admin1")
        first = self.server.request(
            "/api/companion/roomba/onboarding",
            method="POST",
            body=self._onboarding_body(),
            csrf=csrf,
        )
        self.assertEqual(first["status"], 202, first["body"])
        self.assertTrue(started_event.wait(3.0), "le job n'a pas atteint provision_wifi")

        t0 = time.monotonic()
        status = self.server.request("/api/companion/roomba/status", method="GET")
        elapsed = time.monotonic() - t0
        self.assertEqual(status["status"], 200, status["body"])
        self.assertLess(elapsed, 2.0)
        job_summary = status["json"]["job"]
        self.assertEqual(job_summary["id"], first["json"]["job_id"])
        self.assertEqual(job_summary["state"], "running")
        self.assertGreaterEqual(job_summary["progress"], 60)
        self.assertLess(job_summary["progress"], 100)
        self._assert_no_secret(HOME_PSK, text=status["body"])

        second = self.server.request(
            "/api/companion/roomba/onboarding",
            method="POST",
            body=self._onboarding_body(target_blid="AUTREBLID"),
            csrf=csrf,
        )
        self.assertEqual(second["status"], 409, second["body"])
        self._assert_no_secret(HOME_PSK, text=second["body"])

        release_event.set()
        job, response = self._wait_job(first["json"]["job_id"])
        self.assertEqual(job["state"], "done")
        self.assertTrue(job["ok"])
        self._assert_no_secret(HOME_PSK, text=response["body"])

        events, raw_audit = self._audit_snapshot()
        names = [event["event"] for event in events]
        self.assertIn("roomba.onboarding.refused", names)
        audit_text = json.dumps(events, ensure_ascii=False) + raw_audit
        self._assert_no_secret(HOME_PSK, text=audit_text)

    def test_status_sans_identifiants_precédents(self) -> None:
        csrf = self._login("admin1")
        status = self.server.request("/api/companion/roomba/status", method="GET")
        self.assertEqual(status["status"], 200, status["body"])
        self.assertEqual(
            set(status["json"]),
            {"devices", "credentials", "job", "last_scan_at"},
        )
        self.assertEqual(status["json"]["devices"], [])
        self.assertEqual(status["json"]["credentials"], [])
        self.assertIsNone(status["json"]["job"])
        self.assertIsNone(status["json"]["last_scan_at"])
        # Le scan réel n'est jamais appelé sans adaptateur injecté dans ces tests.
        self.assertEqual(self.world.scanner_calls, 0)


if __name__ == "__main__":
    unittest.main()
