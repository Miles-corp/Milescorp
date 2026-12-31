"""Tests d'intégration MILES_API M048.2-B (scripts ISO/provisionnement)."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISA = ROOT / "hardware/packages/usb-installer"


class MilesApiIntegrationTests(unittest.TestCase):
    def test_sysusers_950_950(self) -> None:
        conf = (ISA / "miles-api.sysusers.conf").read_text(encoding="utf-8")
        self.assertIn("g miles-api 950", conf)
        self.assertIn("u miles-api 950:950", conf)
        self.assertIn("/usr/sbin/nologin", conf)

    def test_prepare_service_et_dropin(self) -> None:
        service = (ISA / "miles-api-m048-prepare.service").read_text(encoding="utf-8")
        for marker in (
            "RequiresMountsFor=/var/lib/miles-data",
            "ConditionPathIsMountPoint=/var/lib/miles-data",
            "Before=miles-api-m048.service",
            "ExecStart=/usr/local/libexec/miles-api-m048-prepare",
            "RemainAfterExit=yes",
        ):
            self.assertIn(marker, service)
        dropin = (ISA / "miles-api-m048-prepare.conf").read_text(encoding="utf-8")
        self.assertIn("After=miles-api-m048-prepare.service", dropin)
        self.assertIn("Requires=miles-api-m048-prepare.service", dropin)

    def test_prepare_script_controles(self) -> None:
        script = (ISA / "miles-api-m048-prepare.sh").read_text(encoding="utf-8")
        for marker in (
            "id -u miles-api",
            "950",
            "mountpoint -q \"$DATA\"",
            "/dev/disk/by-partlabel/MILES_DATA",
            "stat -c %d \"$DATA\"",
            "stat -c %d /",
            "private.env",
            "0:0 600",
            "/run/systemd/system/miles-api-m048.service.d",
            "IPAddressAllow=localhost",
            "IPAddressAllow=$ESP32_IP/32",
            "systemctl daemon-reload",
            "MILES_ESP32_SENSORS_ENABLED",
            "MILES_ESP32_DEVICE_ID",
        ):
            self.assertIn(marker, script)

    def test_provision_installe_api_avant_clone_ab(self) -> None:
        provision = (ISA / "miles-provision.sh").read_text(encoding="utf-8")
        api_pos = provision.index("Installation de MILES_API (M048.2-A)")
        ab_pos = provision.index("Initialisation des slots A/B")
        self.assertLess(api_pos, ab_pos)
        for marker in (
            "efb9c94e020aecf93e73b4c16cfb3e1533ea8f711ca1c1b1ba786480ac574280",
            "83227fc5f95b2649c38f861363c74b68c20c251b",
            "systemd-sysusers /usr/lib/sysusers.d/miles-api.conf",
            "--no-index --only-binary=:all: --require-hashes",
            "pip --isolated check",
            "miles-api-m048-prepare.service",
            "miles-api-m048.service.d/10-prepare.conf",
            "systemctl enable miles-api-m048.service",
        ):
            self.assertIn(marker, provision)

    def test_build_iso_et_late_embarquent_le_paquet(self) -> None:
        build = (ISA / "build-iso.sh").read_text(encoding="utf-8")
        self.assertIn("miles-api-0.2.0-M048.2-A-amd64.tar.gz", build)
        self.assertIn("efb9c94e020aecf93e73b4c16cfb3e1533ea8f711ca1c1b1ba786480ac574280", build)
        self.assertIn("API_SIZE_EXPECTED=3915126", build)
        late = (ISA / "miles-late.sh").read_text(encoding="utf-8")
        self.assertIn("miles-api-0.2.0-M048.2-A-amd64.tar.gz", late)
        self.assertIn("/target/opt/miles-install/", late)

    def test_version_1_3_1_coherente(self) -> None:
        self.assertEqual((ISA / "miles-system-version").read_text(encoding="utf-8").strip(), "1.4.1")
        self.assertIn('VERSION = "1.4.1"', (ROOT / "app/version.py").read_text(encoding="utf-8"))
        self.assertIn(
            "miles-prepare-1.4.1.done",
            (ISA / "miles-prepare.service").read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
