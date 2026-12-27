#!/usr/bin/env python3
"""Construit et signe un correctif systeme MILES (clavier AZERTY).

Sorties dans `releases/updates/` :
    miles-system-X.Y.Z.tar.gz
    system-latest.json
    system-latest.json.sig
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / "releases" / "updates"
DEFAULT_KEY = REPO / "releases" / "update-signing-key.pem"
DEFAULT_SOURCE = REPO / "hardware" / "packages" / "system-update" / "keyboard"
DEFAULT_URL = "https://github.com/Miles-corp/Milescorp/releases/download/updates"
FILES = (
    "etc/default/keyboard",
    "etc/vconsole.conf",
    "etc/systemd/system/miles-keyboard.service",
)
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_archive(source: Path, destination: Path) -> None:
    with tarfile.open(destination, "w:gz") as archive:
        for relative in FILES:
            path = source / relative
            if not path.is_file() or path.is_symlink():
                raise SystemExit(f"fichier systeme absent ou invalide : {relative}")
            info = archive.gettarinfo(str(path), arcname=relative)
            info.mode = 0o644
            with path.open("rb") as handle:
                archive.addfile(info, handle)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="version systeme X.Y.Z")
    parser.add_argument("--notes", default="")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--key", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--tarball-url", default="")
    args = parser.parse_args()

    version = args.version.strip()
    if not VERSION_RE.match(version):
        raise SystemExit("version systeme invalide (X.Y.Z)")
    if not args.key.is_file():
        raise SystemExit(f"cle de signature absente : {args.key}")
    source = args.source.resolve()
    if not source.is_dir():
        raise SystemExit(f"source systeme absente : {source}")

    args.out.mkdir(parents=True, exist_ok=True)
    name = f"miles-system-{version}.tar.gz"
    archive = args.out / name
    build_archive(source, archive)
    digest = sha256(archive)
    tarball_url = args.tarball_url.strip() or f"{DEFAULT_URL}/{name}"
    notes = args.notes.strip() or f"Correctif systeme MILES {version}."

    manifest = {
        "kind": "system",
        "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sha256": digest,
        "size": archive.stat().st_size,
        "tarball": tarball_url,
        "notes": notes,
        "files": list(FILES),
    }
    manifest_path = args.out / "system-latest.json"
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(payload)

    signature = args.out / "system-latest.json.sig"
    result = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-sign",
            str(args.key),
            "-out",
            str(signature),
            str(manifest_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit("signature OpenSSL impossible : " + result.stderr.strip())

    print(f"archive   : {archive} ({archive.stat().st_size} octets)")
    print(f"sha256    : {digest}")
    print(f"manifeste : {manifest_path}")
    print(f"signature : {signature}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
