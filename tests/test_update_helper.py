"""Tests Linux du helper de mise à jour (validation, extraction, signature)."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

HELPER = (
    Path(__file__).resolve().parents[1]
    / "hardware"
    / "packages"
    / "usb-installer"
    / "miles-update-helper"
)
MANIFEST = {
    "version": "1.1.1",
    "channel": "stable",
    "created_at": "2026-12-10T10:00:00+00:00",
    "min_version": "1.0.0",
    "sha256": "a" * 64,
    "size": 1024,
    "tarball": "https://github.com/Miles-corp/Milescorp/releases/download/updates/x.tar.gz",
    "notes": "test",
}


def load_helper():
    from importlib.machinery import SourceFileLoader

    loader = SourceFileLoader("miles_update_helper_test", str(HELPER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError("helper introuvable")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@unittest.skipUnless(sys.platform.startswith("linux"), "helper Linux uniquement")
class UpdateHelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_helper()
        cls.module.CONFIG = {
            "manifest_url": "https://github.com/x/y/latest.json",
            "public_key": "/tmp/absente.pub",
            "channel": "stable",
            "allow_loopback": False,
        }

    def test_version_tuple(self) -> None:
        self.assertGreater(
            self.module.version_tuple("1.10.0"), self.module.version_tuple("1.9.9")
        )

    def test_manifeste_valide(self) -> None:
        result = self.module.validate_manifest(dict(MANIFEST), "1.1.0")
        self.assertEqual(result["version"], "1.1.1")

    def test_manifeste_refuse(self) -> None:
        cases = [
            {**MANIFEST, "version": "1.1.0"},
            {**MANIFEST, "version": "1.0.0"},
            {**MANIFEST, "sha256": "zz"},
            {**MANIFEST, "size": 0},
            {**MANIFEST, "tarball": "http://evil.example/x.tar.gz"},
            {**MANIFEST, "channel": "beta"},
            {**MANIFEST, "min_version": "2.0.0"},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                with self.assertRaises(self.module.BadRequest):
                    self.module.validate_manifest(payload, "1.1.0")

    def test_url_loopback_controlee(self) -> None:
        self.module.CONFIG["allow_loopback"] = False
        with self.assertRaises(self.module.BadRequest):
            self.module.check_url("http://127.0.0.1:8089/latest.json")
        self.module.CONFIG["allow_loopback"] = True
        self.module.check_url("http://127.0.0.1:8089/latest.json")

    def test_extraction_refuse_traversee(self) -> None:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            info = tarfile.TarInfo("../evasion.txt")
            data = b"x"
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(self.module.BadRequest):
                self.module.safe_extract(buffer.getvalue(), os.path.join(tmp, "out"))

    def test_extraction_refuse_lien(self) -> None:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            info = tarfile.TarInfo("lien")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            archive.addfile(info)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(self.module.BadRequest):
                self.module.safe_extract(buffer.getvalue(), os.path.join(tmp, "out"))

    def test_extraction_valide(self) -> None:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            data = b'VERSION = "1.1.1"\n'
            info = tarfile.TarInfo("app/version.py")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        with tempfile.TemporaryDirectory() as tmp:
            destination = os.path.join(tmp, "out")
            self.module.safe_extract(buffer.getvalue(), destination)
            self.assertTrue(os.path.isfile(os.path.join(destination, "app", "version.py")))

    @unittest.skipUnless(shutil.which("openssl"), "openssl absent")
    def test_signature(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = root / "key.pem"
            public = root / "update.pub"
            manifest = root / "latest.json"
            signature = root / "latest.json.sig"
            manifest.write_bytes(b'{"version":"1.1.1"}\n')
            subprocess.run(
                ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(key)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["openssl", "ec", "-in", str(key), "-pubout", "-out", str(public)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", str(key), "-out", str(signature), str(manifest)],
                check=True,
                capture_output=True,
            )
            self.module.CONFIG["public_key"] = str(public)
            self.module.verify_signature(manifest.read_bytes(), signature.read_bytes())
            with self.assertRaises(self.module.BadRequest):
                self.module.verify_signature(b'{"version":"9.9.9"}\n', signature.read_bytes())


if __name__ == "__main__":
    unittest.main()
