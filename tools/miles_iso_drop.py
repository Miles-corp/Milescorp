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

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from miles_ui import (  # noqa: E402
    ACCENT,
    BG,
    BG_CARD,
    BG_FIELD,
    BORDER,
    DANGER,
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
    autowrap,
    make_chip,
    mix,
)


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

        self.tk = tk
        self.current: Optional[dict[str, Any]] = None
        self.config = load_config()
        self.root = root
        self.repo_var = tk.StringVar(value=str(self.config.get("repo") or DEFAULT_REPO))
        self.token_var = tk.StringVar()

        self.shell = MilesShell(
            root,
            window_title="Miles ISO Drop — envoi privé des ISO MILES",
            app_name="MILES",
            tagline="ISO Drop",
            width=1140,
            height=760,
            min_width=1020,
            min_height=700,
        )
        self.theme = self.shell.theme
        self._build_shell_views()
        self._apply_connection_status()
        self.shell.show_view("send", animate=False)

    # -- Vues ---------------------------------------------------------------

    def _build_shell_views(self) -> None:
        shell = self.shell
        shell.add_view(
            "send",
            "Envoyer une ISO",
            "iso",
            "Envoyer une ISO",
            "Vérifiez une image MILES puis déposez-la dans le dépôt privé partagé.",
            self._build_send_view,
        )
        shell.add_view(
            "settings",
            "Réglages",
            "settings",
            "Réglages",
            "Dépôt GitHub privé et jeton d’envoi chiffré localement.",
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

    def _build_send_view(self, frame: Any) -> None:
        tk = self.tk
        theme = self.theme
        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 22))
        outer.grid_columnconfigure(0, weight=5, uniform="send")
        outer.grid_columnconfigure(1, weight=3, uniform="send")

        left = RoundedCard(outer, pad=22, radius=18, fill=BG_CARD, outline=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        body = left.body
        body.grid_columnconfigure(0, weight=1)

        head = tk.Frame(body, bg=BG_CARD)
        head.grid(row=0, column=0, sticky="ew")
        head.grid_columnconfigure(0, weight=1)
        tk.Label(
            head, text="Image ISO MILES", bg=BG_CARD, fg=TEXT, font=theme.font("card")
        ).grid(row=0, column=0, sticky="w")
        iso_head_sub = tk.Label(
            head,
            text="Fichier .iso MILES avec preseed, payload et installation A/B",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        )
        iso_head_sub.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        autowrap(iso_head_sub)
        make_chip(head, theme, "Dépôt privé", fg=ACCENT).grid(row=0, column=1, sticky="e")

        self.dropzone = DropZone(
            body,
            theme,
            title="Glissez une ISO MILES ici",
            subtitle="ou cliquez pour choisir un fichier .iso",
            command=self.browse,
            glyph="iso",
            height=148,
        )
        self.dropzone.grid(row=1, column=0, sticky="ew", pady=(16, 12))
        self._register_dropzone(self.dropzone)

        self.result_box = tk.Frame(body, bg=BG_CARD)
        self.result_box.grid(row=2, column=0, sticky="ew")
        self._render_placeholder("Aucun fichier sélectionné", "Les contrôles s’affichent dès qu’une ISO est choisie.")

        self.send_button = NeonButton(
            body,
            theme,
            "Envoyer l’ISO au dépôt privé  →",
            self.send,
            kind="primary",
            height=46,
        )
        self.send_button.grid(row=3, column=0, sticky="ew", pady=(16, 0))
        self.send_button.set_enabled(False)

        self.progress = NeonProgress(body, height=10, bg=BG_CARD)
        self.progress.grid(row=4, column=0, sticky="ew", pady=(16, 0))

        status_row = tk.Frame(body, bg=BG_CARD)
        status_row.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        self.send_status = tk.Label(
            status_row,
            text="En attente d’une image ISO.",
            bg=BG_CARD,
            fg=TEXT_DIM,
            font=theme.font("small"),
            anchor="w",
            justify="left",
        )
        self.send_status.pack(side="left", fill="x", expand=True)
        autowrap(self.send_status)

        right_col = tk.Frame(outer, bg=BG)
        right_col.grid(row=0, column=1, sticky="new")
        checks_card = RoundedCard(right_col, pad=20, radius=18, fill=BG_CARD, outline=BORDER)
        checks_card.pack(fill="x")
        cbody = checks_card.body
        tk.Label(
            cbody, text="Contrôles effectués", bg=BG_CARD, fg=TEXT, font=theme.font("card")
        ).pack(anchor="w")
        tk.Label(
            cbody,
            text="Chaque ISO est analysée avant tout envoi.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        ).pack(anchor="w", pady=(2, 12))
        for title, desc in (
            ("Preseed d’installation", "Présence du fichier preseed.cfg MILES."),
            ("Payload MILES", "Archive source complète et miles.py présent."),
            ("Version détectée", "Lecture de app/version.py dans la payload."),
            ("Installation A/B", "Scripts et preseed compatibles slots A/B."),
            ("Signature RAUC", "Certificat public RAUC embarqué."),
        ):
            self._check_info_row(cbody, title, desc)

        note = RoundedCard(right_col, pad=14, radius=14, fill="#0a1424", outline="#15263f")
        note.pack(fill="x", pady=(14, 0))
        tk.Label(
            note.body, text="Stockage privé uniquement", bg="#0a1424", fg=ACCENT, font=theme.font("small_bold")
        ).pack(anchor="w")
        note_text = tk.Label(
            note.body,
            text=(
                "L’ISO contient l’identité et le hash administrateur de la box. "
                "Tout dépôt non privé est refusé avant l’envoi."
            ),
            bg="#0a1424",
            fg=TEXT_DIM,
            font=theme.font("small"),
        )
        note_text.pack(anchor="w", fill="x", pady=(4, 0))
        autowrap(note_text)

    def _build_settings_view(self, frame: Any) -> None:
        tk = self.tk
        theme = self.theme
        outer = tk.Frame(frame, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 22))
        outer.grid_columnconfigure(0, weight=1, uniform="settings")
        outer.grid_columnconfigure(1, weight=1, uniform="settings")

        form_card = RoundedCard(outer, pad=22, radius=18, fill=BG_CARD, outline=BORDER)
        form_card.grid(row=0, column=0, sticky="new", padx=(0, 16))
        body = form_card.body
        tk.Label(body, text="Dépôt privé & jeton", bg=BG_CARD, fg=TEXT, font=theme.font("card")).pack(anchor="w")
        settings_desc = tk.Label(
            body,
            text="Le dépôt doit rester privé. Le jeton est chiffré localement par DPAPI Windows.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        )
        settings_desc.pack(anchor="w", fill="x", pady=(4, 14))
        autowrap(settings_desc)
        tk.Label(body, text="Dépôt (owner/nom)", bg=BG_CARD, fg=TEXT_DIM, font=theme.font("small_bold")).pack(anchor="w", pady=(0, 6))
        self.repo_entry = NeonEntry(body, theme, self.repo_var, width=38)
        self.repo_entry.pack(fill="x")
        tk.Label(body, text="Jeton GitHub", bg=BG_CARD, fg=TEXT_DIM, font=theme.font("small_bold")).pack(anchor="w", pady=(12, 6))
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
            "Enregistrer les réglages",
            self.save_settings,
            kind="primary",
            height=42,
            width=206,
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

        info_card = RoundedCard(outer, pad=22, radius=18, fill=BG_CARD, outline=BORDER)
        info_card.grid(row=0, column=1, sticky="new")
        ibody = info_card.body
        tk.Label(ibody, text="Stockage privé & sécurité", bg=BG_CARD, fg=TEXT, font=theme.font("card")).pack(anchor="w")
        tk.Label(
            ibody,
            text="Les images MILES ne doivent jamais être publiées ouvertement.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=theme.font("small"),
        ).pack(anchor="w", pady=(4, 14))
        self._info_row(ibody, "Dépôt privé", "Miles-corp/miles-iso-private · release isos")
        self._info_row(ibody, "Contrôle avant envoi", "Refus explicite si le dépôt n’est pas privé")
        self._info_row(ibody, "Jeton local", "Chiffré DPAPI Windows, jamais affiché ni journalisé")
        self._info_row(ibody, "Clé de signature", "Aucune clé privée OTA n’est stockée dans cet outil")

    def _info_row(self, parent: Any, title: str, description: str) -> None:
        tk = self.tk
        theme = self.theme
        row = tk.Frame(parent, bg="#0a1424", highlightthickness=1, highlightbackground="#162a46")
        row.pack(fill="x", pady=4)
        inner = tk.Frame(row, bg="#0a1424")
        inner.pack(fill="x", padx=12, pady=9)
        tk.Label(inner, text=title, bg="#0a1424", fg=TEXT, font=theme.font("small_bold")).pack(anchor="w")
        desc_label = tk.Label(inner, text=description, bg="#0a1424", fg=TEXT_MUTED, font=theme.font("tiny"))
        desc_label.pack(anchor="w", fill="x", pady=(2, 0))
        autowrap(desc_label)

    def _check_info_row(self, parent: Any, title: str, description: str) -> None:
        tk = self.tk
        theme = self.theme
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", pady=5)
        dot = tk.Canvas(row, width=20, height=20, bg=BG_CARD, highlightthickness=0, bd=0)
        dot.pack(side="left", anchor="n")
        dot.create_oval(4, 4, 16, 16, fill="#0e2a40", outline="#245174", width=1)
        dot.create_oval(8.5, 8.5, 11.5, 11.5, fill=ACCENT, outline="")
        text_box = tk.Frame(row, bg=BG_CARD)
        text_box.pack(side="left", padx=(8, 0), fill="x", expand=True)
        tk.Label(text_box, text=title, bg=BG_CARD, fg=TEXT, font=theme.font("small_bold"), anchor="w").pack(fill="x")
        check_desc = tk.Label(
            text_box, text=description, bg=BG_CARD, fg=TEXT_MUTED, font=theme.font("tiny"), anchor="w",
            justify="left",
        )
        check_desc.pack(fill="x", pady=(1, 0))
        autowrap(check_desc, minimum=120)

    def _register_dropzone(self, zone: Any) -> None:
        try:
            from tkinterdnd2 import DND_FILES

            zone.drop_target_register(DND_FILES)
            zone.dnd_bind("<<Drop>>", self._on_drop)
            zone.dnd_bind("<<DropEnter>>", lambda _e: zone.set_drag(True))
            zone.dnd_bind("<<DropLeave>>", lambda _e: zone.set_drag(False))
        except Exception:  # noqa: BLE001
            pass

    # -- État / réglages ----------------------------------------------------

    def _apply_connection_status(self) -> None:
        token = self._token()
        repo = self.repo_var.get().strip() or DEFAULT_REPO
        if token:
            self.shell.set_status("Connecté", repo.split("/")[-1], "ok")
        else:
            self.shell.set_status("Jeton requis", "Ouvrir Réglages", "warn")
        if hasattr(self, "settings_feedback"):
            if self.config.get("token_enc"):
                self.settings_feedback.configure(text="Jeton enregistré localement (DPAPI).", fg=SUCCESS)
            else:
                self.settings_feedback.configure(text="Aucun jeton enregistré.", fg=TEXT_MUTED)

    def _render_placeholder(self, title: str, subtitle: str) -> None:
        tk = self.tk
        theme = self.theme
        for child in self.result_box.winfo_children():
            child.destroy()
        box = tk.Frame(self.result_box, bg="#0a1424", highlightthickness=1, highlightbackground="#162a46")
        box.pack(fill="x")
        inner = tk.Frame(box, bg="#0a1424")
        inner.pack(fill="x", padx=14, pady=14)
        tk.Label(inner, text=title, bg="#0a1424", fg=TEXT_DIM, font=theme.font("body_bold"), anchor="w").pack(fill="x")
        tk.Label(inner, text=subtitle, bg="#0a1424", fg=TEXT_MUTED, font=theme.font("small"), anchor="w").pack(fill="x", pady=(2, 0))

    # -- Analyse ISO --------------------------------------------------------

    def _on_drop(self, event: Any) -> None:
        raw = str(event.data)
        paths = self.root.tk.splitlist(raw)
        self.dropzone.set_drag(False)
        if paths:
            self.check(Path(paths[0]))

    def browse(self) -> None:
        from tkinter import filedialog

        chosen = filedialog.askopenfilename(filetypes=[("Images ISO", "*.iso"), ("Tous fichiers", "*.*")])
        if chosen:
            self.check(Path(chosen))

    def check(self, path: Path) -> None:
        self.current = None
        self.send_button.set_enabled(False)
        self.progress.reset()
        self.dropzone.set_file(path.name, "Analyse de l’ISO en cours…", ok=True)
        self.send_status.configure(text=f"Analyse de {path.name}…", fg=ACCENT)
        self._render_placeholder("Analyse en cours", "Lecture de la structure ISO et calcul de l’empreinte…")
        self.shell.log(f"Analyse de l’ISO {path.name}…", "info")

        def worker() -> None:
            try:
                result = inspect_iso(path)
            except OSError:
                result = {"ok": False, "name": path.name, "size": 0, "errors": ["lecture impossible"], "sha256": "", "checks": {}}
            self.shell.post( lambda r=result: self._checked(r))

        threading.Thread(target=worker, daemon=True).start()

    def _checked(self, result: dict[str, Any]) -> None:
        self.current = result
        ok = bool(result.get("ok"))
        size = int(result.get("size") or 0)
        version = result.get("version") or "inconnue"
        name = str(result.get("name") or "ISO")
        if ok:
            self.dropzone.set_file(name, f"{_human(size)} · version {version} · contrôles OK", ok=True)
            self.send_status.configure(text="Vérifications terminées. Prête à envoyer.", fg=SUCCESS)
            self.shell.log(f"ISO vérifiée : {name} (version {version}).", "success")
            self.shell.toast("ISO vérifiée", f"Version {version} · prête à envoyer.", "success")
        else:
            self.dropzone.set_file(name, "Contrôles refusés — voir le détail ci-dessous", ok=False)
            self.send_status.configure(text="ISO refusée : corrigez le fichier avant l’envoi.", fg=DANGER)
            first_error = (result.get("errors") or ["contrôles refusés"])[0]
            self.shell.log(f"ISO refusée : {name} — {first_error}.", "error")
            self.shell.toast("ISO refusée", str(first_error), "error")
        self._render_result(result)
        self.send_button.set_enabled(ok)

    def _render_result(self, result: dict[str, Any]) -> None:
        tk = self.tk
        theme = self.theme
        for child in self.result_box.winfo_children():
            child.destroy()
        ok = bool(result.get("ok"))
        accent = SUCCESS if ok else DANGER
        box = tk.Frame(self.result_box, bg="#0a1424", highlightthickness=1, highlightbackground=mix("#0a1424", accent, 0.45))
        box.pack(fill="x")
        inner = tk.Frame(box, bg="#0a1424")
        inner.pack(fill="x", padx=14, pady=12)
        head = tk.Frame(inner, bg="#0a1424")
        head.pack(fill="x")
        icon = tk.Canvas(head, width=34, height=34, bg="#0a1424", highlightthickness=0, bd=0)
        icon.pack(side="left", anchor="n")
        icon.create_oval(2, 2, 32, 32, fill=mix("#0a1424", accent, 0.18), outline=accent, width=1.5)
        if ok:
            icon.create_line(10, 18, 15, 23, 24, 11, fill=accent, width=2.5, capstyle="round")
        else:
            icon.create_line(11, 11, 23, 23, fill=accent, width=2.5, capstyle="round")
            icon.create_line(23, 11, 11, 23, fill=accent, width=2.5, capstyle="round")
        titles = tk.Frame(head, bg="#0a1424")
        titles.pack(side="left", padx=(10, 0), fill="x", expand=True)
        tk.Label(
            titles,
            text="ISO complète — prête à envoyer" if ok else "ISO refusée",
            bg="#0a1424",
            fg=SUCCESS if ok else DANGER,
            font=theme.font("body_bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            titles,
            text=f"{result.get('name')} · {_human(int(result.get('size') or 0))}",
            bg="#0a1424",
            fg=TEXT_DIM,
            font=theme.font("small"),
            anchor="w",
        ).pack(anchor="w", pady=(1, 0))

        chips = tk.Frame(inner, bg="#0a1424")
        chips.pack(fill="x", pady=(10, 0))
        version = result.get("version") or "inconnue"
        make_chip(chips, theme, f"Version {version}", fg=ACCENT).pack(side="left", padx=(0, 6))
        checks = result.get("checks") if isinstance(result.get("checks"), dict) else {}
        ab_ok = bool(result.get("ab_install")) and bool(checks.get("ab_preseed", result.get("ab_install")))
        if result.get("ab_install") or checks.get("ab_preseed"):
            make_chip(chips, theme, "A/B prêt" if ab_ok else "A/B partiel", fg=SUCCESS if ab_ok else WARNING).pack(side="left", padx=(0, 6))
        if checks.get("rauc"):
            make_chip(chips, theme, "RAUC", fg=SUCCESS).pack(side="left", padx=(0, 6))
        if checks.get("preseed"):
            make_chip(chips, theme, "Preseed", fg=SUCCESS).pack(side="left", padx=(0, 6))
        if checks.get("payload"):
            make_chip(chips, theme, "Payload", fg=SUCCESS).pack(side="left", padx=(0, 6))

        sha = str(result.get("sha256") or "")
        if sha:
            tk.Label(
                inner, text="SHA-256", bg="#0a1424", fg=TEXT_MUTED, font=theme.font("tiny_bold"), anchor="w"
            ).pack(anchor="w", pady=(10, 3))
            sha_entry = tk.Entry(
                inner,
                bg=BG_FIELD,
                fg=TEXT_DIM,
                readonlybackground=BG_FIELD,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground="#172b47",
                highlightcolor="#244569",
                font=theme.font("mono_small"),
            )
            sha_entry.insert(0, sha)
            sha_entry.configure(state="readonly")
            sha_entry.pack(fill="x")

        errors = result.get("errors") or []
        if errors:
            tk.Label(
                inner, text="Points à corriger", bg="#0a1424", fg=DANGER, font=theme.font("tiny_bold"), anchor="w"
            ).pack(anchor="w", pady=(10, 2))
            for error in errors[:6]:
                tk.Label(
                    inner,
                    text="• " + str(error),
                    bg="#0a1424",
                    fg="#ffb7c2",
                    font=theme.font("small"),
                    anchor="w",
                    justify="left",
                    wraplength=470,
                ).pack(anchor="w")

    # -- Réglages -----------------------------------------------------------

    def save_settings(self) -> bool:
        repo = self.repo_var.get().strip() or DEFAULT_REPO
        token = self.token_var.get().strip()
        config = dict(self.config)
        config["repo"] = repo
        if token:
            try:
                config["token_enc"] = protect_secret(token)
            except OSError:
                self.shell.log("Chiffrement du jeton impossible (DPAPI indisponible).", "error")
                self.shell.toast("Jeton non enregistré", "DPAPI Windows est indisponible.", "error")
                return False
        save_config(config)
        self.config = config
        self.token_var.set("")
        self.repo_var.set(repo)
        self.shell.log(f"Réglages enregistrés (dépôt {repo}, jeton chiffré localement).", "success")
        self.shell.toast("Réglages enregistrés", "Dépôt privé et jeton mis à jour.", "success")
        self._apply_connection_status()
        return True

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

    # -- Envoi --------------------------------------------------------------

    def send(self) -> None:
        if not self.current or not self.current.get("ok"):
            self.shell.log("Aucune ISO valide sélectionnée.", "warn")
            self.shell.toast("Aucune ISO valide", "Choisissez d’abord une ISO vérifiée.", "warn")
            return
        repo = self.repo_var.get().strip() or DEFAULT_REPO
        token = self._token()
        if not repo or not token:
            self.shell.log("Renseigne le dépôt privé et le jeton GitHub puis enregistre les réglages.", "warn")
            self.shell.toast("Réglages requis", "Renseignez le dépôt privé et le jeton GitHub.", "warn")
            self.shell.show_view("settings")
            return
        if not self.save_settings():
            return
        self.send_button.set_enabled(False)
        self.progress.reset()
        self.send_status.configure(text="Préparation de l’envoi…", fg=ACCENT)
        iso_path = Path(self.current["path"])
        sha = str(self.current["sha256"])

        def progress(kind: str, done: int, total: int) -> None:
            percent = int(done * 100 / max(1, total))
            label = "Envoi ISO" if kind == "iso" else "Empreinte"
            mapped = percent if kind == "iso" else min(percent, 100)
            self.shell.post( lambda m=mapped, lab=label, pct=percent: self._on_send_progress(lab, pct, m))

        def worker() -> None:
            try:
                outcome = publish_iso(iso_path, sha, repo, token, progress)
                self.shell.post( lambda o=outcome: self._send_done(o))
            except (RuntimeError, OSError, ValueError) as exc:
                message = "Envoi refusé ou impossible : " + str(exc)[:200]
                self.shell.post( lambda m=message: self._send_failed(m))
            finally:
                self.shell.post( lambda: self.send_button.set_enabled(bool(self.current and self.current.get("ok"))))

        threading.Thread(target=worker, daemon=True).start()

    def _on_send_progress(self, label: str, percent: int, mapped: int) -> None:
        self.progress.set(mapped)
        self.send_status.configure(text=f"{label} : {percent} %", fg=ACCENT)

    def _send_done(self, outcome: dict[str, Any]) -> None:
        self.progress.set(100)
        message = (
            "ISO envoyée dans le dépôt privé — "
            f"{outcome['repo']} · release {outcome['tag']} · {outcome['asset']}"
        )
        self.send_status.configure(text=message, fg=SUCCESS)
        if self.current:
            size = int(self.current.get("size") or 0)
            version = self.current.get("version") or "inconnue"
            self.dropzone.set_file(
                str(self.current.get("name") or "ISO"),
                f"{_human(size)} · version {version} · envoyée dans {outcome['repo']}",
                ok=True,
            )
        self.shell.log(
            f"ISO envoyée : {outcome['asset']} → {outcome['repo']} (release {outcome['tag']}).", "success"
        )
        self.shell.toast(
            "ISO envoyée",
            f"{outcome['asset']} · {outcome['repo']} · release {outcome['tag']}",
            "success",
        )

    def _send_failed(self, message: str) -> None:
        self.send_status.configure(text=message, fg=DANGER)
        self.shell.log(message, "error")
        self.shell.toast("Envoi impossible", message, "error")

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
    if os.environ.get("MILES_UI", "").strip().lower() != "tk":
        try:
            from miles_web_apps import launch_iso_web

            launch_iso_web()
            return 0
        except Exception as exc:  # noqa: BLE001
            print(
                f"Interface web indisponible, repli Tkinter : {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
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
