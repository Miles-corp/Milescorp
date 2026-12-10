"""Client du helper de mise à jour privilégié.

Le site n'a aucun privilège : il envoie du JSON sur le socket Unix du helper.
Aucun secret (clé privée, jeton) ne transite par ce module.
"""

from __future__ import annotations

import json
import socket
import time
from typing import Any, Optional

SOCKET_PATH = "/run/miles-update/control.sock"
MAX_REPLY = 64 * 1024
TIMEOUTS = {
    "status": 20.0,
    "check": 90.0,
    "apply": 300.0,
    "rollback": 180.0,
}


class UpdateError(RuntimeError):
    """Helper indisponible, réponse invalide ou opération refusée."""


def call(command: str, timeout: Optional[float] = None, **fields: Any) -> dict[str, Any]:
    """Envoyer une commande au helper et renvoyer sa réponse JSON."""
    if command not in TIMEOUTS:
        raise UpdateError("commande de mise à jour inconnue")
    if not hasattr(socket, "AF_UNIX"):
        raise UpdateError("helper de mise à jour indisponible sur ce système")
    payload = {"cmd": command, **fields}
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
    except (TypeError, ValueError) as exc:
        raise UpdateError("paramètres de mise à jour invalides") from exc
    if len(data) > 4096:
        raise UpdateError("paramètres de mise à jour trop longs")
    deadline = timeout or TIMEOUTS[command]
    buffer = b""
    for attempt in range(2):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(deadline)
                client.connect(SOCKET_PATH)
                client.sendall(data)
                buffer = b""
                while not buffer.endswith(b"\n") and len(buffer) < MAX_REPLY:
                    chunk = client.recv(4096)
                    if not chunk:
                        break
                    buffer += chunk
            break
        except OSError as exc:
            # Course au premier boot : le socket du helper peut apparaître
            # quelques centaines de ms après le Companion. On réessaie une
            # fois pour les lectures ; jamais pour apply/rollback.
            if command in ("status", "check") and attempt == 0:
                time.sleep(0.5)
                continue
            raise UpdateError("helper de mise à jour indisponible") from exc
    try:
        reply = json.loads(buffer.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("réponse de mise à jour invalide") from exc
    if not isinstance(reply, dict):
        raise UpdateError("réponse de mise à jour invalide")
    return reply
