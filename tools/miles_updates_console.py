#!/usr/bin/env python3
"""Miles Updates Console — publication et approbation des mises a jour A/B.

Deux fondateurs :
1. l'un depose un bundle RAUC signe (`miles-ab-X.Y.Z.raucb`) dans la release
   privee `bundles` du depot Miles-corp/miles-iso-private, puis demande la
   publication (workflow GitHub `publish-ab-update.yml` dans Milescorp) ;
2. le workflow est bloque par l'environnement protege `ota-production` :
   l'AUTRE fondateur approuve ou refuse depuis cet ecran (ou GitHub) ;
3. apres approbation, GitHub Actions signe `ab-latest.json` et le publie sur
   la release publique `updates`. Les box le telechargent avec leur jeton
   prive en lecture seule et appliquent la mise a jour (redemarrage planifie).

Le jeton GitHub (fine-grained) est chiffre localement par DPAPI. Il n'est
jamais affiche, journalise ni commite.
"""

from __future__ import annotations

import base64
import ctypes
import datetime
import hashlib
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

APP_NAME = "MilesUpdates"
APP_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
CONFIG_PATH = APP_DIR / "config.json"
PUBLIC_REPO = "Miles-corp/Milescorp"
PRIVATE_REPO = "Miles-corp/miles-iso-private"
BUNDLE_TAG = "bundles"
WORKFLOW_FILE = "publish-ab-update.yml"
ISO_WORKFLOW_FILE = "publish-iso.yml"
APPROVAL_WORKFLOWS = (WORKFLOW_FILE, ISO_WORKFLOW_FILE)
API = "https://api.github.com"
UPLOADS = "uploads.github.com"
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
BUNDLE_RE = re.compile(r"^miles-ab-(\d+\.\d+\.\d+)\.raucb$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from miles_ui import (  # noqa: E402
    ACCENT,
    ACCENT_SOFT,
    BG,
    BG_CARD,
    BG_CARD_2,
    BG_FIELD,
    BORDER,
    DANGER,
    GOLD,
    SUCCESS,
    TEXT,
    TEXT_DIM,
    TEXT_MUTED,
    WARNING,
    DropZone,
    MilesShell,
    NeonButton,
    NeonEntry,
    NeonProgress,
    RoundedCard,
    ScrollArea,
    StepTimeline,
    autowrap,
    make_chip,
)


def _human_size(size: int) -> str:
    value = float(max(0, size))
    for unit in ("o", "Kio", "Mio", "Gio"):
        if value < 1024 or unit == "Gio":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} o"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI disponible uniquement sous Windows")
    buffer = ctypes.create_string_buffer(data, len(data))
    in_blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DataBlob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("operation DPAPI impossible")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def protect(value: str) -> str:
    return base64.b64encode(_dpapi(value.encode("utf-8"), True)).decode("ascii")


def unprotect(value: str) -> str:
    return _dpapi(base64.b64decode(value.encode("ascii")), False).decode("utf-8")


def load_config() -> dict[str, Any]:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_config(data: dict[str, Any]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def api(method: str, url: str, token: str, payload: Optional[dict[str, Any]] = None) -> tuple[int, Any]:
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "User-Agent": "miles-updates-console/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            raw = response.read().decode("utf-8", "replace")
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw[:300]
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("GitHub injoignable") from exc


def sha256_file(path: Path, progress: Optional[Callable[[int, int], None]] = None) -> str:
    digest = hashlib.sha256()
    total = path.stat().st_size
    done = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return digest.hexdigest()


def ensure_private_repo(token: str) -> None:
    code, payload = api("GET", f"{API}/repos/{PRIVATE_REPO}", token)
    if code != 200 or not isinstance(payload, dict) or payload.get("private") is not True:
        raise RuntimeError("depot prive introuvable ou non prive")


def ensure_release(token: str) -> dict[str, Any]:
    code, payload = api("GET", f"{API}/repos/{PRIVATE_REPO}/releases/tags/{BUNDLE_TAG}", token)
    if code == 200 and isinstance(payload, dict):
        return payload
    if code != 404:
        raise RuntimeError(f"lecture de la release privee impossible (HTTP {code})")
    code, payload = api(
        "POST",
        f"{API}/repos/{PRIVATE_REPO}/releases",
        token,
        {
            "tag_name": BUNDLE_TAG,
            "target_commitish": "main",
            "name": "Bundles OTA (prive)",
            "body": "Bundles RAUC signes pour les box MILES.",
        },
    )
    if code not in (200, 201) or not isinstance(payload, dict):
        raise RuntimeError(f"creation de la release privee impossible (HTTP {code})")
    return payload


def upload_asset(
    token: str,
    release: dict[str, Any],
    path: Path,
    progress: Optional[Callable[[int, int], None]] = None,
    *,
    cancel_token: Any = None,
    sha256: Optional[str] = None,
    phase_callback: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    for asset in release.get("assets", []) or []:
        if asset.get("name") == path.name:
            api("DELETE", f"{API}/repos/{PRIVATE_REPO}/releases/assets/{asset['id']}", token)
    from miles_fast_upload import upload_release_file  # noqa: PLC0415

    return upload_release_file(
        PRIVATE_REPO,
        BUNDLE_TAG,
        token,
        int(release["id"]),
        path,
        path.name,
        progress=progress,
        cancel_token=cancel_token,
        sha256=sha256,
        phase_callback=phase_callback,
    )


def _parse_iso_epoch(raw: str) -> float:
    try:
        return datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        return 0.0


def _resolve_recent_run(
    token: str, workflow_file: str, version: str, asset_name: str, started: float
) -> Optional[int]:
    """Retrouve l'exécution tout juste déclenchée (best effort, sans échouer)."""
    for attempt in range(6):
        code, payload = api(
            "GET",
            f"{API}/repos/{PUBLIC_REPO}/actions/workflows/{workflow_file}/runs"
            "?event=workflow_dispatch&per_page=10",
            token,
        )
        if code != 200 or not isinstance(payload, dict):
            return None
        runs = payload.get("workflow_runs") or []
        candidates: list[tuple[float, int]] = []
        for run in runs:
            if not isinstance(run, dict):
                continue
            run_id = run.get("id")
            if not isinstance(run_id, int):
                continue
            created = _parse_iso_epoch(str(run.get("created_at") or ""))
            # Horloge GitHub légèrement décalée : tolérance de 45 s avant le dispatch.
            if created and created < started - 45:
                continue
            title = str(run.get("display_title") or "")
            # Les workflows n'incluent pas toujours la version dans leur titre :
            # on accepte les runs recents du bon workflow (dispatch serveur).
            if title and not (
                version in title
                or asset_name in title
                or workflow_file in (WORKFLOW_FILE, ISO_WORKFLOW_FILE)
            ):
                continue
            candidates.append((created or float(run_id), run_id))
        if candidates:
            candidates.sort(reverse=True)
            return int(candidates[0][1])
        if attempt < 5:
            time.sleep(0.7)
    return None


def _dispatch_workflow(
    token: str,
    workflow_file: str,
    version: str,
    asset_name: str,
    sha: str,
    size: int,
    notes: str,
) -> Optional[int]:
    started = time.time()
    code, payload = api(
        "POST",
        f"{API}/repos/{PUBLIC_REPO}/actions/workflows/{workflow_file}/dispatches",
        token,
        {
            "ref": "main",
            "inputs": {
                "version": version,
                "asset_name": asset_name,
                "sha256": sha,
                "size": str(size),
                "notes": notes,
            },
        },
    )
    if code not in (200, 201, 204):
        detail = payload.get("message") if isinstance(payload, dict) else payload
        raise RuntimeError(f"demande de publication refusee (HTTP {code} : {detail})")
    return _resolve_recent_run(token, workflow_file, version, asset_name, started)


def request_publication(
    token: str, version: str, asset_name: str, sha: str, size: int, notes: str
) -> Optional[int]:
    return _dispatch_workflow(token, WORKFLOW_FILE, version, asset_name, sha, size, notes)


def request_iso_publication(
    token: str, version: str, asset_name: str, sha: str, size: int, notes: str
) -> Optional[int]:
    if not SEMVER_RE.fullmatch(str(version)):
        raise RuntimeError("version ISO invalide")
    if not re.fullmatch(r"[A-Za-z0-9_.+-]+\.iso", str(asset_name)):
        raise RuntimeError("nom d'ISO invalide")
    if not SHA_RE.fullmatch(str(sha)):
        raise RuntimeError("empreinte ISO invalide")
    return _dispatch_workflow(token, ISO_WORKFLOW_FILE, version, asset_name, sha, size, notes)


def get_run(token: str, run_id: int) -> dict[str, Any]:
    """Lit l'état d'une exécution GitHub Actions (statut, conclusion, URL)."""
    code, payload = api(
        "GET", f"{API}/repos/{PUBLIC_REPO}/actions/runs/{int(run_id)}", token
    )
    if code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"lecture de l'execution impossible (HTTP {code})")
    return payload


def find_run_for_entry(
    token: str,
    workflow_file: str,
    version: str,
    asset_name: str,
    created_epoch: float,
) -> Optional[int]:
    """Retrouve une exécution liée à une demande locale (si run_id absent)."""
    code, payload = api(
        "GET",
        f"{API}/repos/{PUBLIC_REPO}/actions/workflows/{workflow_file}/runs"
        "?event=workflow_dispatch&per_page=20",
        token,
    )
    if code != 200 or not isinstance(payload, dict):
        return None
    best: Optional[tuple[float, int]] = None
    for run in payload.get("workflow_runs") or []:
        if not isinstance(run, dict) or not isinstance(run.get("id"), int):
            continue
        created = _parse_iso_epoch(str(run.get("created_at") or ""))
        if created_epoch and created and abs(created - created_epoch) > 900:
            continue
        title = str(run.get("display_title") or "")
        if version and version not in title and asset_name not in title:
            # Certains runs n'incluent pas la version dans leur titre : on
            # accepte uniquement si l'écart temporel est très proche.
            if not (created and created_epoch and abs(created - created_epoch) <= 120):
                continue
        gap = abs(created - created_epoch) if created and created_epoch else float(run["id"])
        if best is None or gap < best[0]:
            best = (gap, int(run["id"]))
    return best[1] if best else None


def github_user(token: str) -> dict[str, Any]:
    """Compte GitHub associé au jeton (login uniquement, jamais le jeton)."""
    code, payload = api("GET", f"{API}/user", token)
    if code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"compte GitHub illisible (HTTP {code})")
    return {
        "login": str(payload.get("login") or ""),
        "id": payload.get("id"),
        "name": str(payload.get("name") or ""),
    }


def token_diagnostics(token: str) -> dict[str, Any]:
    """Vérifie le compte GitHub et les accès aux dépôts sans exposer le jeton."""
    info: dict[str, Any] = {
        "ok": False,
        "login": "",
        "public_repo": PUBLIC_REPO,
        "private_repo": PRIVATE_REPO,
        "public_access": False,
        "private_access": False,
        "private_read": False,
        "iso_release_ok": False,
        "bundle_release_ok": False,
        "error": "",
    }
    try:
        user = github_user(token)
    except Exception as exc:  # noqa: BLE001
        info["error"] = str(exc)[:160]
        return info
    info["login"] = str(user.get("login") or "")
    info["ok"] = True
    code, _payload = api("GET", f"{API}/repos/{PUBLIC_REPO}", token)
    info["public_access"] = code == 200
    code, payload = api("GET", f"{API}/repos/{PRIVATE_REPO}", token)
    if code == 200 and isinstance(payload, dict):
        perms = payload.get("permissions") if isinstance(payload.get("permissions"), dict) else {}
        info["private_access"] = True
        info["private_read"] = bool(
            payload.get("private") is True
            and (perms.get("pull") or perms.get("push") or perms.get("admin") or perms.get("maintain"))
        )
    for tag, key in (("isos", "iso_release_ok"), ("bundles", "bundle_release_ok")):
        code, _payload = api("GET", f"{API}/repos/{PRIVATE_REPO}/releases/tags/{tag}", token)
        info[key] = code == 200
    return info


def pending_approvals(token: str) -> list[dict[str, Any]]:
    """Liste toutes les demandes en attente, même si le compte ne peut pas approuver.

    `can_approve` indique si le compte du jeton peut décider (reviewer et pas
    d'auto-approbation). Les détails et le téléchargement restent accessibles
    pour toute demande listée, y compris en lecture seule.
    """
    result: list[dict[str, Any]] = []
    seen_runs: set[int] = set()
    for workflow_file in APPROVAL_WORKFLOWS:
        code, runs = api(
            "GET",
            f"{API}/repos/{PUBLIC_REPO}/actions/workflows/{workflow_file}/runs?per_page=10",
            token,
        )
        if code != 200 or not isinstance(runs, dict):
            raise RuntimeError(f"lecture des executions impossible (HTTP {code})")
        for run in runs.get("workflow_runs", []) or []:
            if run.get("status") != "waiting":
                continue
            run_id = int(run["id"])
            if run_id in seen_runs:
                continue
            seen_runs.add(run_id)
            code, deployments = api(
                "GET", f"{API}/repos/{PUBLIC_REPO}/actions/runs/{run_id}/pending_deployments", token
            )
            if code != 200 or not isinstance(deployments, list):
                raise RuntimeError(f"lecture des approbations impossible (HTTP {code})")
            entries = [env for env in deployments if isinstance(env, dict)]
            if not entries:
                continue
            approvable = [env for env in entries if env.get("current_user_can_approve")]
            if approvable:
                env = approvable[0]
                can_approve = True
            else:
                env = next(
                    (
                        item
                        for item in entries
                        if str((item.get("environment") or {}).get("name") or "") == "ota-production"
                    ),
                    entries[0],
                )
                can_approve = False
            environment = env.get("environment") if isinstance(env.get("environment"), dict) else {}
            reviewers: list[str] = []
            for reviewer in env.get("reviewers") or []:
                if not isinstance(reviewer, dict):
                    continue
                user = reviewer.get("reviewer") if isinstance(reviewer.get("reviewer"), dict) else {}
                login = str(user.get("login") or "").strip()
                if login and login not in reviewers:
                    reviewers.append(login)
            actor = run.get("actor") if isinstance(run.get("actor"), dict) else {}
            result.append(
                {
                    "run_id": run["id"],
                    "title": run.get("display_title") or f"execution {run['id']}",
                    "created_at": run.get("created_at", ""),
                    "environment_id": environment.get("id") or env.get("id"),
                    "environment": environment.get("name", ""),
                    "workflow": workflow_file,
                    "can_approve": can_approve,
                    "reviewers": reviewers,
                    "actor": str(actor.get("login") or ""),
                }
            )
    result.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return result


def decide(token: str, run_id: int, environment_id: int, approve: bool) -> None:
    code, payload = api(
        "POST",
        f"{API}/repos/{PUBLIC_REPO}/actions/runs/{run_id}/pending_deployments",
        token,
        {
            "environment_ids": [environment_id],
            "state": "approved" if approve else "rejected",
            "comment": "Approuve depuis Miles Updates" if approve else "Refuse depuis Miles Updates",
        },
    )
    if code not in (200, 201):
        detail = payload.get("message") if isinstance(payload, dict) else payload
        text = str(detail or "")
        lowered = text.lower()
        if code == 403 and ("personal access token" in lowered or "not accessible" in lowered):
            raise RuntimeError(
                "Permission refusée par GitHub (403) : le jeton fine-grained n'a pas la permission "
                "« Deployments: Read and write » sur Miles-corp/Milescorp. Ajoutez-la au jeton "
                "(Repository permissions > Deployments) ou approuvez sur GitHub via « Ouvrir sur GitHub »."
            )
        if code == 403:
            raise RuntimeError(
                "Approbation refusée (403) : "
                + (text or "compte non autorisé")
                + " — vérifiez que le compte connecté est reviewer (IopjklAd) et que le jeton a Deployments: Read and write."
            )
        raise RuntimeError(f"decision refusee (HTTP {code} : {detail})")



class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


class DownloadCancelled(Exception):
    """Téléchargement interrompu par l'utilisateur."""


def _parse_dt(raw: str) -> Optional[datetime.datetime]:
    try:
        return datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        return None


def _fmt_dt(raw: str) -> str:
    value = _parse_dt(raw)
    if value is None:
        return str(raw or "")[:16].replace("T", " ")
    return value.astimezone().strftime("%d/%m/%Y %H:%M")


def get_release_assets(token: str, tag: str) -> list[dict[str, Any]]:
    code, payload = api("GET", f"{API}/repos/{PRIVATE_REPO}/releases/tags/{tag}", token)
    if code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"release privee {tag} illisible (HTTP {code})")
    assets = payload.get("assets")
    return [a for a in (assets or []) if isinstance(a, dict)]


def read_release_asset_text(token: str, asset_id: int, limit: int = 4096) -> str:
    """Lit un petit asset texte de la release privee sans exposer le jeton."""
    url = f"{API}/repos/{PRIVATE_REPO}/releases/assets/{int(asset_id)}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/octet-stream",
            "User-Agent": "miles-updates-console/1.0",
        },
    )
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        response = opener.open(request, timeout=30)
        with response:
            return response.read(limit).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            location = exc.headers.get("Location")
            if not location:
                raise RuntimeError("redirection GitHub sans URL") from exc
            with urllib.request.urlopen(location, timeout=30) as response:
                return response.read(limit).decode("utf-8", "replace")
        raise RuntimeError(f"lecture de l'asset impossible (HTTP {exc.code})") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("telechargement de l'empreinte impossible") from exc


def request_details(token: str, run_id: int, workflow_file: str) -> dict[str, Any]:
    """Retrouve le fichier (ISO ou bundle) et l'empreinte associés à une demande."""
    kind = "iso" if workflow_file == ISO_WORKFLOW_FILE else "bundle"
    tag = "isos" if kind == "iso" else "bundles"
    run = get_run(token, run_id)
    assets = get_release_assets(token, tag)
    ext = ".iso" if kind == "iso" else ".raucb"
    run_dt = _parse_dt(str(run.get("created_at") or ""))
    candidates: list[tuple[datetime.datetime, dict[str, Any]]] = []
    for asset in assets:
        name = str(asset.get("name") or "")
        if not name.endswith(ext) or asset.get("state", "uploaded") != "uploaded":
            continue
        stamped = _parse_dt(str(asset.get("updated_at") or ""))
        if stamped is None:
            stamped = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
        candidates.append((stamped, asset))
    chosen: Optional[dict[str, Any]] = None
    if candidates:
        near = [
            (stamp, asset)
            for stamp, asset in candidates
            if run_dt is None or stamp <= run_dt + datetime.timedelta(seconds=120)
        ]
        if near:
            chosen = max(near, key=lambda item: item[0])[1]
        else:
            chosen = max(candidates, key=lambda item: item[0])[1]
    if chosen is None:
        raise RuntimeError("aucun fichier publié dans le dépôt privé pour cette demande")
    name = str(chosen.get("name") or "")
    size = int(chosen.get("size") or 0)
    sha256 = ""
    checksum_available = False
    checksum_asset = next(
        (a for a in assets if str(a.get("name") or "") == name + ".sha256"), None
    )
    if checksum_asset is not None:
        try:
            text = read_release_asset_text(token, int(checksum_asset["id"])).strip()
            token_hash = text.split()[0].lower() if text else ""
            if SHA_RE.fullmatch(token_hash):
                sha256 = token_hash
                checksum_available = True
        except RuntimeError:
            checksum_available = False
    version = ""
    match = BUNDLE_RE.fullmatch(name)
    if match:
        version = match.group(1)
    elif kind == "iso":
        import re as _re  # noqa: PLC0415

        iso_match = _re.search(r"-ab(\d+)", name)
        if iso_match:
            version = "ab" + iso_match.group(1)
    return {
        "ok": True,
        "run_id": int(run_id),
        "kind": kind,
        "workflow": workflow_file,
        "title": str(run.get("display_title") or run.get("name") or f"Exécution {run_id}")[:160],
        "status": str(run.get("status") or ""),
        "created_at": str(run.get("created_at") or ""),
        "created_text": _fmt_dt(str(run.get("created_at") or "")),
        "html_url": str(run.get("html_url") or ""),
        "asset_id": int(chosen.get("id") or 0),
        "asset_name": name,
        "size": size,
        "size_text": _human_size(size),
        "sha256": sha256,
        "checksum_available": checksum_available,
        "version": version,
        "tag": tag,
    }


def download_release_asset(
    token: str,
    asset_id: int,
    destination: Path,
    *,
    expected_size: int = 0,
    expected_sha256: str = "",
    progress: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[Any] = None,
) -> dict[str, Any]:
    """Télécharge un asset privé sans jamais transmettre le jeton au serveur de stockage."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = f"{API}/repos/{PRIVATE_REPO}/releases/assets/{int(asset_id)}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/octet-stream",
            "User-Agent": "miles-updates-console/1.0",
        },
    )
    opener = urllib.request.build_opener(_NoRedirect())
    direct = None
    location = None
    try:
        direct = opener.open(request, timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            location = exc.headers.get("Location")
        else:
            raise RuntimeError(f"telechargement refuse par GitHub (HTTP {exc.code})") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("GitHub injoignable") from exc
    if location is None and direct is None:
        raise RuntimeError("redirection de telechargement absente")
    stream = direct if direct is not None else urllib.request.urlopen(location, timeout=120)
    total = int(expected_size or 0)
    temp = destination.with_name(destination.name + ".part")
    digest = hashlib.sha256()
    done = 0
    try:
        with stream, temp.open("wb") as handle:
            headers = getattr(stream, "headers", None)
            if not total and headers is not None:
                try:
                    total = int(headers.get("Content-Length") or 0)
                except Exception:  # noqa: BLE001
                    total = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise DownloadCancelled("telechargement annule")
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, max(total, done))
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("telechargement annule")
        if expected_size and done != int(expected_size):
            raise RuntimeError(f"taille inattendue ({done} octets au lieu de {expected_size})")
        actual_sha = digest.hexdigest().lower()
        if expected_sha256 and actual_sha != expected_sha256.lower():
            raise RuntimeError("empreinte SHA-256 incorrecte : fichier supprime")
        os.replace(temp, destination)
        return {
            "path": str(destination),
            "size": done,
            "sha256": actual_sha,
            "sha256_ok": bool(not expected_sha256 or actual_sha == expected_sha256.lower()),
        }
    except Exception:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass
        raise


class ConsoleApp:
    def __init__(self, root: Any) -> None:
        import tkinter as tk

        self.tk = tk
        self.root = root
        self.config = load_config()
        self.pending: list[dict[str, Any]] = []
        self.known_runs: set[int] = set()
        self.selected_run_id: Optional[int] = None
        self._refresh_job: Optional[str] = None
        self._refresh_inflight = False
        self._refresh_again = False
        self._first_refresh = True
        self._row_cards: dict[int, Any] = {}

        self.token_var = tk.StringVar()
        self.file_var = tk.StringVar()
        self.version_var = tk.StringVar()
        self.notes_var = tk.StringVar()

        self.shell = MilesShell(
            root,
            window_title="Miles Updates — publication et approbation",
            app_name="MILES",
            tagline="Updates console",
            width=1140,
            height=760,
            min_width=1020,
            min_height=700,
        )
        self.theme = self.shell.theme
        self._build_shell_views()
        self._apply_connection_status()
        initial_view = "publish" if self.token() else "settings"
        self.shell.show_view(initial_view, animate=False)
        if initial_view == "settings":
            self.root.after(
                500,
                lambda: self.shell.toast(
                    "Bienvenue dans Miles Updates",
                    "Enregistrez votre jeton dans Réglages. Pour approuver une demande, aucun bundle RAUC n’est nécessaire.",
                    "info",
                ),
            )
        self.root.after(350, self.refresh)

    # -- Construction des vues ---------------------------------------------

    def _build_shell_views(self) -> None:
        shell = self.shell
        shell.add_view(
            "publish",
            "Publier",
            "upload",
            "Publier une mise à jour",
            "Proposez un bundle RAUC signé ; pour approuver, ouvrez Approbations (aucun bundle requis).",
            self._build_publish_view,
        )
        shell.add_view(
            "approvals",
            "Approbations",
            "check",
            "Approbations",
            "Validez ou refusez les mises à jour proposées par l’autre fondateur.",
            self._build_approvals_view,
        )
        shell.add_view(
            "settings",
            "Réglages",
            "settings",
            "Réglages",
            "Compte GitHub, stockage privé et sécurité locale du jeton.",
            self._build_settings_view,
        )
        shell.add_view(
            "journal",
            "Journal",
            "log",
            "Journal",
            "Historique des actions de cette session.",
            shell.build_log_view,
        )

    def _build_publish_view(self, frame: Any) -> None:
        tk = self.tk
        theme = self.theme
        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 22))
        outer.grid_columnconfigure(0, weight=5, uniform="pub")
        outer.grid_columnconfigure(1, weight=3, uniform="pub")

        left = RoundedCard(outer, pad=22, radius=18, fill=BG_CARD, outline=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        body = left.body
        body.grid_columnconfigure(0, weight=1)

        head = tk.Frame(body, bg=BG_CARD)
        head.grid(row=0, column=0, sticky="ew")
        head.grid_columnconfigure(0, weight=1)
        tk.Label(
            head, text="Bundle RAUC signé", bg=BG_CARD, fg=TEXT, font=theme.font("card")
        ).grid(row=0, column=0, sticky="w")
        head_sub = tk.Label(
            head,
            text="Fichier .raucb — uniquement pour proposer une mise à jour.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        )
        head_sub.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        autowrap(head_sub)
        make_chip(head, theme, "Stockage privé", fg=ACCENT).grid(row=0, column=1, sticky="e")

        self.dropzone = DropZone(
            body,
            theme,
            title="Déposez le fichier .raucb ici",
            subtitle="ou cliquez pour choisir un fichier (pas un dossier)",
            command=self.pick_file,
            glyph="upload",
            height=148,
        )
        self.dropzone.grid(row=1, column=0, sticky="ew", pady=(16, 12))
        self._register_dropzone(self.dropzone, self._on_bundle_drop)

        form = tk.Frame(body, bg=BG_CARD)
        form.grid(row=2, column=0, sticky="ew")
        form.grid_columnconfigure(1, weight=1)
        tk.Label(
            form, text="Version", bg=BG_CARD, fg=TEXT_DIM, font=theme.font("small_bold")
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.version_entry = NeonEntry(form, theme, self.version_var, width=16)
        self.version_entry.grid(row=1, column=0, sticky="w", padx=(0, 12))
        tk.Label(
            form,
            text="miles-ab-X.Y.Z.raucb",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("mono_small"),
        ).grid(row=1, column=1, sticky="w")
        tk.Label(
            form,
            text="Notes pour l’autre fondateur",
            bg=BG_CARD,
            fg=TEXT_DIM,
            font=theme.font("small_bold"),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 6))
        self.notes_entry = NeonEntry(form, theme, self.notes_var, width=40)
        self.notes_entry.grid(row=3, column=0, columnspan=2, sticky="ew")

        self.publish_button = NeonButton(
            body,
            theme,
            "Envoyer le bundle  →",
            self.publish,
            kind="primary",
            height=46,
        )
        self.publish_button.grid(row=3, column=0, sticky="ew", pady=(18, 0))

        self.publish_progress = NeonProgress(body, height=10, bg=BG_CARD)
        self.publish_progress.grid(row=4, column=0, sticky="ew", pady=(16, 0))

        status_row = tk.Frame(body, bg=BG_CARD)
        status_row.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        self.publish_status = tk.Label(
            status_row,
            text="Prêt à envoyer.",
            bg=BG_CARD,
            fg=TEXT_DIM,
            font=theme.font("small"),
            anchor="w",
            justify="left",
            wraplength=480,
        )
        self.publish_status.pack(side="left", fill="x", expand=True)
        autowrap(self.publish_status)

        right_col = tk.Frame(outer, bg=BG)
        right_col.grid(row=0, column=1, sticky="new")
        circuit = RoundedCard(right_col, pad=20, radius=18, fill=BG_CARD, outline=BORDER)
        circuit.pack(fill="x")
        cbody = circuit.body
        tk.Label(
            cbody, text="Circuit de validation", bg=BG_CARD, fg=TEXT, font=theme.font("card")
        ).pack(anchor="w")
        tk.Label(
            cbody,
            text="Chaque étape est franchie automatiquement.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        ).pack(anchor="w", pady=(2, 0))
        self.timeline = StepTimeline(
            cbody,
            theme,
            [
                ("Dépôt privé", "Le bundle signé reste dans le dépôt privé, jamais public."),
                ("Approbation", "L’autre fondateur valide ou refuse depuis son écran."),
                ("Signature", "Après accord, GitHub Actions signe le manifeste public."),
                ("Box MILES", "Installation dans le slot inactif, redémarrage planifié."),
            ],
            bg=BG_CARD,
        )
        self.timeline.pack(fill="x", pady=(12, 0))

        note = RoundedCard(right_col, pad=14, radius=14, fill="#0a1424", outline="#15263f")
        note.pack(fill="x", pady=(14, 0))
        tk.Label(
            note.body,
            text="Sécurité",
            bg="#0a1424",
            fg=ACCENT,
            font=theme.font("small_bold"),
        ).pack(anchor="w")
        note_text = tk.Label(
            note.body,
            text="Le bundle n’est jamais publié. Seul le manifeste signé l’est, après approbation.",
            bg="#0a1424",
            fg=TEXT_DIM,
            font=theme.font("small"),
        )
        note_text.pack(anchor="w", fill="x", pady=(4, 0))
        autowrap(note_text)

    def _build_approvals_view(self, frame: Any) -> None:
        tk = self.tk
        theme = self.theme
        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 22))

        top = tk.Frame(outer, bg=BG)
        top.pack(fill="x")
        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="x", expand=True)
        self._refresh_dot = tk.Canvas(
            left, width=16, height=16, bg=BG, highlightthickness=0, bd=0
        )
        self._refresh_dot.pack(side="left", padx=(0, 8))
        self._refresh_dot_item = self._refresh_dot.create_oval(4, 4, 12, 12, fill=SUCCESS, outline="")
        self._refresh_dot_ring = self._refresh_dot.create_oval(2, 2, 14, 14, fill="", outline="#134e3f")
        self.refresh_note = tk.Label(
            left,
            text="Actualisation automatique toutes les 15 s",
            bg=BG,
            fg=TEXT_DIM,
            font=theme.font("small"),
        )
        self.refresh_note.pack(side="left")

        refresh_button = NeonButton(
            top,
            theme,
            "Actualiser",
            self.refresh,
            kind="secondary",
            height=36,
            width=128,
            font_role="button_small",
        )
        refresh_button.pack(side="right")

        card = RoundedCard(outer, pad=20, radius=18, fill=BG_CARD, outline=BORDER)
        card.pack(fill="x", pady=(14, 0))
        body = card.body
        head = tk.Frame(body, bg=BG_CARD)
        head.pack(fill="x")
        tk.Label(
            head,
            text="Publications en attente",
            bg=BG_CARD,
            fg=TEXT,
            font=theme.font("card"),
        ).pack(side="left")
        self.pending_count_chip = make_chip(head, theme, "0", fg=ACCENT)
        self.pending_count_chip.pack(side="right")
        tk.Label(
            body,
            text="Les demandes déclenchées par l’autre fondateur apparaissent ici en temps réel.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        ).pack(anchor="w", pady=(4, 0))

        self.approvals_scroll = ScrollArea(body, height=260, bg=BG_CARD)
        self.approvals_scroll.pack(fill="x", pady=(12, 0))
        self.approvals_inner = self.approvals_scroll.inner

        actions = tk.Frame(outer, bg=BG)
        actions.pack(fill="x", pady=(14, 0))
        self.selected_label = tk.Label(
            actions,
            text="Aucune publication sélectionnée",
            bg=BG,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        )
        self.selected_label.pack(side="left")
        self.approve_button = NeonButton(
            actions,
            theme,
            "✓  Approuver",
            lambda: self.decide(True),
            kind="approve",
            height=42,
            width=154,
            font_role="button_small",
        )
        self.approve_button.pack(side="right")
        self.refuse_button = NeonButton(
            actions,
            theme,
            "Refuser",
            lambda: self.decide(False),
            kind="danger",
            height=42,
            width=120,
            font_role="button_small",
        )
        self.refuse_button.pack(side="right", padx=(0, 10))
        self.approve_button.set_enabled(False)
        self.refuse_button.set_enabled(False)
        self._render_approvals()
        self._pulse_refresh_dot()

    def _build_settings_view(self, frame: Any) -> None:
        tk = self.tk
        theme = self.theme
        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 22))
        outer.grid_columnconfigure(0, weight=1, uniform="settings")
        outer.grid_columnconfigure(1, weight=1, uniform="settings")

        token_card = RoundedCard(outer, pad=22, radius=18, fill=BG_CARD, outline=BORDER)
        token_card.grid(row=0, column=0, sticky="new", padx=(0, 16))
        body = token_card.body
        tk.Label(
            body, text="Jeton GitHub", bg=BG_CARD, fg=TEXT, font=theme.font("card")
        ).pack(anchor="w")
        token_desc = tk.Label(
            body,
            text="Jeton personnel fine-grained, chiffré localement avec DPAPI. Il n’est jamais affiché ni journalisé.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        )
        token_desc.pack(anchor="w", fill="x", pady=(4, 14))
        autowrap(token_desc)
        tk.Label(
            body,
            text="Nouveau jeton",
            bg=BG_CARD,
            fg=TEXT_DIM,
            font=theme.font("small_bold"),
        ).pack(anchor="w", pady=(0, 6))
        self.token_entry = NeonEntry(body, theme, self.token_var, show="•", width=38)
        self.token_entry.pack(fill="x")
        tk.Label(
            body,
            text="Laisser vide pour conserver le jeton déjà enregistré.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("tiny"),
        ).pack(anchor="w", pady=(6, 0))
        NeonButton(
            body,
            theme,
            "Enregistrer le jeton",
            self.save_token,
            kind="primary",
            height=42,
            width=196,
            font_role="button_small",
        ).pack(anchor="w", pady=(16, 0))
        self.settings_feedback = tk.Label(
            body,
            text="",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
            anchor="w",
            justify="left",
        )
        self.settings_feedback.pack(anchor="w", fill="x", pady=(8, 0))
        autowrap(self.settings_feedback)

        repos_card = RoundedCard(outer, pad=22, radius=18, fill=BG_CARD, outline=BORDER)
        repos_card.grid(row=0, column=1, sticky="new")
        rbody = repos_card.body
        tk.Label(
            rbody, text="Dépôts & permissions", bg=BG_CARD, fg=TEXT, font=theme.font("card")
        ).pack(anchor="w")
        tk.Label(
            rbody,
            text="Le jeton doit couvrir les deux dépôts suivants.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        ).pack(anchor="w", pady=(4, 14))
        self._info_row(rbody, PUBLIC_REPO, "Actions : lire et écrire · Contents : lire")
        self._info_row(rbody, PRIVATE_REPO, "Contents : lire et écrire")
        tk.Label(
            rbody,
            text="Sécurité",
            bg=BG_CARD,
            fg=ACCENT,
            font=theme.font("small_bold"),
        ).pack(anchor="w", pady=(16, 4))
        security_text = tk.Label(
            rbody,
            text=(
                "• Aucune clé privée de signature dans l’application.\n"
                "• Le bundle reste dans le dépôt privé.\n"
                "• Publication du manifeste uniquement après approbation de l’autre fondateur."
            ),
            bg=BG_CARD,
            fg=TEXT_DIM,
            font=theme.font("small"),
        )
        security_text.pack(anchor="w", fill="x")
        autowrap(security_text)

    def _info_row(self, parent: Any, title: str, description: str) -> None:
        tk = self.tk
        theme = self.theme
        row = tk.Frame(parent, bg="#0a1424", highlightthickness=1, highlightbackground="#162a46")
        row.pack(fill="x", pady=4)
        inner = tk.Frame(row, bg="#0a1424")
        inner.pack(fill="x", padx=12, pady=9)
        tk.Label(
            inner, text=title, bg="#0a1424", fg=TEXT, font=theme.font("mono_small")
        ).pack(anchor="w")
        tk.Label(
            inner, text=description, bg="#0a1424", fg=TEXT_MUTED, font=theme.font("tiny")
        ).pack(anchor="w", pady=(2, 0))

    def _register_dropzone(self, zone: Any, handler: Any) -> None:
        try:
            from tkinterdnd2 import DND_FILES

            zone.drop_target_register(DND_FILES)
            zone.dnd_bind("<<Drop>>", handler)
            zone.dnd_bind("<<DropEnter>>", lambda _e: zone.set_drag(True))
            zone.dnd_bind("<<DropLeave>>", lambda _e: zone.set_drag(False))
        except Exception:  # noqa: BLE001
            pass

    def _on_bundle_drop(self, event: Any) -> None:
        try:
            paths = self.root.tk.splitlist(str(event.data))
        except Exception:  # noqa: BLE001
            paths = []
        self.dropzone.set_drag(False)
        if paths:
            self._select_bundle_path(Path(paths[0]))

    # -- État / connexion ---------------------------------------------------

    def _apply_connection_status(self) -> None:
        token = self.token()
        if token:
            self.shell.set_status("Connecté", "Jeton GitHub actif", "ok")
        else:
            self.shell.set_status("Jeton requis", "Ouvrir Réglages", "warn")
        if hasattr(self, "settings_feedback"):
            if self.config.get("token_enc"):
                self.settings_feedback.configure(
                    text="Jeton enregistré localement (DPAPI).", fg=SUCCESS
                )
            else:
                self.settings_feedback.configure(text="Aucun jeton enregistré.", fg=TEXT_MUTED)

    def _set_publish_status(self, text: str, color: str = TEXT_DIM) -> None:
        if hasattr(self, "publish_status"):
            self.publish_status.configure(text=text, fg=color)

    def _set_refresh_note(self, text: str, color: str = TEXT_DIM) -> None:
        if hasattr(self, "refresh_note"):
            self.refresh_note.configure(text=text, fg=color)

    def _pulse_refresh_dot(self) -> None:
        try:
            self._refresh_dot.itemconfigure(self._refresh_dot_ring, outline="#0f3b32")
            self.root.after(1800, lambda: self._refresh_dot.itemconfigure(self._refresh_dot_ring, outline="#1d6a58"))
            self.root.after(3600, self._pulse_refresh_dot)
        except Exception:  # noqa: BLE001
            pass

    # -- Jeton --------------------------------------------------------------

    def token(self) -> str:
        if self.token_var.get().strip():
            return self.token_var.get().strip()
        enc = str(self.config.get("token_enc") or "")
        if not enc:
            return ""
        try:
            return unprotect(enc)
        except (OSError, ValueError):
            return ""

    def log(self, message: str, level: str = "info") -> None:
        self.shell.log(message, level)

    def save_token(self) -> None:
        token = self.token_var.get().strip()
        if token:
            try:
                self.config["token_enc"] = protect(token)
            except OSError:
                self.log("Chiffrement du jeton impossible (DPAPI indisponible).", "error")
                self.shell.toast("Jeton non enregistré", "DPAPI Windows est indisponible.", "error")
                return
            self.config.setdefault("public_repo", PUBLIC_REPO)
            self.config.setdefault("private_repo", PRIVATE_REPO)
            save_config(self.config)
            self.token_var.set("")
            self.log("Réglages enregistrés : jeton chiffré localement (DPAPI).", "success")
            self.shell.toast("Jeton enregistré", "Chiffré localement avec DPAPI Windows.", "success")
            self._apply_connection_status()
            self.refresh()
            return
        self.config.setdefault("public_repo", PUBLIC_REPO)
        self.config.setdefault("private_repo", PRIVATE_REPO)
        save_config(self.config)
        self.token_var.set("")
        if self.config.get("token_enc"):
            self.log("Jeton déjà enregistré : réglages conservés.", "info")
            self.shell.toast("Réglages enregistrés", "Le jeton existant est conservé.", "info")
        else:
            self.log("Jeton GitHub manquant : saisis un jeton puis Enregistrer.", "warn")
            self.shell.toast("Jeton requis", "Un jeton GitHub fine-grained est nécessaire.", "warn")
        self._apply_connection_status()

    # -- Sélection du bundle ------------------------------------------------

    def _select_bundle_path(self, path: Path) -> None:
        self.file_var.set(str(path))
        match = BUNDLE_RE.match(path.name)
        if match:
            self.version_var.set(match.group(1))
            try:
                size = path.stat().st_size
                meta = f"{_human_size(size)} · version {match.group(1)} détectée"
            except OSError:
                meta = "Fichier introuvable"
            self.dropzone.set_file(path.name, meta, ok=True)
            self._set_publish_status(
                f"Bundle « {path.name} » prêt à être envoyé.", TEXT_DIM
            )
        else:
            self.version_var.set("")
            self.dropzone.set_file(path.name, "Nom attendu : miles-ab-X.Y.Z.raucb", ok=False)
            self.log(
                "Nom de bundle invalide : il doit s’appeler miles-ab-X.Y.Z.raucb.", "warn"
            )
            self._set_publish_status(
                "Nom de fichier invalide : miles-ab-X.Y.Z.raucb est attendu.", DANGER
            )
            self.shell.toast(
                "Nom de fichier invalide", "Le bundle doit s’appeler miles-ab-X.Y.Z.raucb.", "warn"
            )

    def pick_file(self) -> None:
        from tkinter import filedialog

        chosen = filedialog.askopenfilename(
            filetypes=[("Bundle RAUC MILES", "miles-ab-*.raucb"), ("Tous", "*.*")]
        )
        if chosen:
            self._select_bundle_path(Path(chosen))

    # -- Publication --------------------------------------------------------

    def publish(self) -> None:
        token = self.token()
        if not token:
            self.log("Jeton GitHub manquant : enregistre-le d’abord.", "warn")
            self.shell.toast(
                "Jeton requis", "Enregistrez votre jeton GitHub dans Réglages.", "warn"
            )
            self.shell.show_view("settings")
            return
        path = Path(self.file_var.get().strip())
        version = self.version_var.get().strip()
        match = BUNDLE_RE.match(path.name)
        if not path.is_file() or not match or not SEMVER_RE.match(version) or match.group(1) != version:
            self.log(
                "Bundle ou version invalide : le fichier doit s’appeler miles-ab-X.Y.Z.raucb.",
                "warn",
            )
            self.shell.toast(
                "Bundle invalide",
                "Choisissez un fichier miles-ab-X.Y.Z.raucb et vérifiez la version.",
                "warn",
            )
            self._set_publish_status(
                "Bundle ou version invalide : miles-ab-X.Y.Z.raucb est attendu.", DANGER
            )
            return
        self.publish_button.set_enabled(False)
        self.publish_progress.reset()
        self.timeline.set_states(["active", "idle", "idle", "idle"])
        self._set_publish_status("Calcul de l’empreinte SHA-256…", ACCENT)
        notes = self.notes_var.get().strip()

        def progress(kind: str, done: int, total: int) -> None:
            percent = int(done * 100 / max(1, total))
            mapped = int(percent * 0.15) if kind == "sha" else 15 + int(percent * 0.85)
            label = "Empreinte SHA-256" if kind == "sha" else "Envoi au dépôt privé"
            self.shell.post( lambda m=mapped, lab=label, pct=percent: self._on_publish_progress(m, lab, pct))

        def worker() -> None:
            try:
                self.shell.post( lambda: self._set_publish_status("Calcul de l’empreinte SHA-256…", ACCENT))
                sha = sha256_file(path, lambda d, t: progress("sha", d, t))
                size = path.stat().st_size
                self.shell.post( lambda: self._set_publish_status("Vérification du dépôt privé…", ACCENT))
                ensure_private_repo(token)
                release = ensure_release(token)
                self.shell.post( lambda: self._set_publish_status("Envoi du bundle dans le dépôt privé…", ACCENT))
                upload_asset(token, release, path, lambda d, t: progress("upload", d, t))
                self.shell.post( lambda: self.timeline.set_states(["done", "active", "idle", "idle"]))
                self.shell.post( lambda: self._set_publish_status("Demande de publication en cours…", ACCENT))
                request_publication(token, version, path.name, sha, size, notes)
                self.shell.post( lambda: self._publish_done(version))
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:300]
                self.shell.post( lambda m=message: self._publish_failed(m))
            finally:
                self.shell.post( lambda: self.publish_button.set_enabled(True))

        threading.Thread(target=worker, daemon=True).start()

    def _on_publish_progress(self, mapped: int, label: str, percent: int) -> None:
        self.publish_progress.set(mapped)
        self._set_publish_status(f"{label} : {percent} %", ACCENT)

    def _publish_done(self, version: str) -> None:
        self.publish_progress.set(100)
        self.timeline.set_states(["done", "active", "idle", "idle"])
        self._set_publish_status(
            "Demande envoyée — en attente de l’approbation de l’autre fondateur.", SUCCESS
        )
        self.log(
            f"Bundle {version} envoyé ; demande de publication en attente d’approbation (environnement ota-production).",
            "success",
        )
        self.shell.toast(
            "Demande envoyée",
            f"Version {version} — l’autre fondateur doit maintenant approuver.",
            "success",
        )
        self.root.after(500, self.refresh)

    def _publish_failed(self, message: str) -> None:
        self.timeline.set_states(["error", "idle", "idle", "idle"])
        self._set_publish_status("Échec : " + message, DANGER)
        self.log("Échec : " + message, "error")
        self.shell.toast("Envoi impossible", message, "error")

    # -- Approbations -------------------------------------------------------

    def _schedule_refresh(self, delay_ms: int) -> None:
        if self._refresh_job is not None:
            try:
                self.root.after_cancel(self._refresh_job)
            except Exception:  # noqa: BLE001
                pass
        self._refresh_job = self.root.after(delay_ms, self.refresh)

    def refresh(self) -> None:
        if self._refresh_job is not None:
            try:
                self.root.after_cancel(self._refresh_job)
            except Exception:  # noqa: BLE001
                pass
            self._refresh_job = None
        token = self.token()
        if not token:
            self._apply_connection_status()
            self._schedule_refresh(5000)
            return
        if self._refresh_inflight:
            self._refresh_again = True
            return
        self._refresh_inflight = True
        self._schedule_refresh(15000)

        def worker() -> None:
            error: Optional[str] = None
            items: list[dict[str, Any]] = []
            try:
                items = pending_approvals(token)
            except Exception as exc:  # noqa: BLE001
                error = str(exc)[:160]

            def finish() -> None:
                self._refresh_inflight = False
                if error is not None:
                    self._set_refresh_note("Actualisation indisponible — nouvelle tentative dans 15 s", DANGER)
                    if self._refresh_again:
                        self._refresh_again = False
                        self.refresh()
                    return
                self._show_pending(items)
                if self._refresh_again:
                    self._refresh_again = False
                    self.refresh()

            self.shell.post( finish)

        threading.Thread(target=worker, daemon=True).start()

    def _show_pending(self, items: list[dict[str, Any]]) -> None:
        previous = self.known_runs
        current = {int(item["run_id"]) for item in items}
        first = self._first_refresh
        self._first_refresh = False
        new_ones = set() if first else (current - previous)
        self.pending = items
        self.known_runs = current
        if self.selected_run_id is not None and self.selected_run_id not in current:
            self.selected_run_id = None
        self.shell.set_badge("approvals", len(items))
        self._render_approvals()
        self._set_refresh_note(
            f"Synchronisé à {time.strftime('%H:%M:%S')} · actualisation toutes les 15 s", TEXT_MUTED
        )
        if first and items:
            self.shell.toast(
                "Approbation en attente",
                f"{len(items)} publication(s) attendent votre décision.",
                "approval",
            )
        elif new_ones:
            try:
                self.root.bell()
            except Exception:  # noqa: BLE001
                pass
            newest = next((i for i in items if int(i["run_id"]) in new_ones), items[0])
            self.log(f"Nouvelle demande d’approbation : exécution {newest['run_id']}.", "warn")
            self.shell.toast(
                "Nouvelle mise à jour à approuver",
                f"Exécution #{newest['run_id']} — {newest.get('environment', 'ota-production')} en attente.",
                "approval",
            )

    def _format_date(self, raw: str) -> str:
        if not raw:
            return ""
        try:
            import datetime as _dt

            value = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return value.astimezone().strftime("%d/%m/%Y %H:%M")
        except Exception:  # noqa: BLE001
            return raw[:16].replace("T", " ")

    def _clear_frame(self, widget: Any) -> None:
        for child in widget.winfo_children():
            child.destroy()

    def _render_approvals(self) -> None:
        if not hasattr(self, "approvals_inner"):
            return
        tk = self.tk
        theme = self.theme
        self._clear_frame(self.approvals_inner)
        self._row_cards = {}
        self.pending_count_chip.configure(text=str(len(self.pending)))
        if not self.pending:
            empty = tk.Frame(self.approvals_inner, bg=BG_CARD)
            empty.pack(fill="both", expand=True, pady=26)
            ring = tk.Canvas(empty, width=64, height=64, bg=BG_CARD, highlightthickness=0, bd=0)
            ring.pack()
            ring.create_oval(5, 5, 59, 59, fill="#0e1e34", outline="#22446c", width=2)
            ring.create_line(21, 33, 29, 41, fill=ACCENT, width=3, capstyle="round")
            ring.create_line(29, 41, 44, 23, fill=ACCENT, width=3, capstyle="round")
            tk.Label(
                empty,
                text="Tout est à jour",
                bg=BG_CARD,
                fg=TEXT,
                font=theme.font("body_bold"),
            ).pack(pady=(10, 2))
            tk.Label(
                empty,
                text="Aucune mise à jour n’attend votre approbation.",
                bg=BG_CARD,
                fg=TEXT_MUTED,
                font=theme.font("small"),
            ).pack()
            self.selected_run_id = None
            self.selected_label.configure(text="Aucune publication sélectionnée", fg=TEXT_MUTED)
            self.approve_button.set_enabled(False)
            self.refuse_button.set_enabled(False)
            return
        if self.selected_run_id is None:
            self.selected_run_id = int(self.pending[0]["run_id"])
        for item in self.pending:
            run_id = int(item["run_id"])
            selected = run_id == self.selected_run_id
            fill = "#132845" if selected else BG_CARD_2
            outline = ACCENT if selected else BORDER
            card = RoundedCard(
                self.approvals_inner,
                pad=12,
                radius=12,
                fill=fill,
                outline=outline,
                bg=BG_CARD,
            )
            card.pack(fill="x", pady=4)
            body = card.body
            top = tk.Frame(body, bg=fill)
            top.pack(fill="x")
            tk.Label(
                top,
                text=f"Exécution #{run_id}",
                bg=fill,
                fg=TEXT if selected else ACCENT_SOFT,
                font=theme.font("mono_small"),
            ).pack(side="left")
            make_chip(top, theme, str(item.get("environment") or "ota-production"), fg=GOLD).pack(
                side="left", padx=(10, 0)
            )
            date_text = self._format_date(str(item.get("created_at") or ""))
            if date_text:
                tk.Label(
                    top, text=date_text, bg=fill, fg=TEXT_MUTED, font=theme.font("tiny")
                ).pack(side="right")
            title = str(item.get("title") or f"Exécution {run_id}")[:120]
            title_label = tk.Label(
                body,
                text=title,
                bg=fill,
                fg=TEXT,
                font=theme.font("body_bold"),
                anchor="w",
                justify="left",
            )
            title_label.pack(fill="x", pady=(8, 0))
            autowrap(title_label)
            tk.Label(
                body,
                text="En attente de votre approbation ou de votre refus.",
                bg=fill,
                fg=TEXT_DIM,
                font=theme.font("small"),
                anchor="w",
            ).pack(fill="x", pady=(3, 0))
            self._bind_row_click(card, run_id)
            self._row_cards[run_id] = card
        self.selected_label.configure(
            text=f"Exécution #{self.selected_run_id} sélectionnée", fg=TEXT_DIM
        )
        self.approve_button.set_enabled(True)
        self.refuse_button.set_enabled(True)

    def _bind_row_click(self, widget: Any, run_id: int) -> None:
        try:
            widget.configure(cursor="hand2")
        except Exception:  # noqa: BLE001
            pass
        widget.bind("<Button-1>", lambda _e, rid=run_id: self._select_run(rid), add="+")
        for child in widget.winfo_children():
            self._bind_row_click(child, run_id)

    def _select_run(self, run_id: int) -> None:
        if self.selected_run_id != run_id:
            self.selected_run_id = run_id
            self._render_approvals()

    def decide(self, approve: bool) -> None:
        token = self.token()
        if not token:
            self.log("Jeton GitHub manquant : enregistre-le d’abord.", "warn")
            self.shell.toast("Jeton requis", "Enregistrez votre jeton GitHub dans Réglages.", "warn")
            return
        item = next(
            (i for i in self.pending if int(i["run_id"]) == self.selected_run_id), None
        )
        if item is None:
            self.log("Sélectionne une publication en attente.", "warn")
            return
        self.approve_button.set_enabled(False)
        self.refuse_button.set_enabled(False)
        label_action = "Approbation" if approve else "Refus"
        self.log(f"{label_action} de l’exécution {item['run_id']} en cours…", "info")
        run_id = int(item["run_id"])
        environment_id = int(item["environment_id"])

        def worker() -> None:
            failure: Optional[str] = None
            try:
                decide(token, run_id, environment_id, approve)
            except Exception as exc:  # noqa: BLE001
                failure = str(exc)[:300]

            def finish() -> None:
                if failure is not None:
                    self.log("Échec de la décision : " + failure, "error")
                    self.shell.toast("Décision refusée", failure, "error")
                    self._render_approvals()
                else:
                    label = "approuvée" if approve else "refusée"
                    self.log(f"Publication {label} (exécution {run_id}).", "success")
                    self.shell.toast(
                        "Publication " + label,
                        (
                            f"Exécution #{run_id} — le manifeste sera signé après traitement."
                            if approve
                            else f"Exécution #{run_id} — la demande a été refusée."
                        ),
                        "success" if approve else "info",
                    )
                    self.selected_run_id = None
                self.root.after(1500, self.refresh)

            self.shell.post( finish)

        threading.Thread(target=worker, daemon=True).start()

def main() -> int:
    if "--version" in sys.argv:
        print("Miles Updates Console 1.0")
        return 0
    if os.environ.get("MILES_UI", "").strip().lower() != "tk":
        try:
            from miles_web_apps import launch_updates_web

            launch_updates_web()
            return 0
        except Exception as exc:  # noqa: BLE001
            print(
                f"Interface web indisponible, repli Tkinter : {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
    try:
        from tkinterdnd2 import TkinterDnD

        root = TkinterDnD.Tk()
    except Exception:  # noqa: BLE001
        import tkinter as tk

        root = tk.Tk()
    ConsoleApp(root).root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
