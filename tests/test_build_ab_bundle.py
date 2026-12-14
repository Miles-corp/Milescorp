"""Tests du générateur de manifeste RAUC A/B."""

from __future__ import annotations

import unittest

from scripts import build_ab_bundle as builder


class AbBundleManifestTest(unittest.TestCase):
    def test_manifest_contient_compatible_version_et_verity(self) -> None:
        text = builder.manifest_text("1.2.0", "Correctifs")
        self.assertIn("compatible=miles-x86_64-ab-v1", text)
        self.assertIn("version=1.2.0", text)
        self.assertIn("format=verity", text)
        self.assertIn("filename=rootfs.tar.gz", text)
        self.assertIn("description=Correctifs", text)

    def test_notes_sur_une_ligne(self) -> None:
        text = builder.manifest_text("1.2.0", "ligne1\nligne2")
        description = [l for l in text.splitlines() if l.startswith("description=")]
        self.assertEqual(description, ["description=ligne1 ligne2"])

    def test_version_invalide_refusee(self) -> None:
        with self.assertRaises(SystemExit):
            builder.build(
                "v1.2",
                builder.Path("absent.tar.gz"),
                "",
                builder.Path("."),
                builder.Path("absent.pem"),
                builder.Path("absent.pem"),
            )

    def test_archive_absente_refusee(self) -> None:
        with self.assertRaises(SystemExit):
            builder.build(
                "1.2.0",
                builder.Path("archive-absente.tar.gz"),
                "",
                builder.Path("."),
                builder.Path("absent.pem"),
                builder.Path("absent.pem"),
            )


if __name__ == "__main__":
    unittest.main()
