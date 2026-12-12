#!/usr/bin/env python3
"""Miles Admin - publication des mises a jour MILES.

Application Tkinter locale pour deux fondateurs nommes :
- comptes e-mail + mot de passe + TOTP ;
- depot d'une ISO ou d'un tag Git dans un draft release GitHub ;
- notification Gmail au second fondateur ;
- verification du SHA-256 et approbation par l'autre fondateur ;
- publication de la release (le workflow GitHub signe l'OTA).

Aucune cle de signature n'est stockee ici : elle reste dans le secret
GitHub `MILES_UPDATE_SIGNING_KEY`. Les secrets locaux (PAT GitHub, mot de
passe d'application Gmail, secrets TOTP) sont chiffres avec DPAPI Windows.

Usage :
    python admin/miles_admin.py
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import http.client
import json
import os
import queue
import re
import secrets
import smtplib
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Optional

APP_NAME = "MilesAdmin"
APP_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
ACCOUNTS_PATH = APP_DIR / "accounts.json"
CONFIG_PATH = APP_DIR / "config.json"
AUDIT_PATH = APP_DIR / "audit.jsonl"
TMP_DIR = APP_DIR / "tmp"

DEFAULT_REPO = "Miles-corp/Milescorp"
DEFAULT_SMTP_USER = "starcrasher372@gmail.com"
DEFAULT_ENVIRONMENT = "ota-production"
USER_AGENT = "miles-admin/1.0"
API = "https://api.github.com"
UPLOADS = "uploads.github.com"
MARKER_RE = re.compile(r"<!--\s*MILES-OTA\s+(\{.*?\})\s*-->", re.S)
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


# --------------------------------------------------------------------------
# DPAPI Windows
# --------------------------------------------------------------------------


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[Any]]:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _dpapi(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI est disponible uniquement sous Windows")
    in_blob, _buffer = _blob(data)
    out_blob = _DataBlob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob))
    if not ok:
        raise OSError("operation DPAPI impossible")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def protect(data: bytes) -> str:
    return base64.b64encode(_dpapi(data, True)).decode("ascii")


def unprotect(value: str) -> bytes:
    return _dpapi(base64.b64decode(value.encode("ascii")), False)


# --------------------------------------------------------------------------
# TOTP
# --------------------------------------------------------------------------


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret: str, at_time: Optional[float] = None, digits: int = 6, period: int = 30) -> str:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = int((time.time() if at_time is None else at_time) // period)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % (10 ** digits):0{digits}d}"


def verify_totp(secret: str, code: str, window: int = 1) -> bool:
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return False
    now = time.time()
    return any(
        hmac.compare_digest(totp_code(secret, now + offset * 30), code)
        for offset in range(-window, window + 1)
    )


def otpauth_uri(email: str, secret: str) -> str:
    label = urllib.parse.quote(f"Miles Admin:{email}")
    return (
        f"otpauth://totp/{label}?secret={secret}"
        "&issuer=Miles%20Admin&algorithm=SHA1&digits=6&period=30"
    )


# --------------------------------------------------------------------------
# Comptes
# --------------------------------------------------------------------------


def hash_password(password: str, salt: Optional[bytes] = None) -> tuple[str, str]:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return base64.b64encode(salt).decode("ascii"), base64.b64encode(digest).decode("ascii")


def verify_password(password: str, salt_b64: str, hash_b64: str) -> bool:
    salt = base64.b64decode(salt_b64.encode("ascii"))
    expected = base64.b64decode(hash_b64.encode("ascii"))
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return hmac.compare_digest(actual, expected)


def load_accounts() -> list[dict[str, Any]]:
    if not ACCOUNTS_PATH.is_file():
        return []
    data = json.loads(ACCOUNTS_PATH.read_text(encoding="utf-8"))
    accounts = data.get("accounts")
    return accounts if isinstance(accounts, list) else []


def save_accounts(accounts: list[dict[str, Any]]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    ACCOUNTS_PATH.write_text(
        json.dumps({"version": 1, "accounts": accounts}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(ACCOUNTS_PATH, 0o600)
    except OSError:
        pass


def create_account(email: str, password: str) -> dict[str, Any]:
    email = email.strip().lower()
    salt, digest = hash_password(password)
    secret = new_totp_secret()
    return {
        "email": email,
        "salt": salt,
        "hash": digest,
        "totp": protect(secret.encode("ascii")),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.is_file():
        return {}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(config: dict[str, Any]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def config_secret(config: dict[str, Any], key: str) -> str:
    value = config.get(key)
    if not value:
        return ""
    try:
        return unprotect(str(value)).decode("utf-8")
    except (OSError, ValueError):
        return ""


# --------------------------------------------------------------------------
# Journal
# --------------------------------------------------------------------------


def audit(actor: str, action: str, detail: str = "") -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "action": action,
        "detail": detail[:2000],
    }
    with AUDIT_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------
# Marqueur de release
# --------------------------------------------------------------------------


def make_body(notes: str, marker: dict[str, Any]) -> str:
    notes = notes.replace("-->", "-- >").strip()[:4000]
    payload = json.dumps(marker, ensure_ascii=False, separators=(",", ":"))
    return f"{notes}\n\n<!-- MILES-OTA {payload} -->\n"


def parse_marker(body: str) -> Optional[dict[str, Any]]:
    match = MARKER_RE.search(body or "")
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


# --------------------------------------------------------------------------
# GitHub
# --------------------------------------------------------------------------


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: str, repo: str) -> None:
        self.token = token.strip()
        self.repo = repo.strip()
        if not self.token:
            raise GitHubError("PAT GitHub absent")
        if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", self.repo):
            raise GitHubError("depot GitHub invalide")

    def _request(self, method: str, url: str, payload: Optional[dict[str, Any]] = None) -> Any:
        data = None
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                detail = json.loads(raw).get("message", raw)
            except ValueError:
                detail = raw
            raise GitHubError(f"GitHub HTTP {exc.code}: {detail[:300]}") from exc
        except OSError as exc:
            raise GitHubError(f"GitHub injoignable: {exc}") from exc

    def list_releases(self) -> list[dict[str, Any]]:
        data = self._request("GET", f"{API}/repos/{self.repo}/releases?per_page=100")
        return data if isinstance(data, list) else []

    def create_draft(self, tag: str, name: str, body: str) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{API}/repos/{self.repo}/releases",
            {
                "tag_name": tag,
                "target_commitish": "main",
                "name": name,
                "body": body,
                "draft": True,
                "prerelease": False,
            },
        )
        if not isinstance(data, dict):
            raise GitHubError("reponse GitHub invalide")
        return data

    def patch_release(self, release_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        data = self._request("PATCH", f"{API}/repos/{self.repo}/releases/{release_id}", payload)
        if not isinstance(data, dict):
            raise GitHubError("reponse GitHub invalide")
        return data

    def publish(self, release_id: int) -> dict[str, Any]:
        return self.patch_release(release_id, {"draft": False})

    def upload_asset(
        self,
        release_id: int,
        path: Path,
        name: str,
        progress: Optional[Callable[[int, int], None]] = None,
    ) -> dict[str, Any]:
        size = path.stat().st_size
        connection = http.client.HTTPSConnection(UPLOADS, timeout=1800)
        try:
            target = (
                f"/repos/{self.repo}/releases/{release_id}/assets"
                f"?name={urllib.parse.quote(name)}"
            )
            connection.putrequest("POST", target)
            connection.putheader("Authorization", "Bearer " + self.token)
            connection.putheader("Accept", "application/vnd.github+json")
            connection.putheader("User-Agent", USER_AGENT)
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(size))
            connection.endheaders()
            sent = 0
            with path.open("rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    connection.send(chunk)
                    sent += len(chunk)
                    if progress:
                        progress(sent, size)
            response = connection.getresponse()
            raw = response.read().decode("utf-8", "replace")
            if response.status not in (200, 201):
                raise GitHubError(f"upload HTTP {response.status}: {raw[:300]}")
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        finally:
            connection.close()

    def tag_exists(self, ref: str) -> bool:
        ref = ref.strip()
        if not ref:
            return False
        encoded = urllib.parse.quote(ref, safe="")
        for url in (
            f"{API}/repos/{self.repo}/git/ref/tags/{encoded}",
            f"{API}/repos/{self.repo}/commits/{encoded}",
        ):
            try:
                self._request("GET", url)
                return True
            except GitHubError as exc:
                if "HTTP 404" not in str(exc):
                    raise
        return False

    def download_asset(
        self,
        asset_url: str,
        destination: Path,
        progress: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/octet-stream",
            "User-Agent": USER_AGENT,
        }
        request = urllib.request.Request(asset_url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                total = int(response.headers.get("Content-Length") or 0)
                done = 0
                with destination.open("wb") as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)
        except (OSError, urllib.error.HTTPError) as exc:
            raise GitHubError(f"telechargement impossible: {exc}") from exc


# --------------------------------------------------------------------------
# Gmail
# --------------------------------------------------------------------------


def send_mail(config: dict[str, Any], subject: str, body: str) -> None:
    user = str(config.get("smtp_user") or "").strip()
    password = config_secret(config, "smtp_password")
    recipient = str(config.get("notify_to") or "").strip()
    if not user or not password or not recipient:
        raise RuntimeError("SMTP incomplet (adresse, mot de passe d'application ou destinataire)")
    message = EmailMessage()
    message["From"] = user
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(message)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def sha256_file(path: Path, progress: Optional[Callable[[int, int], None]] = None) -> str:
    digest = hashlib.sha256()
    total = path.stat().st_size
    done = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(4 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return digest.hexdigest()


def release_tag(mode: str, version: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"miles-{mode}-{version}-{stamp}"


def human_size(value: int) -> str:
    size = float(value)
    for unit in ("o", "Ko", "Mo", "Go"):
        if size < 1024 or unit == "Go":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{value} o"


# --------------------------------------------------------------------------
# Tkinter
# --------------------------------------------------------------------------


class ScrollText(ttk.Frame):
    def __init__(self, master: tk.Misc, height: int = 8) -> None:
        super().__init__(master)
        self.text = tk.Text(self, height=height, wrap="word")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

    def set(self, value: str) -> None:
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)

    def get(self) -> str:
        return self.text.get("1.0", "end").strip()


class MilesAdmin(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Miles Admin - publication des mises a jour")
        self.geometry("980x700")
        self.minsize(900, 620)
        self.account: Optional[dict[str, Any]] = None
        self.config_data: dict[str, Any] = load_config()
        self.accounts: list[dict[str, Any]] = load_accounts()
        APP_DIR.mkdir(parents=True, exist_ok=True)
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        self.container = ttk.Frame(self, padding=12)
        self.container.pack(fill="both", expand=True)
        self.show_start()

    def clear(self) -> None:
        for child in self.container.winfo_children():
            child.destroy()

    def show_start(self) -> None:
        self.clear()
        if len(self.accounts) < 2:
            SetupFrame(self.container, self)
        else:
            LoginFrame(self.container, self)

    def show_main(self, account: dict[str, Any]) -> None:
        self.account = account
        self.clear()
        MainFrame(self.container, self, account)


class SetupFrame(ttk.Frame):
    def __init__(self, master: tk.Misc, app: MilesAdmin) -> None:
        super().__init__(master)
        self.app = app
        ttk.Label(self, text="Premiere configuration", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(
            self,
            text=(
                "Cree deux comptes nominatifs. Chaque fondateur recevra un secret TOTP "
                "a ajouter dans son application d'authentification."
            ),
            wraplength=900,
        ).pack(anchor="w", pady=(4, 12))

        form = ttk.Frame(self)
        form.pack(fill="x")
        self.entries: list[dict[str, ttk.Entry]] = []
        for index in (1, 2):
            group = ttk.LabelFrame(form, text=f"Fondateur {index}", padding=10)
            group.pack(fill="x", pady=6)
            email = ttk.Entry(group)
            password = ttk.Entry(group, show="*")
            confirm = ttk.Entry(group, show="*")
            ttk.Label(group, text="E-mail").grid(row=0, column=0, sticky="w")
            email.grid(row=0, column=1, sticky="ew", padx=8)
            ttk.Label(group, text="Mot de passe").grid(row=1, column=0, sticky="w")
            password.grid(row=1, column=1, sticky="ew", padx=8)
            ttk.Label(group, text="Confirmation").grid(row=2, column=0, sticky="w")
            confirm.grid(row=2, column=1, sticky="ew", padx=8)
            group.columnconfigure(1, weight=1)
            self.entries.append({"email": email, "password": password, "confirm": confirm})

        ttk.Button(self, text="Creer les deux comptes", command=self.create).pack(anchor="e", pady=12)

    def create(self) -> None:
        values = []
        for index, entry in enumerate(self.entries, start=1):
            email = entry["email"].get().strip().lower()
            password = entry["password"].get()
            confirm = entry["confirm"].get()
            if not email or "@" not in email:
                messagebox.showerror("Comptes", f"E-mail invalide pour le fondateur {index}.")
                return
            if len(password) < 12:
                messagebox.showerror("Comptes", "Le mot de passe doit contenir au moins 12 caracteres.")
                return
            if password != confirm:
                messagebox.showerror("Comptes", f"Les mots de passe du fondateur {index} ne correspondent pas.")
                return
            values.append((email, password))
        if values[0][0] == values[1][0]:
            messagebox.showerror("Comptes", "Les deux comptes doivent avoir des e-mails differents.")
            return
        accounts = [create_account(email, password) for email, password in values]
        save_accounts(accounts)
        secrets_text = []
        for account in accounts:
            secret = unprotect(account["totp"]).decode("ascii")
            secrets_text.append(f"{account['email']}\n  secret : {secret}\n  URI : {otpauth_uri(account['email'], secret)}")
        audit(values[0][0], "setup.accounts", "deux comptes crees")
        messagebox.showinfo(
            "Comptes crees",
            "Ajoute ces deux secrets dans Google Authenticator ou Aegis :\n\n"
            + "\n\n".join(secrets_text)
            + "\n\nIls ne seront plus affiches ensuite.",
        )
        self.app.accounts = load_accounts()
        self.app.show_start()


class LoginFrame(ttk.Frame):
    def __init__(self, master: tk.Misc, app: MilesAdmin) -> None:
        super().__init__(master)
        self.app = app
        box = ttk.Frame(self, padding=24)
        box.place(relx=0.5, rely=0.5, anchor="center")
        ttk.Label(box, text="Miles Admin", font=("Segoe UI", 22, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 16))
        self.email = ttk.Combobox(box, values=[a["email"] for a in app.accounts], state="readonly", width=38)
        self.password = ttk.Entry(box, show="*", width=38)
        self.code = ttk.Entry(box, width=12)
        ttk.Label(box, text="Compte").grid(row=1, column=0, sticky="w", pady=4)
        self.email.grid(row=1, column=1, pady=4)
        ttk.Label(box, text="Mot de passe").grid(row=2, column=0, sticky="w", pady=4)
        self.password.grid(row=2, column=1, pady=4)
        ttk.Label(box, text="Code TOTP").grid(row=3, column=0, sticky="w", pady=4)
        self.code.grid(row=3, column=1, sticky="w", pady=4)
        ttk.Button(box, text="Se connecter", command=self.login).grid(row=4, column=0, columnspan=2, pady=(16, 0), sticky="ew")
        self.email.current(0)
        self.code.bind("<Return>", lambda _event: self.login())
        self.password.bind("<Return>", lambda _event: self.login())

    def login(self) -> None:
        email = self.email.get().strip().lower()
        account = next((a for a in self.app.accounts if a.get("email") == email), None)
        if not account:
            messagebox.showerror("Connexion", "Compte inconnu.")
            return
        if not verify_password(self.password.get(), str(account["salt"]), str(account["hash"])):
            audit(email, "login.failed", "mot de passe")
            messagebox.showerror("Connexion", "Mot de passe incorrect.")
            return
        try:
            secret = unprotect(str(account["totp"])).decode("ascii")
        except (OSError, ValueError):
            messagebox.showerror("Connexion", "Secret TOTP illisible.")
            return
        if not verify_totp(secret, self.code.get()):
            audit(email, "login.failed", "totp")
            messagebox.showerror("Connexion", "Code TOTP invalide.")
            return
        audit(email, "login.ok")
        self.app.show_main(account)


class MainFrame(ttk.Frame):
    def __init__(self, master: tk.Misc, app: MilesAdmin, account: dict[str, Any]) -> None:
        super().__init__(master)
        self.app = app
        self.account = account
        self.email = str(account["email"])
        self.drafts: dict[str, dict[str, Any]] = {}
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text=f"Connecte : {self.email}", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(header, text="Se deconnecter", command=self.logout).pack(side="right")
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.new_tab = NewReleaseTab(self.notebook, self)
        self.pending_tab = PendingTab(self.notebook, self)
        self.settings_tab = SettingsTab(self.notebook, self)
        self.log_tab = LogTab(self.notebook, self)
        self.notebook.add(self.new_tab, text="Nouvelle publication")
        self.notebook.add(self.pending_tab, text="En attente")
        self.notebook.add(self.settings_tab, text="Reglages")
        self.notebook.add(self.log_tab, text="Journal")
        self.ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self.after(50, self._drain_ui)
        self.pending_tab.refresh()

    def post(self, fn: Callable[[], None]) -> None:
        self.ui_queue.put(fn)

    def _drain_ui(self) -> None:
        while True:
            try:
                fn = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:  # noqa: BLE001 - une mise a jour UI ne doit pas tuer la boucle
                pass
        self.after(50, self._drain_ui)

    def logout(self) -> None:
        self.app.account = None
        self.app.show_start()

    def github(self) -> GitHubClient:
        token = config_secret(self.app.config_data, "github_token")
        repo = str(self.app.config_data.get("repo") or DEFAULT_REPO)
        return GitHubClient(token, repo)

    def other_email(self) -> str:
        for account in self.app.accounts:
            if account.get("email") != self.email:
                return str(account.get("email") or "")
        return str(self.app.config_data.get("notify_to") or "")

    def notify(self, subject: str, body: str) -> None:
        recipient = str(self.app.config_data.get("notify_to") or self.other_email()).strip()
        config = dict(self.app.config_data)
        if recipient:
            config["notify_to"] = recipient
        send_mail(config, subject, body)

    def run_task(self, work: Callable[[], Any], done: Callable[[Any], None], error: Callable[[Exception], None]) -> None:
        def runner() -> None:
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001 - remonte a l'UI
                self.post(lambda exc=exc: error(exc))
            else:
                self.post(lambda result=result: done(result))
        threading.Thread(target=runner, daemon=True).start()


class NewReleaseTab(ttk.Frame):
    def __init__(self, master: tk.Misc, main: MainFrame) -> None:
        super().__init__(master, padding=12)
        self.main = main
        self.mode = tk.StringVar(value="ISO (reinstallation)")
        self.version = tk.StringVar()
        self.file_path = tk.StringVar()
        self.source_ref = tk.StringVar()
        self.status = tk.StringVar(value="")
        ttk.Label(self, text="Mode").grid(row=0, column=0, sticky="w", pady=4)
        mode = ttk.Combobox(
            self,
            textvariable=self.mode,
            values=["ISO (reinstallation)", "Application (tag Git)"],
            state="readonly",
            width=32,
        )
        mode.grid(row=0, column=1, sticky="w", pady=4)
        mode.bind("<<ComboboxSelected>>", lambda _event: self.toggle_mode())
        ttk.Label(self, text="Version OTA (X.Y.Z)").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.version, width=20).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(self, text="Notes").grid(row=2, column=0, sticky="nw", pady=4)
        self.notes = ScrollText(self, height=5)
        self.notes.grid(row=2, column=1, sticky="nsew", pady=4)
        ttk.Label(self, text="Fichier ISO").grid(row=3, column=0, sticky="w", pady=4)
        file_row = ttk.Frame(self)
        file_row.grid(row=3, column=1, sticky="ew", pady=4)
        self.file_entry = ttk.Entry(file_row, textvariable=self.file_path)
        self.file_entry.pack(side="left", fill="x", expand=True)
        self.browse_button = ttk.Button(file_row, text="Parcourir...", command=self.browse)
        self.browse_button.pack(side="left", padx=(8, 0))
        ttk.Label(self, text="Tag/commit Git").grid(row=4, column=0, sticky="w", pady=4)
        self.ref_entry = ttk.Entry(self, textvariable=self.source_ref, width=40)
        self.ref_entry.grid(row=4, column=1, sticky="w", pady=4)
        self.progress = ttk.Progressbar(self, mode="determinate", maximum=100)
        self.progress.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 4))
        ttk.Label(self, textvariable=self.status).grid(row=6, column=0, columnspan=2, sticky="w")
        self.create_button = ttk.Button(self, text="Creer le brouillon", command=self.create)
        self.create_button.grid(row=7, column=1, sticky="e", pady=12)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(2, weight=1)
        self.toggle_mode()

    def toggle_mode(self) -> None:
        is_iso = self.mode.get().startswith("ISO")
        state_file = "normal" if is_iso else "disabled"
        state_ref = "disabled" if is_iso else "normal"
        self.file_entry.configure(state=state_file)
        self.browse_button.configure(state=state_file)
        self.ref_entry.configure(state=state_ref)

    def browse(self) -> None:
        path = filedialog.askopenfilename(title="Choisir l'ISO", filetypes=[("Image ISO", "*.iso")])
        if path:
            self.file_path.set(path)

    def set_status(self, text: str, percent: Optional[float] = None) -> None:
        def apply() -> None:
            self.status.set(text)
            if percent is not None:
                self.progress["value"] = max(0, min(100, percent))
        self.main.post(apply)

    def create(self) -> None:
        version = self.version.get().strip()
        if not VERSION_RE.match(version):
            messagebox.showerror("Publication", "Version invalide (format X.Y.Z).")
            return
        notes = self.notes.get()
        if self.mode.get().startswith("ISO"):
            path = Path(self.file_path.get().strip())
            if not path.is_file() or path.suffix.lower() != ".iso":
                messagebox.showerror("Publication", "Choisis un fichier ISO valide.")
                return
            if path.stat().st_size < 50 * 1024 * 1024:
                messagebox.showerror("Publication", "Le fichier ne ressemble pas a une ISO MILES.")
                return
            self.create_iso(version, notes, path)
        else:
            ref = self.source_ref.get().strip()
            if not ref:
                messagebox.showerror("Publication", "Indique un tag ou commit Git.")
                return
            self.create_app(version, notes, ref)

    def create_iso(self, version: str, notes: str, path: Path) -> None:
        self.create_button.configure(state="disabled")
        self.set_status("Calcul du SHA-256...", 0)

        def work() -> dict[str, Any]:
            digest = sha256_file(path, lambda done, total: self.set_status(
                f"SHA-256 : {human_size(done)} / {human_size(total)}",
                (done / total * 100) if total else 0,
            ))
            client = self.main.github()
            tag = release_tag("iso", version)
            marker = {
                "mode": "iso",
                "version": version,
                "sha256": digest,
                "asset": path.name,
                "uploader": self.main.email,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            release = client.create_draft(tag, f"MILES {version} (ISO)", make_body(notes, marker))
            release_id = int(release["id"])
            self.set_status("Envoi de l'ISO sur GitHub...", 1)
            client.upload_asset(
                release_id,
                path,
                path.name,
                lambda done, total: self.set_status(
                    f"Envoi : {human_size(done)} / {human_size(total)}",
                    (done / total * 100) if total else 0,
                ),
            )
            marker["asset_url"] = ""
            client.patch_release(release_id, {"body": make_body(notes, marker)})
            return {"tag": tag, "version": version, "release": release}

        def done(result: dict[str, Any]) -> None:
            self.set_status("Brouillon cree. Le second fondateur doit approuver.", 100)
            self.create_button.configure(state="normal")
            audit(self.main.email, "draft.create.iso", result["tag"])
            try:
                self.main.notify(
                    f"[MILES] Publication {result['version']} en attente d'approbation",
                    f"Tag : {result['tag']}\nVersion : {result['version']}\n"
                    f"Depose par : {self.main.email}\n\n"
                    "Ouvre Miles Admin, onglet En attente, verifie le SHA-256 puis approuve.",
                )
            except Exception as exc:  # noqa: BLE001
                messagebox.showwarning("E-mail", f"Brouillon cree, mais e-mail non envoye : {exc}")
            self.main.pending_tab.refresh()

        def error(exc: Exception) -> None:
            self.create_button.configure(state="normal")
            self.set_status("Echec.", 0)
            audit(self.main.email, "draft.create.failed", str(exc)[:300])
            messagebox.showerror("Publication", str(exc))

        self.main.run_task(work, done, error)

    def create_app(self, version: str, notes: str, ref: str) -> None:
        self.create_button.configure(state="disabled")
        self.set_status("Verification du tag Git...", 0)

        def work() -> dict[str, Any]:
            client = self.main.github()
            if not client.tag_exists(ref):
                raise GitHubError(f"Tag/commit introuvable : {ref}")
            tag = release_tag("app", version)
            marker = {
                "mode": "app",
                "version": version,
                "source_ref": ref,
                "uploader": self.main.email,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            release = client.create_draft(tag, f"MILES {version} (application)", make_body(notes, marker))
            return {"tag": tag, "version": version, "release": release}

        def done(result: dict[str, Any]) -> None:
            self.set_status("Brouillon cree. Le second fondateur doit approuver.", 100)
            self.create_button.configure(state="normal")
            audit(self.main.email, "draft.create.app", f"{result['tag']} ref={ref}")
            try:
                self.main.notify(
                    f"[MILES] Publication {result['version']} en attente d'approbation",
                    f"Tag : {result['tag']}\nVersion : {result['version']}\n"
                    f"Source : {ref}\nDepose par : {self.main.email}\n\n"
                    "Ouvre Miles Admin, onglet En attente, puis approuve.",
                )
            except Exception as exc:  # noqa: BLE001
                messagebox.showwarning("E-mail", f"Brouillon cree, mais e-mail non envoye : {exc}")
            self.main.pending_tab.refresh()

        def error(exc: Exception) -> None:
            self.create_button.configure(state="normal")
            self.set_status("Echec.", 0)
            audit(self.main.email, "draft.create.failed", str(exc)[:300])
            messagebox.showerror("Publication", str(exc))

        self.main.run_task(work, done, error)


class PendingTab(ttk.Frame):
    def __init__(self, master: tk.Misc, main: MainFrame) -> None:
        super().__init__(master, padding=12)
        self.main = main
        self.verified: set[str] = set()
        self.tree = ttk.Treeview(self, columns=("tag", "mode", "version", "uploader", "created"), show="headings", height=10)
        for column, title, width in (
            ("tag", "Tag", 260),
            ("mode", "Mode", 80),
            ("version", "Version", 80),
            ("uploader", "Depose par", 220),
            ("created", "Date", 180),
        ):
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, anchor="w")
        self.tree.grid(row=0, column=0, columnspan=3, sticky="nsew")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=3, sticky="ns")
        self.detail = ScrollText(self, height=10)
        self.detail.grid(row=1, column=0, columnspan=4, sticky="nsew", pady=8)
        self.status = ttk.Label(self, text="")
        self.status.grid(row=2, column=0, columnspan=4, sticky="w")
        self.progress = ttk.Progressbar(self, mode="determinate", maximum=100)
        self.progress.grid(row=3, column=0, columnspan=4, sticky="ew", pady=4)
        self.refresh_button = ttk.Button(self, text="Rafraichir", command=self.refresh)
        self.refresh_button.grid(row=4, column=0, sticky="w", pady=8)
        self.verify_button = ttk.Button(self, text="Telecharger et verifier", command=self.verify)
        self.verify_button.grid(row=4, column=1, sticky="w", pady=8)
        self.publish_button = ttk.Button(self, text="Approuver et publier", command=self.approve)
        self.publish_button.grid(row=4, column=2, sticky="e", pady=8)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.show_selected())

    def set_status(self, text: str, percent: Optional[float] = None) -> None:
        def apply() -> None:
            self.status.set(text)
            if percent is not None:
                self.progress["value"] = max(0, min(100, percent))
        self.main.post(apply)

    def selected(self) -> Optional[dict[str, Any]]:
        selection = self.tree.selection()
        if not selection:
            return None
        return self.main.drafts.get(selection[0])

    def refresh(self) -> None:
        self.status.set("Chargement des brouillons...")
        self.refresh_button.configure(state="disabled")

        def work() -> list[dict[str, Any]]:
            client = self.main.github()
            drafts = []
            for release in client.list_releases():
                if not release.get("draft"):
                    continue
                marker = parse_marker(str(release.get("body") or ""))
                if not marker:
                    continue
                drafts.append({"release": release, "marker": marker})
            return drafts

        def done(drafts: list[dict[str, Any]]) -> None:
            self.main.drafts.clear()
            self.verified.clear()
            for item in self.tree.get_children():
                self.tree.delete(item)
            for draft in drafts:
                release = draft["release"]
                marker = draft["marker"]
                tag = str(release.get("tag_name") or "")
                self.main.drafts[tag] = draft
                self.tree.insert(
                    "",
                    "end",
                    iid=tag,
                    values=(
                        tag,
                        marker.get("mode", "?"),
                        marker.get("version", "?"),
                        marker.get("uploader", "?"),
                        str(marker.get("created_at", ""))[:19],
                    ),
                )
            self.status.set(f"{len(drafts)} brouillon(s) en attente.")
            self.refresh_button.configure(state="normal")

        def error(exc: Exception) -> None:
            self.status.set("Echec du chargement.")
            self.refresh_button.configure(state="normal")
            messagebox.showerror("Brouillons", str(exc))

        self.main.run_task(work, done, error)

    def show_selected(self) -> None:
        draft = self.selected()
        if not draft:
            return
        release = draft["release"]
        marker = draft["marker"]
        lines = [
            f"Tag : {release.get('tag_name')}",
            f"Mode : {marker.get('mode')}",
            f"Version : {marker.get('version')}",
            f"Depose par : {marker.get('uploader')}",
            f"Date : {marker.get('created_at')}",
            f"SHA-256 : {marker.get('sha256') or '(non calculé)'}",
            f"Source : {marker.get('source_ref') or marker.get('asset') or '(non précisée)'}",
            "",
            str(release.get("body") or "").split("<!--")[0].strip(),
        ]
        self.detail.set("\n".join(lines))

    def verify(self) -> None:
        draft = self.selected()
        if not draft:
            messagebox.showinfo("Verification", "Selectionne un brouillon.")
            return
        marker = draft["marker"]
        if marker.get("mode") != "iso":
            self.status.set("Mode application : verification du tag...")
            client = self.main.github()
            ref = str(marker.get("source_ref") or "")
            try:
                ok = client.tag_exists(ref)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Verification", str(exc))
                return
            tag = str(draft["release"].get("tag_name") or "")
            if ok:
                self.verified.add(tag)
            else:
                self.verified.discard(tag)
            messagebox.showinfo("Verification", f"Tag/commit {'trouve' if ok else 'introuvable'} : {ref}")
            return
        expected = str(marker.get("sha256") or "")
        asset_name = str(marker.get("asset") or "")
        assets = draft["release"].get("assets") or []
        asset = next((a for a in assets if a.get("name") == asset_name), None)
        if not asset or not expected:
            messagebox.showerror("Verification", "Asset ISO ou SHA-256 absent du brouillon.")
            return
        destination = TMP_DIR / asset_name
        self.verify_button.configure(state="disabled")
        self.set_status("Telechargement de l'ISO...")

        def work() -> str:
            client = self.main.github()
            client.download_asset(
                str(asset.get("url")),
                destination,
                lambda done, total: self.set_status(
                    f"Telechargement : {human_size(done)} / {human_size(total or 0)}"
                ),
            )
            self.set_status("Calcul du SHA-256...")
            return sha256_file(destination)

        def done(digest: str) -> None:
            self.verify_button.configure(state="normal")
            tag = str(draft["release"].get("tag_name") or "")
            if digest == expected:
                self.verified.add(tag)
                self.status.set("SHA-256 verifie.")
                messagebox.showinfo("Verification", f"SHA-256 conforme.\n\n{digest}")
            else:
                self.verified.discard(tag)
                self.status.set("SHA-256 NON conforme.")
                messagebox.showerror(
                    "Verification",
                    f"SHA-256 different.\n\nAttendu : {expected}\nCalcule : {digest}",
                )

        def error(exc: Exception) -> None:
            self.verify_button.configure(state="normal")
            self.status.set("Echec de la verification.")
            messagebox.showerror("Verification", str(exc))

        self.main.run_task(work, done, error)

    def approve(self) -> None:
        draft = self.selected()
        if not draft:
            messagebox.showinfo("Approbation", "Selectionne un brouillon.")
            return
        marker = draft["marker"]
        release = draft["release"]
        tag = str(release.get("tag_name") or "")
        if marker.get("uploader") == self.main.email:
            messagebox.showerror("Approbation", "Un autre fondateur doit approuver ce brouillon.")
            return
        if tag not in self.verified:
            messagebox.showerror(
                "Approbation",
                "Telecharge et verifie d'abord le SHA-256 (ou le tag) avant d'approuver.",
            )
            return
        if not messagebox.askyesno(
            "Approbation",
            f"Publier {marker.get('version')} ?\n\nLe workflow GitHub va signer et publier l'OTA.",
        ):
            return
        self.publish_button.configure(state="disabled")
        self.status.set("Publication de la release...")

        def work() -> None:
            client = self.main.github()
            client.publish(int(release["id"]))

        def done(_result: Any) -> None:
            self.publish_button.configure(state="normal")
            self.status.set("Release publiee. Le workflow GitHub prend le relais.")
            audit(self.main.email, "release.publish", str(release.get("tag_name")))
            messagebox.showinfo("Approbation", "Release publiee. Verifie l'onglet Actions GitHub.")
            self.refresh()

        def error(exc: Exception) -> None:
            self.publish_button.configure(state="normal")
            self.status.set("Echec de la publication.")
            messagebox.showerror("Approbation", str(exc))

        self.main.run_task(work, done, error)


class SettingsTab(ttk.Frame):
    def __init__(self, master: tk.Misc, main: MainFrame) -> None:
        super().__init__(master, padding=12)
        self.main = main
        config = main.app.config_data
        self.repo = tk.StringVar(value=str(config.get("repo") or DEFAULT_REPO))
        self.token = tk.StringVar(value="")
        self.smtp_user = tk.StringVar(value=str(config.get("smtp_user") or DEFAULT_SMTP_USER))
        self.smtp_password = tk.StringVar(value="")
        self.notify_to = tk.StringVar(value=str(config.get("notify_to") or ""))
        fields = [
            ("Depot GitHub", self.repo, False),
            ("PAT GitHub (laisser vide pour conserver)", self.token, True),
            ("Adresse Gmail d'envoi", self.smtp_user, False),
            ("Mot de passe d'application Gmail (vide = conserver)", self.smtp_password, True),
            ("E-mail du second fondateur", self.notify_to, False),
        ]
        for row, (label, variable, secret) in enumerate(fields):
            ttk.Label(self, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Entry(self, textvariable=variable, show="*" if secret else "", width=60).grid(
                row=row, column=1, sticky="ew", pady=4
            )
        ttk.Button(self, text="Enregistrer", command=self.save).grid(row=len(fields), column=1, sticky="e", pady=12)
        self.columnconfigure(1, weight=1)

    def save(self) -> None:
        repo = self.repo.get().strip()
        if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo):
            messagebox.showerror("Reglages", "Depot GitHub invalide.")
            return
        config = dict(self.main.app.config_data)
        config["repo"] = repo
        if self.token.get().strip():
            config["github_token"] = protect(self.token.get().strip().encode("utf-8"))
        if self.smtp_password.get():
            config["smtp_password"] = protect(self.smtp_password.get().encode("utf-8"))
        config["smtp_user"] = self.smtp_user.get().strip()
        config["notify_to"] = self.notify_to.get().strip()
        config["environment"] = DEFAULT_ENVIRONMENT
        save_config(config)
        self.main.app.config_data = config
        self.token.set("")
        self.smtp_password.set("")
        audit(self.main.email, "settings.save", repo)
        messagebox.showinfo("Reglages", "Configuration enregistree.")


class LogTab(ttk.Frame):
    def __init__(self, master: tk.Misc, main: MainFrame) -> None:
        super().__init__(master, padding=12)
        self.text = ScrollText(self, height=20)
        self.text.pack(fill="both", expand=True)
        ttk.Button(self, text="Rafraichir", command=self.refresh).pack(anchor="e", pady=8)
        self.refresh()

    def refresh(self) -> None:
        if not AUDIT_PATH.is_file():
            self.text.set("(journal vide)")
            return
        lines = AUDIT_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
        self.text.set("\n".join(lines))


def main() -> int:
    if os.name != "nt":
        print("Miles Admin fonctionne sous Windows (DPAPI requis).", file=sys.stderr)
        return 1
    app = MilesAdmin()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
