"""Tests du client tunnel ngrok et de l'expurgation du jeton."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from app.interface.companion import audit, tunnel


class TunnelClientTest(unittest.TestCase):
    def test_commande_inconnue_refusee(self) -> None:
        with self.assertRaises(tunnel.TunnelError):
            tunnel.call("reboot")

    def test_charge_trop_longue_refusee(self) -> None:
        with self.assertRaises(tunnel.TunnelError):
            tunnel.call(
                "set", domain="miles-box.ngrok-free.app", token="x" * 5000
            )

    def test_helper_indisponible_leve_tunnel_error(self) -> None:
        # Sur un poste sans helper (Windows, CI), l'appel doit lever
        # TunnelError - jamais AttributeError/FileNotFoundError brut.
        try:
            tunnel.call("status")
        except tunnel.TunnelError as exc:
            self.assertTrue(str(exc))
        else:  # pragma: no cover - seulement sur une box avec helper
            self.skipTest("helper présent sur ce poste")


class AuditRedactionTunnelTest(unittest.TestCase):
    def test_jeton_jamais_conserve(self) -> None:
        payload = audit._redact(
            {
                "domain": "miles-box.ngrok-free.app",
                "token": "jeton-ngrok-secret",
                "authtoken": "autre-jeton-secret",
            }
        )
        texte = str(payload)
        self.assertNotIn("jeton-ngrok-secret", texte)
        self.assertNotIn("autre-jeton-secret", texte)


class TunnelHelperTest(unittest.TestCase):
    def test_set_transmet_le_fournisseur_cloudflare(self) -> None:
        import importlib.machinery
        import importlib.util

        root = Path(__file__).resolve().parents[1]
        path = root / "hardware" / "packages" / "usb-installer" / "miles-tunnel-helper"
        loader = importlib.machinery.SourceFileLoader("miles_tunnel_helper", str(path))
        spec = importlib.util.spec_from_loader("miles_tunnel_helper", loader)
        assert spec
        helper = importlib.util.module_from_spec(spec)
        loader.exec_module(helper)
        token = "jeton-cloudflare-de-test-123456"
        with mock.patch.object(helper.shutil, "which", return_value="/usr/local/bin/cloudflared"), \
                mock.patch.object(helper, "write_config") as write_config, \
                mock.patch.object(helper, "systemctl", return_value=(0, "")), \
                mock.patch.object(helper, "status", return_value={"ok": True, "provider": "cloudflare"}):
            result = helper.dispatch(
                {"cmd": "set", "provider": "cloudflare", "domain": "miles.example.com", "token": token}
            )
        self.assertTrue(result["ok"])
        write_config.assert_called_once_with("cloudflare", "miles.example.com", token)


if __name__ == "__main__":
    unittest.main()
