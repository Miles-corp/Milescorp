"""Lecture seule de l'état du contrôleur de mise à jour A/B MILES.

Le Companion (utilisateur `miles`, membre du groupe `miles-update`) interroge
le socket Unix `/run/miles-ab/control.sock` avec le seul verbe `status`.
Aucune commande privilégiée (check/download/apply/reboot) n'est exposée ici.
"""

from __future__ import annotations

import json
import socket
from typing import Any

SOCKET_PATH = "/run/miles-ab/control.sock"
STATUS_TOKEN_FILE = "/etc/miles-ab-update/status.token"
MAX_REPLY = 64 * 1024
TIMEOUT = 6.0


class BoxStatusError(RuntimeError):
    """Contrôleur A/B indisponible ou réponse invalide."""


def call_status(timeout: float = TIMEOUT) -> dict[str, Any]:
    if not hasattr(socket, "AF_UNIX"):
        raise BoxStatusError("socket Unix indisponible sur ce système")
    payload = b'{"cmd":"status"}\n'
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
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
        raise BoxStatusError("le contrôleur A/B a refusé la lecture")
    reply.pop("ok", None)
    reply.pop("cmd", None)
    return reply


def read_status_token(path: str = STATUS_TOKEN_FILE) -> str:
    """Lit le jeton de lecture déposé par l'administrateur (fichier 0640 root:miles)."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""
