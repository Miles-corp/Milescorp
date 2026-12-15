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
API = "https://api.github.com"
UPLOADS = "uploads.github.com"
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
BUNDLE_RE = re.compile(r"^miles-ab-(\d+\.\d+\.\d+)\.raucb$")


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
) -> dict[str, Any]:
    for asset in release.get("assets", []) or []:
        if asset.get("name") == path.name:
            api("DELETE", f"{API}/repos/{PRIVATE_REPO}/releases/assets/{asset['id']}", token)
    connection = http.client.HTTPSConnection(UPLOADS, timeout=600)
    try:
        connection.putrequest(
            "POST",
            f"/repos/{PRIVATE_REPO}/releases/{release['id']}/assets?name={urllib.parse.quote(path.name)}",
        )
        connection.putheader("Authorization", "Bearer " + token)
        connection.putheader("Accept", "application/vnd.github+json")
        connection.putheader("User-Agent", "miles-updates-console/1.0")
        connection.putheader("Content-Type", "application/octet-stream")
        size = path.stat().st_size
        connection.putheader("Content-Length", str(size))
        connection.endheaders()
        done = 0
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                connection.send(chunk)
                done += len(chunk)
                if progress:
                    progress(done, size)
        response = connection.getresponse()
        body = response.read().decode("utf-8", "replace")
        if response.status not in (200, 201):
            raise RuntimeError(f"envoi du bundle refuse (HTTP {response.status})")
        return json.loads(body)
    finally:
        connection.close()


def request_publication(token: str, version: str, asset_name: str, sha: str, size: int, notes: str) -> None:
    code, payload = api(
        "POST",
        f"{API}/repos/{PUBLIC_REPO}/actions/workflows/{WORKFLOW_FILE}/dispatches",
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


def pending_approvals(token: str) -> list[dict[str, Any]]:
    code, runs = api(
        "GET",
        f"{API}/repos/{PUBLIC_REPO}/actions/workflows/{WORKFLOW_FILE}/runs?per_page=10",
        token,
    )
    if code != 200 or not isinstance(runs, dict):
        raise RuntimeError(f"lecture des executions impossible (HTTP {code})")
    result: list[dict[str, Any]] = []
    for run in runs.get("workflow_runs", []) or []:
        if run.get("status") != "waiting":
            continue
        code, deployments = api(
            "GET", f"{API}/repos/{PUBLIC_REPO}/actions/runs/{run['id']}/pending_deployments", token
        )
        if code != 200 or not isinstance(deployments, list):
            continue
        for env in deployments:
            if isinstance(env, dict) and env.get("current_user_can_approve"):
                result.append(
                    {
                        "run_id": run["id"],
                        "title": run.get("display_title") or f"execution {run['id']}",
                        "created_at": run.get("created_at", ""),
                        "environment_id": env.get("id"),
                        "environment": (env.get("environment") or {}).get("name", ""),
                    }
                )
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
        raise RuntimeError(f"decision refusee (HTTP {code} : {detail})")


class ConsoleApp:
    def __init__(self, root: Any) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk = tk, ttk
        self.root = root
        self.config = load_config()
        self.pending: list[dict[str, Any]] = []
        self.known_runs: set[int] = set()
        self.root.title("Miles Updates — publication et approbation")
        self.root.geometry("780x640")
        self.root.minsize(720, 600)
        self._build()
        self.root.after(300, self.refresh)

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

    def _build(self) -> None:
        tk, ttk = self.tk, self.ttk
        main = ttk.Frame(self.root, padding=14)
        main.pack(fill="both", expand=True)

        settings = ttk.LabelFrame(main, text="Compte GitHub (jeton chiffre DPAPI sur ce PC)", padding=8)
        settings.pack(fill="x")
        ttk.Label(settings, text="Jeton GitHub").grid(row=0, column=0, sticky="w")
        self.token_var = tk.StringVar()
        ttk.Entry(settings, textvariable=self.token_var, show="•", width=52).grid(row=0, column=1, padx=6, sticky="ew")
        ttk.Label(settings, text="(vide = conserver le jeton enregistre)").grid(row=1, column=1, sticky="w", padx=6)
        ttk.Button(settings, text="Enregistrer", command=self.save_token).grid(row=0, column=2)
        settings.columnconfigure(1, weight=1)

        publish = ttk.LabelFrame(main, text="1. Envoyer un bundle signe et demander la publication", padding=8)
        publish.pack(fill="x", pady=(10, 0))
        ttk.Label(publish, text="Bundle RAUC").grid(row=0, column=0, sticky="w")
        self.file_var = tk.StringVar()
        ttk.Entry(publish, textvariable=self.file_var, width=54).grid(row=0, column=1, padx=6, sticky="ew")
        ttk.Button(publish, text="Choisir…", command=self.pick_file).grid(row=0, column=2)
        ttk.Label(publish, text="Version").grid(row=1, column=0, sticky="w", pady=4)
        self.version_var = tk.StringVar()
        ttk.Entry(publish, textvariable=self.version_var, width=14).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(publish, text="miles-ab-X.Y.Z.raucb").grid(row=1, column=1, sticky="e", padx=6)
        ttk.Label(publish, text="Notes").grid(row=2, column=0, sticky="w")
        self.notes_var = tk.StringVar()
        ttk.Entry(publish, textvariable=self.notes_var).grid(row=2, column=1, columnspan=2, padx=6, sticky="ew")
        self.publish_button = ttk.Button(
            publish, text="Envoyer le bundle puis demander publication", command=self.publish
        )
        self.publish_button.grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        publish.columnconfigure(1, weight=1)

        approvals = ttk.LabelFrame(main, text="2. Publications en attente d'approbation (l'autre fondateur)", padding=8)
        approvals.pack(fill="both", expand=True, pady=(10, 0))
        self.pending_list = tk.Listbox(approvals, height=5, font=("Consolas", 9))
        self.pending_list.pack(fill="x")
        row = ttk.Frame(approvals)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Actualiser", command=self.refresh).pack(side="left")
        ttk.Button(row, text="Refuser", command=lambda: self.decide(False)).pack(side="right")
        ttk.Button(row, text="Approuver", command=lambda: self.decide(True)).pack(side="right", padx=6)

        ttk.Label(main, text="Journal").pack(anchor="w", pady=(8, 2))
        self.log_text = tk.Text(main, height=10, font=("Consolas", 9), wrap="word")
        self.log_text.pack(fill="both", expand=True)
        self.progress = ttk.Progressbar(main, mode="determinate")
        self.progress.pack(fill="x", pady=(6, 0))

    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_text.insert("end", f"[{stamp}] {message}\n")
        self.log_text.see("end")
        self.log_text.update_idletasks()

    def save_token(self) -> None:
        token = self.token_var.get().strip()
        if token:
            self.config["token_enc"] = protect(token)
        self.config.setdefault("public_repo", PUBLIC_REPO)
        self.config.setdefault("private_repo", PRIVATE_REPO)
        save_config(self.config)
        self.token_var.set("")
        self.log("Réglages enregistrés (jeton chiffré localement).")

    def pick_file(self) -> None:
        from tkinter import filedialog

        chosen = filedialog.askopenfilename(filetypes=[("Bundle RAUC MILES", "miles-ab-*.raucb"), ("Tous", "*.*")])
        if not chosen:
            return
        path = Path(chosen)
        self.file_var.set(str(path))
        match = BUNDLE_RE.match(path.name)
        if match:
            self.version_var.set(match.group(1))

    def publish(self) -> None:
        token = self.token()
        if not token:
            self.log("Jeton GitHub manquant : enregistre-le d'abord.")
            return
        path = Path(self.file_var.get().strip())
        version = self.version_var.get().strip()
        match = BUNDLE_RE.match(path.name)
        if not path.is_file() or not match or not SEMVER_RE.match(version) or match.group(1) != version:
            self.log("Bundle ou version invalide : le fichier doit s'appeler miles-ab-X.Y.Z.raucb.")
            return
        self.publish_button.configure(state="disabled")
        notes = self.notes_var.get().strip()

        def progress(kind: str, done: int, total: int) -> None:
            percent = int(done * 100 / max(1, total))
            self.root.after(0, lambda: self.progress.configure(value=percent))

        def worker() -> None:
            try:
                self.root.after(0, lambda: self.log("Calcul de l'empreinte du bundle…"))
                sha = sha256_file(path, lambda d, t: progress("sha", d, t))
                size = path.stat().st_size
                ensure_private_repo(token)
                release = ensure_release(token)
                self.root.after(0, lambda: self.log("Envoi du bundle dans le dépôt privé (patience)…"))
                upload_asset(token, release, path, lambda d, t: progress("upload", d, t))
                self.root.after(0, lambda: self.log(f"Bundle envoyé ({size} octets). Demande de publication…"))
                request_publication(token, version, path.name, sha, size, notes)
                self.root.after(
                    0,
                    lambda: self.log(
                        "Demande envoyée : elle attend l'approbation de l'AUTRE fondateur (environnement ota-production)."
                    ),
                )
                self.root.after(500, self.refresh)
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:300]
                self.root.after(0, lambda: self.log("Échec : " + message))
            finally:
                self.root.after(0, lambda: self.publish_button.configure(state="normal"))

        threading.Thread(target=worker, daemon=True).start()

    def refresh(self) -> None:
        token = self.token()
        if not token:
            self.root.after(15000, self.refresh)
            return

        def worker() -> None:
            try:
                items = pending_approvals(token)
            except Exception:  # noqa: BLE001
                self.root.after(15000, self.refresh)
                return
            self.root.after(0, lambda: self._show_pending(items))

        threading.Thread(target=worker, daemon=True).start()

    def _show_pending(self, items: list[dict[str, Any]]) -> None:
        previous = self.known_runs
        current = {int(item["run_id"]) for item in items}
        new_ones = current - previous
        self.pending = items
        self.pending_list.delete(0, "end")
        for item in items:
            self.pending_list.insert(
                "end",
                f"exécution {item['run_id']} — {item['environment']} — {item['created_at']} — {item['title'][:46]}",
            )
        if not items:
            self.pending_list.insert("end", "Aucune publication en attente.")
        self.known_runs = current
        if new_ones:
            try:
                self.root.bell()
            except Exception:  # noqa: BLE001
                pass
        self.root.after(15000, self.refresh)

    def decide(self, approve: bool) -> None:
        token = self.token()
        selection = self.pending_list.curselection()
        if not token or not selection or not self.pending:
            self.log("Sélectionne une publication en attente.")
            return
        item = self.pending[int(selection[0])]

        def worker() -> None:
            try:
                decide(token, int(item["run_id"]), int(item["environment_id"]), approve)
                label = "approuvée" if approve else "refusée"
                self.root.after(0, lambda: self.log(f"Publication {label} (exécution {item['run_id']})."))
                time.sleep(2)
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:300]
                self.root.after(0, lambda: self.log("Échec de la décision : " + message))
            finally:
                self.refresh()

        threading.Thread(target=worker, daemon=True).start()


def main() -> int:
    if "--version" in sys.argv:
        print("Miles Updates Console 1.0")
        return 0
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
