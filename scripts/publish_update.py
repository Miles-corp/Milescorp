#!/usr/bin/env python3
"""Publie les assets OTA sur la release GitHub `updates`.

Le jeton est lu depuis `GITHUB_TOKEN` ou le gestionnaire d'identifiants Git ;
il n'est jamais affiché ni écrit sur disque. Les assets existants portant le
même nom sont remplacés (latest.json, latest.json.sig, archive).
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"
UPLOADS = "uploads.github.com"
USER_AGENT = "miles-update-publisher"


def token() -> str:
    value = os.environ.get("GITHUB_TOKEN", "").strip()
    if value:
        return value
    try:
        result = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            text=True,
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit("jeton GitHub introuvable") from exc
    for line in result.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("jeton GitHub introuvable (git credential)")


def api_request(method: str, url: str, auth: str, payload: object | None = None) -> tuple[int, object]:
    headers = {
        "Authorization": "Bearer " + auth,
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw
        return exc.code, body


def ensure_release(repo: str, tag: str, auth: str) -> int:
    status, payload = api_request(
        "GET", f"{API}/repos/{repo}/releases/tags/{tag}", auth
    )
    if status == 200 and isinstance(payload, dict):
        return int(payload["id"])
    if status != 404:
        raise SystemExit(f"lecture de la release impossible (HTTP {status})")
    status, payload = api_request(
        "POST",
        f"{API}/repos/{repo}/releases",
        auth,
        {
            "tag_name": tag,
            "target_commitish": "main",
            "name": "Mises a jour MILES",
            "body": "Canal stable des mises a jour signees de la box MILES.",
        },
    )
    if status not in (200, 201) or not isinstance(payload, dict):
        raise SystemExit(f"creation de la release impossible (HTTP {status})")
    return int(payload["id"])


def delete_existing_assets(repo: str, release_id: int, names: set[str], auth: str) -> None:
    status, payload = api_request(
        "GET", f"{API}/repos/{repo}/releases/{release_id}/assets?per_page=100", auth
    )
    if status != 200 or not isinstance(payload, list):
        raise SystemExit(f"lecture des assets impossible (HTTP {status})")
    for asset in payload:
        if asset.get("name") in names:
            code, _ = api_request(
                "DELETE", f"{API}/repos/{repo}/releases/assets/{asset['id']}", auth
            )
            if code not in (204, 200):
                raise SystemExit(f"suppression de {asset['name']} impossible (HTTP {code})")
            print(f"supprime : {asset['name']}")


def upload(repo: str, release_id: int, path: Path, auth: str) -> None:
    connection = http.client.HTTPSConnection(UPLOADS, timeout=600)
    size = path.stat().st_size
    connection.putrequest(
        "POST",
        f"/repos/{repo}/releases/{release_id}/assets?name={urllib.parse.quote(path.name)}",
    )
    connection.putheader("Authorization", "Bearer " + auth)
    connection.putheader("Accept", "application/vnd.github+json")
    connection.putheader("User-Agent", USER_AGENT)
    connection.putheader("Content-Type", "application/octet-stream")
    connection.putheader("Content-Length", str(size))
    connection.endheaders()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            connection.send(chunk)
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    if response.status not in (200, 201):
        try:
            detail = json.loads(body).get("message", "")
        except ValueError:
            detail = body[:200]
        raise SystemExit(f"upload de {path.name} impossible (HTTP {response.status} {detail})")
    print(f"publie : {path.name} ({size} octets)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="Miles-corp/Milescorp")
    parser.add_argument("--tag", default="updates")
    parser.add_argument("--dir", type=Path, default=Path("releases/updates"))
    parser.add_argument(
        "--manifest",
        default="latest.json",
        help="manifeste à publier (latest.json ou system-latest.json)",
    )
    parser.add_argument(
        "--asset",
        action="append",
        default=[],
        help="asset à publier (défaut : manifeste, signature, archive)",
    )
    args = parser.parse_args()
    if not args.dir.is_dir():
        raise SystemExit(f"dossier absent : {args.dir}")
    if args.asset:
        assets = [args.dir / name for name in args.asset]
    else:
        manifest_path = args.dir / args.manifest
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        archive_name = Path(urllib.parse.urlparse(manifest["tarball"]).path).name
        assets = [
            manifest_path,
            args.dir / (args.manifest + ".sig"),
            args.dir / archive_name,
        ]
    for path in assets:
        if not path.is_file():
            raise SystemExit(f"asset absent : {path}")
    auth = token()
    release_id = ensure_release(args.repo, args.tag, auth)
    delete_existing_assets(args.repo, release_id, {path.name for path in assets}, auth)
    for path in assets:
        upload(args.repo, release_id, path, auth)
    print(f"release : https://github.com/{args.repo}/releases/tag/{args.tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
