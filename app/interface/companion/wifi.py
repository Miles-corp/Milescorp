"""Client du helper Wi-Fi privilégié (aucun privilège côté site).

Ce module se contente d'envoyer du JSON sur un socket Unix. Il ne journalise
jamais la requête : elle peut contenir le PSK.
"""

from __future__ import annotations

import json
import socket
from typing import Any, Optional

SOCKET_PATH = "/run/miles-wifi/control.sock"
MAX_REPLY = 64 * 1024
TIMEOUTS = {
    "status": 15.0,
    "scan": 30.0,
    "connect": 75.0,
    "disconnect": 60.0,
    "setup_ap_enter": 75.0,
    "setup_ap_leave": 75.0,
}


class WifiError(RuntimeError):
    """Helper indisponible, réponse invalide ou opération refusée."""


def call(command: str, timeout: Optional[float] = None, **fields: Any) -> dict[str, Any]:
    """Envoyer une commande au helper et renvoyer sa réponse JSON."""
    if command not in TIMEOUTS:
        raise WifiError("commande Wi-Fi inconnue")
    if not hasattr(socket, "AF_UNIX"):
        # Windows sans AF_UNIX (ou noyau sans support) : le helper n'existe
        # que sur la box Linux, on le dit au lieu de lever AttributeError.
        raise WifiError("helper Wi-Fi indisponible sur ce système")
    payload = {"cmd": command, **fields}
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
    except (TypeError, ValueError) as exc:
        raise WifiError("paramètres Wi-Fi invalides") from exc
    if len(data) > 4096:
        raise WifiError("paramètres Wi-Fi trop longs")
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
        raise WifiError("helper Wi-Fi indisponible") from exc
    try:
        reply = json.loads(buffer.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WifiError("réponse Wi-Fi invalide") from exc
    if not isinstance(reply, dict):
        raise WifiError("réponse Wi-Fi invalide")
    return reply
