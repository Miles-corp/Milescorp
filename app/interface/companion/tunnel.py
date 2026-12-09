"""Client du helper de tunnel ngrok privilégié (aucun privilège côté site).

Ce module envoie du JSON sur un socket Unix. Le jeton ngrok n'est **jamais**
journalisé : ni ici, ni par l'appelant, ni dans les erreurs remontées.
"""

from __future__ import annotations

import json
import socket
from typing import Any, Optional

SOCKET_PATH = "/run/miles-tunnel/control.sock"
MAX_REPLY = 64 * 1024
TIMEOUTS = {
    "status": 15.0,
    "set": 60.0,
    "start": 45.0,
    "stop": 45.0,
    "restart": 60.0,
}


class TunnelError(RuntimeError):
    """Helper indisponible, réponse invalide ou opération refusée."""


def call(command: str, timeout: Optional[float] = None, **fields: Any) -> dict[str, Any]:
    """Envoyer une commande au helper et renvoyer sa réponse JSON."""
    if command not in TIMEOUTS:
        raise TunnelError("commande tunnel inconnue")
    if not hasattr(socket, "AF_UNIX"):
        # Windows sans AF_UNIX (ou noyau sans support) : le helper n'existe
        # que sur la box Linux, on le dit au lieu de lever AttributeError.
        raise TunnelError("helper tunnel indisponible sur ce système")
    payload = {"cmd": command, **fields}
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
    except (TypeError, ValueError) as exc:
        raise TunnelError("paramètres tunnel invalides") from exc
    if len(data) > 4096:
        raise TunnelError("paramètres tunnel trop longs")
    deadline = timeout or TIMEOUTS[command]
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
    except OSError as exc:
        raise TunnelError("helper tunnel indisponible") from exc
    try:
        reply = json.loads(buffer.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TunnelError("réponse tunnel invalide") from exc
    if not isinstance(reply, dict):
        raise TunnelError("réponse tunnel invalide")
    return reply
