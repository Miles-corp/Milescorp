"""Découverte et contrôle locale des aspirateurs iRobot Roomba.

La box découvre seule les Roomba présents sur le réseau local via le protocole
iRobot (broadcast UDP « irobotmcs » sur le port 5678). La réponse contient le
modèle (SKU), le nom, l'adresse IP, le firmware et l'identifiant BLID ; aucun
appel au cloud iRobot n'est nécessaire pour la découverte.

Le contrôle local utilise le protocole MQTT/TLS (port 8883) des modèles
v1/v2/v3 (séries 600/800/900, e/i/j, Combo) avec l'identifiant BLID et le
mot de passe local de la Roomba. Ce mot de passe est un secret stocké
uniquement sur la box (fichier 0600), jamais renvoyé ni journalisé. Les
modèles « Matter-first » (protocole v4) ne sont pas contrôlables par cette
voie locale.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import ssl
import struct
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Iterable, Optional

DISCOVERY_PORT = 5678
DISCOVERY_PAYLOAD = b"irobotmcs"
MQTT_TLS_PORT = 8883

#: Commandes locales sûres exposées par MILES.
ALLOWED_COMMANDS = ("clean", "start", "pause", "stop", "resume", "dock", "find")

_KNOWN_SKUS = {
    "R675020": "Roomba 675",
    "R690020": "Roomba 690",
    "R695020": "Roomba 695",
    "R960060": "Roomba 960",
    "R980020": "Roomba 980",
    "R985020": "Roomba 985",
    "R9600": "Roomba 960",
    "R9800": "Roomba 980",
}


def model_from_sku(sku: str) -> str:
    """Traduire le SKU iRobot en nom de modèle lisible."""
    clean = (sku or "").strip().upper()
    if not clean:
        return "Roomba (modèle inconnu)"
    if clean in _KNOWN_SKUS:
        return _KNOWN_SKUS[clean]
    # Séries 600/800/900 : SKU du type R675020 -> chiffres 675.
    if clean.startswith("R") and len(clean) >= 4 and clean[1:4].isdigit():
        series = int(clean[1:4])
        if 600 <= series <= 999:
            return f"Roomba {series}"
    # Séries e/i/j/s et Braava m : SKU du type i7158, j7558, e5150, m6110.
    if len(clean) >= 2 and clean[0] in "EIJSM" and clean[1].isdigit():
        family = clean[0].lower()
        if family == "m":
            return f"Braava m{clean[1]}"
        return f"Roomba {family}{clean[1]}"
    return f"iRobot (SKU {sku.strip()[:16]})"


def control_protocol(version: Any, proto: Any = "") -> str:
    """Retourner le protocole de contrôle local possible pour cette Roomba."""
    ver = str(version or "").strip().lower()
    p = str(proto or "").strip().lower()
    if ver == "4" or p in ("matter", "v4"):
        return "unsupported"
    if p == "http" or ver == "1":
        return "http-v1"
    if p == "mqtt" or ver in ("2", "3", ""):
        return "mqtt-tls"
    return "unknown"


def parse_announcement(payload: bytes | str, sender: str = "") -> Optional[dict[str, Any]]:
    """Analyser une réponse de découverte iRobot ; None si ce n'en est pas une."""
    try:
        text = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else payload
        if not text or text.strip() == DISCOVERY_PAYLOAD.decode("ascii"):
            return None
        data = json.loads(text)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    hostname = str(data.get("hostname") or "").strip()
    if not hostname.startswith(("Roomba-", "iRobot-")):
        return None
    blid = hostname.split("-", 1)[1].strip() if "-" in hostname else ""
    ip = str(data.get("ip") or sender or "").strip()
    if not ip:
        return None
    sku = str(data.get("sku") or "").strip()
    version = data.get("ver")
    proto = data.get("proto")
    return {
        "id": blid or ip,
        "kind": "roomba",
        "name": str(data.get("robotname") or "Roomba").strip()[:80],
        "model": model_from_sku(sku),
        "sku": sku,
        "ip": ip,
        "mac": str(data.get("mac") or "").strip(),
        "firmware": str(data.get("sw") or "").strip(),
        "hardware": str(version or "").strip(),
        "proto": str(proto or "").strip(),
        "blid": blid,
        "control": control_protocol(version, proto),
        "capabilities": data.get("cap") if isinstance(data.get("cap"), dict) else {},
    }


def _default_targets() -> list[str]:
    """Adresses de diffusion : broadcast global + broadcast du sous-réseau."""
    targets = ["255.255.255.255"]
    hostname = socket.gethostname()
    try:
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith(("127.", "169.254.")):
                continue
            targets.append(".".join(ip.split(".")[:3] + ["255"]))
    except OSError:
        pass
    return list(dict.fromkeys(targets))


def discover_roombas(
    timeout: float = 8.0,
    *,
    targets: Optional[Iterable[str]] = None,
    target_port: Optional[int] = None,
    bind_port: int = DISCOVERY_PORT,
    repeat_interval: float = 2.0,
) -> list[dict[str, Any]]:
    """Chercher les Roomba sur le réseau local ; retourne une liste sans secret."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return []
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    except OSError:
        pass
    if hasattr(socket, "SIO_UDP_CONNRESET"):
        # Windows : désactive WSAECONNRESET (ICMP port unreachable) qui
        # interrompait la boucle de découverte avant la réponse du Roomba.
        try:
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        except OSError:
            pass
    sock.settimeout(0.4)
    try:
        sock.bind(("", int(bind_port)))
    except OSError:
        # Port occupé : on continue sur un port éphémère (réponses unicast).
        try:
            sock.bind(("", 0))
        except OSError:
            sock.close()
            return []
    port = int(target_port or DISCOVERY_PORT)
    addresses = list(targets) if targets is not None else _default_targets()
    found: dict[str, dict[str, Any]] = {}
    started = time.time()
    last_send = 0.0
    try:
        while time.time() - started < timeout:
            now = time.time()
            if now - last_send >= repeat_interval or last_send == 0.0:
                for address in addresses:
                    try:
                        sock.sendto(DISCOVERY_PAYLOAD, (address, port))
                    except OSError:
                        continue
                last_send = now
            try:
                data, peer = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(0.05)
                continue
            device = parse_announcement(data, peer[0])
            if device is not None:
                found[device["id"]] = device
    finally:
        sock.close()
    return list(found.values())


# --------------------------------------------------------------------------
# Client MQTT/TLS minimal (sans dépendance externe)
# --------------------------------------------------------------------------

def _mqtt_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length:
            byte |= 0x80
        out.append(byte)
        if not length:
            return bytes(out)


def _mqtt_string(value: str | bytes) -> bytes:
    raw = value if isinstance(value, bytes) else value.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def mqtt_connect_packet(client_id: str, username: str, password: str) -> bytes:
    variable = _mqtt_string("MQTT") + bytes([4, 0xC2]) + struct.pack("!H", 60)
    payload = _mqtt_string(client_id) + _mqtt_string(username) + _mqtt_string(password)
    body = variable + payload
    return bytes([0x10]) + _mqtt_remaining_length(len(body)) + body


def mqtt_publish_packet(topic: str, payload: bytes | str) -> bytes:
    raw = payload if isinstance(payload, bytes) else payload.encode("utf-8")
    body = _mqtt_string(topic) + raw
    return bytes([0x30]) + _mqtt_remaining_length(len(body)) + body


def mqtt_subscribe_packet(topic: str, packet_id: int = 1) -> bytes:
    body = struct.pack("!H", packet_id & 0xFFFF) + _mqtt_string(topic) + bytes([0])
    return bytes([0x82]) + _mqtt_remaining_length(len(body)) + body


def _read_packet(sock: socket.socket, timeout: float) -> tuple[int, int, bytes] | None:
    sock.settimeout(timeout)
    try:
        head = sock.recv(1)
    except OSError:
        return None
    if not head:
        return None
    first = head[0]
    multiplier = 1
    length = 0
    try:
        while True:
            chunk = sock.recv(1)
            if not chunk:
                return None
            byte = chunk[0]
            length += (byte & 0x7F) * multiplier
            if not (byte & 0x80):
                break
            multiplier *= 128
            if multiplier > 128 * 128 * 128:
                return None
    except OSError:
        return None
    body = bytearray()
    while len(body) < length:
        try:
            chunk = sock.recv(length - len(body))
        except OSError:
            return None
        if not chunk:
            return None
        body.extend(chunk)
    return first >> 4, first & 0x0F, bytes(body)


def decode_publish(flags: int, body: bytes) -> tuple[str, bytes] | None:
    if len(body) < 2:
        return None
    topic_len = struct.unpack("!H", body[:2])[0]
    end = 2 + topic_len
    if len(body) < end:
        return None
    topic = body[2:end].decode("utf-8", "replace")
    offset = end
    qos = (flags >> 1) & 0x03
    if qos > 0:
        offset += 2
    return topic, body[offset:]


def _roomba_tls_context() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # certificat auto-signé de la Roomba
    context.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    try:
        context.minimum_version = ssl.TLSVersion.TLSv1
    except (AttributeError, ValueError):
        pass
    try:
        context.set_ciphers("DEFAULT:AES128-SHA256:AES256-SHA:AES128-SHA@SECLEVEL=0")
    except ssl.SSLError:
        pass
    return context


class RoombaLocalClient:
    """Connexion locale MQTT/TLS à une Roomba (jamais de secret renvoyé)."""

    def __init__(
        self,
        host: str,
        blid: str,
        password: str,
        *,
        port: int = MQTT_TLS_PORT,
        timeout: float = 10.0,
    ) -> None:
        self._host = host
        self._blid = blid
        self._password = password
        self._port = int(port)
        self._timeout = float(timeout)

    def _connect(self) -> ssl.SSLSocket:
        raw = socket.create_connection((self._host, self._port), timeout=self._timeout)
        sock = _roomba_tls_context().wrap_socket(raw, server_hostname=None)
        sock.sendall(mqtt_connect_packet(self._blid, self._blid, self._password))
        reply = _read_packet(sock, self._timeout)
        if reply is None or reply[0] != 2 or len(reply[2]) < 2 or reply[2][1] != 0:
            sock.close()
            raise ConnectionError("Roomba : authentification MQTT refusée.")
        return sock

    def get_state(self, timeout: float = 4.0) -> dict[str, Any]:
        """Lire l'état annoncé par la Roomba (sans jamais exposer le mot de passe)."""
        sock = self._connect()
        state: dict[str, Any] = {}
        try:
            sock.sendall(mqtt_subscribe_packet("#", 1))
            deadline = time.time() + timeout
            while time.time() < deadline:
                packet = _read_packet(sock, max(0.2, min(1.0, deadline - time.time())))
                if packet is None:
                    continue
                kind, flags, body = packet
                if kind != 3:
                    continue
                decoded = decode_publish(flags, body)
                if decoded is None:
                    continue
                _topic, raw = decoded
                try:
                    data = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                reported = (data.get("state") or {}).get("reported") if isinstance(data, dict) else None
                if isinstance(reported, dict):
                    state.update(reported)
            try:
                sock.sendall(bytes([0xE0, 0x00]))  # DISCONNECT
            except OSError:
                pass
        finally:
            sock.close()
        return state

    def command(self, name: str) -> dict[str, Any]:
        """Envoyer une commande locale autorisée (clean, pause, dock, ...)."""
        clean = (name or "").strip().lower()
        if clean not in ALLOWED_COMMANDS:
            raise ValueError(f"Commande Roomba non autorisée : {name!r}")
        sock = self._connect()
        try:
            payload = json.dumps(
                {"command": clean, "time": int(time.time()), "initiator": "localApp"}
            )
            sock.sendall(mqtt_publish_packet("cmd", payload))
            time.sleep(0.2)
        finally:
            sock.close()
        return {"ok": True, "command": clean}


# --------------------------------------------------------------------------
# Identifiants locaux (stockés uniquement sur la box, jamais affichés)
# --------------------------------------------------------------------------

def credentials_path() -> Path:
    configured = os.environ.get("MILES_ROOMBA_CREDENTIALS", "").strip()
    if configured:
        return Path(configured)
    return Path("/var/lib/miles-data/devices/roomba.json")


def _load_credentials_file(path: Path) -> dict[str, dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_credentials(blid: str, password: str, *, ip: str = "", path: Optional[Path] = None) -> Path:
    """Enregistrer l'identifiant local d'une Roomba (fichier 0600)."""
    if not blid or not password:
        raise ValueError("BLID et mot de passe local requis.")
    target = path or credentials_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target.parent, 0o700)
    except OSError:
        pass
    data = _load_credentials_file(target)
    entry = dict(data.get(blid) or {})
    entry.update({"blid": blid, "password": password})
    if ip:
        entry["ip"] = ip
    data[blid] = entry
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, target)
    return target


def load_credentials(blid: str, *, path: Optional[Path] = None) -> Optional[dict[str, str]]:
    data = _load_credentials_file(path or credentials_path())
    entry = data.get(blid)
    return dict(entry) if isinstance(entry, dict) else None


def list_credential_metadata(
    devices: Optional[Iterable[dict[str, Any]]] = None,
    *,
    path: Optional[Path] = None,
) -> list[dict[str, str]]:
    """Lister les Roomba configurées sans jamais exposer le mot de passe.

    Les noms/modèles peuvent être enrichis par un scan récent (``devices``).
    Seuls blid, nom, modèle et adresse IP sont renvoyés.
    """
    data = _load_credentials_file(path or credentials_path())
    scan_by_blid: dict[str, dict[str, Any]] = {}
    for item in devices or ():
        if not isinstance(item, dict):
            continue
        key = str(item.get("blid") or item.get("id") or "").strip().lower()
        if key:
            scan_by_blid[key] = item
    entries: list[dict[str, str]] = []
    for key, raw in data.items():
        if not isinstance(raw, dict):
            continue
        blid = str(raw.get("blid") or key or "").strip()[:64]
        if not blid:
            continue
        meta = scan_by_blid.get(blid.lower(), {})
        entries.append(
            {
                "blid": blid,
                "name": str(raw.get("name") or meta.get("name") or "")[:80],
                "model": str(raw.get("model") or meta.get("model") or "")[:80],
                "ip": str(raw.get("ip") or "")[:64],
            }
        )
    return sorted(entries, key=lambda item: item["blid"])


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Découverte/contrôle locale Roomba")
    sub = parser.add_subparsers(dest="action", required=True)
    scan = sub.add_parser("scan", help="Chercher les Roomba sur le réseau local")
    scan.add_argument("--timeout", type=float, default=8.0)
    scan.add_argument("--target", action="append", default=None)
    state = sub.add_parser("state", help="Lire l'état d'une Roomba connue")
    state.add_argument("--blid", required=True)
    cmd = sub.add_parser("command", help="Envoyer une commande locale autorisée")
    cmd.add_argument("--blid", required=True)
    cmd.add_argument("command", choices=ALLOWED_COMMANDS)
    cred = sub.add_parser("set-credentials", help="Enregistrer le mot de passe local (saisie masquée)")
    cred.add_argument("--blid", required=True)
    cred.add_argument("--ip", default="")
    args = parser.parse_args(argv)

    if args.action == "scan":
        devices = discover_roombas(timeout=args.timeout, targets=args.target)
        _print_json({"devices": devices, "count": len(devices)})
        return 0
    if args.action == "set-credentials":
        password = getpass.getpass("Mot de passe local de la Roomba (non affiché) : ")
        path = save_credentials(args.blid, password, ip=args.ip)
        print("Identifiants enregistrés (secret non affiché) :", path)
        return 0
    stored = load_credentials(args.blid)
    if not stored or not stored.get("password"):
        print("Aucun identifiant local enregistré pour cette Roomba.", file=sys.stderr)
        return 2
    ip = stored.get("ip") or ""
    if not ip:
        print("Adresse IP absente des identifiants enregistrés.", file=sys.stderr)
        return 2
    client = RoombaLocalClient(ip, args.blid, stored["password"])
    if args.action == "state":
        _print_json(client.get_state())
        return 0
    if args.action == "command":
        _print_json(client.command(args.command))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
