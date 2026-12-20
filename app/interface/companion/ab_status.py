"""Lecture et contrôle borné du contrôleur de mise à jour A/B MILES.

Le Companion (utilisateur `miles`, membre du groupe `miles-update`) interroge
le socket Unix `/run/miles-ab/control.sock`. Les verbes de contrôle
(`check`, `download`, `apply`, `reboot`, `auto_now`, `reboot_now`,
`restart_services`) ne sont accessibles qu'aux routes protégées par le jeton
de contrôle `control.token` ou à une session administrateur.
"""

from __future__ import annotations

import json
import socket
from typing import Any

SOCKET_PATH = "/run/miles-ab/control.sock"
STATUS_TOKEN_FILE = "/etc/miles-ab-update/status.token"
CONTROL_TOKEN_FILE = "/etc/miles-ab-update/control.token"
MAX_REPLY = 64 * 1024
TIMEOUT = 6.0
CONTROL_TIMEOUT = 120.0
ALLOWED_COMMANDS = {
    "status",
    "check",
    "download",
    "apply",
    "reboot",
    "auto_now",
    "reboot_now",
    "rollback",
    "restart_services",
}


class BoxStatusError(RuntimeError):
    """Contrôleur A/B indisponible ou réponse invalide."""


def call_controller(command: str, timeout: float | None = None) -> dict[str, Any]:
    """Envoyer une commande bornée au contrôleur A/B et renvoyer sa réponse."""
    if command not in ALLOWED_COMMANDS:
        raise BoxStatusError("commande contrôleur refusée")
    if not hasattr(socket, "AF_UNIX"):
        raise BoxStatusError("socket Unix indisponible sur ce système")
    deadline = float(timeout if timeout is not None else (CONTROL_TIMEOUT if command != "status" else TIMEOUT))
    payload = (json.dumps({"cmd": command}) + "\n").encode("utf-8")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(deadline)
            client.connect(SOCKET_PATH)
            client.sendall(payload)
            buffer = b""
            while not buffer.endswith(b"\n") and len(buffer) < MAX_REPLY:
                chunk = client.recv(4096)
                if not chunk:
                    break
                buffer += chunk
    except OSError as exc:
        raise BoxStatusError("contrôleur A/B indisponible") from exc
    try:
        reply = json.loads(buffer.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BoxStatusError("réponse du contrôleur A/B invalide") from exc
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        detail = reply.get("error") if isinstance(reply, dict) else ""
        raise BoxStatusError(str(detail or "le contrôleur A/B a refusé la demande")[:160])
    reply.pop("ok", None)
    reply.pop("cmd", None)
    return reply


def call_status(timeout: float = TIMEOUT) -> dict[str, Any]:
    return call_controller("status", timeout=timeout)


def _read_token(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def read_status_token(path: str = STATUS_TOKEN_FILE) -> str:
    """Lit le jeton de lecture déposé par l'administrateur (fichier 0640 root:miles)."""
    return _read_token(path)


def read_control_token(path: str = CONTROL_TOKEN_FILE) -> str:
    """Lit le jeton de contrôle (fichier 0640 root:miles)."""
    return _read_token(path)
