#!/usr/bin/env python3
"""Construit un bundle RAUC A/B signé et son manifeste signé.

Entrées :
- une archive tar.gz de la racine du système à déployer (créée sur la box ou en
  CI depuis une image de slot) ;
- une version X.Y.Z ;
- la clé privée ECDSA existante (`releases/update-signing-key.pem`) et son
  certificat RAUC public.

Sorties dans --out :
    miles-ab-<version>.raucb     bundle RAUC (format verity, signé CMS)
    ab-latest.json               manifeste MILES vérifié par la box
    ab-latest.json.sig           signature ECDSA du manifeste

La clé privée n'est jamais copiée dans le bundle ; `rauc` doit être installé
(localement, dans la VM de test ou en CI). Aucun secret n'est affiché.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / "releases" / "updates"
DEFAULT_KEY = REPO / "releases" / "update-signing-key.pem"
DEFAULT_CERT = REPO / "hardware" / "packages" / "updates" / "rauc-cert.pem"
COMPATIBLE = "miles-x86_64-ab-v1"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def manifest_text(version: str, notes: str) -> str:
    clean_notes = notes.replace("\n", " ").strip()[:300]
    return (
        "[update]\n"
        f"compatible={COMPATIBLE}\n"
        f"version={version}\n"
        f"description={clean_notes}\n"
        "\n"
        "[bundle]\n"
        "format=verity\n"
        "\n"
        "[image.rootfs]\n"
        "filename=rootfs.tar.gz\n"
    )


REQUIRED_ROOTFS_DIRS = (
    "./dev",
    "./proc",
    "./sys",
    "./run",
    "./tmp",
    "./mnt",
    "./media",
    "./boot/efi",
    "./var/lib/miles-data",
)


def validate_rootfs_tar(path: Path) -> None:
    """Refuse une archive sans les répertoires de points de montage.

    Un tar qui exclut ./dev, ./proc, ./run, etc. au lieu de leur contenu
    produit un slot B qui panique au démarrage (pas de /dev/console) ; GRUB
    revient alors sur A et le cycle A/B échoue sans message clair.
    """
    dirs: set[str] = set()
    with tarfile.open(path, "r:*") as archive:
        for member in archive:
            if member.isdir():
                dirs.add(member.name.rstrip("/"))
    missing = [name for name in REQUIRED_ROOTFS_DIRS if name not in dirs]
    if missing:
        raise SystemExit(
            "archive rootfs invalide : points de montage absents : " + ", ".join(missing)
        )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build(
    version: str,
    rootfs_tar: Path,
    notes: str,
    out: Path,
    key: Path,
    cert: Path,
    bundle_url: str = "",
    rauc: str = "rauc",
) -> dict:
    if not VERSION_RE.fullmatch(version):
        raise SystemExit("version invalide (X.Y.Z attendu)")
    if not rootfs_tar.is_file():
        raise SystemExit("archive racine absente")
    validate_rootfs_tar(rootfs_tar)
    if not key.is_file() or not cert.is_file():
        raise SystemExit("clé ou certificat RAUC absent")
    out.mkdir(parents=True, exist_ok=True)
    name = f"miles-ab-{version}.raucb"
    bundle_path = out / name

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        shutil.copyfile(rootfs_tar, tmp / "rootfs.tar.gz")
        (tmp / "manifest.raucm").write_text(manifest_text(version, notes), encoding="utf-8")
        result = subprocess.run(
            [
                rauc,
                "bundle",
                "--cert",
                str(cert),
                "--key",
                str(key),
                "--keyring",
                str(cert),
                str(tmp),
                str(bundle_path),
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "").strip().splitlines()
            raise SystemExit("rauc bundle a échoué : " + (message[-1][:200] if message else "erreur"))

    digest = sha256_file(bundle_path)
    url = bundle_url.strip() or (
        "https://github.com/Miles-corp/Milescorp/releases/download/updates/" + name
    )
    manifest = {
        "kind": "system-ab",
        "compatible": COMPATIBLE,
        "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sha256": digest,
        "size": bundle_path.stat().st_size,
        "bundle_url": url,
        "notes": notes.strip()[:2000],
    }
    manifest_path = out / "ab-latest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    signature_path = out / "ab-latest.json.sig"
    signature = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-sign",
            str(key),
            "-out",
            str(signature_path),
            str(manifest_path),
        ],
        capture_output=True,
        text=True,
    )
    if signature.returncode != 0:
        raise SystemExit("signature du manifeste impossible")
    return {
        "bundle": str(bundle_path),
        "manifest": str(manifest_path),
        "signature": str(signature_path),
        "sha256": digest,
        "size": manifest["size"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--rootfs-tar", required=True, type=Path)
    parser.add_argument("--notes", default="Mise à jour système MILES")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--key", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--cert", type=Path, default=DEFAULT_CERT)
    parser.add_argument("--bundle-url", default="")
    parser.add_argument("--rauc", default="rauc")
    args = parser.parse_args()
    info = build(
        args.version,
        args.rootfs_tar,
        args.notes,
        args.out,
        args.key,
        args.cert,
        args.bundle_url,
        args.rauc,
    )
    print(f"bundle   : {info['bundle']} ({info['size']} octets)")
    print(f"sha256   : {info['sha256']}")
    print(f"manifeste: {info['manifest']}")
    print(f"signature: {info['signature']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
