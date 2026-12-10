#!/usr/bin/env python3
"""Construit un paquet de mise à jour signé pour la box MILES.

Le manifeste et son archive sont destinés à la release GitHub `updates` :

    latest.json        manifeste signé (version, sha256, URL, notes)
    latest.json.sig    signature ECDSA P-256 (OpenSSL)
    miles-box-X.Y.Z.tar.gz

Le script n'écrit jamais la clé privée : elle reste dans `releases/` (ignoré
par Git) et n'est lue que par OpenSSL pour signer.

`--source` permet d'empaqueter une autre racine que ce dépôt : la publication
GitHub s'en sert pour construire l'OTA depuis le source contenu dans l'ISO.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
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
DEFAULT_URL = (
    "https://github.com/Miles-corp/Milescorp/releases/download/updates"
)
VERSION_RE = re.compile(r'^VERSION\s*=\s*"[^"]*"', re.M)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def runtime_files(source: Path = REPO) -> list[Path]:
    files: list[Path] = []
    for name in ("miles.py",):
        path = source / name
        if path.is_file():
            files.append(path)
    for root in ("app", "assets"):
        base = source / root
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source).as_posix()
            if "/__pycache__/" in "/" + relative or relative.endswith(".pyc"):
                continue
            if relative.startswith("app/interface/companion/frontend/"):
                continue
            files.append(path)
    return files


def inject_version(source: Path, version: str, temporary: Path) -> Path:
    version_source = source / "app" / "version.py"
    content = version_source.read_text(encoding="utf-8")
    updated, count = VERSION_RE.subn(f'VERSION = "{version}"', content, count=1)
    if count != 1:
        raise SystemExit("app/version.py ne contient pas VERSION = \"...\"")
    target = temporary / "version.py"
    target.write_text(updated, encoding="utf-8")
    return target


def build_archive(source: Path, version: str, destination: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        version_file = inject_version(source, version, Path(tmp))
        with tarfile.open(destination, "w:gz") as tar:
            for path in runtime_files(source):
                relative = path.relative_to(source).as_posix()
                if relative == "app/version.py":
                    tar.add(version_file, arcname="app/version.py")
                else:
                    tar.add(path, arcname=relative)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="version installée, ex. 1.1.1")
    parser.add_argument("--notes", default="", help="notes affichées à l'admin")
    parser.add_argument("--channel", default="stable")
    parser.add_argument("--min-version", default="1.0.0")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--key", type=Path, default=DEFAULT_KEY)
    parser.add_argument(
        "--source",
        type=Path,
        default=REPO,
        help="racine du code a empaqueter (defaut : ce depot)",
    )
    parser.add_argument(
        "--tarball-url",
        default="",
        help="URL absolue de l'archive (défaut : release GitHub `updates`)",
    )
    args = parser.parse_args()

    version = args.version.strip()
    if not re.match(r"^\d+\.\d+\.\d+$", version):
        raise SystemExit("version invalide (format X.Y.Z)")
    if not args.key.is_file():
        raise SystemExit(f"clé de signature absente : {args.key}")
    source = args.source.resolve()
    if not (source / "miles.py").is_file() or not (source / "app" / "version.py").is_file():
        raise SystemExit(f"source invalide (miles.py et app/version.py requis) : {source}")

    args.out.mkdir(parents=True, exist_ok=True)
    name = f"miles-box-{version}.tar.gz"
    archive = args.out / name
    build_archive(source, version, archive)
    digest = sha256(archive)
    tarball_url = args.tarball_url.strip() or f"{DEFAULT_URL}/{name}"
    notes = args.notes.strip() or f"Mise à jour MILES {version}."

    manifest = {
        "version": version,
        "channel": args.channel,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "min_version": args.min_version,
        "sha256": digest,
        "size": archive.stat().st_size,
        "tarball": tarball_url,
        "notes": notes,
    }
    manifest_path = args.out / "latest.json"
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(payload)

    signature = args.out / "latest.json.sig"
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
