"""Le formulaire de clé fournisseur est réservé à la box, jamais au tunnel."""

from __future__ import annotations

import os
import re
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from app.config import provider_config
from app.interface.companion import server as companion
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer


class CompanionSetupLocalOnlyTest(CompanionStoreCase):
    def test_setup_page_remains_available_from_direct_loopback(self) -> None:
        with CompanionTestServer() as server:
            response = server.request("/setup")
        self.assertEqual(response["status"], 200)
        self.assertIn("Connecter un fournisseur IA", response["body"])

    def test_setup_post_remains_available_from_direct_loopback(self) -> None:
        with CompanionTestServer() as server:
            page = server.request("/setup")
            self.assertEqual(page["status"], 200)
            match = re.search(r'name="csrf" value="([^"]+)"', page["body"])
            self.assertIsNotNone(match)
            form = urllib.parse.urlencode(
                {
                    "csrf": match.group(1),
                    "provider": "openai",
                    "api_key": "test-not-a-real-key",
                    "model": "test-model",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                server.origin + "/setup",
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": server.origin,
                },
                method="POST",
            )
            with server.opener.open(request, timeout=15) as response:
                body = response.read().decode("utf-8", "replace")
                status = response.status
        self.assertEqual(status, 200)
        self.assertIn("Clé enregistrée", body)
        self.assertNotIn("test-not-a-real-key", body)

    def test_setup_page_rejects_loopback_reverse_proxy_headers(self) -> None:
        forwarded_headers = (
            {"X-Forwarded-For": "203.0.113.10"},
            {"X-Forwarded-Proto": "https"},
            {"Forwarded": "for=203.0.113.10;proto=https"},
            {
                "X-Forwarded-For": "203.0.113.10",
                "X-Forwarded-Host": "miles.example.ngrok-free.app",
                "X-Forwarded-Proto": "https",
            },
            {"X-Real-IP": "203.0.113.10"},
            {"CF-Connecting-IP": "203.0.113.10"},
            {"Via": "1.1 miles-proxy"},
            {"X-Forwarded-Port": "443"},
            {"Host": "miles.example.ngrok-free.app"},
        )
        with CompanionTestServer() as server:
            for headers in forwarded_headers:
                with self.subTest(headers=tuple(headers)):
                    response = server.request("/setup", headers=headers)
                    self.assertEqual(response["status"], 403)

    def test_setup_loopback_direct_refuse_ipv4_mappee_et_hotes_non_locaux(self) -> None:
        class _Stub:
            def __init__(self, address: str, headers: dict[str, str]) -> None:
                self.client_address = (address, 4242)
                self.headers = headers

        host_local = {"Host": "127.0.0.1:8787"}
        self.assertTrue(
            companion.Handler._setup_is_direct_loopback(_Stub("127.0.0.1", host_local))
        )
        self.assertTrue(
            companion.Handler._setup_is_direct_loopback(_Stub("::1", {"Host": "[::1]:8787"}))
        )
        self.assertFalse(
            companion.Handler._setup_is_direct_loopback(_Stub("::ffff:127.0.0.1", host_local))
        )
        self.assertFalse(
            companion.Handler._setup_is_direct_loopback(
                _Stub("127.0.0.1", {"Host": "miles.example.ngrok-free.app"})
            )
        )
        self.assertFalse(
            companion.Handler._setup_is_direct_loopback(
                _Stub("192.168.1.20", host_local)
            )
        )
        for name in (
            "X-Real-IP",
            "CF-Connecting-IP",
            "Via",
            "X-Forwarded-Port",
        ):
            headers = {"Host": "127.0.0.1:8787", name: "203.0.113.10"}
            with self.subTest(proxy_header=name):
                self.assertFalse(
                    companion.Handler._setup_is_direct_loopback(_Stub("127.0.0.1", headers))
                )

    def test_setup_configure_openai_compat_en_local(self) -> None:
        cle = "sk-compat-setup-123456"
        with CompanionTestServer() as server:
            page = server.request("/setup")
            self.assertEqual(page["status"], 200)
            self.assertIn('value="openai_compat"', page["body"])
            match = re.search(r'name="csrf" value="([^"]+)"', page["body"])
            self.assertIsNotNone(match)
            form = urllib.parse.urlencode(
                {
                    "csrf": match.group(1),
                    "provider": "openai_compat",
                    "api_key": cle,
                    "model": "modele-compat",
                    "base_url": "https://api.exemple.tld/v1/",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                server.origin + "/setup",
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": server.origin,
                },
                method="POST",
            )
            with server.opener.open(request, timeout=15) as response:
                body = response.read().decode("utf-8", "replace")
                status = response.status
        self.assertEqual(status, 200)
        self.assertIn("Clé enregistrée", body)
        self.assertNotIn(cle, body)
        contenu = Path(os.environ["MILES_ENV_FILE"]).read_text(encoding="utf-8")
        self.assertIn(f"MILES_OPENAI_COMPAT_API_KEY={cle}", contenu)
        self.assertIn("MILES_OPENAI_COMPAT_MODEL=modele-compat", contenu)
        self.assertIn("MILES_OPENAI_COMPAT_BASE_URL=https://api.exemple.tld/v1", contenu)
        self.assertNotIn("MILES_API_KEY_OPENAI_COMPAT=", contenu)

    def test_setup_refuse_url_openai_compat_invalide_sans_secret(self) -> None:
        cle = "sk-compat-setup-999999"
        with CompanionTestServer() as server:
            page = server.request("/setup")
            match = re.search(r'name="csrf" value="([^"]+)"', page["body"])
            self.assertIsNotNone(match)
            form = urllib.parse.urlencode(
                {
                    "csrf": match.group(1),
                    "provider": "openai_compat",
                    "api_key": cle,
                    "model": "modele-compat",
                    "base_url": "https://u:SecretSetupPass@api.exemple.tld/v1",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                server.origin + "/setup",
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": server.origin,
                },
                method="POST",
            )
            try:
                with server.opener.open(request, timeout=15) as response:
                    body = response.read().decode("utf-8", "replace")
                    status = response.status
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")
                status = exc.code
        self.assertEqual(status, 400)
        self.assertNotIn("SecretSetupPass", body)
        self.assertNotIn(cle, body)
        self.assertFalse(Path(os.environ["MILES_ENV_FILE"]).exists())

    def test_setup_echec_ecriture_oserror_preserve_env_precedent(self) -> None:
        cle = "sk-compat-setup-oserror"
        env_path = Path(os.environ["MILES_ENV_FILE"])
        avant = (
            "MILES_OPENAI_COMPAT_API_KEY=sk-ancienne-000000\n"
            "MILES_OPENAI_COMPAT_MODEL=ancien-modele\n"
            "MILES_OPENAI_COMPAT_BASE_URL=https://ancien.exemple.tld/v1\n"
        )
        env_path.write_text(avant, encoding="utf-8")
        with CompanionTestServer() as server:
            page = server.request("/setup")
            match = re.search(r'name="csrf" value="([^"]+)"', page["body"])
            self.assertIsNotNone(match)
            form = urllib.parse.urlencode(
                {
                    "csrf": match.group(1),
                    "provider": "openai_compat",
                    "api_key": cle,
                    "model": "nouveau-modele",
                    "base_url": "https://nouveau.exemple.tld/v1",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                server.origin + "/setup",
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": server.origin,
                },
                method="POST",
            )
            with mock.patch.object(
                provider_config, "write_env", side_effect=OSError("disque plein")
            ):
                try:
                    with server.opener.open(request, timeout=15) as response:
                        body = response.read().decode("utf-8", "replace")
                        status = response.status
                except urllib.error.HTTPError as exc:
                    body = exc.read().decode("utf-8", "replace")
                    status = exc.code
        self.assertEqual(status, 400)
        self.assertNotIn(cle, body)
        self.assertNotIn("sk-ancienne-000000", body)
        self.assertEqual(env_path.read_text(encoding="utf-8"), avant)

    def test_setup_entree_invalide_preserve_env_precedent(self) -> None:
        env_path = Path(os.environ["MILES_ENV_FILE"])
        avant = "MILES_OPENAI_COMPAT_MODEL=ancien-modele\n"
        env_path.write_text(avant, encoding="utf-8")
        with CompanionTestServer() as server:
            page = server.request("/setup")
            match = re.search(r'name="csrf" value="([^"]+)"', page["body"])
            self.assertIsNotNone(match)
            form = urllib.parse.urlencode(
                {
                    "csrf": match.group(1),
                    "provider": "openai_compat",
                    "api_key": "sk-compat-setup-invalide",
                    "model": "nouveau-modele",
                    "base_url": "https://127.1/v1",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                server.origin + "/setup",
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": server.origin,
                },
                method="POST",
            )
            try:
                with server.opener.open(request, timeout=15) as response:
                    body = response.read().decode("utf-8", "replace")
                    status = response.status
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")
                status = exc.code
        self.assertEqual(status, 400)
        self.assertNotIn("sk-compat-setup-invalide", body)
        self.assertEqual(env_path.read_text(encoding="utf-8"), avant)

    def test_setup_post_rejects_forwarded_request_before_reading_secret(self) -> None:
        with CompanionTestServer() as server:
            response = server.request(
                "/setup",
                method="POST",
                body={
                    "csrf": "not-a-real-token",
                    "provider": "openai",
                    "api_key": "test-not-a-secret",
                    "model": "test-model",
                },
                headers={
                    "X-Forwarded-For": "203.0.113.10",
                    "X-Forwarded-Proto": "https",
                },
            )
        self.assertEqual(response["status"], 403)
        self.assertNotIn("test-not-a-secret", response["body"])


if __name__ == "__main__":
    unittest.main()
