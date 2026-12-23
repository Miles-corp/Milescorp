"""Tests du générateur de manifeste RAUC A/B."""

from __future__ import annotations

import io
import tarfile
import tempfile
import unittest
from pathlib import Path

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


    def _tar_with(self, dirs: list[str]) -> Path:
        tmp = tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False)
        tmp.close()
        path = Path(tmp.name)
        with tarfile.open(path, "w:gz") as archive:
            for name in dirs:
                info = tarfile.TarInfo(name=name)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
        return path

    def test_validate_rootfs_accepte_les_points_de_montage(self) -> None:
        path = self._tar_with(list(builder.REQUIRED_ROOTFS_DIRS))
        try:
            builder.validate_rootfs_tar(path)
        finally:
            path.unlink(missing_ok=True)

    def test_validate_rootfs_refuse_un_tar_sans_dev(self) -> None:
        dirs = [d for d in builder.REQUIRED_ROOTFS_DIRS if d != "./dev"]
        path = self._tar_with(dirs)
        try:
            with self.assertRaises(SystemExit) as ctx:
                builder.validate_rootfs_tar(path)
            self.assertIn("./dev", str(ctx.exception))
        finally:
            path.unlink(missing_ok=True)

    def test_build_refuse_une_archive_invalide(self) -> None:
        path = self._tar_with(["./boot/efi"])
        try:
            with self.assertRaises(SystemExit) as ctx:
                builder.build(
                    "1.2.0",
                    path,
                    "",
                    builder.Path("."),
                    builder.Path("absent.pem"),
                    builder.Path("absent.pem"),
                )
            self.assertIn("points de montage absents", str(ctx.exception))
        finally:
            path.unlink(missing_ok=True)

if __name__ == "__main__":
    unittest.main()
