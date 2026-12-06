"""Outils du mode développeur pour le site Miles Companion.

Principe : **aucun shell libre**. Trois primitives seulement, toutes bornées :

``run_miles_command``
    Exécute une commande MILES d'une liste fermée (``/status``, ``/provider``,
    ``/memory``, ``/help``) en lançant le CLI avec une entrée simulée.

``system_logs``
    Lit les dernières lignes des services MILES (journalctl si le compte peut
    lire le journal, sinon les fichiers de provisionnement), avec la raison
    exacte quand la lecture est refusée.

``network_state``
    Lit l'état réseau réel (interfaces, adresses, NetworkManager, WiFi) et
    déclare « indisponible » plutôt que d'inventer.

Chaque fonction renvoie un dictionnaire prêt pour le JSON et ne lève jamais
d'exception vers l'appelant : l'erreur est une donnée, pas un plantage.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

#: Commandes MILES autorisées (identifiant -> description courte).
ALLOWED_COMMANDS: dict[str, str] = {
    "/status": "État de MILES",
    "/provider": "Fournisseur actif",
    "/memory": "Souvenirs récents",
    "/help": "Commandes disponibles",
}

_MAX_OUTPUT = 8000
_TIMEOUT_S = 25


def _repo_root() -> Path:
    """Racine du dépôt, déduite de l'emplacement de ce module."""
    return Path(__file__).resolve().parents[3]


def _python() -> str:
    """Interpréteur à utiliser : venv du dépôt, puis python3, puis l'hôte."""
    root = _repo_root()
    for candidate in (
        root / ".venv" / "bin" / "python3",
        root / ".venv" / "Scripts" / "python.exe",
    ):
        if candidate.exists():
            return str(candidate)
    found = shutil.which("python3")
    if found:
        return found
    # Windows de développement : « python3 » n'existe pas, l'interpréteur
    # courant est toujours valable.
    return sys.executable or "python3"


def commands_catalog() -> list[dict[str, str]]:
    """Liste fermée des commandes proposées par l'interface."""
    return [{"id": key, "label": value} for key, value in ALLOWED_COMMANDS.items()]


def run_miles_command(command: str) -> dict[str, Any]:
    """Exécute une commande MILES autorisée et renvoie sa sortie brute."""
    command = (command or "").strip()
    if command not in ALLOWED_COMMANDS:
        return {
            "ok": False,
            "command": command,
            "error": "Commande non autorisée.",
        }
    root = _repo_root()
    entry = root / "miles.py"
    if not entry.exists():
        return {"ok": False, "command": command, "error": "miles.py introuvable."}

    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": "fr_FR.UTF-8",
        "LC_ALL": "fr_FR.UTF-8",
        "PYTHONIOENCODING": "utf-8",
    }
    try:
        proc = subprocess.run(
            [_python(), str(entry)],
            input=f"{command}\n/quit\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT_S,
            cwd=str(root),
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "command": command,
            "error": f"Délai dépassé ({_TIMEOUT_S} s).",
        }
    except OSError as exc:
        return {"ok": False, "command": command, "error": type(exc).__name__}

    output = (proc.stdout or "") + (proc.stderr or "")
    return {
        "ok": proc.returncode == 0,
        "command": command,
        "exit_code": proc.returncode,
        "output": output[-_MAX_OUTPUT:],
    }


def _read_tail(path: Path, lines: int) -> str:
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(content[-lines:])


def system_logs(lines: int = 150) -> dict[str, Any]:
    """Dernières lignes des services MILES, avec la source réellement lue."""
    lines = max(20, min(int(lines), 500))
    journalctl = shutil.which("journalctl")
    if journalctl:
        try:
            proc = subprocess.run(
                [
                    journalctl,
                    "-u", "miles",
                    "-u", "miles-companion",
                    "-n", str(lines),
                    "--no-pager",
                    "-o", "short-iso",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return {
                    "available": True,
                    "source": "journalctl",
                    "content": proc.stdout[-_MAX_OUTPUT * 2:],
                }
            reason = (proc.stderr or "").strip() or "journal vide"
        except (subprocess.TimeoutExpired, OSError) as exc:
            reason = type(exc).__name__
    else:
        reason = "journalctl absent"

    # Repli : journaux de provisionnement, lisibles sans privilège.
    fallback = Path("/var/log/miles-provision.log")
    content = _read_tail(fallback, lines)
    if content:
        return {
            "available": True,
            "source": str(fallback),
            "reason": f"journal indisponible ({reason})",
            "content": content,
        }
    return {
        "available": False,
        "source": None,
        "reason": f"journal indisponible ({reason}) et {fallback} illisible",
        "content": "",
    }


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, type(exc).__name__


def network_state() -> dict[str, Any]:
    """État réseau réel : interfaces, adresses, NetworkManager, WiFi."""
    result: dict[str, Any] = {"available": True, "interfaces": [], "wifi": None}

    if shutil.which("ip"):
        code, out = _run(["ip", "-4", "-o", "addr", "show"])
        if code == 0:
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 4:
                    result["interfaces"].append(
                        {"name": parts[1], "address": parts[3]}
                    )

    nmcli = shutil.which("nmcli")
    if not nmcli:
        result["wifi"] = {"available": False, "reason": "NetworkManager absent"}
        return result

    code, out = _run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    devices = []
    if code == 0:
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) >= 4:
                devices.append(
                    {
                        "device": parts[0],
                        "type": parts[1],
                        "state": parts[2],
                        "connection": parts[3],
                    }
                )
    result["devices"] = devices

    wifi_devices = [d["device"] for d in devices if d["type"] == "wifi"]
    if not wifi_devices:
        result["wifi"] = {"available": False, "reason": "aucune interface WiFi"}
        return result

    code, out = _run(["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list"])
    if code != 0:
        result["wifi"] = {
            "available": False,
            "reason": (out.strip() or "scan refusé")[:300],
        }
        return result
    networks = []
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) >= 3 and parts[0]:
            networks.append(
                {"ssid": parts[0], "signal": parts[1], "security": parts[2]}
            )
    result["wifi"] = {"available": True, "networks": networks[:40]}
    return result


def data_state(data_dir: Path) -> dict[str, Any]:
    """Taille et fichiers de l'état local (sans jamais lire le contenu)."""
    files = []
    total = 0
    if not data_dir.is_dir():
        return {"available": False, "reason": "dossier absent", "files": []}
    try:
        for item in sorted(data_dir.rglob("*")):
            if item.is_file():
                size = item.stat().st_size
                total += size
                files.append(
                    {"name": item.relative_to(data_dir).as_posix(), "bytes": size}
                )
    except OSError as exc:
        return {"available": False, "reason": type(exc).__name__, "files": []}
    return {"available": True, "total_bytes": total, "files": files[:200]}
