#!/usr/bin/env python3
"""Interfaces pywebview v2 de Miles Updates et Miles ISO Drop.

La logique métier reste dans `miles_updates_console.py` et
`miles_iso_drop.py` (fonctions testées). Cette couche expose une API locale à
l'interface HTML/CSS/JS (`tools/webui/`) via pywebview (WebView2 sur Windows),
avec un repli Tkinter si pywebview n'est pas disponible.

Les événements asynchrones (journal, toasts, progression, approbations, ISO)
sont déposés dans une file lue par l'interface via `poll()`. Les jetons ne
quittent jamais le processus Python après enregistrement (DPAPI).
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
import zipfile
from pathlib import Path
from typing import Any, Optional

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import miles_iso_drop as iso_mod  # noqa: E402
import miles_tracking as tracking_mod  # noqa: E402
import miles_updates_console as updates_mod  # noqa: E402
from miles_fast_upload import CancelToken, CancelledUpload  # noqa: E402

WEBUI_DIR = TOOLS_DIR / "webui"
APP_VERSION = "3.5.6"
#: Apres une approbation, la box est redemarree tout de suite si l'installation
#: se termine dans ce delai ; sinon le redemarrage reste planifie a 03h00.
AUTO_REBOOT_FAST_SECONDS = 120
APP_UPDATE_MANIFEST_URL = (
    "https://github.com/Miles-corp/Milescorp/releases/download/updates/miles-updates-app.json"
)
APP_UPDATE_URL_PREFIX = (
    "https://github.com/Miles-corp/Milescorp/releases/download/updates/"
)
# CREATE_NO_WINDOW uniquement : DETACHED_PROCESS (0x8) fait quitter powershell.exe
# immédiatement sans exécuter le script de mise à jour.
HIDDEN_PROCESS_FLAGS = 0x08000000 if os.name == "nt" else 0


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_update_script(
    *,
    target_pid: int,
    staging: str,
    dest: str,
    python_exe: str,
    launch_script: str,
    log_path: str,
) -> str:
    """Script PowerShell de remplacement des fichiers puis relance automatique."""
    launch_arg = _ps_quote('"' + launch_script + '"')
    return (
        "$ErrorActionPreference = 'Continue'\n"
        f"$targetPid = {int(target_pid)}\n"
        f"$log = {_ps_quote(log_path)}\n"
        f"$staging = {_ps_quote(staging)}\n"
        f"$dest = {_ps_quote(dest)}\n"
        "function Write-Log([string]$msg) {\n"
        "  try { Add-Content -LiteralPath $log -Value ('[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg) -Encoding UTF8 } catch {}\n"
        "}\n"
        "try { Set-Content -LiteralPath $log -Value '' -Encoding UTF8 } catch {}\n"
        'Write-Log "Demarrage maj : pid=$targetPid staging=$staging dest=$dest"\n'
        "try { Wait-Process -Id $targetPid -Timeout 45 -ErrorAction SilentlyContinue } catch {}\n"
        "Start-Sleep -Milliseconds 700\n"
        "$copied = $false\n"
        "for ($i = 0; $i -lt 20; $i++) {\n"
        "  try {\n"
        "    Copy-Item -Path (Join-Path $staging '*') -Destination $dest -Recurse -Force -ErrorAction Stop\n"
        "    $copied = $true\n"
        "    Write-Log ('Copie OK tentative ' + ($i + 1))\n"
        "    break\n"
        "  } catch {\n"
        "    Write-Log ('Copie tentative ' + ($i + 1) + ' echouee : ' + $_.Exception.Message)\n"
        "    Start-Sleep -Milliseconds 500\n"
        "  }\n"
        "}\n"
        "if (-not $copied) { Write-Log 'ECHEC copie'; exit 1 }\n"
        "try {\n"
        f"  Start-Process -FilePath {_ps_quote(python_exe)} -ArgumentList {launch_arg} -WorkingDirectory $dest -ErrorAction Stop\n"
        "  Write-Log 'Relance OK'\n"
        "} catch {\n"
        "  Write-Log ('ECHEC relance : ' + $_.Exception.Message)\n"
        "  exit 1\n"
        "}\n"
    )


def _version_key(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in str(value or "").strip().lstrip("v").split("."):
        try:
            parts.append(int(re.sub(r"[^0-9].*$", "", piece) or "0"))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:4])


def _human_size_update(size: int) -> str:
    value = float(max(0, int(size or 0)))
    for unit in ("o", "Ko", "Mo", "Go"):
        if value < 1024 or unit == "Go":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{int(size or 0)} o"


class _WebApiBase:
    """Base commune : file d'événements thread-safe et contrôles de fenêtre."""

    def __init__(self) -> None:
        self._window: Any = None
        self._events: list[dict[str, Any]] = []
        self._events_lock = threading.Lock()
        self._maximized = False

    def _attach(self, window: Any) -> None:
        self._window = window

    def _emit(self, event_type: str, **payload: Any) -> None:
        with self._events_lock:
            self._events.append({"type": event_type, **payload})

    def _log(self, message: str, level: str = "info") -> None:
        self._emit(
            "log",
            level=level,
            message=message,
            time=time.strftime("%H:%M:%S"),
        )

    def _desktop_notify(self, title: str, message: str) -> None:
        """Notification Windows native (best effort, ne lève jamais)."""
        try:
            tracking_mod.send_windows_toast(title, message)
        except Exception:  # noqa: BLE001
            pass

    def _toast(self, kind: str, title: str, message: str) -> None:
        if kind == "approval" and os.name == "nt":
            try:
                ctypes.windll.user32.MessageBeep(0x40)
            except Exception:  # noqa: BLE001
                pass
        self._emit("toast", kind=kind, title=title, message=message)

    # -- API exposée à JavaScript ------------------------------------------

    def poll(self) -> list[dict[str, Any]]:
        with self._events_lock:
            events = self._events
            self._events = []
        return events

    def window_minimize(self) -> bool:
        try:
            if self._window is not None:
                self._window.minimize()
        except Exception:  # noqa: BLE001
            pass
        return True

    def window_toggle_maximize(self) -> bool:
        try:
            if self._window is not None:
                if self._maximized:
                    self._window.restore()
                else:
                    self._window.maximize()
                self._maximized = not self._maximized
                return self._maximized
        except Exception:  # noqa: BLE001
            pass
        return False

    def window_toggle_fullscreen(self) -> bool:
        try:
            if self._window is not None and hasattr(self._window, "toggle_fullscreen"):
                self._window.toggle_fullscreen()
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def window_close(self) -> bool:
        try:
            if self._window is not None:
                self._window.destroy()
        except Exception:  # noqa: BLE001
            pass
        return True

    def intro_done(self) -> dict[str, Any]:
        """Fin de l'animation d'intro : autorise le redimensionnement/agrandissement."""
        try:
            if self._window is not None:
                try:
                    self._window.resizable = True
                except Exception:  # noqa: BLE001
                    pass
                native = getattr(self._window, "native", None)
                if native is not None:
                    try:
                        native.MaximizeBox = True
                    except Exception:  # noqa: BLE001
                        pass
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True}


class UpdatesWebApi(_WebApiBase):
    def __init__(self) -> None:
        super().__init__()
        self._config = updates_mod.load_config()
        self._pending: list[dict[str, Any]] = []
        self._known_runs: set[int] = set()
        self._first_refresh = True
        self._refresh_inflight = False
        self._publishing = False
        self._deciding = False
        self._checking = False
        self._check_seq = 0
        self._selection: Optional[dict[str, Any]] = None
        self._cancel_token: Optional[CancelToken] = None
        self._can_cancel = False
        self._tracking_refresh_inflight = False
        self._startup_tracking_done = False
        self._details_cache: dict[int, dict[str, Any]] = {}
        self._details_inflight: set[int] = set()
        self._download_busy = False
        self._download_cancel: Optional[threading.Event] = None
        self._downloads: dict[int, dict[str, Any]] = {}
        self._update_busy = False
        self._token_info: dict[str, Any] = {}
        self._token_check_inflight = False
        self._box_status: dict[str, dict[str, Any]] = {}
        self._box_seen: dict[str, str] = {}
        self._boxes_lock = threading.Lock()
        self._boxes_inflight = False

    # -- Jeton / configuration ---------------------------------------------

    def _token(self) -> str:
        encrypted = str(self._config.get("token_enc") or "")
        if not encrypted:
            return ""
        try:
            return updates_mod.unprotect(encrypted)
        except (OSError, ValueError):
            return ""

    def bootstrap(self) -> dict[str, Any]:
        token = self._token()
        has_token = bool(token)
        welcome = None
        if not has_token:
            welcome = {
                "title": "Bienvenue dans Miles Updates",
                "message": (
                    "Enregistrez votre jeton dans Réglages. Déposez ensuite une ISO ou un "
                    "bundle .raucb pour lancer une demande d’approbation."
                ),
            }
        items = tracking_mod.load_tracking()
        active = tracking_mod.active_entries(items)
        formatted = tracking_mod.format_entries(items)
        if not has_token:
            initial_view = "settings"
        elif active:
            initial_view = "suivi"
        else:
            initial_view = "publish"
        return {
            "ok": True,
            "mode": "updates",
            "has_token": has_token,
            "token_saved": bool(self._config.get("token_enc")),
            "public_repo": updates_mod.PUBLIC_REPO,
            "private_repo": updates_mod.PRIVATE_REPO,
            "initial_view": initial_view,
            "welcome": welcome,
            "tracking": formatted,
            "has_active_tracking": bool(active),
            "box_url": str(self._config.get("box_url") or ""),
            "box_token_saved": bool(self._config.get("box_token_enc")),
            "box_configured": bool(
                str(self._config.get("box_url") or "").strip() and self._box_token()
            ),
            "boxes": self._boxes_public(),
            "version": APP_VERSION,
        }

    def check_token(self) -> dict[str, Any]:
        """Vérifie en arrière-plan le compte GitHub et les accès (événement token_info)."""
        token = self._token()
        if not token:
            self._token_info = {}
            self._emit("token_info", ok=False, has_token=False, login="", error="Aucun jeton enregistré.")
            return {"ok": False, "reason": "no_token"}
        if self._token_check_inflight:
            return {"ok": True, "skipped": True}
        self._token_check_inflight = True

        def worker() -> None:
            try:
                diag = updates_mod.token_diagnostics(token)
            except Exception as exc:  # noqa: BLE001
                diag = {
                    "ok": False,
                    "login": "",
                    "public_access": False,
                    "private_access": False,
                    "private_read": False,
                    "iso_release_ok": False,
                    "bundle_release_ok": False,
                    "error": str(exc)[:160],
                }
            finally:
                self._token_check_inflight = False
            payload = dict(diag)
            payload["has_token"] = True
            self._token_info = payload
            self._emit("token_info", **payload)
            if not payload.get("ok"):
                self._log(
                    "Vérification du jeton impossible : " + str(payload.get("error") or "erreur inconnue"),
                    "warn",
                )

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def open_external_url(self, url: Any) -> dict[str, Any]:
        """Ouvre une page GitHub du dépôt dans le navigateur par défaut."""
        text = str(url or "").strip()
        if not text.startswith("https://github.com/Miles-corp/"):
            return {"ok": False, "error": "URL non autorisée."}
        try:
            webbrowser.open(text)
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)[:120]}

    def _box_token(self) -> str:
        encrypted = str(self._config.get("box_token_enc") or "")
        if not encrypted:
            return ""
        try:
            return updates_mod.unprotect(encrypted)
        except (OSError, ValueError):
            return ""

    def save_box_settings(self, url: Any, token: Any) -> dict[str, Any]:
        url_text = str(url or "").strip().rstrip("/")
        token_text = str(token or "").strip()
        if url_text and not (url_text.startswith("http://") or url_text.startswith("https://")):
            return {
                "ok": False,
                "error": "URL invalide : commencez par http:// ou https://",
                "box_url": str(self._config.get("box_url") or ""),
                "box_token_saved": bool(self._config.get("box_token_enc")),
            }
        config = dict(self._config)
        config["box_url"] = url_text
        if token_text:
            try:
                config["box_token_enc"] = updates_mod.protect(token_text)
            except OSError:
                self._log("Chiffrement du jeton box impossible (DPAPI indisponible).", "error")
                self._toast("error", "Jeton box non enregistré", "DPAPI Windows est indisponible.")
                return {
                    "ok": False,
                    "box_url": str(self._config.get("box_url") or ""),
                    "box_token_saved": bool(self._config.get("box_token_enc")),
                }
        updates_mod.save_config(config)
        self._config = config
        self._log("Suivi box enregistré (URL et jeton de lecture chiffré localement).", "success")
        self._toast(
            "success",
            "Suivi box enregistré",
            "L’avancement réel de la box sera interrogé automatiquement." if url_text and self._box_token()
            else "URL enregistrée. Ajoutez le jeton de lecture box pour le suivi réel.",
        )
        return {
            "ok": True,
            "box_url": url_text,
            "box_token_saved": bool(config.get("box_token_enc")),
            "box_configured": bool(url_text and self._box_token()),
        }

    # -- Parc de box (cartes, suivi, actions de contrôle) -------------------

    def _boxes(self) -> list[dict[str, Any]]:
        with self._boxes_lock:
            boxes = self._config.get("boxes")
            if not isinstance(boxes, list):
                boxes = []
                legacy_url = str(self._config.get("box_url") or "").strip().rstrip("/")
                legacy_tok = str(self._config.get("box_token_enc") or "").strip()
                if legacy_url and legacy_tok:
                    boxes.append(
                        {
                            "id": "box-" + uuid.uuid4().hex[:8],
                            "name": "Box MILES",
                            "local_url": legacy_url,
                            "remote_url": "",
                            "status_token_enc": legacy_tok,
                            "control_token_enc": "",
                            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        }
                    )
                self._config["boxes"] = boxes
                if boxes:
                    updates_mod.save_config(self._config)
            return boxes

    @staticmethod
    def _box_secret(box: dict[str, Any], key: str) -> str:
        encrypted = str(box.get(key) or "").strip()
        if not encrypted:
            return ""
        try:
            return updates_mod.unprotect(encrypted)
        except (OSError, ValueError):
            return ""

    def _box_public(self, box: dict[str, Any]) -> dict[str, Any]:
        bid = str(box.get("id") or "")
        cache = self._box_status.get(bid, {})
        return {
            "id": bid,
            "name": str(box.get("name") or "Box MILES"),
            "local_url": str(box.get("local_url") or ""),
            "remote_url": str(box.get("remote_url") or ""),
            "status_token_saved": bool(box.get("status_token_enc")),
            "control_token_saved": bool(box.get("control_token_enc")),
            "online": bool(cache.get("online")),
            "active_url": str(cache.get("active_url") or ""),
            "latency_ms": cache.get("latency_ms"),
            "error": str(cache.get("error") or ""),
            "status": cache.get("status"),
            "checked_at": str(cache.get("checked_at") or ""),
            "created_at": str(box.get("created_at") or ""),
        }

    def _boxes_public(self) -> list[dict[str, Any]]:
        return [self._box_public(box) for box in self._boxes()]

    def check_boxes(self) -> dict[str, Any]:
        """Interroge en arrière-plan chaque box (URL locale puis ngrok)."""
        boxes = self._boxes()
        if not boxes:
            self._emit("boxes", items=[], checked_at=time.strftime("%H:%M:%S"))
            return {"ok": True, "items": []}
        if self._boxes_inflight:
            return {"ok": True, "skipped": True}
        self._boxes_inflight = True

        def worker() -> None:
            cache: dict[str, dict[str, Any]] = {}
            try:
                for box in boxes:
                    bid = str(box.get("id") or "")
                    token = self._box_secret(box, "status_token_enc")
                    urls = [
                        str(u or "").strip().rstrip("/")
                        for u in (box.get("local_url"), box.get("remote_url"))
                        if str(u or "").strip()
                    ]
                    entry: dict[str, Any] = {
                        "online": False,
                        "active_url": "",
                        "latency_ms": None,
                        "error": "",
                        "status": None,
                    }
                    for url in urls:
                        started = time.monotonic()
                        try:
                            if token:
                                status = tracking_mod.query_box_status(url, token, timeout=3.5)
                                entry.update(
                                    {
                                        "online": True,
                                        "active_url": url,
                                        "latency_ms": int((time.monotonic() - started) * 1000),
                                        "status": {
                                            "configured": status.get("configured"),
                                            "installed": status.get("installed"),
                                            "slot": status.get("slot"),
                                            "available": status.get("available"),
                                            "downloaded": status.get("downloaded"),
                                            "pending_reboot": status.get("pending_reboot"),
                                            "checked_at": status.get("checked_at"),
                                            "last_result": status.get("last_result"),
                                        },
                                    }
                                )
                                break
                            request = urllib.request.Request(
                                url + "/healthz",
                                headers={"Accept": "application/json", "User-Agent": "miles-updates-console/1.0"},
                            )
                            with urllib.request.urlopen(request, timeout=3.5) as response:
                                json.loads(response.read(4096).decode("utf-8", "replace"))
                            entry.update(
                                {
                                    "online": True,
                                    "active_url": url,
                                    "latency_ms": int((time.monotonic() - started) * 1000),
                                    "error": "Jeton de suivi manquant : l’état OTA n’est pas lisible.",
                                }
                            )
                            break
                        except Exception as exc:  # noqa: BLE001
                            entry["error"] = str(exc)[:160] or "box injoignable"
                    entry["checked_at"] = time.strftime("%H:%M:%S")
                    cache[bid] = entry
                    if entry.get("online") and isinstance(entry.get("status"), dict):
                        st = entry["status"]
                        available = st.get("available") if isinstance(st.get("available"), dict) else None
                        pending = st.get("pending_reboot") if isinstance(st.get("pending_reboot"), dict) else None
                        last = st.get("last_result") if isinstance(st.get("last_result"), dict) else {}
                        fingerprint = "|".join(
                            [
                                str(st.get("installed") or ""),
                                str((available or {}).get("version") or ""),
                                str((pending or {}).get("version") or ""),
                                str(last.get("outcome") or ""),
                                str(last.get("version") or ""),
                            ]
                        )
                        previous = self._box_seen.get(bid)
                        self._box_seen[bid] = fingerprint
                        if previous != fingerprint:
                            label = str(box.get("name") or "Box MILES")
                            if available and available.get("version"):
                                msg = (
                                    f"{label} : version {available['version']} disponible "
                                    f"(installée : {st.get('installed') or '?'})."
                                )
                                self._desktop_notify("Mise à jour disponible", msg)
                                self._toast("info", "Mise à jour disponible", msg)
                            elif pending and pending.get("version"):
                                msg = f"{label} : version {pending['version']} installée, redémarrage en attente."
                                self._desktop_notify("Redémarrage en attente", msg)
                                self._toast("info", "Redémarrage en attente", msg)
                            elif last.get("outcome") == "updated" and previous is not None:
                                msg = f"{label} : mise à jour {st.get('installed') or last.get('version') or ''} active."
                                self._desktop_notify("Mise à jour installée", msg)
                                self._toast("success", "Mise à jour installée", msg)
            finally:
                self._boxes_inflight = False
            self._box_status = cache
            self._emit(
                "boxes",
                items=self._boxes_public(),
                checked_at=time.strftime("%H:%M:%S"),
            )

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True}

    def list_boxes(self) -> dict[str, Any]:
        return {"ok": True, "items": self._boxes_public()}

    def save_box(
        self,
        name: Any = "",
        local_url: Any = "",
        remote_url: Any = "",
        status_token: Any = "",
        control_token: Any = "",
        box_id: Any = "",
    ) -> dict[str, Any]:
        def clean_url(raw: Any) -> str:
            value = str(raw or "").strip().rstrip("/")
            if value and not (value.startswith("http://") or value.startswith("https://")):
                return "!"
            return value

        local = clean_url(local_url)
        remote = clean_url(remote_url)
        if local == "!" or remote == "!":
            return {"ok": False, "error": "URL invalide : commencez par http:// ou https://."}
        if not local and not remote:
            return {"ok": False, "error": "Indiquez au moins une URL locale ou ngrok."}
        name_text = str(name or "").strip()[:60] or "Box MILES"
        tokens = {"status_token": str(status_token or "").strip(), "control_token": str(control_token or "").strip()}
        encrypted: dict[str, str] = {}
        for key, value in tokens.items():
            if value:
                try:
                    encrypted[key] = updates_mod.protect(value)
                except OSError:
                    self._log("Chiffrement du jeton box impossible (DPAPI indisponible).", "error")
                    return {"ok": False, "error": "DPAPI Windows indisponible."}
        with self._boxes_lock:
            boxes = list(self._config.get("boxes") or [])
            target = next((b for b in boxes if str(b.get("id")) == str(box_id or "")), None) if box_id else None
            if target is None:
                target = {
                    "id": "box-" + uuid.uuid4().hex[:8],
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "status_token_enc": "",
                    "control_token_enc": "",
                }
                boxes.append(target)
            target["name"] = name_text
            target["local_url"] = local
            target["remote_url"] = remote
            if encrypted.get("status_token"):
                target["status_token_enc"] = encrypted["status_token"]
            if encrypted.get("control_token"):
                target["control_token_enc"] = encrypted["control_token"]
            config = dict(self._config)
            config["boxes"] = boxes
            updates_mod.save_config(config)
            self._config = config
        self._log(f"Box enregistrée : {name_text}.", "success")
        self._toast("success", "Box enregistrée", f"{name_text} — jetons chiffrés localement (DPAPI).")
        self.check_boxes()
        return {"ok": True, "items": self._boxes_public(), "id": str(target["id"])}

    def delete_box(self, box_id: Any) -> dict[str, Any]:
        with self._boxes_lock:
            boxes = list(self._config.get("boxes") or [])
            kept = [b for b in boxes if str(b.get("id")) != str(box_id or "")]
            if len(kept) == len(boxes):
                return {"ok": False, "error": "Box introuvable."}
            config = dict(self._config)
            config["boxes"] = kept
            updates_mod.save_config(config)
            self._config = config
        self._box_status.pop(str(box_id or ""), None)
        self._log("Box supprimée du parc.", "info")
        return {"ok": True, "items": self._boxes_public()}

    def open_box(self, box_id: Any, remote: Any = False) -> dict[str, Any]:
        box = next((b for b in self._boxes() if str(b.get("id")) == str(box_id or "")), None)
        if box is None:
            return {"ok": False, "error": "Box introuvable."}
        use_remote = bool(remote)
        url = str(box.get("remote_url") if use_remote else box.get("local_url") or "").strip()
        if not url:
            url = str(box.get("local_url") or box.get("remote_url") or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            return {"ok": False, "error": "URL de la box invalide."}
        try:
            webbrowser.open(url)
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)[:120]}

    def _force_box_update(
        self,
        urls: list[str],
        control_token: str,
        status_token: str,
    ) -> tuple[bool, str, Any]:
        """Installer tout de suite puis redemarrer des que le slot est pret."""
        last_error = ""
        for url in urls:
            base = url.rstrip("/")
            try:
                request = urllib.request.Request(
                    base + "/api/companion/box/action",
                    data=json.dumps({"action": "ota_install"}).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "User-Agent": "miles-updates-console/1.0",
                        "X-Miles-Box-Control": control_token,
                    },
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=30) as response:
                    raw = response.read().decode("utf-8", "replace")
                    data = json.loads(raw) if raw else {}
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    last_error = "Jeton de contrôle refusé par la box."
                elif exc.code == 404:
                    last_error = "Action indisponible sur cette box (Companion 1.2.0 requis)."
                else:
                    last_error = f"Box HTTP {exc.code}"
                continue
            except Exception as exc:  # noqa: BLE001
                last_error = "Box injoignable : " + str(exc)[:120]
                continue
            if not status_token:
                return True, "Installation demandée à la box ; redémarrage planifié à 03h00.", data
            deadline = time.time() + 300
            while time.time() < deadline:
                time.sleep(3)
                try:
                    status_request = urllib.request.Request(
                        base + "/api/companion/ab-status",
                        headers={
                            "Accept": "application/json",
                            "User-Agent": "miles-updates-console/1.0",
                            "X-Miles-Box-Token": status_token,
                        },
                    )
                    with urllib.request.urlopen(status_request, timeout=8) as response:
                        status = json.loads(response.read().decode("utf-8", "replace") or "{}")
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(status, dict):
                    continue
                pending = status.get("pending_reboot")
                last = status.get("last_result") if isinstance(status.get("last_result"), dict) else {}
                if isinstance(pending, dict) and pending.get("version"):
                    version = str(pending.get("version"))
                    try:
                        reboot_request = urllib.request.Request(
                            base + "/api/companion/box/action",
                            data=json.dumps({"action": "reboot"}).encode("utf-8"),
                            headers={
                                "Content-Type": "application/json",
                                "Accept": "application/json",
                                "User-Agent": "miles-updates-console/1.0",
                                "X-Miles-Box-Control": control_token,
                            },
                            method="POST",
                        )
                        with urllib.request.urlopen(reboot_request, timeout=20) as response:
                            response.read()
                    except Exception as exc:  # noqa: BLE001
                        return (
                            True,
                            f"Mise à jour {version} installée ; redémarrage non confirmé ({str(exc)[:80]}).",
                            status,
                        )
                    return True, f"Mise à jour {version} installée ; redémarrage demandé.", status
                outcome = str(last.get("outcome") or "")
                if outcome in ("up_to_date", "updated"):
                    installed = str(status.get("installed") or "")
                    if outcome == "up_to_date":
                        return True, f"Version déjà à jour ({installed}).", status
                    return True, f"Mise à jour {installed} installée.", status
            return True, "Installation en cours sur la box ; le redémarrage reste planifié à 03h00.", None
        return False, last_error or "Box injoignable.", None

    def _maybe_quick_reboot(
        self,
        url: str,
        control_token: str,
        status_token: str,
        version: str,
        box_name: str = "",
    ) -> bool:
        """Redemarrer immediatement si l'installation se termine rapidement."""
        deadline = time.time() + AUTO_REBOOT_FAST_SECONDS
        while time.time() < deadline:
            time.sleep(3)
            try:
                status_request = urllib.request.Request(
                    url + "/api/companion/ab-status",
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "miles-updates-console/1.0",
                        "X-Miles-Box-Token": status_token,
                    },
                )
                with urllib.request.urlopen(status_request, timeout=8) as response:
                    status = json.loads(response.read().decode("utf-8", "replace") or "{}")
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(status, dict):
                continue
            pending = status.get("pending_reboot")
            last = status.get("last_result") if isinstance(status.get("last_result"), dict) else {}
            if isinstance(pending, dict) and pending.get("version"):
                try:
                    reboot_request = urllib.request.Request(
                        url + "/api/companion/box/action",
                        data=json.dumps({"action": "reboot"}).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                            "User-Agent": "miles-updates-console/1.0",
                            "X-Miles-Box-Control": control_token,
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(reboot_request, timeout=20) as response:
                        response.read()
                except Exception:  # noqa: BLE001
                    return False
                label = box_name or url
                self._log(
                    f"Mise à jour {version} rapide : redémarrage immédiat de {label}.",
                    "success",
                )
                self._toast(
                    "success",
                    "Mise à jour rapide",
                    f"{label} : version {version} installée, redémarrage immédiat.",
                )
                self._desktop_notify(
                    "Mise à jour installée",
                    f"{label} : version {version} installée, redémarrage immédiat.",
                )
                return True
            if str(last.get("outcome") or "") in ("up_to_date", "updated"):
                return False
        self._log(
            f"Mise à jour {version} plus longue que {AUTO_REBOOT_FAST_SECONDS} s : "
            "redémarrage laissé à 03h00.",
            "info",
        )
        self._desktop_notify(
            "Mise à jour en attente",
            f"Version {version} installée mais installation plus longue que {AUTO_REBOOT_FAST_SECONDS} s : "
            "redémarrage planifié à 03h00.",
        )
        return False

    def _auto_push_update_to_boxes(self, version: str) -> int:
        """Apres approbation d'un bundle, demander l'installation aux box configurees."""
        pushed = 0
        for box in self._boxes():
            token = self._box_secret(box, "control_token_enc")
            if not token:
                continue
            status_token = self._box_secret(box, "status_token_enc")
            urls = [
                str(u or "").strip().rstrip("/")
                for u in (box.get("local_url"), box.get("remote_url"))
                if str(u or "").strip()
            ]
            for url in urls:
                try:
                    request = urllib.request.Request(
                        url + "/api/companion/box/action",
                        data=json.dumps({"action": "ota_install"}).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                            "User-Agent": "miles-updates-console/1.0",
                            "X-Miles-Box-Control": token,
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(request, timeout=20) as response:
                        response.read()
                    pushed += 1
                    if status_token:
                        threading.Thread(
                            target=self._maybe_quick_reboot,
                            args=(url, token, status_token, version, str(box.get("name") or "")),
                            daemon=True,
                        ).start()
                    break
                except Exception:  # noqa: BLE001
                    continue
        if pushed:
            self._log(f"Mise à jour {version} poussée à {pushed} box.", "success")
            self._toast(
                "info",
                "Mise à jour poussée",
                f"Installation de {version} demandée à {pushed} box. "
                f"Redémarrage immédiat si l'installation prend moins de {AUTO_REBOOT_FAST_SECONDS} s, sinon 03h00.",
            )
            self._desktop_notify(
                "Mise à jour poussée",
                f"Installation de {version} demandée à {pushed} box.",
            )
        return pushed

    def box_action(self, box_id: Any, action: Any, payload: Any = None) -> dict[str, Any]:
        allowed = {
            "ota_check",
            "ota_install",
            "force_update",
            "reboot",
            "rollback",
            "restart_services",
            "tunnel_stop",
            "mission",
        }
        act = str(action or "").strip()
        if act not in allowed:
            return {"ok": False, "error": "Action inconnue."}
        box = next((b for b in self._boxes() if str(b.get("id")) == str(box_id or "")), None)
        if box is None:
            return {"ok": False, "error": "Box introuvable."}
        token = self._box_secret(box, "control_token_enc")
        if not token:
            return {
                "ok": False,
                "error": "Jeton de contrôle requis (Companion 1.2.0) pour piloter cette box.",
            }
        urls = [
            str(u or "").strip().rstrip("/")
            for u in (box.get("local_url"), box.get("remote_url"))
            if str(u or "").strip()
        ]
        body_extra = dict(payload) if isinstance(payload, dict) else {}
        body = json.dumps({"action": act, **body_extra}).encode("utf-8")
        bid = str(box.get("id") or "")

        def worker() -> None:
            if act == "force_update":
                self._toast("info", "Mise à jour forcée", "Installation en cours sur la box…")
                ok_force, message_force, data_force = self._force_box_update(
                    urls, token, self._box_secret(box, "status_token_enc")
                )
                self._log(
                    f"Action box (force_update) : " + ("OK" if ok_force else message_force),
                    "success" if ok_force else "warn",
                )
                self._toast(
                    "success" if ok_force else "warn",
                    "Mise à jour forcée" + ("" if ok_force else " impossible"),
                    message_force,
                )
                self._desktop_notify(
                    "Mise à jour forcée" + ("" if ok_force else " impossible"),
                    message_force,
                )
                self._emit(
                    "box_action_result",
                    ok=ok_force,
                    box_id=bid,
                    action=act,
                    message=message_force,
                    data=data_force,
                )
                self.check_boxes()
                return
            ok = False
            message = ""
            data: Any = None
            for url in urls:
                request = urllib.request.Request(
                    url + "/api/companion/box/action",
                    data=body,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "User-Agent": "miles-updates-console/1.0",
                        "X-Miles-Box-Control": token,
                    },
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(request, timeout=60) as response:
                        raw = response.read().decode("utf-8", "replace")
                        data = json.loads(raw) if raw else {}
                    ok = True
                    server_message = str(data.get("message") or "").strip() if isinstance(data, dict) else ""
                    message = server_message or "Action demandée à la box."
                    break
                except urllib.error.HTTPError as exc:
                    detail = ""
                    try:
                        detail = exc.read().decode("utf-8", "replace")
                    except Exception:  # noqa: BLE001
                        pass
                    if exc.code in (401, 403):
                        message = "Jeton de contrôle refusé par la box."
                    elif exc.code == 404:
                        message = "Action indisponible sur cette box (Companion 1.2.0 requis)."
                    else:
                        message = f"Box HTTP {exc.code} : {detail[:120]}"
                    data = {"http": exc.code}
                except Exception as exc:  # noqa: BLE001
                    message = "Box injoignable : " + str(exc)[:120]
                    data = None
            toast_title = "Action box" + (" envoyée" if ok else " impossible")
            if ok and act == "ota_check" and "déjà à jour" in message.lower():
                toast_title = "Box à jour"
            self._log(f"Action box ({act}) : " + ("OK" if ok else message), "success" if ok else "warn")
            self._toast(
                "success" if ok else "warn",
                toast_title,
                message,
            )
            self._emit(
                "box_action_result",
                ok=ok,
                box_id=bid,
                action=act,
                message=message,
                data=data,
            )
            self.check_boxes()

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True}

    def ranger(self, entry_id: Any) -> dict[str, Any]:
        entry = tracking_mod.find_entry(str(entry_id or ""))
        if entry is None:
            return {"ok": False, "error": "Demande introuvable."}
        items = tracking_mod.load_tracking()
        formatted = tracking_mod.format_entries(items)
        return {
            "ok": True,
            "entry": tracking_mod.format_entry(entry),
            "items": formatted,
            "has_active": bool(tracking_mod.active_entries(items)),
        }

    def clear_finished_tracking(self) -> dict[str, Any]:
        items = tracking_mod.clear_finished()
        formatted = tracking_mod.format_entries(items)
        self._emit(
            "tracking",
            items=formatted,
            has_active=bool(tracking_mod.active_entries(items)),
        )
        return {"ok": True, "items": formatted, "has_active": bool(tracking_mod.active_entries(items))}

    def save_token(self, token: Any) -> dict[str, Any]:
        value = str(token or "").strip()
        if value:
            try:
                encrypted = updates_mod.protect(value)
            except OSError:
                self._log("Chiffrement du jeton impossible (DPAPI indisponible).", "error")
                self._toast("error", "Jeton non enregistré", "DPAPI Windows est indisponible.")
                return {
                    "ok": False,
                    "has_token": bool(self._token()),
                    "token_saved": bool(self._config.get("token_enc")),
                }
            self._config["token_enc"] = encrypted
            self._config.setdefault("public_repo", updates_mod.PUBLIC_REPO)
            self._config.setdefault("private_repo", updates_mod.PRIVATE_REPO)
            updates_mod.save_config(self._config)
            self._first_refresh = True
            self._known_runs = set()
            self._token_info = {}
            self._details_cache.clear()
            self._log("Réglages enregistrés : jeton chiffré localement (DPAPI).", "success")
            self._toast("success", "Jeton enregistré", "Chiffré localement avec DPAPI Windows.")
            return {"ok": True, "saved": True, "has_token": True, "token_saved": True}
        self._config.setdefault("public_repo", updates_mod.PUBLIC_REPO)
        self._config.setdefault("private_repo", updates_mod.PRIVATE_REPO)
        updates_mod.save_config(self._config)
        if self._config.get("token_enc"):
            self._log("Jeton déjà enregistré : réglages conservés.", "info")
            self._toast("info", "Réglages enregistrés", "Le jeton existant est conservé.")
            return {"ok": True, "saved": False, "has_token": True, "token_saved": True}
        self._log("Jeton GitHub manquant : saisis un jeton puis Enregistrer.", "warn")
        self._toast("warn", "Jeton requis", "Un jeton GitHub fine-grained est nécessaire.")
        return {"ok": True, "saved": False, "has_token": False, "token_saved": False}

    # -- Sélection unifiée : bundle .raucb OU ISO .iso ---------------------

    def _clear_selection(self) -> None:
        self._selection = None

    def _accept_file_path(self, path: Path) -> dict[str, Any]:
        if path.is_dir():
            message = "Un dossier n’est pas accepté : déposez une ISO (.iso) ou un bundle miles-ab-X.Y.Z.raucb."
            self._log(message, "warn")
            self._toast("warn", "Dossier refusé", message)
            self._emit(
                "file_selected",
                kind="unknown",
                valid=False,
                name=path.name,
                version="",
                subtitle=message,
                result={"ok": False, "name": path.name, "errors": [message]},
            )
            return {"ok": False}
        suffix = path.suffix.lower()
        if suffix == ".iso":
            return self._start_iso_check(path)
        if suffix == ".raucb":
            return self._select_bundle_path(path)
        if not path.is_file():
            message = "Fichier introuvable : choisissez une ISO (.iso) ou un bundle .raucb existant."
        else:
            message = "Fichier non pris en charge : choisissez une ISO (.iso) ou un bundle miles-ab-X.Y.Z.raucb."
        self._clear_selection()
        self._log(message, "warn")
        self._toast("warn", "Fichier refusé", message)
        self._emit(
            "file_selected",
            kind="unknown",
            valid=False,
            name=path.name,
            version="",
            subtitle=message,
            result={"ok": False, "name": path.name, "errors": [message]},
        )
        return {"ok": False}

    def _select_bundle_path(self, path: Path) -> dict[str, Any]:
        match = updates_mod.BUNDLE_RE.match(path.name)
        if match and path.is_file():
            version = match.group(1)
            try:
                size = path.stat().st_size
                size_text = _human_size(size)
            except OSError:
                size = 0
                size_text = "taille inconnue"
            self._selection = {
                "kind": "bundle",
                "path": str(path),
                "name": path.name,
                "version": version,
                "size": size,
                "size_text": size_text,
                "sha256": "",
            }
            subtitle = f"{size_text} · version {version} détectée"
            result = {
                "ok": True,
                "name": path.name,
                "size_text": size_text,
                "version_text": version,
                "sha256": "",
                "checks": {},
                "errors": [],
                "ab_install": False,
            }
            self._emit(
                "file_selected",
                kind="bundle",
                valid=True,
                name=path.name,
                version=version,
                subtitle=subtitle,
                result=result,
            )
            return {"ok": True}
        if not path.is_file():
            message = "Fichier introuvable : choisissez un fichier .raucb existant."
        else:
            message = "Nom attendu : miles-ab-X.Y.Z.raucb"
        self._clear_selection()
        self._emit(
            "file_selected",
            kind="bundle",
            valid=False,
            name=path.name,
            version="",
            subtitle=message,
            result={"ok": False, "name": path.name, "errors": [message]},
        )
        if path.is_file():
            self._log("Nom de bundle invalide : il doit s’appeler miles-ab-X.Y.Z.raucb.", "warn")
            self._toast(
                "warn",
                "Nom de fichier invalide",
                "Le bundle doit s’appeler miles-ab-X.Y.Z.raucb.",
            )
        else:
            self._log(message, "warn")
            self._toast("warn", "Fichier introuvable", message)
        return {"ok": False}

    def _start_iso_check(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            message = "Fichier introuvable : choisissez une image .iso existante."
            self._clear_selection()
            self._log(message, "warn")
            self._toast("warn", "Fichier introuvable", message)
            self._emit(
                "file_selected",
                kind="iso",
                valid=False,
                name=path.name,
                version="",
                subtitle=message,
                result={"ok": False, "name": path.name, "errors": [message]},
            )
            return {"ok": False}
        self._clear_selection()
        self._check_seq += 1
        seq = self._check_seq
        self._checking = True
        self._emit("file_checking", kind="iso", name=path.name)
        self._log(f"Analyse de l’ISO {path.name}…", "info")

        def worker() -> None:
            try:
                result = iso_mod.inspect_iso(path)
            except OSError:
                result = {
                    "ok": False,
                    "name": path.name,
                    "size": 0,
                    "errors": ["lecture impossible"],
                    "sha256": "",
                    "checks": {},
                }
            if seq != self._check_seq:
                return
            self._checking = False
            ok = bool(result.get("ok"))
            size = int(result.get("size") or 0)
            version = result.get("version") or "inconnue"
            name = str(result.get("name") or "ISO")
            checks = result.get("checks") if isinstance(result.get("checks"), dict) else {}
            errors = [str(err) for err in (result.get("errors") or [])][:6]
            formatted: dict[str, Any] = {
                "ok": ok,
                "name": name,
                "path": str(result.get("path") or path),
                "size": size,
                "size_text": _human_size(size),
                "sha256": str(result.get("sha256") or ""),
                "version": result.get("version"),
                "version_text": version,
                "ab_install": bool(result.get("ab_install")),
                "checks": checks,
                "errors": errors,
            }
            subtitle = (
                f"{formatted['size_text']} · version {version} · contrôles OK"
                if ok
                else "Contrôles refusés — voir le détail ci-dessous"
            )
            if ok:
                self._selection = {
                    "kind": "iso",
                    "path": str(path),
                    "name": name,
                    "version": version,
                    "size": size,
                    "size_text": formatted["size_text"],
                    "sha256": formatted["sha256"],
                }
                self._emit(
                    "file_selected",
                    kind="iso",
                    valid=True,
                    name=name,
                    version=version,
                    subtitle=subtitle,
                    result=formatted,
                )
                self._log(f"ISO vérifiée : {name} (version {version}).", "success")
                self._toast(
                    "success",
                    "ISO vérifiée",
                    f"Version {version} · prête à être envoyée pour approbation.",
                )
            else:
                first_error = errors[0] if errors else "contrôles refusés"
                self._emit(
                    "file_selected",
                    kind="iso",
                    valid=False,
                    name=name,
                    version=version if updates_mod.SEMVER_RE.match(str(version)) else "",
                    subtitle=subtitle,
                    result=formatted,
                )
                self._log(f"ISO refusée : {name} — {first_error}.", "error")
                self._toast("error", "ISO refusée", first_error)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True}

    def choose_file(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        try:
            files = self._window.create_file_dialog(
                10,
                allow_multiple=False,
                file_types=(
                    "Fichiers MILES (*.iso;*.raucb)",
                    "Images ISO MILES (*.iso)",
                    "Bundles RAUC MILES (*.raucb)",
                    "Tous les fichiers (*.*)",
                ),
            )
        except Exception:  # noqa: BLE001
            self._log("Sélection de fichier impossible.", "error")
            self._toast("error", "Sélection impossible", "Impossible d’ouvrir le sélecteur de fichier.")
            return {"ok": False}
        if not files:
            return {"cancelled": True}
        return self._accept_file_path(Path(files[0]))

    def choose_bundle(self) -> dict[str, Any]:
        return self.choose_file()

    def _handle_dropped_path(self, path_text: str) -> dict[str, Any]:
        return self._accept_file_path(Path(path_text))

    # -- Publication / demande d'approbation --------------------------------

    def publish(self, version: Any, notes: Any) -> dict[str, Any]:
        token = self._token()
        if not token:
            self._log("Jeton GitHub manquant : enregistre-le d’abord.", "warn")
            self._toast("warn", "Jeton requis", "Enregistrez votre jeton GitHub dans Réglages.")
            return {"ok": False, "open_view": "settings"}
        if self._publishing:
            self._log("Une publication est déjà en cours.", "warn")
            return {"ok": False}
        selection = self._selection
        path = Path(str(selection.get("path") or "")) if selection else None
        if selection is None or path is None or not path.is_file():
            message = "Aucun fichier valide sélectionné : déposez une ISO (.iso) ou un bundle miles-ab-X.Y.Z.raucb."
            self._log(message, "warn")
            self._toast("warn", "Fichier requis", message)
            self._emit(
                "publish_progress",
                value=0,
                percent=None,
                status={"text": message, "tone": "danger"},
            )
            return {"ok": False}
        notes_text = str(notes or "").strip()
        kind = str(selection.get("kind") or "")
        version_input = str(version or "").strip()
        if kind == "bundle":
            match = updates_mod.BUNDLE_RE.match(path.name)
            version_text = version_input or str(selection.get("version") or "")
            if (
                not match
                or not updates_mod.SEMVER_RE.match(version_text)
                or match.group(1) != version_text
            ):
                self._log(
                    "Bundle ou version invalide : le fichier doit s’appeler miles-ab-X.Y.Z.raucb.",
                    "warn",
                )
                self._toast(
                    "warn",
                    "Bundle invalide",
                    "Choisissez un fichier miles-ab-X.Y.Z.raucb et vérifiez la version.",
                )
                self._emit(
                    "publish_progress",
                    value=0,
                    percent=None,
                    status={
                        "text": "Bundle ou version invalide : miles-ab-X.Y.Z.raucb est attendu.",
                        "tone": "danger",
                    },
                )
                return {"ok": False}
            self._start_bundle_publication(path, version_text, notes_text, token)
            return {"ok": True}
        if kind == "iso":
            version_text = str(selection.get("version") or "")
            if not updates_mod.SEMVER_RE.match(version_text):
                message = "Version système de l’ISO introuvable : publication impossible."
                self._log(message, "warn")
                self._toast("warn", "Version ISO invalide", message)
                self._emit(
                    "publish_progress",
                    value=0,
                    percent=None,
                    status={"text": message, "tone": "danger"},
                )
                return {"ok": False}
            self._start_iso_publication(path, version_text, notes_text, token)
            return {"ok": True}
        self._log("Type de fichier non pris en charge.", "warn")
        return {"ok": False}

    def cancel(self) -> dict[str, Any]:
        if not self._publishing:
            return {"ok": False, "error": "Aucun envoi en cours."}
        if not self._can_cancel or self._cancel_token is None:
            return {"ok": False, "error": "Assemblage en cours : annulation impossible."}
        self._cancel_token.cancel()
        return {"ok": True}

    def _start_bundle_publication(self, path: Path, version_text: str, notes_text: str, token: str) -> None:
        self._publishing = True
        cancel_token = CancelToken()
        self._cancel_token = cancel_token
        self._can_cancel = True
        self._emit("publish_busy", busy=True)
        self._emit("timeline", states=["active", "idle", "idle", "idle"])
        self._emit(
            "publish_progress",
            value=0,
            percent=0,
            status={"text": "Calcul de l’empreinte SHA-256…", "tone": "accent"},
        )

        def worker() -> None:
            try:
                def progress(kind: str, done: int, total: int) -> None:
                    percent = int(done * 100 / max(1, total))
                    # Barre : 0-15 % empreinte, 16-84 % envoi, 85-90 % assemblage.
                    mapped = int(percent * 0.15) if kind == "sha" else 15 + int(percent * 0.69)
                    label = "Empreinte SHA-256" if kind == "sha" else "Envoi au dépôt privé"
                    self._emit(
                        "publish_progress",
                        value=mapped,
                        percent=mapped,
                        status={"text": f"{label} : {percent} %", "tone": "accent"},
                    )

                self._emit(
                    "publish_progress",
                    value=0,
                    percent=0,
                    status={"text": "Calcul de l’empreinte SHA-256…", "tone": "accent"},
                )

                def on_hash(done: int, total: int) -> None:
                    cancel_token.raise_if_cancelled()
                    progress("sha", done, total)

                sha = updates_mod.sha256_file(path, on_hash)
                size = path.stat().st_size
                cancel_token.raise_if_cancelled()
                self._emit(
                    "publish_progress",
                    value=15,
                    percent=15,
                    status={"text": "Vérification du dépôt privé…", "tone": "accent"},
                )
                updates_mod.ensure_private_repo(token)
                release = updates_mod.ensure_release(token)
                cancel_token.raise_if_cancelled()
                self._emit(
                    "publish_progress",
                    value=16,
                    percent=16,
                    status={"text": "Envoi du bundle dans le dépôt privé…", "tone": "accent"},
                )

                def phase(value: str) -> None:
                    self._can_cancel = value == "uploading"
                    if value == "assembling":
                        self._emit(
                            "publish_progress",
                            value=86,
                            percent=86,
                            status={
                                "text": "Assemblage et vérification SHA-256 sur GitHub…",
                                "tone": "accent",
                            },
                        )
                        self._log("Parties envoyées : assemblage et vérification sur GitHub…", "info")
                    elif value == "done":
                        self._emit(
                            "publish_progress",
                            value=90,
                            percent=90,
                            status={"text": "Fichier final vérifié sur GitHub.", "tone": "accent"},
                        )

                updates_mod.upload_asset(
                    token,
                    release,
                    path,
                    lambda d, t: progress("upload", d, t),
                    cancel_token=cancel_token,
                    sha256=sha,
                    phase_callback=phase,
                )
                self._can_cancel = False
                cancel_token.raise_if_cancelled()
                self._emit("timeline", states=["done", "active", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=92,
                    percent=92,
                    status={"text": "Demande de publication en cours…", "tone": "accent"},
                )
                run_id = updates_mod.request_publication(
                    token, version_text, path.name, sha, size, notes_text
                )
                entry = tracking_mod.new_entry(
                    kind="bundle",
                    name=path.name,
                    version=version_text,
                    sha256=sha,
                    size=size,
                    notes=notes_text,
                    run_id=run_id if isinstance(run_id, int) else None,
                )
                formatted_entry = tracking_mod.format_entry(entry)
                try:
                    items = tracking_mod.add_entry(entry)
                    formatted = tracking_mod.format_entries(items)
                    has_active = bool(tracking_mod.active_entries(items))
                except OSError as exc:
                    self._log("Suivi local non enregistré : " + str(exc)[:120], "warn")
                    formatted = [formatted_entry]
                    has_active = True
                self._emit(
                    "publish_success",
                    request=formatted_entry,
                    items=formatted,
                    has_active=has_active,
                )
                self._emit("tracking", items=formatted, has_active=has_active)
                self._emit("timeline", states=["done", "active", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=100,
                    percent=100,
                    status={
                        "text": "Demande envoyée — en attente de l’approbation de l’autre fondateur.",
                        "tone": "success",
                    },
                )
                self._log(
                    f"Bundle {version_text} envoyé ; demande de publication en attente d’approbation "
                    "(environnement ota-production).",
                    "success",
                )
                self._toast(
                    "success",
                    "Demande envoyée",
                    f"Bundle {version_text} — l’autre fondateur doit maintenant approuver.",
                )
                threading.Timer(0.7, self.refresh_pending).start()
                threading.Timer(1.2, self.refresh_tracking).start()
            except CancelledUpload:
                self._emit("timeline", states=["idle", "idle", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=0,
                    percent=None,
                    status={"text": "Envoi annulé.", "tone": "warn"},
                )
                self._log("Envoi annulé par l’utilisateur.", "warn")
                self._toast("info", "Envoi annulé", "Le transfert a été interrompu.")
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:300]
                self._emit("timeline", states=["error", "idle", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=0,
                    percent=None,
                    status={"text": "Échec : " + message, "tone": "danger"},
                )
                self._log("Échec : " + message, "error")
                self._toast("error", "Envoi impossible", message)
            finally:
                self._publishing = False
                self._can_cancel = False
                self._cancel_token = None
                self._emit("publish_busy", busy=False)

        threading.Thread(target=worker, daemon=True).start()

    def _start_iso_publication(self, path: Path, version_text: str, notes_text: str, token: str) -> None:
        selection = self._selection or {}
        sha = str(selection.get("sha256") or "")
        size = int(selection.get("size") or 0)
        repo = str(self._config.get("repo") or iso_mod.DEFAULT_REPO)
        self._publishing = True
        cancel_token = CancelToken()
        self._cancel_token = cancel_token
        self._can_cancel = True
        self._emit("publish_busy", busy=True)
        self._emit("timeline", states=["active", "idle", "idle", "idle"])
        self._emit(
            "publish_progress",
            value=0,
            percent=0,
            status={"text": "Envoi de l’ISO dans le dépôt privé…", "tone": "accent"},
        )

        def worker() -> None:
            try:
                def progress(kind: str, done: int, total: int) -> None:
                    percent = int(done * 100 / max(1, total))
                    mapped = int(percent * 0.82)
                    label = "Envoi ISO" if kind == "iso" else "Empreinte"
                    self._emit(
                        "publish_progress",
                        value=mapped,
                        percent=mapped,
                        status={"text": f"{label} : {percent} %", "tone": "accent"},
                    )

                def phase(value: str) -> None:
                    self._can_cancel = value == "uploading"
                    if value == "assembling":
                        self._emit(
                            "publish_progress",
                            value=84,
                            percent=84,
                            status={
                                "text": "Assemblage et vérification SHA-256 sur GitHub…",
                                "tone": "accent",
                            },
                        )
                        self._log("Parties ISO envoyées : assemblage et vérification sur GitHub…", "info")
                    elif value == "done":
                        self._emit(
                            "publish_progress",
                            value=90,
                            percent=90,
                            status={"text": "ISO finale vérifiée sur GitHub.", "tone": "accent"},
                        )

                iso_mod.publish_iso(
                    path,
                    sha,
                    repo,
                    token,
                    progress,
                    cancel_token=cancel_token,
                    phase_callback=phase,
                )
                self._can_cancel = False
                cancel_token.raise_if_cancelled()
                self._emit("timeline", states=["done", "active", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=92,
                    percent=92,
                    status={"text": "Demande d’approbation en cours…", "tone": "accent"},
                )
                iso_size = max(size, path.stat().st_size)
                run_id = updates_mod.request_iso_publication(
                    token, version_text, path.name, sha, iso_size, notes_text
                )
                entry = tracking_mod.new_entry(
                    kind="iso",
                    name=path.name,
                    version=version_text,
                    sha256=sha,
                    size=iso_size,
                    notes=notes_text,
                    run_id=run_id if isinstance(run_id, int) else None,
                )
                formatted_entry = tracking_mod.format_entry(entry)
                try:
                    items = tracking_mod.add_entry(entry)
                    formatted = tracking_mod.format_entries(items)
                    has_active = bool(tracking_mod.active_entries(items))
                except OSError as exc:
                    self._log("Suivi local non enregistré : " + str(exc)[:120], "warn")
                    formatted = [formatted_entry]
                    has_active = True
                self._emit(
                    "publish_success",
                    request=formatted_entry,
                    items=formatted,
                    has_active=has_active,
                )
                self._emit("tracking", items=formatted, has_active=has_active)
                self._emit("timeline", states=["done", "active", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=100,
                    percent=100,
                    status={
                        "text": "Demande envoyée — en attente de l’approbation de l’autre fondateur.",
                        "tone": "success",
                    },
                )
                self._log(
                    f"ISO {version_text} ({path.name}) envoyée dans le dépôt privé ; demande de "
                    "publication en attente d’approbation (environnement ota-production).",
                    "success",
                )
                self._toast(
                    "success",
                    "Demande envoyée",
                    f"ISO {version_text} — l’autre fondateur doit maintenant approuver.",
                )
                threading.Timer(0.7, self.refresh_pending).start()
                threading.Timer(1.2, self.refresh_tracking).start()
            except CancelledUpload:
                self._emit("timeline", states=["idle", "idle", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=0,
                    percent=None,
                    status={"text": "Envoi annulé.", "tone": "warn"},
                )
                self._log("Envoi annulé par l’utilisateur.", "warn")
                self._toast("info", "Envoi annulé", "Le transfert a été interrompu.")
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:300]
                self._emit("timeline", states=["error", "idle", "idle", "idle"])
                self._emit(
                    "publish_progress",
                    value=0,
                    percent=None,
                    status={"text": "Échec : " + message, "tone": "danger"},
                )
                self._log("Échec : " + message, "error")
                self._toast("error", "Envoi impossible", message)
            finally:
                self._publishing = False
                self._can_cancel = False
                self._cancel_token = None
                self._emit("publish_busy", busy=False)

        threading.Thread(target=worker, daemon=True).start()

    # -- Approbations -------------------------------------------------------

    @staticmethod
    def _format_date(raw: str) -> str:
        if not raw:
            return ""
        try:
            import datetime as dt

            value = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return value.astimezone().strftime("%d/%m/%Y %H:%M")
        except Exception:  # noqa: BLE001
            return raw[:16].replace("T", " ")

    def refresh_tracking(self) -> dict[str, Any]:
        """Met à jour l'avancement GitHub + box des demandes rangées dans Suivi."""
        token = self._token()
        items = tracking_mod.load_tracking()
        if not tracking_mod.active_entries(items):
            self._startup_tracking_done = True
            return {"ok": True, "skipped": True}
        if not token:
            return {"ok": False, "reason": "no_token"}
        if self._tracking_refresh_inflight:
            return {"ok": True, "skipped": True}
        self._tracking_refresh_inflight = True
        box_url = str(self._config.get("box_url") or "").strip()
        box_token = self._box_token()
        box_configured = bool(box_url and box_token)

        def _run() -> None:
            box: Optional[dict[str, Any]] = None
            reachable = False
            if box_configured:
                try:
                    box = tracking_mod.query_box_status(box_url, box_token)
                    reachable = True
                except Exception:  # noqa: BLE001
                    reachable = False
            current_items = tracking_mod.load_tracking()
            notifications: list[dict[str, Any]] = []
            changed = False
            for index, entry in enumerate(current_items):
                if tracking_mod.is_terminal(entry):
                    continue
                updated = dict(entry)
                workflow = str(
                    updated.get("workflow")
                    or (
                        updates_mod.ISO_WORKFLOW_FILE
                        if updated.get("kind") == "iso"
                        else updates_mod.WORKFLOW_FILE
                    )
                )
                if not isinstance(updated.get("run_id"), int):
                    try:
                        import datetime as dt

                        created_raw = str(updated.get("created_at") or "")
                        created_epoch = (
                            dt.datetime.fromisoformat(created_raw.replace("Z", "+00:00")).timestamp()
                            if created_raw
                            else 0.0
                        )
                    except Exception:  # noqa: BLE001
                        created_epoch = 0.0
                    try:
                        found = updates_mod.find_run_for_entry(
                            token,
                            workflow,
                            str(updated.get("version") or ""),
                            str(updated.get("name") or ""),
                            created_epoch,
                        )
                    except Exception:  # noqa: BLE001
                        found = None
                    if isinstance(found, int):
                        updated["run_id"] = found
                run_info: Optional[dict[str, Any]] = None
                if isinstance(updated.get("run_id"), int):
                    try:
                        run_info = updates_mod.get_run(token, int(updated["run_id"]))
                    except Exception:  # noqa: BLE001
                        run_info = None
                derived = tracking_mod.derive_entry(
                    updated,
                    run_info=run_info,
                    pending_ids=set(),
                    box=box,
                    box_configured=box_configured,
                    box_reachable=reachable,
                )
                derived["workflow"] = workflow
                if (
                    derived.get("kind") == "bundle"
                    and str(derived.get("status") or "") in ("published", "box_waiting")
                ):
                    pushed_version = str(updated.get("auto_pushed_version") or "")
                    if pushed_version != str(derived.get("version") or ""):
                        pushed = self._auto_push_update_to_boxes(str(derived.get("version") or ""))
                        if pushed:
                            derived["auto_pushed_version"] = str(derived.get("version") or "")
                            derived["auto_pushed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                            changed = True
                old_status = str(entry.get("status") or "")
                old_detail = str(entry.get("detail") or "")
                if (
                    str(derived.get("status") or "") != old_status
                    or str(derived.get("detail") or "") != old_detail
                    or updated.get("run_id") != entry.get("run_id")
                    or str(derived.get("run_url") or "") != str(entry.get("run_url") or "")
                    or str(derived.get("box_checked_at") or "") != str(entry.get("box_checked_at") or "")
                ):
                    changed = True
                    new_status = str(derived.get("status") or old_status)
                    if new_status != str(entry.get("seen_status") or ""):
                        notification = tracking_mod.notification_payload(derived)
                        notifications.append(notification)
                        derived["seen_status"] = new_status
                    import datetime as dt

                    derived["updated_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
                    current_items[index] = derived
            if changed:
                try:
                    tracking_mod.save_tracking(current_items)
                except OSError:
                    pass
            self._startup_tracking_done = True
            formatted = tracking_mod.format_entries(current_items)
            has_active = bool(tracking_mod.active_entries(current_items))
            self._emit("tracking", items=formatted, has_active=has_active)
            for notification in notifications:
                self._emit(
                    "notification",
                    kind=notification.get("kind", "info"),
                    title=notification.get("title", "Miles Updates"),
                    message=notification.get("message", ""),
                )
                self._log(
                    f"{notification.get('title', 'Suivi')} — {notification.get('message', '')}",
                    "success" if notification.get("kind") == "success" else "warn",
                )
                tracking_mod.send_windows_toast(
                    str(notification.get("title") or "Miles Updates"),
                    str(notification.get("message") or ""),
                )

        def worker() -> None:
            try:
                _run()
            except Exception as exc:  # noqa: BLE001
                self._log("Suivi : actualisation impossible (" + str(exc)[:120] + ").", "warn")
            finally:
                self._tracking_refresh_inflight = False

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    # -- Détails, téléchargement et sandbox d'une demande -------------------

    def _pending_item(self, run_id: Any) -> Optional[dict[str, Any]]:
        try:
            rid = int(run_id)
        except (TypeError, ValueError):
            return None
        return next((item for item in self._pending if int(item["run_id"]) == rid), None)

    def fetch_request_details(self, run_id: Any, workflow: Any = None) -> dict[str, Any]:
        token = self._token()
        if not token:
            self._toast("warn", "Jeton requis", "Enregistrez votre jeton GitHub dans Réglages.")
            return {"ok": False, "open_view": "settings"}
        item = self._pending_item(run_id) or {}
        try:
            rid = int(run_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Demande invalide."}
        wf = str(workflow or item.get("workflow") or updates_mod.WORKFLOW_FILE)
        if rid in self._details_inflight:
            return {"ok": True, "skipped": True}
        self._details_inflight.add(rid)

        def worker() -> None:
            try:
                details = updates_mod.request_details(token, rid, wf)
                self._details_cache[rid] = details
                self._emit("approval_details", **details)
            except Exception as exc:  # noqa: BLE001
                self._emit("approval_details_error", run_id=rid, message=str(exc)[:260])
            finally:
                self._details_inflight.discard(rid)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    @staticmethod
    def _find_defender() -> Optional[str]:
        candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Windows Defender"
            / "MpCmdRun.exe",
        ]
        platform_root = Path(
            os.environ.get("ProgramData", r"C:\ProgramData")
        ) / "Microsoft" / "Windows Defender" / "Platform"
        try:
            if platform_root.is_dir():
                versions = sorted(
                    [p for p in platform_root.iterdir() if p.is_dir()],
                    key=lambda p: p.name,
                    reverse=True,
                )
                for version in versions[:3]:
                    candidates.append(version / "MpCmdRun.exe")
        except OSError:
            pass
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return None

    def download_request(
        self, run_id: Any, workflow: Any = None, sandbox: Any = False
    ) -> dict[str, Any]:
        token = self._token()
        if not token:
            self._toast("warn", "Jeton requis", "Enregistrez votre jeton GitHub dans Réglages.")
            return {"ok": False, "open_view": "settings"}
        try:
            rid = int(run_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Demande invalide."}
        if self._download_busy:
            return {"ok": False, "error": "Un téléchargement est déjà en cours."}
        item = self._pending_item(rid) or {}
        wf = str(workflow or item.get("workflow") or updates_mod.WORKFLOW_FILE)
        use_sandbox = bool(sandbox)
        self._download_busy = True
        cancel_event = threading.Event()
        self._download_cancel = cancel_event
        self._emit("download_busy", busy=True, run_id=rid, sandbox=use_sandbox)

        def emit_progress(value: int, text: str, percent: Optional[int] = None, tone: str = "accent") -> None:
            self._emit(
                "download_progress",
                run_id=rid,
                value=int(value),
                percent=(int(value) if percent is None else percent),
                status={"text": text, "tone": tone},
            )

        def worker() -> None:
            try:
                details = self._details_cache.get(rid)
                if not details or not details.get("asset_id"):
                    details = updates_mod.request_details(token, rid, wf)
                    self._details_cache[rid] = details
                    self._emit("approval_details", **details)
                asset_name = str(details.get("asset_name") or "")
                if not re.fullmatch(r"[A-Za-z0-9_.+-]+", asset_name):
                    raise RuntimeError("nom de fichier refuse")
                asset_id = int(details["asset_id"])
                size = int(details.get("size") or 0)
                sha_expected = str(details.get("sha256") or "")
                if not sha_expected:
                    self._emit(
                        "download_info",
                        run_id=rid,
                        message="Empreinte SHA-256 absente du dépôt privé : vérification limitée à la taille.",
                    )
                if use_sandbox:
                    folder = (
                        updates_mod.APP_DIR
                        / "sandbox"
                        / f"demande-{rid}-{time.strftime('%Y%m%d-%H%M%S')}"
                    )
                    dest = folder / asset_name
                else:
                    base = (
                        Path(os.environ.get("USERPROFILE") or str(Path.home()))
                        / "Downloads"
                        / "Miles Updates"
                    )
                    dest = base / asset_name
                dest.parent.mkdir(parents=True, exist_ok=True)
                emit_progress(0, f"Téléchargement de {asset_name}…", 0)
                self._log(
                    f"Téléchargement de {asset_name} ({details.get('size_text', '')})"
                    + (" dans une sandbox isolée…" if use_sandbox else "…"),
                    "info",
                )

                def on_progress(done: int, total: int) -> None:
                    ratio = int(done * 100 / max(1, total))
                    mapped = int(ratio * 0.80)
                    emit_progress(
                        mapped,
                        f"Téléchargement : {ratio} % ({_human_size(done)} / {_human_size(total)})",
                        mapped,
                    )

                outcome = updates_mod.download_release_asset(
                    token,
                    asset_id,
                    dest,
                    expected_size=size,
                    expected_sha256=sha_expected,
                    progress=on_progress,
                    cancel_event=cancel_event,
                )
                emit_progress(84, "Fichier téléchargé — vérification de l’empreinte…", 84)
                sha_ok = bool(outcome.get("sha256_ok"))
                defender_status = "non_effectue"
                sandbox_launched = False
                notes: list[str] = []
                if use_sandbox:
                    readme = dest.parent / "LISEZ-MOI-SANDBOX.txt"
                    readme.write_text(
                        "Dossier sandbox MILES Updates\n"
                        f"Demande : #{rid}\n"
                        f"Fichier : {asset_name}\n"
                        f"SHA-256 : {outcome.get('sha256', '')}\n"
                        "Ce fichier n'a PAS ete execute ni monte automatiquement.\n"
                        "Windows Sandbox (si disponible) ouvre ce dossier en lecture seule.\n",
                        encoding="utf-8",
                    )
                    defender = self._find_defender()
                    if defender:
                        emit_progress(90, "Analyse Windows Defender en cours…", 90)
                        try:
                            scan = subprocess.run(
                                [
                                    defender,
                                    "-Scan",
                                    "-ScanType",
                                    "3",
                                    "-File",
                                    str(dest),
                                    "-DisableRemediation",
                                ],
                                capture_output=True,
                                text=True,
                                timeout=240,
                            )
                            rc = scan.returncode
                            if rc == 0:
                                defender_status = "propre"
                            elif rc == 2:
                                defender_status = "menace"
                            else:
                                defender_status = f"indetermine (code {rc})"
                        except Exception:  # noqa: BLE001
                            defender_status = "indisponible"
                    else:
                        defender_status = "indisponible"
                    if defender_status == "menace":
                        try:
                            dest.unlink()
                        except OSError:
                            pass
                        notes.append(
                            "Menace détectée par Windows Defender : le fichier a été supprimé, ne l’ouvrez pas."
                        )
                    else:
                        notes.append(
                            "Téléchargé dans un dossier isolé, jamais exécuté automatiquement."
                        )
                        notes.append(
                            "Windows Defender : "
                            + ("aucune menace detectee." if defender_status == "propre" else defender_status + ".")
                        )
                        wsb_exe = (
                            Path(os.environ.get("SystemRoot", r"C:\Windows"))
                            / "System32"
                            / "WindowsSandbox.exe"
                        )
                        if wsb_exe.is_file():
                            wsb = dest.parent / "inspecter-en-sandbox.wsb"
                            wsb.write_text(
                                "<Configuration>\n"
                                "  <Networking>Disable</Networking>\n"
                                "  <MappedFolders>\n"
                                "    <MappedFolder>\n"
                                f"      <HostFolder>{dest.parent}</HostFolder>\n"
                                "      <SandboxFolder>C:\\MilesSandbox</SandboxFolder>\n"
                                "      <ReadOnly>true</ReadOnly>\n"
                                "    </MappedFolder>\n"
                                "  </MappedFolders>\n"
                                "  <LogonCommand>\n"
                                "    <Command>cmd.exe /c start C:\\MilesSandbox</Command>\n"
                                "  </LogonCommand>\n"
                                "</Configuration>\n",
                                encoding="utf-8",
                            )
                            try:
                                subprocess.Popen([str(wsb_exe), str(wsb)])
                                sandbox_launched = True
                                notes.append("Windows Sandbox lancée avec le dossier monté en lecture seule.")
                            except Exception:  # noqa: BLE001
                                notes.append("Windows Sandbox n’a pas pu être lancée ; dossier isolé disponible.")
                        else:
                            notes.append(
                                "Windows Sandbox n’est pas disponible sur cette édition de Windows : "
                                "utilisez le dossier isolé et l’analyse Defender."
                            )
                emit_progress(100, "Téléchargement terminé.", 100, "success")
                record = {
                    "run_id": rid,
                    "path": str(dest),
                    "folder": str(dest.parent),
                    "sandbox": use_sandbox,
                    "asset_name": asset_name,
                    "size": outcome.get("size", 0),
                    "size_text": _human_size(int(outcome.get("size", 0))),
                    "sha256": outcome.get("sha256", ""),
                    "sha256_ok": sha_ok,
                    "defender": defender_status,
                    "sandbox_launched": sandbox_launched,
                    "message": " ".join(notes),
                }
                self._downloads[rid] = record
                self._emit("download_done", ok=True, **record)
                self._log(
                    f"Téléchargé : {asset_name} → {dest} (SHA-256 {'OK' if sha_ok else 'invalide'}"
                    + (f", Defender: {defender_status}" if use_sandbox else "")
                    + ").",
                    "success",
                )
                self._toast(
                    "success",
                    "Fichier téléchargé" if not use_sandbox else "Téléchargement sandbox terminé",
                    f"{asset_name} · SHA-256 {'vérifié' if sha_ok else 'non vérifié'}"
                    + (f" · Defender : {defender_status}" if use_sandbox else ""),
                )
            except updates_mod.DownloadCancelled:
                self._emit(
                    "download_cancelled",
                    run_id=rid,
                    message="Téléchargement annulé — fichier partiel supprimé.",
                )
                self._log("Téléchargement annulé par l’utilisateur.", "warn")
                self._toast("info", "Téléchargement annulé", "Le fichier partiel a été supprimé.")
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:300]
                self._emit("download_error", run_id=rid, message=message)
                self._log("Échec du téléchargement : " + message, "error")
                self._toast("error", "Téléchargement impossible", message)
            finally:
                self._download_busy = False
                self._download_cancel = None
                self._emit("download_busy", busy=False, run_id=rid)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True}

    def cancel_download(self) -> dict[str, Any]:
        event = self._download_cancel
        if event is None:
            return {"ok": False, "error": "Aucun téléchargement en cours."}
        event.set()
        return {"ok": True}

    def open_download_folder(self, run_id: Any) -> dict[str, Any]:
        try:
            rid = int(run_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Demande invalide."}
        record = self._downloads.get(rid)
        if not record:
            return {"ok": False, "error": "Aucun fichier téléchargé pour cette demande."}
        path = Path(str(record.get("path") or ""))
        try:
            if path.is_file():
                subprocess.Popen(["explorer.exe", "/select,", str(path)])
            else:
                folder = Path(str(record.get("folder") or path.parent))
                if not folder.is_dir():
                    return {"ok": False, "error": "Dossier introuvable."}
                subprocess.Popen(["explorer.exe", str(folder)])
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)[:160]}

    # -- Mises à jour du logiciel -------------------------------------------

    def check_app_update(self) -> dict[str, Any]:
        """Vérifie le manifeste public de l'application (sans jeton)."""
        def worker() -> None:
            try:
                request = urllib.request.Request(
                    APP_UPDATE_MANIFEST_URL,
                    headers={"User-Agent": "miles-updates-app/" + APP_VERSION, "Accept": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=8) as response:
                    manifest = json.loads(response.read(32768).decode("utf-8", "replace"))
                if not isinstance(manifest, dict):
                    raise ValueError("manifeste invalide")
                latest = str(manifest.get("version") or "").strip()
                url = str(manifest.get("url") or "").strip()
                sha = str(manifest.get("sha256") or "").strip().lower()
                if not latest or not url.startswith(APP_UPDATE_URL_PREFIX) or not re.fullmatch(r"[0-9a-f]{64}", sha):
                    raise ValueError("manifeste incomplet ou invalide")
                available = _version_key(latest) > _version_key(APP_VERSION)
                payload = {
                    "available": available,
                    "current": APP_VERSION,
                    "latest": latest,
                    "notes": str(manifest.get("notes") or "")[:400],
                    "size": int(manifest.get("size") or 0),
                    "size_text": _human_size_update(int(manifest.get("size") or 0)),
                    "url": url,
                    "sha256": sha,
                }
                self._emit("app_update", **payload)
                if available:
                    self._log(f"Mise à jour du logiciel disponible : {latest} (actuelle {APP_VERSION}).", "info")
                    self._toast(
                        "info",
                        "Mise à jour disponible",
                        f"Miles Updates {latest} est disponible — ouvrez Réglages pour l’installer.",
                    )
                    self._desktop_notify(
                        "Mise à jour disponible",
                        f"Miles Updates {latest} est disponible (actuelle {APP_VERSION}).",
                    )
            except Exception as exc:  # noqa: BLE001
                self._emit("app_update_error", message=str(exc)[:160])

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def install_app_update(self, url: Any, sha256: Any, version: Any) -> dict[str, Any]:
        url_text = str(url or "").strip()
        sha_text = str(sha256 or "").strip().lower()
        version_text = str(version or "").strip()
        if not url_text.startswith(APP_UPDATE_URL_PREFIX) or not url_text.endswith(".zip"):
            return {"ok": False, "error": "URL de mise à jour refusée."}
        if not re.fullmatch(r"[0-9a-f]{64}", sha_text) or not version_text:
            return {"ok": False, "error": "Manifeste de mise à jour invalide."}
        if self._update_busy:
            return {"ok": False, "error": "Mise à jour déjà en cours."}
        self._update_busy = True
        self._emit("app_update_status", busy=True, percent=0, text="Préparation de la mise à jour…", tone="accent")

        def status(percent: int, text: str, tone: str = "accent", busy: bool = True) -> None:
            self._emit("app_update_status", busy=busy, percent=percent, text=text, tone=tone)

        def worker() -> None:
            try:
                updates_root = updates_mod.APP_DIR / "updates"
                updates_root.mkdir(parents=True, exist_ok=True)
                archive = updates_root / "MilesUpdatesApp.zip"
                temp = updates_root / "MilesUpdatesApp.zip.part"
                status(2, "Téléchargement de la mise à jour…")
                request = urllib.request.Request(
                    url_text, headers={"User-Agent": "miles-updates-app/" + APP_VERSION}
                )
                digest = hashlib.sha256()
                done = 0
                with urllib.request.urlopen(request, timeout=60) as response, temp.open("wb") as handle:
                    total = int(response.headers.get("Content-Length") or 0)
                    while True:
                        chunk = response.read(256 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        pct = 4 + int(done * 76 / max(1, total or done))
                        if done == len(chunk) or total == 0 or done * 100 // max(1, total) % 10 < 3:
                            status(pct, f"Téléchargement : {done * 100 // max(1, total or done)} %")
                if digest.hexdigest().lower() != sha_text:
                    raise RuntimeError("empreinte SHA-256 de la mise à jour incorrecte")
                os.replace(temp, archive)
                status(84, "Vérification et préparation des fichiers…")
                staging = updates_root / f"staging-{version_text}"
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
                staging.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(archive) as bundle:
                    base = staging.resolve()
                    for member in bundle.infolist():
                        target = (staging / member.filename).resolve()
                        if not str(target).startswith(str(base)):
                            raise RuntimeError("archive de mise à jour invalide")
                    bundle.extractall(staging)
                if not (staging / "miles_updates_console.py").is_file() or not (staging / "miles_web_apps.py").is_file():
                    raise RuntimeError("archive de mise à jour incomplète")
                status(92, "Programmation du remplacement au redémarrage…")
                dest = str(TOOLS_DIR)
                staging_str = str(staging)
                python_exe = sys.executable
                pyw = Path(python_exe).with_name("pythonw.exe")
                if pyw.is_file():
                    python_exe = str(pyw)
                launcher = staging / "miles_launcher.py"
                if launcher.is_file():
                    launch_script = str(TOOLS_DIR / "miles_launcher.py")
                else:
                    launch_script = str(TOOLS_DIR / "miles_updates_console.py")

                updater = updates_root / "apply-update.ps1"
                updater.write_text(
                    build_update_script(
                        target_pid=os.getpid(),
                        staging=staging_str,
                        dest=dest,
                        python_exe=python_exe,
                        launch_script=launch_script,
                        log_path=str(updates_root / "apply-update.log"),
                    ),
                    encoding="utf-8-sig",
                )
                subprocess.Popen(
                    [
                        "powershell",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-WindowStyle",
                        "Hidden",
                        "-File",
                        str(updater),
                    ],
                    creationflags=HIDDEN_PROCESS_FLAGS,
                    close_fds=True,
                )
                status(100, f"Mise à jour {version_text} prête — redémarrage du logiciel…", "success", False)
                self._log(f"Mise à jour {version_text} téléchargée ; remplacement et redémarrage en cours.", "success")
                self._emit("app_update_restart", version=version_text, message="Le logiciel redémarre pour appliquer la mise à jour.")
                threading.Timer(1.2, self.window_close).start()
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:260]
                self._emit(
                    "app_update_status",
                    busy=False,
                    percent=0,
                    text="Échec : " + message,
                    tone="danger",
                )
                self._log("Échec de la mise à jour : " + message, "error")
                self._toast("error", "Mise à jour impossible", message)
            finally:
                self._update_busy = False

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True}

    def refresh_pending(self) -> dict[str, Any]:
        token = self._token()
        if not token:
            return {"ok": False, "reason": "no_token"}
        if self._refresh_inflight:
            return {"ok": True, "skipped": True}
        self._refresh_inflight = True

        def worker() -> None:
            error: Optional[str] = None
            items: list[dict[str, Any]] = []
            try:
                items = updates_mod.pending_approvals(token)
            except Exception as exc:  # noqa: BLE001
                error = str(exc)[:160]
            self._refresh_inflight = False
            if error is not None:
                self._emit("pending_error", message=error)
                return
            current = {int(item["run_id"]) for item in items}
            first = self._first_refresh
            self._first_refresh = False
            new_ids = set() if first else (current - self._known_runs)
            self._pending = items
            self._known_runs = current
            formatted: list[dict[str, Any]] = []
            for item in items:
                workflow = str(item.get("workflow") or updates_mod.WORKFLOW_FILE)
                formatted.append(
                    {
                        "run_id": int(item["run_id"]),
                        "environment_id": int(item["environment_id"]),
                        "environment": str(item.get("environment") or "ota-production"),
                        "title": str(item.get("title") or f"Exécution {item['run_id']}")[:160],
                        "workflow": workflow,
                        "kind": "iso" if workflow == updates_mod.ISO_WORKFLOW_FILE else "bundle",
                        "created_at": str(item.get("created_at") or ""),
                        "created_text": self._format_date(str(item.get("created_at") or "")),
                        "can_approve": bool(item.get("can_approve", True)),
                        "reviewers": [str(r) for r in (item.get("reviewers") or []) if str(r)],
                        "actor": str(item.get("actor") or ""),
                    }
                )
            self._emit(
                "pending",
                items=formatted,
                count=len(formatted),
                first=first,
                new_ids=sorted(new_ids),
                synced_at=time.strftime("%H:%M:%S"),
                account=str(self._token_info.get("login") or ""),
            )
            if first and formatted:
                self._toast(
                    "approval",
                    "Approbation en attente",
                    f"{len(formatted)} demande(s) attendent votre décision.",
                )
                self._desktop_notify(
                    "Approbation en attente",
                    f"{len(formatted)} demande(s) attendent votre décision.",
                )
            elif new_ids:
                newest = next((f for f in formatted if f["run_id"] in new_ids), formatted[0])
                self._log(
                    f"Nouvelle demande d’approbation : exécution {newest['run_id']}.",
                    "warn",
                )
                self._toast(
                    "approval",
                    "Nouvelle demande à approuver",
                    f"Exécution #{newest['run_id']} — {newest['environment']} en attente.",
                )
                self._desktop_notify(
                    "Nouvelle demande à approuver",
                    f"Exécution #{newest['run_id']} — {newest['environment']} en attente.",
                )

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def decide(self, approve: Any, run_id: Any) -> dict[str, Any]:
        token = self._token()
        if not token:
            self._log("Jeton GitHub manquant : enregistre-le d’abord.", "warn")
            self._toast("warn", "Jeton requis", "Enregistrez votre jeton GitHub dans Réglages.")
            return {"ok": False, "open_view": "settings"}
        try:
            rid = int(run_id)
        except (TypeError, ValueError):
            rid = -1
        item = next((item for item in self._pending if int(item["run_id"]) == rid), None)
        if item is None:
            self._log("Sélectionne une demande en attente.", "warn")
            return {"ok": False}
        if item.get("can_approve") is False:
            reviewers = ", ".join(str(r) for r in (item.get("reviewers") or []) if str(r)) or "l’autre fondateur"
            message = f"Ce compte GitHub ne peut pas approuver cette demande (compte reviewer requis : {reviewers})."
            self._log(message, "warn")
            self._toast("warn", "Approbation réservée", message)
            return {"ok": False, "error": message}
        if self._deciding:
            return {"ok": False}
        decision = bool(approve)
        environment_id = int(item["environment_id"])
        self._deciding = True
        self._emit("decision_busy", busy=True)
        self._log(
            f"{'Approbation' if decision else 'Refus'} de l’exécution {rid} en cours…",
            "info",
        )

        def worker() -> None:
            failure: Optional[str] = None
            try:
                updates_mod.decide(token, rid, environment_id, decision)
            except Exception as exc:  # noqa: BLE001
                failure = str(exc)[:300]
            self._deciding = False
            self._emit("decision_busy", busy=False)
            if failure is not None:
                self._log("Échec de la décision : " + failure, "error")
                self._toast("error", "Décision refusée", failure)
                self._emit("decision_done", run_id=rid, approve=decision, ok=False)
            else:
                label = "approuvée" if decision else "refusée"
                self._log(f"Demande {label} (exécution {rid}).", "success")
                self._toast(
                    "success" if decision else "info",
                    "Demande " + label,
                    (
                        f"Exécution #{rid} — le manifeste sera signé, publié puis poussé automatiquement vers les box."
                        if decision
                        else f"Exécution #{rid} — la demande a été refusée."
                    ),
                )
                self._emit("decision_done", run_id=rid, approve=decision, ok=True)
            threading.Timer(1.5, self.refresh_pending).start()
            threading.Timer(2.0, self.refresh_tracking).start()

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}


class IsoWebApi(_WebApiBase):
    def __init__(self) -> None:
        super().__init__()
        self._config = iso_mod.load_config()
        self._repo = str(self._config.get("repo") or iso_mod.DEFAULT_REPO)
        self._current: Optional[dict[str, Any]] = None
        self._checking = False
        self._sending = False

    def _token(self) -> str:
        encrypted = self._config.get("token_enc")
        if not encrypted:
            return ""
        try:
            return iso_mod.unprotect_secret(str(encrypted))
        except (OSError, ValueError):
            return ""

    def bootstrap(self) -> dict[str, Any]:
        has_token = bool(self._token())
        welcome = None
        if not has_token:
            welcome = {
                "title": "Bienvenue dans Miles ISO Drop",
                "message": "Enregistrez le dépôt privé et votre jeton dans Réglages pour envoyer une ISO.",
            }
        return {
            "ok": True,
            "mode": "iso",
            "has_token": has_token,
            "token_saved": bool(self._config.get("token_enc")),
            "repo": self._repo,
            "default_repo": iso_mod.DEFAULT_REPO,
            "initial_view": "send" if has_token else "settings",
            "welcome": welcome,
            "version": "2.0",
        }

    def save_settings(self, repo: Any, token: Any) -> dict[str, Any]:
        repo_text = str(repo or "").strip() or iso_mod.DEFAULT_REPO
        token_text = str(token or "").strip()
        config = dict(self._config)
        config["repo"] = repo_text
        if token_text:
            try:
                config["token_enc"] = iso_mod.protect_secret(token_text)
            except OSError:
                self._log("Chiffrement du jeton impossible (DPAPI indisponible).", "error")
                self._toast("error", "Jeton non enregistré", "DPAPI Windows est indisponible.")
                return {"ok": False}
        iso_mod.save_config(config)
        self._config = config
        self._repo = repo_text
        token_saved = bool(config.get("token_enc"))
        self._log(
            f"Réglages enregistrés (dépôt {repo_text}, jeton chiffré localement).",
            "success",
        )
        self._toast(
            "success",
            "Réglages enregistrés",
            "Dépôt privé et jeton mis à jour." if token_text else "Dépôt privé enregistré.",
        )
        return {
            "ok": True,
            "repo": repo_text,
            "has_token": bool(self._token()),
            "token_saved": token_saved,
        }

    # -- Analyse ISO --------------------------------------------------------

    def _handle_iso_path(self, path: Path) -> dict[str, Any]:
        if self._checking:
            return {"ok": False}
        if path.is_dir():
            message = "Un dossier n’est pas accepté : choisissez un fichier .iso."
            self._log(message, "warn")
            self._toast("warn", "Dossier refusé", message)
            return {"ok": False}
        if not path.is_file():
            message = "Fichier introuvable : choisissez une image .iso existante."
            self._log(message, "warn")
            self._toast("warn", "Fichier introuvable", message)
            return {"ok": False}
        self._checking = True
        self._current = None
        self._emit("checking", name=path.name)
        self._log(f"Analyse de l’ISO {path.name}…", "info")

        def worker() -> None:
            try:
                result = iso_mod.inspect_iso(path)
            except OSError:
                result = {
                    "ok": False,
                    "name": path.name,
                    "size": 0,
                    "errors": ["lecture impossible"],
                    "sha256": "",
                    "checks": {},
                }
            self._checking = False
            ok = bool(result.get("ok"))
            size = int(result.get("size") or 0)
            version = result.get("version") or "inconnue"
            name = str(result.get("name") or "ISO")
            checks = result.get("checks") if isinstance(result.get("checks"), dict) else {}
            errors = [str(err) for err in (result.get("errors") or [])][:6]
            formatted: dict[str, Any] = {
                "ok": ok,
                "name": name,
                "path": str(result.get("path") or path),
                "size": size,
                "size_text": _human_size(size),
                "sha256": str(result.get("sha256") or ""),
                "version": result.get("version"),
                "version_text": version,
                "ab_install": bool(result.get("ab_install")),
                "checks": checks,
                "errors": errors,
            }
            subtitle = (
                f"{formatted['size_text']} · version {version} · contrôles OK"
                if ok
                else "Contrôles refusés — voir le détail ci-dessous"
            )
            if ok:
                self._current = formatted
                self._emit("iso_result", result=formatted, subtitle=subtitle)
                self._log(f"ISO vérifiée : {name} (version {version}).", "success")
                self._toast("success", "ISO vérifiée", f"Version {version} · prête à envoyer.")
            else:
                first_error = errors[0] if errors else "contrôles refusés"
                self._emit("iso_result", result=formatted, subtitle=subtitle)
                self._log(f"ISO refusée : {name} — {first_error}.", "error")
                self._toast("error", "ISO refusée", first_error)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True}

    def choose_iso(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False}
        try:
            files = self._window.create_file_dialog(
                10,
                allow_multiple=False,
                file_types=("Images ISO MILES (*.iso)", "Tous les fichiers (*.*)"),
            )
        except Exception:  # noqa: BLE001
            self._log("Sélection de fichier impossible.", "error")
            self._toast("error", "Sélection impossible", "Impossible d’ouvrir le sélecteur de fichier.")
            return {"ok": False}
        if not files:
            return {"cancelled": True}
        return self._handle_iso_path(Path(files[0]))

    # -- Envoi ISO ----------------------------------------------------------

    def send_iso(self) -> dict[str, Any]:
        if self._sending:
            return {"ok": False}
        current = self._current
        if not current or not current.get("ok"):
            self._log("Aucune ISO valide sélectionnée.", "warn")
            self._toast("warn", "Aucune ISO valide", "Choisissez d’abord une ISO vérifiée.")
            return {"ok": False}
        token = self._token()
        if not self._repo or not token:
            self._log(
                "Renseigne le dépôt privé et le jeton GitHub puis enregistre les réglages.",
                "warn",
            )
            self._toast("warn", "Réglages requis", "Renseignez le dépôt privé et le jeton GitHub.")
            return {"ok": False, "open_view": "settings"}
        self._sending = True
        self._emit("iso_busy", busy=True)
        self._emit(
            "iso_progress",
            value=0,
            percent=0,
            status={"text": "Préparation de l’envoi…", "tone": "accent"},
        )
        iso_path = Path(current["path"])
        sha = str(current["sha256"])
        repo = self._repo
        size_text = str(current.get("size_text") or "")
        version = str(current.get("version_text") or current.get("version") or "inconnue")
        name = str(current.get("name") or iso_path.name)

        def worker() -> None:
            try:
                def progress(kind: str, done: int, total: int) -> None:
                    percent = int(done * 100 / max(1, total))
                    label = "Envoi ISO" if kind == "iso" else "Empreinte"
                    self._emit(
                        "iso_progress",
                        value=percent,
                        percent=percent,
                        status={"text": f"{label} : {percent} %", "tone": "accent"},
                    )

                outcome = iso_mod.publish_iso(iso_path, sha, repo, token, progress)
                message = (
                    "ISO envoyée dans le dépôt privé — "
                    f"{outcome['repo']} · release {outcome['tag']} · {outcome['asset']}"
                )
                self._emit(
                    "iso_progress",
                    value=100,
                    percent=100,
                    status={"text": message, "tone": "success"},
                )
                subtitle = f"{size_text} · version {version} · envoyée dans {outcome['repo']}"
                self._emit("iso_sent", outcome=outcome, subtitle=subtitle)
                self._log(
                    f"ISO envoyée : {outcome['asset']} → {outcome['repo']} "
                    f"(release {outcome['tag']}).",
                    "success",
                )
                self._toast(
                    "success",
                    "ISO envoyée",
                    f"{name} · {outcome['repo']} · release {outcome['tag']}",
                )
            except (RuntimeError, OSError, ValueError) as exc:
                message = "Envoi refusé ou impossible : " + str(exc)[:200]
                self._emit("iso_failed", message=message)
                self._log(message, "error")
                self._toast("error", "Envoi impossible", message)
            finally:
                self._sending = False
                self._emit("iso_busy", busy=False)

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}


def _human_size(size: int) -> str:
    value = float(max(0, size))
    for unit in ("o", "Kio", "Mio", "Gio"):
        if value < 1024 or unit == "Gio":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} o"


def _register_drop_handler(window: Any, api: _WebApiBase) -> None:
    """Transmet à l'API le chemin complet des fichiers glissés-déposés."""

    def _on_loaded() -> None:
        try:
            from webview.dom import DOMEventHandler

            def _on_drop(event: Any) -> None:
                try:
                    data = event.get("dataTransfer") if isinstance(event, dict) else None
                    files = (data or {}).get("files") or []
                    for item in files:
                        if not isinstance(item, dict):
                            continue
                        full_path = item.get("pywebviewFullPath") or item.get("path")
                        if full_path and hasattr(api, "_handle_dropped_path"):
                            api._handle_dropped_path(str(full_path))
                            break
                except Exception:  # noqa: BLE001
                    pass

            window.dom.document.events.dragover += DOMEventHandler(lambda _e: None, prevent_default=True)
            window.dom.document.events.drop += DOMEventHandler(_on_drop, prevent_default=True)
        except Exception:  # noqa: BLE001
            pass

    try:
        window.events.loaded += _on_loaded
    except Exception:  # noqa: BLE001
        pass


def _launch_web(api: _WebApiBase, title: str, *, width: int = 1180, height: int = 790) -> bool:
    # Rendu logiciel de WebView2 : evite les fenetres noires/bloquees sur
    # certains pilotes graphiques (AMD/Intel notamment) sans changer l'interface.
    os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--disable-gpu")
    import webview

    index = WEBUI_DIR / "index.html"
    if not index.is_file():
        raise RuntimeError(f"interface web absente : {index}")
    window = webview.create_window(
        title,
        url=index.as_uri(),
        js_api=api,
        width=width,
        height=height,
        min_size=(1020, 700),
        resizable=True,
        frameless=False,
        easy_drag=False,
        maximized=False,
        background_color="#050912",
        text_select=True,
        confirm_close=False,
    )
    if window is None:
        raise RuntimeError("fenêtre pywebview indisponible")
    api._attach(window)
    _register_drop_handler(window, api)
    webview.start(debug=bool(os.environ.get("MILES_WEBVIEW_DEBUG")))
    return True


def launch_updates_web() -> bool:
    return _launch_web(UpdatesWebApi(), "Miles Updates — publication et approbation")


def launch_iso_web() -> bool:
    return _launch_web(IsoWebApi(), "Miles ISO Drop — envoi privé des ISO MILES")
