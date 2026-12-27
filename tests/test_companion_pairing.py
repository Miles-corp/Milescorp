"""Appairage par QR code : identité de la box, jeton et appareils associés.

Les tests ne sortent jamais du réseau local : le serveur écoute sur
`127.0.0.1` et l'identité est écrite dans un dossier temporaire.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.interface.companion import auth, pairing
from app.interface.companion import server as companion
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer


class IdentityCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._previous = os.environ.get("COMPANION_IDENTITY")
        os.environ["COMPANION_IDENTITY"] = str(self.tmp / "box_identity.json")
        pairing.reset_identity()
        companion._PAIR_ATTEMPTS.clear()

    def tearDown(self) -> None:
        pairing.reset_identity()
        companion._PAIR_ATTEMPTS.clear()
        if self._previous is None:
            os.environ.pop("COMPANION_IDENTITY", None)
        else:
            os.environ["COMPANION_IDENTITY"] = self._previous
        self._tmp.cleanup()


class IdentityTest(IdentityCase):
    def test_identity_is_created_once_and_persisted(self) -> None:
        first = pairing.get_identity()
        self.assertTrue(first["token"])
        self.assertRegex(first["box_id"], r"^[a-f0-9]{12}$")
        path = Path(os.environ["COMPANION_IDENTITY"])
        self.assertTrue(path.is_file())
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["token"], first["token"])

        pairing.reset_identity()
        second = pairing.get_identity()
        self.assertEqual(second["token"], first["token"])
        self.assertNotIn("_created", second)

    def test_pairing_url_keeps_the_token_in_the_fragment(self) -> None:
        identity = pairing.get_identity()
        url = pairing.pairing_url(identity, "192.168.1.42", 8787)
        self.assertTrue(url.startswith("http://192.168.1.42:8787/appairer#t="))
        self.assertNotIn("?t=", url)
        self.assertTrue(url.endswith(identity["token"]))

    def test_token_comparison(self) -> None:
        identity = pairing.get_identity()
        self.assertTrue(pairing.token_matches(identity["token"], identity))
        self.assertFalse(pairing.token_matches("mauvais", identity))
        self.assertFalse(pairing.token_matches("", identity))

    def test_rotation_invalidates_the_previous_token(self) -> None:
        before = dict(pairing.get_identity())
        after = pairing.rotate()
        self.assertNotEqual(before["token"], after["token"])
        self.assertEqual(before["box_id"], after["box_id"])
        self.assertFalse(pairing.token_matches(before["token"], after))
        self.assertTrue(pairing.token_matches(after["token"], after))

    def test_qr_files_are_written(self) -> None:
        identity = pairing.get_identity()
        url = pairing.pairing_url(identity, "192.168.1.42")
        png = pairing.write_qr(url, self.tmp / "box.png")
        svg = pairing.write_qr(url, self.tmp / "box.svg")
        self.assertGreater(png.stat().st_size, 500)
        self.assertIn(b"<svg", svg.read_bytes())


class PairingRoutesTest(CompanionStoreCase):
    def setUp(self) -> None:
        super().setUp()
        self._identity = tempfile.TemporaryDirectory()
        self._previous_identity = os.environ.get("COMPANION_IDENTITY")
        os.environ["COMPANION_IDENTITY"] = str(Path(self._identity.name) / "box.json")
        pairing.reset_identity()
        companion._PAIR_ATTEMPTS.clear()

        self.admin = auth.create_account(
            "admin1", "mot-de-passe-admin1", role="admin", store=self.store
        )
        self.user = auth.create_account("user1", "mot-de-passe-user1", store=self.store)
        self.server = CompanionTestServer()
        self.addCleanup(self.server.close)
        self.token = pairing.get_identity()["token"]

    def tearDown(self) -> None:
        pairing.reset_identity()
        companion._PAIR_ATTEMPTS.clear()
        if self._previous_identity is None:
            os.environ.pop("COMPANION_IDENTITY", None)
        else:
            os.environ["COMPANION_IDENTITY"] = self._previous_identity
        self._identity.cleanup()
        super().tearDown()

    def _login(self, username: str) -> str:
        result = self.server.login(username, "mot-de-passe-" + username)
        self.assertEqual(result["status"], 200)
        return str(result["csrf"])

    def test_pair_without_account_sets_a_device_cookie(self) -> None:
        result = self.server.request(
            "/api/companion/pair", method="POST", body={"token": self.token, "label": "Téléphone"}
        )
        self.assertEqual(result["status"], 200, result["body"])
        self.assertEqual(result["json"]["box"]["name"], pairing.get_identity()["name"])
        self.assertEqual(result["json"]["device"]["label"], "Téléphone")
        cookie = result["headers"].get("Set-Cookie", "")
        self.assertIn("miles_companion_device=", cookie)
        self.assertIn("HttpOnly", cookie)

    def test_wrong_token_is_refused(self) -> None:
        result = self.server.request(
            "/api/companion/pair", method="POST", body={"token": "mauvais-jeton"}
        )
        self.assertEqual(result["status"], 401)
        self.assertNotIn("miles_companion_device", result["headers"].get("Set-Cookie", ""))

    def test_foreign_origin_is_refused(self) -> None:
        result = self.server.request(
            "/api/companion/pair",
            method="POST",
            body={"token": self.token},
            origin="http://attaquant.example",
        )
        self.assertEqual(result["status"], 403)

    def test_same_origin_lan_is_accepted(self) -> None:
        """Le site ouvert via l'IP du LAN doit pouvoir appairer un téléphone."""
        result = self.server.request(
            "/api/companion/pair",
            method="POST",
            body={"token": self.token},
            headers={"Origin": "http://192.168.1.50:8787", "Host": "192.168.1.50:8787"},
        )
        self.assertEqual(result["status"], 200, result["body"])

    def test_attempts_are_rate_limited(self) -> None:
        statuses = []
        for _ in range(companion.PAIR_MAX_ATTEMPTS + 1):
            result = self.server.request(
                "/api/companion/pair", method="POST", body={"token": "mauvais"}
            )
            statuses.append(result["status"])
        self.assertEqual(statuses[-1], 429)

    def test_device_appears_in_me_and_can_be_revoked(self) -> None:
        self._login("admin1")
        paired = self.server.request(
            "/api/companion/pair", method="POST", body={"token": self.token, "label": "Tablette"}
        )
        self.assertEqual(paired["status"], 200)

        me = self.server.request("/api/companion/me")
        self.assertEqual(me["status"], 200)
        self.assertEqual(me["json"]["device"]["label"], "Tablette")
        self.assertTrue(me["json"]["box_name"])

        listed = self.server.request("/api/companion/devices")
        self.assertEqual(listed["status"], 200)
        self.assertEqual(len(listed["json"]["devices"]), 1)
        device_id = listed["json"]["devices"][0]["id"]

        csrf = self.server.request("/api/companion/me")["json"]["csrf_token"]
        revoked = self.server.request(
            "/api/companion/devices/%s" % device_id, method="DELETE", csrf=csrf
        )
        self.assertEqual(revoked["status"], 200)
        self.assertIsNone(self.server.request("/api/companion/me")["json"]["device"])

    def test_devices_list_is_admin_only(self) -> None:
        self._login("user1")
        result = self.server.request("/api/companion/devices")
        self.assertEqual(result["status"], 403)

    def test_token_never_reaches_the_access_log(self) -> None:
        self.server.request("/api/companion/pair", method="POST", body={"token": self.token})
        log = Path(os.environ["COMPANION_AUDIT_LOG"])
        content = log.read_text(encoding="utf-8") if log.exists() else ""
        self.assertNotIn(self.token, content)


class LocalCodeTest(unittest.TestCase):
    """Code court V1 : 6 chiffres, 2 minutes, usage unique, temps constant."""

    def setUp(self) -> None:
        self.now = 1_700_000_000.0
        self.manager = pairing.LocalCodeManager(now=lambda: self.now)

    def test_code_is_six_digits_and_expires_after_two_minutes(self) -> None:
        challenge = self.manager.generate()
        self.assertRegex(challenge["code"], r"^[0-9]{6}$")
        self.assertEqual(challenge["ttl_s"], 120)
        self.assertEqual(challenge["expires_at"], self.now + pairing.LOCAL_CODE_TTL_S)
        self.assertEqual(self.manager.verify(challenge["code"]), {"ok": True, "reason": "ok"})

    def test_leading_zeros_are_preserved(self) -> None:
        with mock.patch.object(pairing.secrets, "randbelow", return_value=42):
            self.assertEqual(self.manager.generate()["code"], "000042")

    def test_code_is_single_use(self) -> None:
        code = self.manager.generate()["code"]
        self.assertTrue(self.manager.verify(code)["ok"])
        replay = self.manager.verify(code)
        self.assertFalse(replay["ok"])
        self.assertEqual(replay["reason"], "absent")

    def test_expired_code_is_refused(self) -> None:
        code = self.manager.generate()["code"]
        self.now += pairing.LOCAL_CODE_TTL_S
        result = self.manager.verify(code)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "expired")
        self.assertEqual(self.manager.verify(code)["reason"], "absent")

    def test_wrong_code_is_rate_limited_and_new_code_unlocks(self) -> None:
        code = self.manager.generate()["code"]
        wrong = "000000" if code != "000000" else "111111"
        reasons = [
            self.manager.verify(wrong)["reason"]
            for _ in range(pairing.LOCAL_CODE_MAX_ATTEMPTS)
        ]
        self.assertEqual(
            reasons[:-1], ["incorrect"] * (pairing.LOCAL_CODE_MAX_ATTEMPTS - 1)
        )
        self.assertEqual(reasons[-1], "limited")
        self.assertEqual(self.manager.verify(wrong)["reason"], "limited")
        fresh = self.manager.generate()["code"]
        self.assertTrue(self.manager.verify(fresh)["ok"])

    def test_new_code_invalidates_the_previous_one(self) -> None:
        with mock.patch.object(pairing.secrets, "randbelow", side_effect=[123456, 654321]):
            old = self.manager.generate()["code"]
            new = self.manager.generate()["code"]
        self.assertEqual(old, "123456")
        self.assertEqual(new, "654321")
        self.assertFalse(self.manager.verify(old)["ok"])
        self.assertTrue(self.manager.verify(new)["ok"])

    def test_verification_uses_constant_time_comparison(self) -> None:
        code = self.manager.generate()["code"]
        wrong = "000000" if code != "000000" else "111111"
        original = hmac.compare_digest
        with mock.patch.object(pairing.hmac, "compare_digest", wraps=original) as compare:
            result = self.manager.verify(wrong)
        self.assertFalse(result["ok"])
        self.assertTrue(compare.called)

    def test_local_address_classification(self) -> None:
        for address in (
            "127.0.0.1",
            "::1",
            "192.168.1.42",
            "10.0.0.7",
            "172.16.4.2",
            "fd00::1",
            "::ffff:192.168.1.20",
        ):
            self.assertTrue(pairing.is_local_client_address(address), address)
        for address in (
            "8.8.8.8",
            "1.1.1.1",
            "2001:4860:4860::8888",
            # Link-local : jamais accepté comme client local.
            "169.254.1.1",
            "169.254.169.254",
            "fe80::1",
            "fe80::dead:beef",
            # Documentation / test, non spécifiées, multicast.
            "192.0.2.1",
            "198.51.100.7",
            "203.0.113.9",
            "2001:db8::1",
            "0.0.0.0",
            "::",
            "224.0.0.1",
            "ff02::1",
            "",
            "inconnu",
        ):
            self.assertFalse(pairing.is_local_client_address(address), address)
        for address in (
            "169.254.1.1",
            "fe80::1",
            "192.0.2.1",
            "2001:db8::1",
            "0.0.0.0",
            "::",
            "127.0.0.1",
        ):
            self.assertFalse(pairing.is_lan_address(address), address)
        self.assertTrue(pairing.is_lan_address("192.168.1.42"))
        self.assertTrue(pairing.is_lan_address("fd00::1"))
        self.assertTrue(pairing.is_loopback_address("127.0.0.1"))
        self.assertTrue(pairing.is_loopback_address("::1"))
        self.assertFalse(pairing.is_loopback_address("192.168.1.42"))


class LocalDeviceStoreTest(CompanionStoreCase):
    """Jeton d'appareil stocké haché, résolu et révoqué immédiatement."""

    def setUp(self) -> None:
        super().setUp()
        pairing.reset_local_pairing()
        self.addCleanup(pairing.reset_local_pairing)

    def test_token_is_stored_hashed_and_resolves(self) -> None:
        device, token = pairing.create_paired_device(
            "Téléphone",
            ip="192.168.1.20",
            user_agent="Test/1.0",
            store=self.store,
        )
        self.assertGreaterEqual(len(token), 32)
        row = self.store.query_one(
            "SELECT * FROM paired_devices WHERE id = ?", (device["id"],)
        )
        self.assertIsNotNone(row)
        self.assertNotEqual(row["token_hash"], token)
        self.assertEqual(row["token_hash"], pairing.hash_device_token(token))
        self.assertEqual(row["token_hash"], hashlib.sha256(token.encode("utf-8")).hexdigest())
        resolved = pairing.resolve_paired_device(token, store=self.store)
        self.assertEqual(resolved["id"], device["id"])
        self.assertEqual(resolved["label"], "Téléphone")
        self.assertIsNone(pairing.resolve_paired_device("mauvais-jeton", store=self.store))
        self.assertIsNone(pairing.resolve_paired_device("", store=self.store))

    def test_revocation_is_immediate(self) -> None:
        device, token = pairing.create_paired_device("Tablette", store=self.store)
        self.assertIsNotNone(pairing.resolve_paired_device(token, store=self.store))
        removed = pairing.revoke_paired_device(device["id"], store=self.store)
        self.assertEqual(removed["id"], device["id"])
        self.assertIsNone(pairing.resolve_paired_device(token, store=self.store))
        self.assertIsNone(pairing.revoke_paired_device(device["id"], store=self.store))
        self.assertEqual(pairing.list_paired_devices(store=self.store), [])

    def test_list_devices(self) -> None:
        first, _ = pairing.create_paired_device("Un", store=self.store)
        second, _ = pairing.create_paired_device("Deux", store=self.store)
        listed = pairing.list_paired_devices(store=self.store)
        self.assertEqual({item["id"] for item in listed}, {first["id"], second["id"]})

    def test_local_pairing_logic_opens_no_socket(self) -> None:
        with (
            mock.patch("socket.socket", side_effect=AssertionError("socket interdite")),
            mock.patch(
                "socket.create_connection",
                side_effect=AssertionError("connexion interdite"),
            ),
            mock.patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("http interdit"),
            ),
        ):
            manager = pairing.LocalCodeManager()
            code = manager.generate()["code"]
            self.assertTrue(manager.verify(code)["ok"])
            device, token = pairing.create_paired_device("Sans réseau", store=self.store)
            self.assertIsNotNone(pairing.resolve_paired_device(token, store=self.store))
            self.assertIsNotNone(
                pairing.revoke_paired_device(device["id"], store=self.store)
            )


class LocalPairingHttpTest(CompanionStoreCase):
    """Routes HTTP du jumelage local V1, sans compte ni porte."""

    def setUp(self) -> None:
        super().setUp()
        pairing.reset_local_pairing()
        companion._PAIR_ATTEMPTS.clear()
        self.addCleanup(pairing.reset_local_pairing)
        self.addCleanup(companion._PAIR_ATTEMPTS.clear)

    def _server(self, *, gate: bool = False) -> CompanionTestServer:
        srv = CompanionTestServer(gate=gate)
        self.addCleanup(srv.close)
        return srv

    def _code(self, srv: CompanionTestServer) -> str:
        result = srv.request("/api/companion/pair/local/code", method="POST", body={})
        self.assertEqual(result["status"], 200, result["body"])
        return str(result["json"]["code"])

    def test_code_generation_is_loopback_only_and_returns_six_digits(self) -> None:
        srv = self._server()
        result = srv.request("/api/companion/pair/local/code", method="POST", body={})
        self.assertEqual(result["status"], 200, result["body"])
        self.assertRegex(result["json"]["code"], r"^[0-9]{6}$")
        self.assertEqual(result["json"]["ttl_s"], 120)
        self.assertGreater(result["json"]["expires_at"], 0)
        self.assertIn("no-store", result["headers"].get("Cache-Control", ""))
        self.assertEqual(auth.list_accounts(), [])

        proxied = srv.request(
            "/api/companion/pair/local/code",
            method="POST",
            body={},
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(proxied["status"], 403)

    def test_pairing_with_code_returns_revocable_token_and_needs_no_account(self) -> None:
        srv = self._server()
        self.assertEqual(auth.list_accounts(), [])
        code = self._code(srv)
        paired = srv.request(
            "/api/companion/pair/local",
            method="POST",
            body={"code": code, "label": "Téléphone"},
        )
        self.assertEqual(paired["status"], 200, paired["body"])
        payload = paired["json"]
        self.assertTrue(payload["ok"])
        token = payload["token"]
        self.assertGreaterEqual(len(token), 32)
        self.assertEqual(payload["device"]["label"], "Téléphone")
        self.assertEqual(payload["box"]["name"], pairing.get_identity()["name"])
        cookie = paired["headers"].get("Set-Cookie", "")
        self.assertIn("miles_companion_device=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertNotIn("miles_companion_session", cookie)
        self.assertEqual(auth.list_accounts(), [])

        status = srv.request("/api/companion/pair/local/status")
        self.assertEqual(status["status"], 200, status["body"])
        self.assertTrue(status["json"]["paired"])
        self.assertEqual(status["json"]["device"]["label"], "Téléphone")

        client2 = self._server()
        bearer = client2.request(
            "/api/companion/pair/local/status",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(bearer["status"], 200, bearer["body"])
        self.assertEqual(bearer["json"]["device"]["id"], payload["device"]["id"])

        listed = srv.request("/api/companion/pair/local/devices")
        self.assertEqual(listed["status"], 200, listed["body"])
        self.assertEqual(
            [item["id"] for item in listed["json"]["devices"]],
            [payload["device"]["id"]],
        )

        revoked = srv.request(
            "/api/companion/pair/local/revoke",
            method="POST",
            body={"device_id": payload["device"]["id"]},
        )
        self.assertEqual(revoked["status"], 200, revoked["body"])
        self.assertTrue(revoked["json"]["ok"])
        self.assertEqual(srv.request("/api/companion/pair/local/status")["status"], 401)
        after = client2.request(
            "/api/companion/pair/local/status",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(after["status"], 401)
        self.assertEqual(auth.list_accounts(), [])

    def test_wrong_code_is_refused_without_cookie_or_session(self) -> None:
        srv = self._server()
        code = self._code(srv)
        wrong = "000000" if code != "000000" else "111111"
        result = srv.request(
            "/api/companion/pair/local", method="POST", body={"code": wrong}
        )
        self.assertEqual(result["status"], 401)
        self.assertIn("error", result["json"])
        self.assertNotIn("Set-Cookie", result["headers"])
        self.assertEqual(pairing.list_paired_devices(), [])
        self.assertEqual(
            self.store.query_one("SELECT COUNT(*) AS n FROM sessions")["n"], 0
        )
        self.assertEqual(auth.list_accounts(), [])

    def test_expired_code_is_refused_explicitly(self) -> None:
        now = 1_800_000_000.0
        with mock.patch.object(pairing, "_now", side_effect=lambda: now):
            srv = self._server()
            code = self._code(srv)
            now += pairing.LOCAL_CODE_TTL_S + 0.01
            result = srv.request(
                "/api/companion/pair/local", method="POST", body={"code": code}
            )
        self.assertEqual(result["status"], 410)
        self.assertIn("expiré", result["json"]["error"])
        self.assertNotIn("Set-Cookie", result["headers"])
        self.assertEqual(pairing.list_paired_devices(), [])
        self.assertEqual(
            self.store.query_one("SELECT COUNT(*) AS n FROM sessions")["n"], 0
        )

    def test_replayed_code_is_refused(self) -> None:
        srv = self._server()
        code = self._code(srv)
        first = srv.request(
            "/api/companion/pair/local", method="POST", body={"code": code}
        )
        self.assertEqual(first["status"], 200, first["body"])
        other = self._server()
        replay = other.request(
            "/api/companion/pair/local", method="POST", body={"code": code}
        )
        self.assertEqual(replay["status"], 401)
        self.assertNotIn("Set-Cookie", replay["headers"])
        self.assertEqual(len(pairing.list_paired_devices()), 1)

    def test_attempts_are_limited_and_new_code_unlocks(self) -> None:
        srv = self._server()
        code = self._code(srv)
        wrong = "000000" if code != "000000" else "111111"
        statuses = [
            srv.request(
                "/api/companion/pair/local", method="POST", body={"code": wrong}
            )["status"]
            for _ in range(pairing.LOCAL_CODE_MAX_ATTEMPTS)
        ]
        self.assertEqual(
            statuses[:-1], [401] * (pairing.LOCAL_CODE_MAX_ATTEMPTS - 1)
        )
        self.assertEqual(statuses[-1], 429)
        self.assertEqual(
            srv.request(
                "/api/companion/pair/local", method="POST", body={"code": code}
            )["status"],
            429,
        )
        with mock.patch.object(pairing.secrets, "randbelow", return_value=424242):
            fresh = self._code(srv)
        self.assertEqual(fresh, "424242")
        ok = srv.request(
            "/api/companion/pair/local", method="POST", body={"code": fresh}
        )
        self.assertEqual(ok["status"], 200, ok["body"])

    def test_foreign_origin_and_proxy_headers_are_refused(self) -> None:
        srv = self._server()
        foreign_code = srv.request(
            "/api/companion/pair/local/code",
            method="POST",
            body={},
            origin="http://attaquant.example",
        )
        self.assertEqual(foreign_code["status"], 403)
        code = self._code(srv)
        foreign_pair = srv.request(
            "/api/companion/pair/local",
            method="POST",
            body={"code": code},
            origin="http://attaquant.example",
        )
        self.assertEqual(foreign_pair["status"], 403)
        proxied = srv.request(
            "/api/companion/pair/local",
            method="POST",
            body={"code": code},
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(proxied["status"], 403)
        self.assertEqual(
            srv.request(
                "/api/companion/pair/local/devices",
                headers={"Forwarded": "for=203.0.113.9"},
            )["status"],
            403,
        )
        self.assertEqual(
            srv.request(
                "/api/companion/pair/local/status",
                headers={"X-Forwarded-For": "203.0.113.9"},
            )["status"],
            403,
        )
        self.assertEqual(
            srv.request(
                "/api/companion/pair/local/revoke",
                method="POST",
                body={"device_id": "0123456789abcdef"},
                headers={"X-Forwarded-Proto": "https"},
            )["status"],
            403,
        )
        # Le code n'a pas été consommé par les requêtes refusées avant vérification.
        ok = srv.request(
            "/api/companion/pair/local", method="POST", body={"code": code}
        )
        self.assertEqual(ok["status"], 200, ok["body"])

    def test_local_routes_reject_foreign_host_and_origin(self) -> None:
        srv = self._server()
        routes = (
            ("/api/companion/pair/local/code", "POST", {}),
            ("/api/companion/pair/local/devices", "GET", None),
            (
                "/api/companion/pair/local/revoke",
                "POST",
                {"device_id": "0123456789abcdef"},
            ),
            ("/api/companion/pair/local/status", "GET", None),
            ("/api/companion/pair/local", "POST", {"code": "123456"}),
        )
        for path, method, body in routes:
            with self.subTest(path=path, header="Host"):
                result = srv.request(
                    path,
                    method=method,
                    body=body,
                    headers={"Host": "attaquant.example"},
                )
                self.assertEqual(result["status"], 403, result["body"])
            with self.subTest(path=path, header="Origin"):
                result = srv.request(
                    path,
                    method=method,
                    body=body,
                    origin="http://attaquant.example",
                )
                self.assertEqual(result["status"], 403, result["body"])

    def test_localhost_host_is_accepted_and_code_has_no_cors_header(self) -> None:
        srv = self._server()
        allowed = "http://127.0.0.1:%d" % srv.port
        with mock.patch.dict(
            os.environ, {"COMPANION_ALLOWED_ORIGINS": allowed}, clear=False
        ):
            result = srv.request(
                "/api/companion/pair/local/code",
                method="POST",
                body={},
                headers={"Host": "localhost:%d" % srv.port},
                origin=allowed,
            )
        self.assertEqual(result["status"], 200, result["body"])
        self.assertRegex(result["json"]["code"], r"^[0-9]{6}$")
        headers = {key.lower(): value for key, value in result["headers"].items()}
        self.assertNotIn("access-control-allow-origin", headers)
        self.assertNotIn("access-control-allow-credentials", headers)

        plain = srv.request(
            "/api/companion/pair/local/code",
            method="POST",
            body={},
            headers={"Host": "localhost"},
            origin=None,
        )
        self.assertEqual(plain["status"], 200, plain["body"])
        ipv6 = srv.request(
            "/api/companion/pair/local/code",
            method="POST",
            body={},
            headers={"Host": "[::1]:%d" % srv.port},
            origin=None,
        )
        self.assertEqual(ipv6["status"], 200, ipv6["body"])

    def test_code_and_token_never_reach_the_audit_log(self) -> None:
        srv = self._server()
        with mock.patch.object(pairing.secrets, "randbelow", return_value=482913):
            result = srv.request(
                "/api/companion/pair/local/code", method="POST", body={}
            )
        code = result["json"]["code"]
        self.assertEqual(code, "482913")
        paired = srv.request(
            "/api/companion/pair/local",
            method="POST",
            body={"code": code, "label": "Journal"},
        )
        self.assertEqual(paired["status"], 200, paired["body"])
        token = paired["json"]["token"]
        log = Path(os.environ["COMPANION_AUDIT_LOG"])
        content = log.read_text(encoding="utf-8") if log.exists() else ""
        self.assertTrue(content)
        self.assertNotIn(token, content)
        for line in content.splitlines():
            event = json.loads(line)
            for field in ("event", "account", "target", "outcome"):
                self.assertNotIn(code, str(event.get(field, "")))
            self.assertNotIn(code, json.dumps(event.get("detail", {}), ensure_ascii=False))

    def test_existing_admin_device_revocation_revokes_local_pairing(self) -> None:
        auth.create_account(
            "admin_local", "mot-de-passe-admin1", role="admin", store=self.store
        )
        srv = self._server(gate=True)
        code = self._code(srv)
        paired = srv.request(
            "/api/companion/pair/local",
            method="POST",
            body={"code": code, "label": "Local"},
        )
        self.assertEqual(paired["status"], 200, paired["body"])
        device_id = paired["json"]["device"]["id"]
        login = srv.login("admin_local", "mot-de-passe-admin1")
        self.assertEqual(login["status"], 200, login["body"])
        listed = srv.request("/api/companion/devices")
        self.assertEqual(listed["status"], 200, listed["body"])
        self.assertIn(device_id, [item["id"] for item in listed["json"]["devices"]])
        revoked = srv.request(
            "/api/companion/devices/%s" % device_id,
            method="DELETE",
            csrf=login["csrf"],
        )
        self.assertEqual(revoked["status"], 200, revoked["body"])
        self.assertEqual(srv.request("/api/companion/pair/local/status")["status"], 401)


if __name__ == "__main__":
    unittest.main()
