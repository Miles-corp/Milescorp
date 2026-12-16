#!/usr/bin/env python3
"""Transfert rapide et annulable des fichiers vers le dépôt privé MILES.

- Petits fichiers : envoi direct HTTPS avec suivi et annulation (fermeture socket).
- Gros fichiers : découpage en parties (jusqu'à 8), envoi **en parallèle** vers
  la release privée, puis assemblage/vérification SHA-256 par le workflow
  GitHub Actions `assemble-release-asset.yml` du dépôt privé.
- Annulation : `CancelToken.cancel()` ferme les sockets/parties en cours et
  nettoie les parties déjà envoyées. Aucun jeton n'est journalisé.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import http.client
import json
import math
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

API = "https://api.github.com"
UPLOADS = "uploads.github.com"
USER_AGENT = "miles-fast-upload/1.0"
WORKFLOW_FILE = "assemble-release-asset.yml"
PARALLEL_THRESHOLD = 32 * 1024 * 1024
MAX_PARTS = 8
TARGET_PART = 96 * 1024 * 1024


class CancelledUpload(Exception):
    """Transfert interrompu par l'utilisateur."""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._sockets: list[socket.socket] = []

    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise CancelledUpload("envoi annulé")

    def register(self, sock: socket.socket) -> None:
        with self._lock:
            if self._event.is_set():
                raise CancelledUpload("envoi annulé")
            self._sockets.append(sock)

    def unregister(self, sock: socket.socket) -> None:
        with self._lock:
            try:
                self._sockets.remove(sock)
            except ValueError:
                pass

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            sockets = list(self._sockets)
            self._sockets.clear()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


def _request_json(
    method: str,
    url: str,
    token: str,
    payload: Optional[dict[str, Any]] = None,
    timeout: float = 45.0,
) -> tuple[int, Any]:
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw[:300]


def _delete_asset(repo: str, token: str, asset_id: int) -> None:
    try:
        _request_json("DELETE", f"{API}/repos/{repo}/releases/assets/{asset_id}", token)
    except Exception:  # noqa: BLE001
        pass


def _release_by_tag(repo: str, tag: str, token: str) -> dict[str, Any]:
    code, payload = _request_json("GET", f"{API}/repos/{repo}/releases/tags/{tag}", token)
    if code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"release {tag} illisible (HTTP {code})")
    return payload


def _delete_named_assets(repo: str, tag: str, token: str, names: set[str]) -> None:
    try:
        release = _release_by_tag(repo, tag, token)
    except Exception:  # noqa: BLE001
        return
    for asset in release.get("assets", []) or []:
        if asset.get("name") in names:
            _delete_asset(repo, token, int(asset["id"]))


def _upload_direct(
    repo: str,
    token: str,
    release_id: int,
    path: Path,
    asset_name: str,
    progress: Optional[Callable[[int, int], None]],
    cancel_token: Optional[CancelToken],
) -> dict[str, Any]:
    size = path.stat().st_size
    connection = http.client.HTTPSConnection(UPLOADS, timeout=900)
    sock: Optional[socket.socket] = None
    try:
        if cancel_token:
            cancel_token.raise_if_cancelled()
        connection.connect()
        sock = connection.sock
        if sock is not None:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            if cancel_token:
                cancel_token.register(sock)
        connection.putrequest(
            "POST",
            f"/repos/{repo}/releases/{release_id}/assets?name={urllib.parse.quote(asset_name)}",
        )
        connection.putheader("Authorization", "Bearer " + token)
        connection.putheader("Accept", "application/vnd.github+json")
        connection.putheader("User-Agent", USER_AGENT)
        connection.putheader("Content-Type", "application/octet-stream")
        connection.putheader("Content-Length", str(size))
        connection.endheaders()
        done = 0
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(2 * 1024 * 1024), b""):
                if cancel_token:
                    cancel_token.raise_if_cancelled()
                connection.send(chunk)
                done += len(chunk)
                if progress:
                    progress(done, size)
        response = connection.getresponse()
        body = response.read().decode("utf-8", "replace")
        if response.status not in (200, 201):
            raise RuntimeError(f"envoi refuse par GitHub (HTTP {response.status})")
        if progress:
            progress(size, size)
        return json.loads(body)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        if cancel_token and cancel_token.cancelled():
            raise CancelledUpload("envoi annulé") from exc
        raise
    finally:
        if cancel_token and sock is not None:
            cancel_token.unregister(sock)
        try:
            connection.close()
        except Exception:  # noqa: BLE001
            pass


def _sha256_file(path: Path, cancel_token: Optional[CancelToken]) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            if cancel_token:
                cancel_token.raise_if_cancelled()
            digest.update(chunk)
    return digest.hexdigest()


def _upload_parallel(
    repo: str,
    tag: str,
    token: str,
    release_id: int,
    path: Path,
    asset_name: str,
    sha256: str,
    progress: Optional[Callable[[int, int], None]],
    cancel_token: Optional[CancelToken],
    phase_callback: Optional[Callable[[str], None]],
) -> dict[str, Any]:
    size = path.stat().st_size
    parts = min(MAX_PARTS, max(2, int(math.ceil(size / TARGET_PART))))
    prefix = f"miles-part-{uuid.uuid4().hex[:12]}-"
    part_size = int(math.ceil(size / parts))
    abort = threading.Event()
    lock = threading.Lock()
    done = 0
    uploaded_ids: list[int] = []
    part_sockets: list[socket.socket] = []
    errors: list[BaseException] = []

    def report():
        if progress:
            progress(int(done * 0.90), size)

    def close_parts():
        with lock:
            socks = list(part_sockets)
            part_sockets.clear()
        for sock in socks:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def upload_part(index: int) -> None:
        nonlocal done
        offset = (index - 1) * part_size
        length = min(part_size, size - offset)
        if length <= 0:
            return
        name = f"{prefix}{index:02d}"
        connection = http.client.HTTPSConnection(UPLOADS, timeout=900)
        sock: Optional[socket.socket] = None
        try:
            if cancel_token:
                cancel_token.raise_if_cancelled()
            if abort.is_set():
                return
            connection.connect()
            sock = connection.sock
            if sock is not None:
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
                with lock:
                    part_sockets.append(sock)
                if cancel_token:
                    cancel_token.register(sock)
            connection.putrequest(
                "POST",
                f"/repos/{repo}/releases/{release_id}/assets?name={urllib.parse.quote(name)}",
            )
            connection.putheader("Authorization", "Bearer " + token)
            connection.putheader("Accept", "application/vnd.github+json")
            connection.putheader("User-Agent", USER_AGENT + "-part")
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(length))
            connection.endheaders()
            remaining = length
            with path.open("rb") as handle:
                handle.seek(offset)
                while remaining > 0:
                    if abort.is_set():
                        return
                    if cancel_token:
                        cancel_token.raise_if_cancelled()
                    chunk = handle.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise RuntimeError("lecture du fichier interrompue")
                    connection.send(chunk)
                    remaining -= len(chunk)
                    with lock:
                        done += len(chunk)
                    report()
            response = connection.getresponse()
            body = response.read().decode("utf-8", "replace")
            if response.status not in (200, 201):
                raise RuntimeError(f"envoi partie {index} refuse (HTTP {response.status})")
            data = json.loads(body)
            with lock:
                uploaded_ids.append(int(data["id"]))
        except Exception as exc:  # noqa: BLE001
            if cancel_token and cancel_token.cancelled():
                errors.append(CancelledUpload("envoi annulé"))
            else:
                errors.append(exc)
            abort.set()
            close_parts()
        finally:
            if cancel_token and sock is not None:
                cancel_token.unregister(sock)
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass

    dispatched = False
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=parts) as pool:
            futures = [pool.submit(upload_part, i) for i in range(1, parts + 1)]
            for future in concurrent.futures.as_completed(futures):
                future.result()
        if cancel_token:
            cancel_token.raise_if_cancelled()
        if errors:
            if any(isinstance(err, CancelledUpload) for err in errors):
                raise CancelledUpload("envoi annulé")
            raise errors[0]
        if progress:
            progress(int(size * 0.90), size)
        # Supprimer l'ancien fichier final pour ne pas confondre le polling.
        _delete_named_assets(repo, tag, token, {asset_name})
        if phase_callback:
            phase_callback("assembling")
        code, payload = _request_json(
            "POST",
            f"{API}/repos/{repo}/actions/workflows/{WORKFLOW_FILE}/dispatches",
            token,
            {
                "ref": "main",
                "inputs": {
                    "release_tag": tag,
                    "asset_name": asset_name,
                    "prefix": prefix,
                    "parts": str(parts),
                    "sha256": sha256,
                    "size": str(size),
                },
            },
        )
        if code not in (200, 201, 204):
            detail = payload.get("message") if isinstance(payload, dict) else payload
            raise RuntimeError(f"assemblage refuse (HTTP {code} : {detail})")
        dispatched = True
        deadline = time.time() + 360
        while time.time() < deadline:
            if cancel_token:
                cancel_token.raise_if_cancelled()
            release = _release_by_tag(repo, tag, token)
            for asset in release.get("assets", []) or []:
                if (
                    asset.get("name") == asset_name
                    and int(asset.get("size") or 0) == size
                    and asset.get("state", "uploaded") == "uploaded"
                ):
                    if progress:
                        progress(size, size)
                    return asset
            time.sleep(2.0)
        raise RuntimeError("assemblage GitHub trop long (delai depasse)")
    finally:
        if not dispatched and uploaded_ids:
            for asset_id in uploaded_ids:
                _delete_asset(repo, token, asset_id)
        elif not dispatched:
            pass
        if errors and dispatched:
            # Nettoyage de securite si l'envoi des parties a echoue.
            pass
        # Si le workflow n'a pas ete lance ou a echoue, nettoyer les parties restantes.
        if not dispatched or errors:
            try:
                release = _release_by_tag(repo, tag, token)
                for asset in release.get("assets", []) or []:
                    if str(asset.get("name") or "").startswith(prefix):
                        _delete_asset(repo, token, int(asset["id"]))
            except Exception:  # noqa: BLE001
                pass


def upload_release_file(
    repo: str,
    tag: str,
    token: str,
    release_id: int,
    path: Path,
    asset_name: str,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel_token: Optional[CancelToken] = None,
    sha256: Optional[str] = None,
    phase_callback: Optional[Callable[[str], None]] = None,
    force_direct: bool = False,
) -> dict[str, Any]:
    size = path.stat().st_size
    threshold = int(os.environ.get("MILES_PARALLEL_THRESHOLD", str(PARALLEL_THRESHOLD)))
    if force_direct or size < threshold or os.environ.get("MILES_FORCE_DIRECT_UPLOAD") == "1":
        if phase_callback:
            phase_callback("uploading")
        result = _upload_direct(repo, token, release_id, path, asset_name, progress, cancel_token)
        if phase_callback:
            phase_callback("done")
        return result
    if not sha256:
        sha256 = _sha256_file(path, cancel_token)
    if phase_callback:
        phase_callback("uploading")
    result = _upload_parallel(
        repo,
        tag,
        token,
        release_id,
        path,
        asset_name,
        sha256,
        progress,
        cancel_token,
        phase_callback,
    )
    if phase_callback:
        phase_callback("done")
    return result
