"""Tests des scripts de préparation automatique 1.4.0."""
from __future__ import annotations
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class BoxPrepareTest(unittest.TestCase):
    def test_version_1_3_0(self) -> None:
        self.assertEqual((ROOT / "hardware/packages/usb-installer/miles-system-version").read_text(encoding="utf-8").strip(), "1.4.1")
        self.assertIn('VERSION = "1.4.1"', (ROOT / "app/version.py").read_text(encoding="utf-8"))

    def test_prepare_service_et_script(self) -> None:
        script = (ROOT / "hardware/packages/usb-installer/miles-prepare.sh").read_text(encoding="utf-8")
        for marker in ("box_voice_offline_setup.sh", "opencv-python-headless", "imageio-ffmpeg", "tailscale set --operator=miles", "tailscale serve --bg 8787", "MILES_VERSION", "https://ollama.com/install.sh", "ollama", "OLLAMA_MODELS=/var/lib/miles-data/ai/ollama/models", "OLLAMA_MAX_LOADED_MODELS=1"):
            self.assertIn(marker, script)
        service = (ROOT / "hardware/packages/usb-installer/miles-prepare.service").read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/local/libexec/miles-prepare", service)
        self.assertIn("TimeoutStartSec=3600", service)
        timer = (ROOT / "hardware/packages/usb-installer/miles-prepare.timer").read_text(encoding="utf-8")
        self.assertIn("Unit=miles-prepare.service", timer)
        provision = (ROOT / "hardware/packages/usb-installer/miles-provision.sh").read_text(encoding="utf-8")
        self.assertIn("miles-prepare.timer", provision)
        self.assertIn("miles-prepare.sh", provision)
        prep = (ROOT / "scripts/box_prepare_next_version.sh").read_text(encoding="utf-8")
        self.assertIn("box_voice_offline_setup.sh", prep)
        self.assertIn("restart_services", prep)
        self.assertIn("tailscale serve --bg 8787", prep)

    def test_ab_setup_preserve_les_points_de_montage_dans_le_clone_b(self) -> None:
        setup = (ROOT / "hardware/packages/usb-installer/miles-ab-setup").read_text(encoding="utf-8")
        # Regression 1.4.0 : --exclude=/proc/*** excluait aussi /proc lui-meme -> panique B.
        self.assertIn("--exclude=/proc/*", setup)
        self.assertIn("--exclude=/dev/*", setup)
        self.assertIn("--exclude=/boot/efi/*", setup)
        self.assertNotIn("--exclude=/proc/***", setup)
        self.assertNotIn("--exclude=/dev/***", setup)
        self.assertIn("clone B incomplet", setup)

    def test_provision_clone_b_apres_tout_le_provisionnement(self) -> None:
        provision = (ROOT / "hardware/packages/usb-installer/miles-provision.sh").read_text(encoding="utf-8")
        clone_pos = provision.index("Initialisation des slots A/B")
        self.assertGreater(clone_pos, provision.index("miles-routines.service"))
        self.assertGreater(clone_pos, provision.index("miles-prepare.service"))
        self.assertGreater(clone_pos, provision.index("Installation de MILES_API"))
        self.assertLess(clone_pos, provision.index("# 7. Marqueur de fin"))
        self.assertIn("private.env par defaut cree", provision)

    def test_provision_arme_prepare_apres_ab_et_pose_version_et_labels_tot(self) -> None:
        provision = (ROOT / "hardware/packages/usb-installer/miles-provision.sh").read_text(encoding="utf-8")
        # Regression ab16 : enable --now declenchait miles-prepare pendant le clone rsync.
        self.assertNotIn("enable --now miles-prepare.timer", provision)
        clone_pos = provision.index("Initialisation des slots A/B")
        # Version systeme et etiquettes GPT posees avant tout demarrage de service.
        self.assertLess(provision.index("miles-system-version"), provision.index("miles-prepare.service"))
        self.assertLess(provision.index("--change-name=6:MILES_DATA"), clone_pos)
        # Le service et le timer de preparation ne demarrent qu'apres le clone A/B.
        self.assertGreater(provision.index("systemctl start --no-block miles-prepare.service"), clone_pos)
        self.assertGreater(provision.index("systemctl start miles-prepare.timer"), clone_pos)

    def test_ab_setup_exclut_fichiers_volatils_et_nettoie_le_montage(self) -> None:
        setup = (ROOT / "hardware/packages/usb-installer/miles-ab-setup").read_text(encoding="utf-8")
        # Regression ab16 : apt/Tailscale pendant le clone -> rsync code 24.
        self.assertIn("--exclude=/var/cache/apt/archives/*", setup)
        self.assertIn("--exclude=/var/log/*", setup)
        self.assertIn("--exclude=/var/tmp/*", setup)
        self.assertIn("RSYNC_RC", setup)
        self.assertIn("-ne 24", setup)
        self.assertIn("trap cleanup_mount_b EXIT", setup)
        self.assertIn('mountpoint -q "$MOUNT_B"', setup)
        # Partitions optionnelles absentes sur les box 6 partitions : nofail.
        self.assertIn("nofail,x-systemd.device-timeout=5s", setup)
        self.assertNotIn("defaults,noatime,x-systemd.requires-mounts-for=/var/lib/miles-data 0 2", setup)

    def test_prepare_migre_private_env_miles_api(self) -> None:
        script = (ROOT / "hardware/packages/usb-installer/miles-prepare.sh").read_text(encoding="utf-8")
        self.assertIn("MILES_API : private.env par defaut cree", script)
        self.assertIn("ESP32_HOST=192.168.1.50", script)
        self.assertIn("chmod 0600 \"$API_CFG/private.env\"", script)

if __name__ == "__main__":
    unittest.main()
