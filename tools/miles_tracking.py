"""Suivi local des demandes Miles Updates (persistance + progression GitHub/box).

Ce module est volontairement sans interface ni réseau pour la logique de
persistance et de dérivation d'état. Les appels GitHub et la requête vers la
box sont faits par `miles_web_apps.py` (ou testés séparément).

Le fichier `tracking.json` reste dans `%LOCALAPPDATA%\\MilesUpdates` (à côté
de `config.json`) ; il ne contient aucun jeton.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Optional

import miles_updates_console as updates_mod

TRACKING_PATH = updates_mod.APP_DIR / "tracking.json"
MAX_ENTRIES = 20

# États finaux : plus rien à suivre côté logiciel.
TERMINAL_STATUSES = {"box_installed", "rejected", "failed", "cancelled"}

STATUS_LABELS = {
    "awaiting_approval": "En attente d’approbation",
    "approved": "Approuvée — publication en cours",
    "published": "Manifeste signé et publié",
    "box_waiting": "En attente de la box",
    "box_downloading": "Téléchargement sur la box",
    "box_installing": "Installation sur la box",
    "box_reboot_pending": "Installée — redémarrage planifié",
    "box_installed": "Mise à jour installée",
    "rejected": "Demande refusée",
    "failed": "Échec de la publication",
    "cancelled": "Demande annulée",
}

# Libellés des 4 étapes (index 0..3) selon le type.
STEP_LABELS = {
    "bundle": ["Dépôt privé", "Approbation", "Signature", "Box MILES"],
    "iso": ["Dépôt privé", "Approbation", "Signature", "Publication"],
}


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def format_date(raw: str) -> str:
    if not raw:
        return ""
    try:
        value = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return value.astimezone().strftime("%d/%m/%Y %H:%M")
    except Exception:  # noqa: BLE001
        return str(raw)[:16].replace("T", " ")


def human_size(size: int) -> str:
    value = float(max(0, int(size or 0)))
    for unit in ("o", "Kio", "Mio", "Gio"):
        if value < 1024 or unit == "Gio":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{int(size or 0)} o"


def version_tuple(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for part in str(value or "").strip().split("."):
        try:
            parts.append(int(part))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def load_tracking(path: Optional[Path] = None) -> list[dict[str, Any]]:
    target = Path(path) if path else TRACKING_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(raw, dict):
        raw = raw.get("requests")
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("id"):
            result.append(dict(item))
    return result[:MAX_ENTRIES]


def save_tracking(items: list[dict[str, Any]], path: Optional[Path] = None) -> None:
    target = Path(path) if path else TRACKING_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "requests": items[:MAX_ENTRIES]}
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def new_entry(
    *,
    kind: str,
    name: str,
    version: str,
    sha256: str,
    size: int,
    notes: str,
    run_id: Optional[int] = None,
) -> dict[str, Any]:
    entry_id = uuid.uuid4().hex[:12]
    now_iso = _now_iso()
    status = "awaiting_approval"
    return {
        "id": entry_id,
        "kind": "iso" if kind == "iso" else "bundle",
        "name": name,
        "version": version,
        "sha256": sha256,
        "size": int(size or 0),
        "size_text": human_size(int(size or 0)),
        "notes": notes or "",
        "run_id": int(run_id) if run_id else None,
        "workflow": (
            updates_mod.ISO_WORKFLOW_FILE if kind == "iso" else updates_mod.WORKFLOW_FILE
        ),
        "created_at": now_iso,
        "created_text": format_date(now_iso),
        "updated_at": now_iso,
        "status": status,
        "detail": "En attente de l’approbation de l’autre fondateur.",
        "seen_status": status,
        "run_url": "",
        "box_checked_at": "",
    }


def add_entry(entry: dict[str, Any], path: Optional[Path] = None) -> list[dict[str, Any]]:
    items = load_tracking(path)
    items = [item for item in items if item.get("id") != entry.get("id")]
    items.insert(0, entry)
    items = items[:MAX_ENTRIES]
    save_tracking(items, path)
    return items


def update_entry(
    entry_id: str, changes: dict[str, Any], path: Optional[Path] = None
) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
    items = load_tracking(path)
    updated: Optional[dict[str, Any]] = None
    for index, item in enumerate(items):
        if item.get("id") == entry_id:
            merged = dict(item)
            merged.update(changes)
            merged["updated_at"] = _now_iso()
            items[index] = merged
            updated = merged
            break
    if updated is not None:
        save_tracking(items, path)
    return items, updated


def find_entry(entry_id: str, path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    for item in load_tracking(path):
        if item.get("id") == entry_id:
            return item
    return None


def is_terminal(entry: dict[str, Any]) -> bool:
    status = str(entry.get("status") or "")
    if status in TERMINAL_STATUSES:
        return True
    # Une ISO n'a pas d'étape box : publiée = terminé.
    if entry.get("kind") == "iso" and status == "published":
        return True
    return False


def active_entries(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in items if not is_terminal(item)]


def clear_finished(path: Optional[Path] = None) -> list[dict[str, Any]]:
    items = load_tracking(path)
    kept = [item for item in items if not is_terminal(item)]
    save_tracking(kept, path)
    return kept


def _box_stage(
    entry: dict[str, Any],
    box: Optional[dict[str, Any]],
    *,
    box_configured: bool,
    box_reachable: bool,
) -> tuple[str, str]:
    """Déduit l'étape réelle de la box à partir du statut du contrôleur A/B."""
    version = str(entry.get("version") or "")
    if not box_reachable:
        if not box_configured:
            return (
                "published",
                "En attente de la box — suivi box non configuré (vérifications à 01h/07h/13h/19h, "
                "redémarrage à 03h00).",
            )
        return (
            "published",
            "En attente de la box — box injoignable pour le moment (nouvelle tentative automatique).",
        )
    box = box if isinstance(box, dict) else {}
    installed = str(box.get("installed") or "")
    slot = str(box.get("slot") or "").strip()
    if installed and version_tuple(installed) >= version_tuple(version):
        where = f" (slot {slot})" if slot else ""
        return ("box_installed", f"Version {version} active sur la box{where}.")
    pending = box.get("pending_reboot")
    if isinstance(pending, dict) and str(pending.get("version") or "") == version:
        target_slot = str(pending.get("slot") or "inactif")
        at = ""
        last = box.get("last_result")
        if isinstance(last, dict) and last.get("action") in ("auto", "reboot"):
            at = str(last.get("at") or "")
        when = f" à {at}" if at else " (03h00 par défaut)"
        return (
            "box_reboot_pending",
            f"Installée sur le slot {target_slot} — redémarrage planifié{when}.",
        )
    downloaded = box.get("downloaded")
    if isinstance(downloaded, dict) and str(downloaded.get("version") or "") == version:
        last = box.get("last_result")
        if isinstance(last, dict) and last.get("outcome") == "ready_to_reboot":
            return (
                "box_reboot_pending",
                "Installée sur le slot inactif — redémarrage planifié (03h00 par défaut).",
            )
        return (
            "box_installing",
            "Bundle téléchargé et vérifié — installation sur le slot inactif en cours.",
        )
    available = box.get("available")
    if isinstance(available, dict) and str(available.get("version") or "") == version:
        return (
            "box_downloading",
            "La box a détecté la version " + version + " — téléchargement du bundle en cours.",
        )
    checked = box.get("checked_at")
    extra = ""
    if isinstance(checked, (int, float)) and checked > 0:
        try:
            stamp = dt.datetime.fromtimestamp(float(checked)).strftime("%d/%m %H:%M")
            extra = f" Dernière vérification box : {stamp}."
        except Exception:  # noqa: BLE001
            extra = ""
    return (
        "box_waiting",
        "En attente de la box — vérification automatique à 01h/07h/13h/19h, "
        f"redémarrage à 03h00.{extra}",
    )


def derive_entry(
    entry: dict[str, Any],
    *,
    run_info: Optional[dict[str, Any]] = None,
    pending_ids: Optional[set[int]] = None,
    box: Optional[dict[str, Any]] = None,
    box_configured: bool = False,
    box_reachable: bool = False,
) -> dict[str, Any]:
    """Calcule le nouvel état d'une demande sans le sauvegarder."""
    updated = copy.deepcopy(entry)
    pending = pending_ids or set()
    run_id = entry.get("run_id")
    kind = entry.get("kind") or "bundle"
    version = str(entry.get("version") or "")
    previous = str(entry.get("status") or "awaiting_approval")

    if isinstance(run_id, int) and run_info:
        run_status = str(run_info.get("status") or "")
        conclusion = str(run_info.get("conclusion") or "")
        if run_info.get("html_url"):
            updated["run_url"] = str(run_info["html_url"])
        if run_status == "waiting" or run_id in pending:
            status = "awaiting_approval"
            detail = "En attente de l’approbation de l’autre fondateur."
        elif run_status in ("queued", "requested", "pending"):
            status = "awaiting_approval"
            detail = "Demande enregistrée — en attente de l’approbation de l’autre fondateur."
        elif run_status == "in_progress":
            status = "approved"
            detail = "Approuvée — GitHub Actions signe et publie le manifeste…"
        elif run_status == "completed":
            if conclusion == "success":
                status = "published"
                detail = (
                    "Manifeste signé et publié — l’ISO reste dans le stockage privé."
                    if kind == "iso"
                    else "Manifeste signé et publié."
                )
            elif conclusion in ("failure", "cancelled", "timed_out", "action_required", "stale"):
                status = "rejected"
                detail = (
                    "Demande refusée ou publication échouée (exécution #"
                    + str(run_id)
                    + ")."
                )
            else:
                status = "approved"
                detail = "Publication en cours sur GitHub Actions…"
        else:
            status = previous if previous else "awaiting_approval"
            detail = str(entry.get("detail") or "")
    elif isinstance(run_id, int) and run_id in pending:
        status = "awaiting_approval"
        detail = "En attente de l’approbation de l’autre fondateur."
    elif previous in ("published", "box_waiting", "box_downloading", "box_installing", "box_reboot_pending", "box_installed"):
        status = previous
        detail = str(entry.get("detail") or "")
    elif previous in ("rejected", "failed", "cancelled"):
        status = previous
        detail = str(entry.get("detail") or "")
    else:
        status = previous if previous else "awaiting_approval"
        detail = str(entry.get("detail") or "")

    # Pour un bundle publié (ou en cours de suivi box), préciser l'état box.
    if kind == "bundle" and status in ("published", "box_waiting", "box_downloading", "box_installing", "box_reboot_pending", "box_installed"):
        # Si le run est déjà publié ou en cours box, et qu'on a un état box :
        if box_reachable or box_configured:
            status, detail = _box_stage(
                updated, box, box_configured=box_configured, box_reachable=box_reachable
            )
        elif status == "published":
            status, detail = _box_stage(
                updated, box, box_configured=box_configured, box_reachable=box_reachable
            )

    updated["status"] = status
    updated["detail"] = detail
    if box_reachable and isinstance(box, dict) and box.get("checked_at"):
        try:
            updated["box_checked_at"] = dt.datetime.fromtimestamp(
                float(box["checked_at"])
            ).strftime("%d/%m %H:%M")
        except Exception:  # noqa: BLE001
            pass
    return updated


def step_states(entry: dict[str, Any]) -> list[str]:
    status = str(entry.get("status") or "awaiting_approval")
    kind = entry.get("kind") or "bundle"
    if status == "awaiting_approval":
        return ["done", "active", "idle", "idle"]
    if status == "approved":
        return ["done", "done", "active", "idle"]
    if status == "published":
        if kind == "iso":
            return ["done", "done", "done", "done"]
        return ["done", "done", "done", "active"]
    if status in ("box_waiting", "box_downloading", "box_installing", "box_reboot_pending"):
        return ["done", "done", "done", "active"]
    if status == "box_installed":
        return ["done", "done", "done", "done"]
    if status in ("rejected", "failed", "cancelled"):
        return ["done", "error", "idle", "idle"]
    return ["done", "active", "idle", "idle"]


def format_entry(entry: dict[str, Any]) -> dict[str, Any]:
    status = str(entry.get("status") or "awaiting_approval")
    kind = entry.get("kind") or "bundle"
    return {
        "id": str(entry.get("id") or ""),
        "run_id": entry.get("run_id"),
        "kind": kind,
        "name": str(entry.get("name") or ""),
        "version": str(entry.get("version") or ""),
        "sha256": str(entry.get("sha256") or ""),
        "size": int(entry.get("size") or 0),
        "size_text": str(entry.get("size_text") or human_size(int(entry.get("size") or 0))),
        "notes": str(entry.get("notes") or ""),
        "created_at": str(entry.get("created_at") or ""),
        "created_text": str(entry.get("created_text") or format_date(str(entry.get("created_at") or ""))),
        "updated_at": str(entry.get("updated_at") or ""),
        "status": status,
        "status_label": STATUS_LABELS.get(status, status),
        "detail": str(entry.get("detail") or ""),
        "steps": step_states(entry),
        "step_labels": STEP_LABELS["iso" if kind == "iso" else "bundle"],
        "active": not is_terminal(entry),
        "run_url": str(entry.get("run_url") or ""),
        "box_checked_at": str(entry.get("box_checked_at") or ""),
    }


def format_entries(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [format_entry(item) for item in items]


def needs_notification(entry: dict[str, Any]) -> bool:
    """Vrai si l'état courant n'a pas encore été notifié/vu par l'utilisateur."""
    return str(entry.get("status") or "") != str(entry.get("seen_status") or "")


def notification_payload(entry: dict[str, Any]) -> dict[str, Any]:
    status = str(entry.get("status") or "")
    name = str(entry.get("name") or "Mise à jour")
    version = str(entry.get("version") or "")
    kind = "ISO" if entry.get("kind") == "iso" else "Bundle OTA"
    labels = {
        "awaiting_approval": ("Demande envoyée", f"{kind} {version} — en attente d’approbation."),
        "approved": ("Demande approuvée", f"{kind} {version} — publication en cours."),
        "published": ("Mise à jour publiée", f"{kind} {version} — manifeste signé et publié."),
        "box_waiting": ("En attente de la box", f"{kind} {version} — la box n’a pas encore installé."),
        "box_downloading": ("Téléchargement sur la box", f"{kind} {version} — la box télécharge la mise à jour."),
        "box_installing": ("Installation sur la box", f"{kind} {version} — installation sur le slot inactif."),
        "box_reboot_pending": (
            "Redémarrage planifié",
            f"{kind} {version} — installée sur la box, redémarrage prévu.",
        ),
        "box_installed": ("Mise à jour installée", f"{kind} {version} — active sur la box."),
        "rejected": ("Demande refusée", f"{kind} {version} — demande refusée ou échouée."),
        "failed": ("Échec de la publication", f"{kind} {version} — la publication a échoué."),
    }
    title, message = labels.get(status, ("Mise à jour du suivi", f"{name} — {status}"))
    return {"kind": "approval" if status in ("rejected", "failed") else "success", "title": title, "message": message}


def _send_windows_balloon(title: str, message: str) -> bool:
    """Notification native Windows (bulle NotifyIcon) sans processus externe."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        import threading
        from ctypes import wintypes

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class _NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", _GUID),
                ("hBalloonIcon", wintypes.HICON),
            ]

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32
        user32.LoadIconW.restype = wintypes.HICON
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        hwnd = user32.CreateWindowExW(
            0,
            "STATIC",
            "MilesNotify",
            0,
            0,
            0,
            0,
            0,
            wintypes.HWND(-3),
            None,
            kernel32.GetModuleHandleW(None),
            None,
        )
        if not hwnd:
            return False
        icon = user32.LoadIconW(None, ctypes.cast(32516, wintypes.LPCWSTR))
        data = _NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        data.hWnd = hwnd
        data.uID = 0x4D4C
        data.uFlags = 0x2 | 0x4 | 0x10  # NIF_ICON | NIF_TIP | NIF_INFO
        data.hIcon = icon
        data.szTip = "Miles Updates"
        data.szInfoTitle = str(title or "Miles Updates")[:63]
        data.szInfo = str(message or "")[:255]
        data.dwInfoFlags = 0x1  # NIIF_INFO
        if not shell32.Shell_NotifyIconW(0, ctypes.byref(data)):  # NIM_ADD
            user32.DestroyWindow(hwnd)
            return False

        def cleanup() -> None:
            try:
                time.sleep(6.0)
                shell32.Shell_NotifyIconW(2, ctypes.byref(data))  # NIM_DELETE
                user32.DestroyWindow(hwnd)
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=cleanup, daemon=True).start()
        return True
    except Exception:  # noqa: BLE001
        return False


def send_windows_toast(title: str, message: str) -> bool:
    """Notification Windows native (bulle NotifyIcon, repli toast WinRT)."""
    if os.name != "nt":
        return False
    if _send_windows_balloon(title, message):
        return True
    ps = (
        "$ErrorActionPreference = 'Stop';"
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$texts = $xml.GetElementsByTagName('text');"
        "$texts.Item(0).AppendChild($xml.CreateTextNode($env:MILES_TOAST_TITLE)) > $null;"
        "$texts.Item(1).AppendChild($xml.CreateTextNode($env:MILES_TOAST_MESSAGE)) > $null;"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Miles Updates').Show($toast);"
    )
    env = dict(os.environ)
    env["MILES_TOAST_TITLE"] = str(title or "Miles Updates")[:120]
    env["MILES_TOAST_MESSAGE"] = str(message or "")[:220]
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            timeout=10,
            env=env,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        return result.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def query_box_status(box_url: str, token: str, timeout: float = 5.0) -> dict[str, Any]:
    """Interroge la route Companion `/api/companion/ab-status` (lecture seule)."""
    url = str(box_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("URL de la box manquante")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("URL de la box invalide")
    endpoint = url + "/api/companion/ab-status"
    headers = {"Accept": "application/json", "User-Agent": "miles-updates-tracking/1.0"}
    if token:
        headers["X-Miles-Box-Token"] = token
    request = urllib.request.Request(endpoint, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            data = json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"box HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError("box injoignable") from exc
    if not isinstance(data, dict):
        raise RuntimeError("réponse box invalide")
    return data
