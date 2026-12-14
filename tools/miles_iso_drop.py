#!/usr/bin/env python3
"""Miles ISO Drop — vérifier et envoyer une ISO MILES vers un dépôt privé.

Outil Windows (Tkinter) pour les fondateurs :
- glisser-déposer une ISO (ou Parcourir) ;
- calcul SHA-256 et contrôle de structure (preseed, payload MILES, version, A/B) ;
- envoi de l'ISO + empreinte vers une release GitHub d'un dépôt PRIVÉ partagé
  (refus explicite si le dépôt n'est pas privé : l'ISO contient l'identité et
  le hash administrateur de la box, jamais publiables).

Le jeton GitHub est chiffré localement avec DPAPI (jamais affiché, jamais
journalisé, jamais commité). Aucune clé de signature OTA n'est stockée ici.

Usage :
    pythonw tools/miles_iso_drop.py              # interface
    python tools/miles_iso_drop.py --check X.iso # vérification sans interface
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import hmac
import http.client
import json
import os
import re
import sys
import tarfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

APP_NAME = "MilesIsoDrop"
APP_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
CONFIG_PATH = APP_DIR / "config.json"
DEFAULT_REPO = "Miles-corp/miles-iso-private"
API = "https://api.github.com"
UPLOADS = "uploads.github.com"
RELEASE_TAG = "isos"
VERSION_RE = re.compile(r'^\s*VERSION\s*=\s*"([^"]+)"', re.M)
USER_AGENT = "miles-iso-drop/1.0"


# --------------------------------------------------------------------------
# Chiffrement local (DPAPI Windows)
# --------------------------------------------------------------------------

class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_uint32),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI est disponible uniquement sous Windows")
    buffer = ctypes.create_string_buffer(data, len(data))
    in_blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DataBlob()
    fn = (
        ctypes.windll.crypt32.CryptProtectData
        if protect
        else ctypes.windll.crypt32.CryptUnprotectData
    )
    if not fn(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("opération DPAPI impossible")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def protect_secret(value: str) -> str:
    return base64.b64encode(_dpapi(value.encode("utf-8"), True)).decode("ascii")


def unprotect_secret(value: str) -> str:
    return _dpapi(base64.b64decode(value.encode("ascii")), False).decode("utf-8")


def load_config() -> dict[str, Any]:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_config(data: dict[str, Any]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, CONFIG_PATH)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


# --------------------------------------------------------------------------
# Lecture ISO 9660 minimale (sans outil externe)
# --------------------------------------------------------------------------

def _le32(raw: bytes, offset: int) -> int:
    return int.from_bytes(raw[offset : offset + 4], "little")


def _norm(name: str) -> str:
    """Normalise un nom ISO 9660 (niveau 1 : tirets/points -> soulignés)."""
    return re.sub(r"[^a-z0-9]", "", name.split(";", 1)[0].lower())


def _record(raw: bytes, offset: int) -> tuple[str, int, int, bool] | None:
    length = raw[offset]
    if length == 0:
        return None
    rec = raw[offset : offset + length]
    if len(rec) < 34:
        return None
    extent = _le32(rec, 2)
    size = _le32(rec, 10)
    is_dir = bool(rec[25] & 0x02)
    name_len = rec[32]
    name = rec[33 : 33 + name_len].decode("latin-1", "replace")
    if name in ("\x00", "\x01"):
        return ("", 0, 0, False)
    name = name.split(";", 1)[0].rstrip(".")
    return (name, extent, size, is_dir)


class IsoReader:
    """Accès en lecture seule aux fichiers d'une image ISO 9660 (secteurs 2048)."""

    def __init__(self, path: Path) -> None:
        self._fh = path.open("rb")

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "IsoReader":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _sector(self, lba: int) -> bytes:
        self._fh.seek(lba * 2048)
        return self._fh.read(2048)

    def _root(self) -> tuple[int, int]:
        pvd = self._sector(16)
        if len(pvd) < 2048 or pvd[1:6] != b"CD001":
            raise ValueError("image ISO 9660 invalide")
        if pvd[0] != 1:
            raise ValueError("descripteur ISO principal absent")
        record = pvd[156:190]
        return _le32(record, 2), _le32(record, 10)

    def _list_dir(self, extent: int, size: int) -> dict[str, tuple[int, int, bool]]:
        self._fh.seek(extent * 2048)
        raw = self._fh.read(size)
        entries: dict[str, tuple[int, int, bool]] = {}
        offset = 0
        while offset < len(raw):
            if raw[offset] == 0:
                offset = ((offset // 2048) + 1) * 2048
                continue
            item = _record(raw, offset)
            offset += raw[offset]
            if item is None or item[0] == "":
                continue
            name, lba, length, is_dir = item
            entries[_norm(name)] = (lba, length, is_dir)
        return entries

    def find(self, relative: str) -> Optional[tuple[int, int]]:
        extent, size = self._root()
        parts = [part for part in relative.strip("/").split("/") if part]
        for index, part in enumerate(parts):
            entries = self._list_dir(extent, size)
            found = entries.get(_norm(part))
            if found is None:
                return None
            extent, size, is_dir = found
            if index < len(parts) - 1 and not is_dir:
                return None
        return extent, size

    def read(self, relative: str, limit: int = 64 * 1024 * 1024) -> Optional[bytes]:
        found = self.find(relative)
        if found is None:
            return None
        extent, size = found
        if size > limit:
            raise ValueError("fichier ISO trop volumineux")
        self._fh.seek(extent * 2048)
        return self._fh.read(size)


# --------------------------------------------------------------------------
# Vérification d'une ISO MILES
# --------------------------------------------------------------------------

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


def inspect_iso(path: Path) -> dict[str, Any]:
    """Vérifie qu'une ISO est bien une image d'installation MILES complète."""
    result: dict[str, Any] = {
        "path": str(path),
        "name": path.name,
        "size": path.stat().st_size,
        "sha256": "",
        "version": None,
        "ab_install": False,
        "ok": False,
        "errors": [],
        "checks": {},
    }
    if path.suffix.lower() != ".iso":
        result["errors"].append("extension .iso attendue")
    result["sha256"] = sha256_file(path)
    try:
        with IsoReader(path) as iso:
            preseed = iso.read("preseed.cfg")
            payload = iso.read("files/miles-source.tar.gz")
            result["checks"]["preseed"] = preseed is not None
            result["checks"]["payload"] = payload is not None
            if preseed is None:
                result["errors"].append("preseed.cfg absent de l'ISO")
            if payload is None:
                result["errors"].append("payload MILES absente de l'ISO")
            if payload is not None:
                import io

                try:
                    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
                        names = set(archive.getnames())
                        result["checks"]["miles_py"] = "miles.py" in names
                        result["checks"]["ab_install"] = (
                            "hardware/packages/usb-installer/miles-ab-setup" in names
                        )
                        result["checks"]["rauc"] = (
                            "hardware/packages/updates/rauc-cert.pem" in names
                        )
                        version_member = archive.extractfile("app/version.py")
                        if version_member is not None:
                            match = VERSION_RE.search(
                                version_member.read().decode("utf-8", "replace")
                            )
                            if match:
                                result["version"] = match.group(1)
                except (tarfile.TarError, OSError, KeyError) as exc:
                    result["errors"].append("payload MILES illisible (%s)" % type(exc).__name__)
                result["ab_install"] = bool(result["checks"].get("ab_install"))
            if preseed is not None:
                text = preseed.decode("utf-8", "replace")
                result["checks"]["ab_preseed"] = "miles-ab" in text
    except (OSError, ValueError) as exc:
        result["errors"].append("ISO illisible (%s)" % type(exc).__name__)
    if not result["checks"].get("miles_py"):
        result["errors"].append("miles.py absent de la payload")
    result["ok"] = not result["errors"]
    return result


# --------------------------------------------------------------------------
# GitHub : dépôt privé uniquement
# --------------------------------------------------------------------------

def _api(
    method: str,
    url: str,
    token: str,
    payload: Optional[dict[str, Any]] = None,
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
        with urllib.request.urlopen(request, timeout=45) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("GitHub injoignable") from exc


def ensure_private_repo(repo: str, token: str) -> dict[str, Any]:
    status, payload = _api("GET", f"{API}/repos/{repo}", token)
    if status != 200 or not isinstance(payload, dict):
        raise RuntimeError("dépôt introuvable ou accès refusé")
    if payload.get("private") is not True:
        raise RuntimeError("dépôt public refusé : l'ISO contient des secrets de box")
    return payload


def ensure_release(repo: str, token: str) -> dict[str, Any]:
    status, payload = _api("GET", f"{API}/repos/{repo}/releases/tags/{RELEASE_TAG}", token)
    if status == 200 and isinstance(payload, dict):
        return payload
    if status != 404:
        raise RuntimeError("lecture de la release impossible (HTTP %s)" % status)
    status, payload = _api(
        "POST",
        f"{API}/repos/{repo}/releases",
        token,
        {
            "tag_name": RELEASE_TAG,
            "target_commitish": "main",
            "name": "ISO MILES (privé)",
            "body": "Dépôt privé des ISO MILES pour les fondateurs.",
            "prerelease": False,
        },
    )
    if status not in (200, 201) or not isinstance(payload, dict):
        raise RuntimeError("création de la release impossible (HTTP %s)" % status)
    return payload


def _delete_asset(repo: str, token: str, asset_id: int) -> None:
    _api("DELETE", f"{API}/repos/{repo}/releases/assets/{asset_id}", token)


def upload_asset(
    repo: str,
    token: str,
    release: dict[str, Any],
    file_path: Path,
    asset_name: str,
    progress: Optional[Callable[[int, int], None]] = None,
) -> dict[str, Any]:
    for asset in release.get("assets", []) or []:
        if asset.get("name") == asset_name:
            _delete_asset(repo, token, int(asset["id"]))
    size = file_path.stat().st_size
    connection = http.client.HTTPSConnection(UPLOADS, timeout=120)
    try:
        connection.putrequest(
            "POST",
            f"/repos/{repo}/releases/{release['id']}/assets?name={urllib.parse.quote(asset_name)}",
        )
        connection.putheader("Authorization", "Bearer " + token)
        connection.putheader("Accept", "application/vnd.github+json")
        connection.putheader("Content-Type", "application/octet-stream")
        connection.putheader("Content-Length", str(size))
        connection.putheader("User-Agent", USER_AGENT)
        connection.endheaders()
        done = 0
        with file_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                connection.send(chunk)
                done += len(chunk)
                if progress:
                    progress(done, size)
        response = connection.getresponse()
        body = response.read().decode("utf-8", "replace")
        if response.status not in (200, 201):
            raise RuntimeError("envoi refusé par GitHub (HTTP %s)" % response.status)
        return json.loads(body)
    finally:
        connection.close()


def publish_iso(
    iso_path: Path,
    sha256: str,
    repo: str,
    token: str,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> dict[str, Any]:
    """Envoie ISO + .sha256 dans un dépôt privé. Refuse tout dépôt public."""
    ensure_private_repo(repo, token)
    release = ensure_release(repo, token)
    checksum_path = iso_path.with_name(iso_path.name + ".sha256")
    checksum_path.write_text(f"{sha256}  {iso_path.name}\n", encoding="utf-8")
    try:
        upload_asset(
            repo,
            token,
            release,
            iso_path,
            iso_path.name,
            (lambda d, t: progress("iso", d, t)) if progress else None,
        )
        # Relire la release pour récupérer l'ID du premier asset et éviter un
        # écrasement accidentel.
        release = ensure_release(repo, token)
        upload_asset(
            repo,
            token,
            release,
            checksum_path,
            checksum_path.name,
            (lambda d, t: progress("sha", d, t)) if progress else None,
        )
    finally:
        try:
            checksum_path.unlink()
        except OSError:
            pass
    return {"repo": repo, "tag": RELEASE_TAG, "asset": iso_path.name, "sha256": sha256}


# --------------------------------------------------------------------------
# Interface Tkinter
# --------------------------------------------------------------------------

def _human(size: int) -> str:
    value = float(size)
    for unit in ("o", "Kio", "Mio", "Gio"):
        if value < 1024 or unit == "Gio":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} o"


class IsoDropApp:
    def __init__(self, root: Any) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.current: Optional[dict[str, Any]] = None
        self.config = load_config()
        self.root = root
        self.root.title("Miles ISO Drop")
        self.root.geometry("760x600")
        self.root.minsize(700, 560)
        self._build()

    def _build(self) -> None:
        tk, ttk = self.tk, self.ttk
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)

        self.drop = tk.Label(
            main,
            text="Glissez une ISO MILES ici\nou cliquez pour choisir un fichier",
            font=("Segoe UI", 13),
            relief="groove",
            borderwidth=2,
            padx=16,
            pady=34,
            cursor="hand2",
        )
        self.drop.pack(fill="x")
        self.drop.bind("<Button-1>", lambda _e: self.browse())
        try:
            from tkinterdnd2 import DND_FILES

            self.drop.drop_target_register(DND_FILES)
            self.drop.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:  # noqa: BLE001
            pass

        self.info = tk.Text(main, height=12, wrap="word", font=("Consolas", 9))
        self.info.pack(fill="both", expand=True, pady=(12, 8))

        self.progress = ttk.Progressbar(main, mode="determinate")
        self.progress.pack(fill="x")

        ttk.Separator(main).pack(fill="x", pady=10)

        settings = ttk.LabelFrame(main, text="Dépôt GitHub privé (partagé avec ton collègue)", padding=8)
        settings.pack(fill="x")
        ttk.Label(settings, text="Dépôt").grid(row=0, column=0, sticky="w")
        self.repo_var = tk.StringVar(value=str(self.config.get("repo") or DEFAULT_REPO))
        ttk.Entry(settings, textvariable=self.repo_var, width=36).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Label(settings, text="Jeton GitHub").grid(row=1, column=0, sticky="w", pady=4)
        self.token_var = tk.StringVar()
        ttk.Entry(settings, textvariable=self.token_var, show="•", width=36).grid(row=1, column=1, sticky="ew", padx=6)
        ttk.Label(settings, text="(laisser vide pour conserver le jeton enregistré)").grid(row=2, column=1, sticky="w", padx=6)
        settings.columnconfigure(1, weight=1)

        buttons = ttk.Frame(main)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Enregistrer les réglages", command=self.save_settings).pack(side="left")
        self.send_button = ttk.Button(buttons, text="Envoyer l'ISO au dépôt privé", command=self.send, state="disabled")
        self.send_button.pack(side="right")

    def _on_drop(self, event: Any) -> None:
        raw = str(event.data)
        paths = self.root.tk.splitlist(raw)
        if paths:
            self.check(Path(paths[0]))

    def browse(self) -> None:
        from tkinter import filedialog

        chosen = filedialog.askopenfilename(filetypes=[("Images ISO", "*.iso"), ("Tous fichiers", "*.*")])
        if chosen:
            self.check(Path(chosen))

    def _show(self, text: str) -> None:
        self.info.delete("1.0", "end")
        self.info.insert("1.0", text)

    def check(self, path: Path) -> None:
        self.current = None
        self.send_button.configure(state="disabled")
        self._show(f"Analyse de {path.name}...")
        self.progress.configure(value=0, maximum=100)

        def worker() -> None:
            try:
                result = inspect_iso(path)
            except OSError as exc:
                result = {"ok": False, "name": path.name, "errors": ["lecture impossible"], "sha256": ""}
            self.root.after(0, lambda: self._checked(result))

        threading.Thread(target=worker, daemon=True).start()

    def _checked(self, result: dict[str, Any]) -> None:
        self.current = result
        lines = [
            f"Fichier : {result.get('name')}",
            f"Taille  : {_human(int(result.get('size') or 0))}",
            f"SHA-256 : {result.get('sha256')}",
            f"Version MILES : {result.get('version') or 'inconnue'}",
            f"Installation A/B : {'oui' if result.get('ab_install') else 'non'}",
            f"Contrôles : {result.get('checks')}",
            "",
            "RÉSULTAT : " + ("OK — ISO complète" if result.get("ok") else "REFUSÉE"),
        ]
        lines.extend("  - " + err for err in result.get("errors", []))
        self._show("\n".join(lines))
        self.send_button.configure(state="normal" if result.get("ok") else "disabled")

    def save_settings(self) -> None:
        repo = self.repo_var.get().strip() or DEFAULT_REPO
        token = self.token_var.get().strip()
        config = dict(self.config)
        config["repo"] = repo
        if token:
            try:
                config["token_enc"] = protect_secret(token)
            except OSError:
                self._show("Impossible de chiffrer le jeton (DPAPI indisponible).")
                return
        save_config(config)
        self.config = config
        self.token_var.set("")
        self._show("Réglages enregistrés (jeton chiffré localement par DPAPI).")

    def _token(self) -> str:
        if self.token_var.get().strip():
            return self.token_var.get().strip()
        encrypted = self.config.get("token_enc")
        if not encrypted:
            return ""
        try:
            return unprotect_secret(str(encrypted))
        except (OSError, ValueError):
            return ""

    def send(self) -> None:
        if not self.current or not self.current.get("ok"):
            return
        repo = self.repo_var.get().strip() or DEFAULT_REPO
        token = self._token()
        if not repo or not token:
            self._show("Renseigne le dépôt privé et le jeton GitHub puis enregistre les réglages.")
            return
        self.save_settings()
        self.send_button.configure(state="disabled")
        iso_path = Path(self.current["path"])
        sha = str(self.current["sha256"])

        def progress(kind: str, done: int, total: int) -> None:
            percent = int(done * 100 / max(1, total))
            label = "ISO" if kind == "iso" else "empreinte"
            self.root.after(0, lambda: (self.progress.configure(value=percent), self._show(f"Envoi {label} : {percent}%")))

        def worker() -> None:
            try:
                outcome = publish_iso(iso_path, sha, repo, token, progress)
                message = (
                    "ISO envoyée dans le dépôt privé.\n"
                    f"Dépôt : {outcome['repo']}\nRelease : {outcome['tag']}\n"
                    f"Fichier : {outcome['asset']}\nSHA-256 : {outcome['sha256']}"
                )
            except (RuntimeError, OSError, ValueError) as exc:
                message = "Envoi refusé ou impossible : " + str(exc)[:200]
            self.root.after(0, lambda: self._show(message))
            self.root.after(0, lambda: self.send_button.configure(state="normal"))

        threading.Thread(target=worker, daemon=True).start()

    def run(self) -> None:
        self.root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Miles ISO Drop")
    parser.add_argument("--check", type=Path, help="vérifier une ISO sans interface")
    args = parser.parse_args()
    if args.check:
        result = inspect_iso(args.check)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    import tkinter as tk

    try:
        from tkinterdnd2 import TkinterDnD

        root = TkinterDnD.Tk()
    except Exception:  # noqa: BLE001
        root = tk.Tk()
    IsoDropApp(root).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
