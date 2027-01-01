"""Mise en service automatique d'une Roomba par la box MILES (V1).

Ce module orchestre la découverte puis, si nécessaire, la configuration Wi-Fi
d'une Roomba sans demander de tâches réseau complexes à l'utilisateur :

1. scan LAN renforcé (broadcast iRobot ``irobotmcs``, balayage unicast des
   sous-réseaux, sondage des ports 8883/80/443, indices ARP/OUI) ;
2. si la Roomba est absente du réseau maison, la box bascule temporairement
   son Wi-Fi sur le réseau de configuration de la Roomba
   (``Roomba-<BLID>`` / ``iRobot-<BLID>``, adresse 192.168.10.1), échange le
   mot de passe local sur TLS 8883, envoie les réglages Wi-Fi 2,4 GHz par
   MQTT/TLS, puis revient **toujours** sur le Wi-Fi maison avant de retrouver
   la Roomba et de vérifier la connexion MQTT locale.

Limites assumées (V1) :
* la Roomba doit être sur sa base et, pour ouvrir son AP de configuration,
  l'utilisateur doit maintenir une combinaison de boutons (HOME+SPOT, ou
  DOCK+SPOT sur les modèles sans HOME) jusqu'à la mélodie : la box ne peut
  pas appuyer sur les boutons à distance ;
* les modèles « Matter-first » (protocole v4) et l'ancien protocole local
  v1/HTTP ne sont pas pris en charge ;
* la Roomba se connecte uniquement en Wi-Fi 2,4 GHz WPA2 ;
* la Roomba n'accepte qu'une seule connexion MQTT/TLS à la fois.

Aucun secret (mot de passe Wi-Fi, mot de passe local Roomba) n'apparaît dans
les événements, journaux, sorties JSON, argv ou exceptions renvoyées. Les
adaptateurs sont injectables et un mode simulation permet les tests unitaires
sans toucher au réseau réel du poste.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import getpass
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import string
import subprocess
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Protocol, Sequence

from app.devices import roomba

# ---------------------------------------------------------------------------
# Constantes protocole (sources détaillées dans docs/specs/ROOMBA_ONBOARDING.md)
# ---------------------------------------------------------------------------

SETUP_AP_HOST = "192.168.10.1"
SETUP_AP_PORT = roomba.MQTT_TLS_PORT  # 8883
SETUP_AP_TARGETS = (SETUP_AP_HOST, "192.168.10.255", "255.255.255.255")
SETUP_AP_SSID_RE = re.compile(r"^(?:Roomba|iRobot)-[A-Za-z0-9]{4,32}$")
_ROOMBA_PASSWORD_ALPHABET = string.ascii_letters + string.digits
_ROOMBA_PASSWORD_TS_RE = re.compile(r"^:1:(\d+):([A-Za-z0-9]{16})$")
_TZ_RE = re.compile(r"^[A-Za-z0-9_+\-]{1,64}(?:/[A-Za-z0-9_+\-]{1,64})*$")

#: Trame MQTT « Authentication Exchange » : 0xf0 + longueur + magie + mot de passe.
AUTH_MAGIC = b"\xef\xcc\x3b\x29\x00"

#: Ports sondés en TCP lors du scan LAN (indices seulement, jamais identité).
PROBE_PORTS = (8883, 80, 443)

#: OUIs utilisés comme simple indice ARP (non concluant à eux seuls).
IROBOT_MAC_OUIS = {
    "50:14:79": "iRobot Corporation",
    "70:66:55": "AzureWave (module Wi-Fi embarqué par iRobot)",
}

DEFAULT_SETUP_ACTION = (
    "Mettre la Roomba sur sa base, puis maintenir HOME+SPOT (ou DOCK+SPOT "
    "sur les modèles sans bouton HOME) jusqu'à la mélodie et au clignotement "
    "du voyant Wi-Fi, puis relancer la détection."
)

SETUP_PLANNED_STEPS = (
    "enter_setup_ap",
    "discover_setup_robot",
    "check_compatibility",
    "provision_password",
    "provision_wifi",
    "restore_home",
    "home_rediscovery",
    "verify_local",
)

WIFI_KEY_MGMT = ("wpa-psk", "sae")


# ---------------------------------------------------------------------------
# Erreurs et expurgation
# ---------------------------------------------------------------------------


class RoombaSetupError(Exception):
    """Échec de mise en service avec un message sûr pour l'utilisateur."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = str(code)
        self.message = str(message)


def redact(text: str, secret_values: Iterable[str]) -> str:
    """Remplacer toute occurrence des secrets fournis par ``***``."""
    out = str(text)
    for secret in secret_values:
        if secret:
            out = out.replace(str(secret), "***")
    return out


def _sanitize(value: Any, secret_values: Sequence[str]) -> Any:
    if isinstance(value, str):
        return redact(value, secret_values)
    if isinstance(value, dict):
        return {str(key): _sanitize(item, secret_values) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_sanitize(item, secret_values) for item in value]
    return value


# ---------------------------------------------------------------------------
# Validation et génération (sans exposer de secret)
# ---------------------------------------------------------------------------


def is_setup_ap_ssid(ssid: str) -> bool:
    """Vrai si le SSID ressemble à un AP de configuration Roomba."""
    return isinstance(ssid, str) and bool(SETUP_AP_SSID_RE.fullmatch(ssid))


def generate_roomba_password(timestamp: Optional[int] = None) -> str:
    """Générer un mot de passe local Roomba au format ``:1:<epoch>:<16 alnum>``."""
    stamp = int(time.time() if timestamp is None else timestamp)
    token = "".join(secrets.choice(_ROOMBA_PASSWORD_ALPHABET) for _ in range(16))
    return f":1:{stamp}:{token}"


def wifi_password_encoding(protocol_version: Any, policy: str = "auto") -> str:
    """Choisir l'encodage du mot de passe Wi-Fi dans ``wlcfg.pass``.

    ``auto`` suit v6ak/Roomba980-Python-WiFi-only : texte pour ``ver == 2``,
    hexadécimal sinon. Certains modèles (ex. Roomba 960 testée par
    twotaco/dead-reckoning, ``ver`` annoncé « 3 ») exigent le texte : forcer
    ``plain`` dans ce cas.
    """
    clean = str(policy or "auto").strip().lower()
    if clean not in ("auto", "plain", "hex"):
        raise ValueError("policy d'encodage Wi-Fi invalide")
    if clean != "auto":
        return clean
    version = str(protocol_version if protocol_version is not None else "3").strip()
    return "plain" if version == "2" else "hex"


def validate_home_wifi(ssid: str, psk: str) -> tuple[str, str]:
    """Valider le SSID et la clé Wi-Fi maison (mêmes règles que le helper)."""
    if not isinstance(ssid, str) or not ssid:
        raise RoombaSetupError("wifi_ssid_missing", "Nom du Wi-Fi maison manquant.")
    raw_ssid = ssid.encode("utf-8")
    if not 1 <= len(raw_ssid) <= 32:
        raise RoombaSetupError("wifi_ssid_invalid", "Nom du Wi-Fi maison invalide (1 à 32 octets).")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in ssid):
        raise RoombaSetupError("wifi_ssid_invalid", "Nom du Wi-Fi maison invalide (caractères de contrôle).")
    if not isinstance(psk, str):
        raise RoombaSetupError("wifi_psk_missing", "Mot de passe Wi-Fi maison manquant.")
    if not psk:
        raise RoombaSetupError("wifi_psk_missing", "Mot de passe Wi-Fi maison manquant.")
    if len(psk) == 64 and re.fullmatch(r"[0-9A-Fa-f]{64}", psk):
        return ssid, psk
    if not 8 <= len(psk) <= 63:
        raise RoombaSetupError("wifi_psk_invalid", "Mot de passe Wi-Fi invalide (8 à 63 caractères).")
    if any(not 0x20 <= ord(char) <= 0x7E for char in psk):
        raise RoombaSetupError("wifi_psk_invalid", "Mot de passe Wi-Fi invalide (ASCII imprimable uniquement).")
    return ssid, psk


# ---------------------------------------------------------------------------
# Trames protocolaires (pures, testables sans réseau)
# ---------------------------------------------------------------------------


def build_auth_exchange_packet(password: str) -> bytes:
    """Construire la trame d'échange du mot de passe local (TLS 8883)."""
    if not isinstance(password, str) or not password:
        raise ValueError("mot de passe Roomba vide")
    payload = AUTH_MAGIC + password.encode("utf-8")
    if len(payload) > 127:
        raise ValueError("mot de passe Roomba trop long pour la trame d'échange")
    return b"\xf0" + roomba._mqtt_remaining_length(len(payload)) + payload  # noqa: SLF001


@dataclass(frozen=True)
class ProvisionMessage:
    """Message MQTT ``topic`` + ``state`` pour la configuration Wi-Fi Roomba."""

    topic: str
    state: dict[str, Any]

    def __repr__(self) -> str:  # ne jamais laisser fuiter le secret dans un repr
        return f"ProvisionMessage(topic={self.topic!r}, keys={sorted(self.state)})"

    __str__ = __repr__


def build_provision_messages(
    ssid: str,
    wifi_psk: str,
    *,
    protocol_version: Any = "3",
    password_encoding: str = "auto",
    timezone: str = "Europe/Paris",
    utctime: Optional[int] = None,
    localtime_offset_minutes: Optional[int] = None,
) -> list[ProvisionMessage]:
    """Séquence ``wifictl``/``delta`` sourcée pour basculer la Roomba en station.

    Le SSID est encodé en hexadécimal UTF-8. Le mot de passe Wi-Fi est envoyé
    en clair ou en hexadécimal selon le firmware (voir
    :func:`wifi_password_encoding`). Le mot de passe reste uniquement dans la
    mémoire du processus, jamais dans un journal.
    """
    validate_home_wifi(ssid, wifi_psk)
    encoding = wifi_password_encoding(protocol_version, password_encoding)
    password_value = wifi_psk if encoding == "plain" else wifi_psk.encode("utf-8").hex()
    ssid_hex = ssid.encode("utf-8").hex()
    stamp = int(time.time() if utctime is None else utctime)
    offset = int(-time.timezone // 60) if localtime_offset_minutes is None else int(localtime_offset_minutes)
    messages: list[ProvisionMessage] = [
        ProvisionMessage("wifictl", {"wactivate": False}),
        ProvisionMessage("wifictl", {"utctime": stamp}),
        ProvisionMessage("wifictl", {"localtimeoffset": offset}),
    ]
    clean_tz = str(timezone or "").strip()
    if clean_tz:
        messages.append(ProvisionMessage("delta", {"timezone": clean_tz}))
    messages.extend(
        [
            ProvisionMessage(
                "wifictl",
                {"wlcfg": {"pass": password_value, "sec": 7, "ssid": ssid_hex}},
            ),
            ProvisionMessage("wifictl", {"chkssid": True}),
            ProvisionMessage("wifictl", {"wactivate": True}),
            ProvisionMessage("wifictl", {"get": "netinfo"}),
            ProvisionMessage("wifictl", {"uap": False}),
        ]
    )
    return messages


# ---------------------------------------------------------------------------
# Types d'adaptateurs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WifiStatus:
    wifi_connected: bool = False
    wifi_ssid: str = ""
    wifi_ipv4: tuple[str, ...] = ()
    ethernet_connected: bool = False

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "wifi_connected": self.wifi_connected,
            "wifi_ssid": self.wifi_ssid,
            "wifi_ipv4": list(self.wifi_ipv4),
            "ethernet_connected": self.ethernet_connected,
        }


@dataclass(frozen=True)
class WifiNetwork:
    ssid: str
    signal: int = 0
    security: str = ""
    in_use: bool = False
    key_mgmt: str = "wpa-psk"


@dataclass
class LanScanReport:
    devices: list[dict[str, Any]] = field(default_factory=list)
    probed: dict[str, list[int]] = field(default_factory=dict)
    arp_candidates: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    targets_udp: int = 0

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "devices": [public_device(item) for item in self.devices],
            "probed": {str(key): list(value) for key, value in self.probed.items()},
            "arp_candidates": list(self.arp_candidates),
            "notes": list(self.notes),
            "targets_udp": int(self.targets_udp),
        }


PUBLIC_DEVICE_FIELDS = (
    "id",
    "kind",
    "name",
    "model",
    "sku",
    "ip",
    "mac",
    "firmware",
    "hardware",
    "proto",
    "blid",
    "control",
)


def public_device(device: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Sous-ensemble public d'une annonce Roomba (jamais de champ secret)."""
    if not isinstance(device, dict):
        return {}
    return {key: device.get(key, "") for key in PUBLIC_DEVICE_FIELDS if key in device}


class LanScanner(Protocol):
    def scan(self, *, timeout: float = 8.0) -> LanScanReport: ...


class WifiControl(Protocol):
    def status(self) -> WifiStatus: ...
    def scan(self) -> list[WifiNetwork]: ...
    def enter_setup_ap(self, ssid: str) -> WifiStatus: ...
    def restore_home(self, home_ssid: str) -> WifiStatus: ...


class SetupTransport(Protocol):
    def discover_setup_robot(self, *, timeout: float = 8.0) -> Optional[dict[str, Any]]: ...
    def exchange_password(self, host: str, password: str) -> bool: ...
    def provision_wifi(
        self,
        host: str,
        blid: str,
        password: str,
        ssid: str,
        wifi_psk: str,
        *,
        protocol_version: Any = "3",
        timezone: str = "Europe/Paris",
        password_encoding: str = "auto",
        pause: float = 1.5,
    ) -> None: ...
    def verify_local(
        self, host: str, blid: str, password: str, *, timeout: float = 6.0
    ) -> dict[str, Any]: ...


class CredentialStore(Protocol):
    def load(self, blid: str) -> Optional[dict[str, str]]: ...
    def save(self, blid: str, password: str, *, ip: str = "") -> None: ...


@dataclass
class RoombaAdapters:
    scanner: LanScanner
    wifi: WifiControl
    transport: SetupTransport
    store: CredentialStore


# ---------------------------------------------------------------------------
# Scan LAN renforcé (production)
# ---------------------------------------------------------------------------


def normalize_subnet(value: str, default_prefix: int = 24) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("sous-réseau vide")
    if "/" not in text:
        return f"{text}/{default_prefix}"
    return text


def expand_subnet_targets(cidrs: Sequence[str], max_hosts: int = 512) -> tuple[list[str], bool]:
    """Lister les hôtes unicast des sous-réseaux, plafonné à ``max_hosts``."""
    targets: list[str] = []
    truncated = False
    for cidr in cidrs:
        try:
            network = ipaddress.ip_network(normalize_subnet(cidr), strict=False)
        except ValueError:
            continue
        if network.prefixlen == 32:
            hosts: Iterable[ipaddress._BaseAddress] = (network.network_address,)
        elif network.prefixlen == 31:
            hosts = (network.network_address, network.broadcast_address)
        else:
            hosts = network.hosts()
        for host in hosts:
            if len(targets) >= max_hosts:
                truncated = True
                break
            targets.append(str(host))
        if truncated:
            break
    return list(dict.fromkeys(targets)), truncated


def broadcast_targets_for(cidrs: Sequence[str], include_global: bool = True) -> list[str]:
    targets: list[str] = ["255.255.255.255"] if include_global else []
    for cidr in cidrs:
        try:
            network = ipaddress.ip_network(normalize_subnet(cidr), strict=False)
        except ValueError:
            continue
        if network.prefixlen <= 30:
            targets.append(str(network.broadcast_address))
    return list(dict.fromkeys(targets))


def local_ipv4_subnets() -> list[str]:
    """Sous-réseaux IPv4 probables du poste (hypothèse /24 si masque inconnu)."""
    addresses: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if ip.startswith(("127.", "169.254.")):
                continue
            addresses.add(ip)
    except OSError:
        pass
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("192.0.2.1", 9))  # route lookup, aucun paquet émis
            ip = str(sock.getsockname()[0])
            if not ip.startswith(("127.", "169.254.")):
                addresses.add(ip)
        finally:
            sock.close()
    except OSError:
        pass
    return [f"{ip}/24" for ip in sorted(addresses)]


_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}$")
_ARP_TEXT_RE = re.compile(
    r"(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5})"
)


def _normalize_mac(mac: str) -> str:
    return str(mac or "").strip().replace("-", ":").upper()


def is_irobot_mac(mac: str) -> bool:
    """Indice OUI non concluant : vrai si le préfixe fait partie des OUIs connus."""
    clean = _normalize_mac(mac)
    if not _MAC_RE.match(clean):
        return False
    return clean[:8] in IROBOT_MAC_OUIS


def parse_proc_net_arp(text: str) -> dict[str, str]:
    """Analyser ``/proc/net/arp`` (IP -> MAC), en ignorant les entrées incomplètes."""
    result: dict[str, str] = {}
    for index, line in enumerate(str(text or "").splitlines()):
        fields = line.split()
        if index == 0 and fields and fields[0].lower() == "ip":
            continue
        if len(fields) < 4:
            continue
        ip_raw, flags, mac_raw = fields[0], fields[2], fields[3]
        if flags == "0x0":
            continue
        try:
            ip = ipaddress.ip_address(ip_raw)
        except ValueError:
            continue
        clean_mac = _normalize_mac(mac_raw)
        if not isinstance(ip, ipaddress.IPv4Address):
            continue
        if clean_mac in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF") or not _MAC_RE.match(clean_mac):
            continue
        result[str(ip)] = clean_mac
    return result


def parse_windows_arp(text: str) -> dict[str, str]:
    """Analyser la sortie ``arp -a`` (Windows) en paires IP -> MAC."""
    result: dict[str, str] = {}
    for match in _ARP_TEXT_RE.finditer(str(text or "")):
        ip_raw, mac_raw = match.group(1), match.group(2)
        try:
            ip = ipaddress.ip_address(ip_raw)
        except ValueError:
            continue
        if not isinstance(ip, ipaddress.IPv4Address) or ip.is_multicast or ip.is_unspecified:
            continue
        if ip_raw.endswith(".255") or ip_raw == "255.255.255.255":
            continue
        clean_mac = _normalize_mac(mac_raw)
        if clean_mac in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
            continue
        result[ip_raw] = clean_mac
    return result


def read_arp_table() -> dict[str, str]:
    """Lire la table ARP locale (lecture seule) sans exécuter de shell."""
    proc_path = Path("/proc/net/arp")
    try:
        if proc_path.exists():
            return parse_proc_net_arp(proc_path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        pass
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["arp", "-a"],
                capture_output=True,
                text=True,
                timeout=5,
                shell=False,
            )
            if proc.returncode == 0:
                return parse_windows_arp(proc.stdout or "")
        except (OSError, subprocess.SubprocessError):
            pass
    return {}


def probe_tcp_ports(
    hosts: Sequence[str],
    ports: Sequence[int] = PROBE_PORTS,
    *,
    timeout: float = 0.35,
    max_workers: int = 64,
) -> dict[str, list[int]]:
    """Sonder quelques ports TCP en parallèle ; renvoie uniquement les ports ouverts."""
    targets = [(host, int(port)) for host in dict.fromkeys(hosts) for port in ports]
    if not targets:
        return {}

    def probe(item: tuple[str, int]) -> tuple[str, int, bool]:
        host, port = item
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            return host, port, sock.connect_ex((host, port)) == 0
        except OSError:
            return host, port, False
        finally:
            try:
                sock.close()
            except OSError:
                pass

    result: dict[str, list[int]] = {}
    workers = max(1, min(int(max_workers), len(targets)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for host, port, is_open in pool.map(probe, targets):
            if is_open:
                result.setdefault(host, []).append(port)
    for host in result:
        result[host] = sorted(set(result[host]))
    return result


class SocketLanScanner:
    """Scan LAN lecture seule : UDP irobotmcs + unicast + ports + ARP/OUI."""

    def __init__(
        self,
        *,
        subnets: Optional[Sequence[str]] = None,
        subnet_provider: Optional[Callable[[], Sequence[str]]] = None,
        discovery_port: int = roomba.DISCOVERY_PORT,
        bind_port: int = roomba.DISCOVERY_PORT,
        probe_ports: Sequence[int] = PROBE_PORTS,
        probe_timeout: float = 0.35,
        probe_workers: int = 64,
        arp_reader: Optional[Callable[[], dict[str, str]]] = None,
        include_global_broadcast: bool = True,
        max_sweep_hosts: int = 512,
        sweep: bool = True,
        repeat_interval: float = 2.0,
    ) -> None:
        self._subnets = list(subnets) if subnets is not None else None
        self._subnet_provider = subnet_provider
        self._discovery_port = int(discovery_port)
        self._bind_port = int(bind_port)
        self._probe_ports = tuple(int(port) for port in probe_ports)
        self._probe_timeout = float(probe_timeout)
        self._probe_workers = int(probe_workers)
        self._arp_reader = arp_reader
        self._include_global_broadcast = bool(include_global_broadcast)
        self._max_sweep_hosts = int(max_sweep_hosts)
        self._sweep = bool(sweep)
        self._repeat_interval = max(0.05, float(repeat_interval))

    def _cidrs(self) -> list[str]:
        if self._subnets is not None:
            raw = list(self._subnets)
        elif self._subnet_provider is not None:
            try:
                raw = list(self._subnet_provider() or [])
            except Exception:  # noqa: BLE001 - fournisseur de sous-réseaux optionnel
                raw = []
        else:
            raw = local_ipv4_subnets()
        cleaned: list[str] = []
        for item in raw:
            try:
                cleaned.append(normalize_subnet(str(item)))
            except ValueError:
                continue
        return cleaned

    def scan(self, *, timeout: float = 8.0) -> LanScanReport:
        notes: list[str] = []
        cidrs = self._cidrs()
        broadcasts = broadcast_targets_for(cidrs, include_global=self._include_global_broadcast)
        sweep_targets: list[str] = []
        truncated = False
        if self._sweep:
            sweep_targets, truncated = expand_subnet_targets(cidrs, self._max_sweep_hosts)
            if truncated:
                notes.append(
                    f"balayage unicast plafonné à {self._max_sweep_hosts} adresses (sous-réseau large)"
                )
        if not cidrs and not broadcasts:
            notes.append("aucun sous-réseau IPv4 détecté et broadcast global désactivé")

        found: dict[str, dict[str, Any]] = {}
        udp_targets = list(dict.fromkeys([*broadcasts, *sweep_targets]))
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        except OSError:
            sock = None
            notes.append("socket UDP indisponible")
        if sock is not None:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            except OSError:
                pass
            try:
                sock.bind(("", self._bind_port))
            except OSError:
                try:
                    sock.bind(("", 0))
                except OSError:
                    notes.append("impossible d'écouter sur le port de découverte")
            deadline = time.monotonic() + max(0.05, float(timeout))
            last_send = 0.0
            try:
                while time.monotonic() < deadline:
                    now = time.monotonic()
                    if udp_targets and (last_send == 0.0 or now - last_send >= self._repeat_interval):
                        for address in udp_targets:
                            try:
                                sock.sendto(roomba.DISCOVERY_PAYLOAD, (address, self._discovery_port))
                            except OSError:
                                continue
                        last_send = now
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    sock.settimeout(min(0.25, remaining))
                    try:
                        data, peer = sock.recvfrom(4096)
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    device = roomba.parse_announcement(data, peer[0])
                    if device is not None:
                        found[device["id"]] = device
            finally:
                try:
                    sock.close()
                except OSError:
                    pass

        arp: dict[str, str] = {}
        try:
            arp = dict(self._arp_reader() if self._arp_reader is not None else read_arp_table())
        except Exception:  # noqa: BLE001 - la table ARP est un indice facultatif
            arp = {}
        arp_candidates = sorted(ip for ip, mac in arp.items() if is_irobot_mac(mac))
        if arp_candidates:
            notes.append("candidat(s) OUI iRobot/AzureWave dans la table ARP (indice non concluant)")
        discovered_ips = {str(item.get("ip") or "") for item in found.values()}
        for ip in arp_candidates:
            if ip not in discovered_ips:
                notes.append(f"{ip}: OUI iRobot/AzureWave mais aucune réponse irobotmcs")

        probed: dict[str, list[int]] = {}
        if self._probe_ports:
            probe_hosts = list(sweep_targets)
            if not probe_hosts:
                probe_hosts = list(dict.fromkeys([*discovered_ips, *arp_candidates]))
            if probe_hosts:
                try:
                    probed = probe_tcp_ports(
                        probe_hosts,
                        self._probe_ports,
                        timeout=self._probe_timeout,
                        max_workers=self._probe_workers,
                    )
                except Exception:  # noqa: BLE001 - sondage indicatif
                    notes.append("sondage des ports TCP impossible")

        return LanScanReport(
            devices=list(found.values()),
            probed=probed,
            arp_candidates=arp_candidates,
            notes=notes,
            targets_udp=len(udp_targets),
        )


# ---------------------------------------------------------------------------
# Adaptateurs Wi-Fi, transport TLS/MQTT et stockage
# ---------------------------------------------------------------------------


class CompanionWifiControl:
    """Adaptateur Wi-Fi de la box : appels au helper privilégié via son socket.

    Tous les verbes passent par le client JSON ``wifi.call`` du helper
    (``status``, ``scan``, ``setup_ap_enter``, ``setup_ap_leave``). Le client
    peut être injecté pour les tests unitaires (``call=...``) sans toucher au
    socket Unix réel. Aucun secret n'est passé en argument : seul un SSID
    validé par motif strict transite pour la bascule vers l'AP Roomba.
    """

    def __init__(
        self,
        *,
        call: Optional[Callable[..., dict[str, Any]]] = None,
    ) -> None:
        self._call_impl = call

    def _call_api(self, command: str, **fields: Any) -> dict[str, Any]:
        if self._call_impl is not None:
            api_call = self._call_impl
        else:
            from app.interface.companion import wifi as companion_wifi

            api_call = companion_wifi.call
        try:
            reply = api_call(command, **fields)
        except RoombaSetupError:
            raise
        except Exception as exc:  # noqa: BLE001 - message générique sans détail sensible
            raise RoombaSetupError(
                "wifi_helper_unavailable", "Helper Wi-Fi de la box indisponible."
            ) from exc
        if not isinstance(reply, dict):
            raise RoombaSetupError("wifi_helper_unavailable", "Réponse du helper Wi-Fi invalide.")
        if reply.get("ok") is False:
            raise RoombaSetupError(
                "wifi_helper_refused",
                "Le helper Wi-Fi de la box a refusé la requête.",
            )
        return reply

    @staticmethod
    def _status_from_reply(reply: dict[str, Any]) -> WifiStatus:
        body = reply.get("status") if isinstance(reply.get("status"), dict) else reply
        wifi_obj = body.get("wifi") if isinstance(body.get("wifi"), dict) else {}
        ethernet_obj = body.get("ethernet") if isinstance(body.get("ethernet"), dict) else {}
        connected = wifi_obj.get("state") == "connected"
        ipv4_raw = wifi_obj.get("ipv4") if connected else []
        ipv4 = tuple(str(item).strip() for item in (ipv4_raw or []) if str(item).strip())
        return WifiStatus(
            wifi_connected=connected,
            wifi_ssid=str(wifi_obj.get("ssid") or "").strip() if connected else "",
            wifi_ipv4=ipv4 if connected else (),
            ethernet_connected=ethernet_obj.get("state") == "connected",
        )

    def status(self) -> WifiStatus:
        return self._status_from_reply(self._call_api("status"))

    def scan(self) -> list[WifiNetwork]:
        reply = self._call_api("scan")
        raw = reply.get("networks")
        networks: list[WifiNetwork] = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                ssid = str(item.get("ssid") or "").strip()
                if not ssid:
                    continue
                try:
                    signal = int(item.get("signal") or 0)
                except (TypeError, ValueError):
                    signal = 0
                key_mgmt = str(item.get("key_mgmt") or "wpa-psk")
                if key_mgmt not in WIFI_KEY_MGMT:
                    key_mgmt = "wpa-psk"
                networks.append(
                    WifiNetwork(
                        ssid=ssid,
                        signal=signal,
                        security=str(item.get("security") or ""),
                        in_use=bool(item.get("in_use")),
                        key_mgmt=key_mgmt,
                    )
                )
        return networks

    def enter_setup_ap(self, ssid: str) -> WifiStatus:
        if not is_setup_ap_ssid(ssid):
            raise RoombaSetupError(
                "invalid_setup_ap", "Nom du réseau de configuration Roomba invalide."
            )
        reply = self._call_api("setup_ap_enter", ssid=ssid)
        return self._status_from_reply(reply)

    def restore_home(self, home_ssid: str) -> WifiStatus:
        reply = self._call_api("setup_ap_leave")
        return self._status_from_reply(reply)


class FileCredentialStore:
    """Stockage des identifiants locaux via ``roomba.py`` (fichier 0600)."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = path

    def load(self, blid: str) -> Optional[dict[str, str]]:
        try:
            entry = roomba.load_credentials(blid, path=self._path)
        except Exception as exc:  # noqa: BLE001
            raise RoombaSetupError(
                "credential_store_failed", "Lecture des identifiants locaux impossible."
            ) from exc
        return dict(entry) if isinstance(entry, dict) else None

    def save(self, blid: str, password: str, *, ip: str = "") -> None:
        try:
            roomba.save_credentials(blid, password, ip=ip, path=self._path)
        except Exception as exc:  # noqa: BLE001
            raise RoombaSetupError(
                "credential_store_failed",
                "Impossible d'enregistrer les identifiants locaux de la Roomba sur la box.",
            ) from exc


class TlsSetupTransport:
    """Transport réel : TLS 8883 + MQTT/TLS local (réutilise ``roomba.py``)."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        wake_touches: bool = True,
        tls_context_factory: Optional[Callable[[], ssl.SSLContext]] = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._timeout = float(timeout)
        self._wake_touches = bool(wake_touches)
        self._tls_context = tls_context_factory or roomba._roomba_tls_context  # noqa: SLF001
        self._sleeper = sleeper

    def _wake_setup_ap(self) -> None:
        """Séquence empirique (dead-reckoning) pour réveiller l'AP de configuration."""
        for port in (80, 443, 1883, 8080, 8443):
            try:
                probe = socket.create_connection((SETUP_AP_HOST, port), timeout=1.5)
                probe.close()
            except OSError:
                pass
            self._sleeper(0.5)

    def discover_setup_robot(self, *, timeout: float = 8.0) -> Optional[dict[str, Any]]:
        devices = roomba.discover_roombas(
            timeout=max(1.0, float(timeout)),
            targets=list(SETUP_AP_TARGETS),
            bind_port=roomba.DISCOVERY_PORT,
            repeat_interval=1.0,
        )
        if not devices and self._wake_touches:
            self._wake_setup_ap()
            devices = roomba.discover_roombas(
                timeout=max(3.0, float(timeout) / 2.0),
                targets=list(SETUP_AP_TARGETS),
                bind_port=roomba.DISCOVERY_PORT,
                repeat_interval=1.0,
            )
        for device in devices:
            if device.get("id"):
                return device
        return None

    def exchange_password(self, host: str, password: str) -> bool:
        try:
            packet = build_auth_exchange_packet(password)
        except ValueError as exc:
            raise RoombaSetupError(
                "password_exchange_failed", "Mot de passe local Roomba invalide."
            ) from exc
        expected_length = len(packet)
        try:
            connection = socket.create_connection((host, SETUP_AP_PORT), timeout=self._timeout)
        except OSError as exc:
            raise RoombaSetupError(
                "password_exchange_failed",
                "Roomba injoignable sur son réseau de configuration (port 8883).",
            ) from exc
        tls_sock: Optional[ssl.SSLSocket] = None
        data = bytearray()
        try:
            tls_sock = self._tls_context().wrap_socket(connection, server_hostname=None)
            tls_sock.settimeout(self._timeout)
            tls_sock.sendall(packet)
            deadline = time.monotonic() + min(self._timeout, 10.0)
            while len(data) < expected_length:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                tls_sock.settimeout(min(2.0, max(0.1, remaining)))
                try:
                    chunk = tls_sock.recv(4096)
                except socket.timeout:
                    break
                except OSError:
                    break
                if not chunk:
                    break
                data.extend(chunk)
        except ssl.SSLError as exc:
            raise RoombaSetupError(
                "password_exchange_failed",
                "Handshake TLS impossible avec la Roomba en mode configuration.",
            ) from exc
        except OSError as exc:
            raise RoombaSetupError(
                "password_exchange_failed",
                "Échange du mot de passe local interrompu avec la Roomba.",
            ) from exc
        finally:
            if tls_sock is not None:
                try:
                    tls_sock.close()
                except OSError:
                    pass
            else:
                try:
                    connection.close()
                except OSError:
                    pass
        if not data:
            raise RoombaSetupError(
                "password_exchange_failed",
                "La Roomba n'a pas répondu à l'échange de mot de passe sur son réseau de configuration.",
            )
        return len(data) > 7

    def _open_setup_mqtt(self, host: str, blid: str, password: str) -> ssl.SSLSocket:
        try:
            connection = socket.create_connection((host, SETUP_AP_PORT), timeout=self._timeout)
        except OSError as exc:
            raise RoombaSetupError(
                "provision_failed",
                "Roomba injoignable sur son réseau de configuration (port 8883).",
            ) from exc
        sock: Optional[ssl.SSLSocket] = None
        try:
            sock = self._tls_context().wrap_socket(connection, server_hostname=None)
            sock.settimeout(self._timeout)
            sock.sendall(roomba.mqtt_connect_packet(blid, blid, password))
            reply = roomba._read_packet(sock, self._timeout)  # noqa: SLF001
            if reply is None or reply[0] != 2 or len(reply[2]) < 2 or reply[2][1] != 0:
                raise RoombaSetupError(
                    "provision_auth_refused",
                    "La Roomba a refusé la connexion MQTT locale avec le mot de passe défini.",
                )
            return sock
        except RoombaSetupError:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            else:
                try:
                    connection.close()
                except OSError:
                    pass
            raise
        except ssl.SSLError as exc:
            try:
                connection.close()
            except OSError:
                pass
            raise RoombaSetupError(
                "provision_failed",
                "Handshake TLS impossible avec la Roomba en mode configuration.",
            ) from exc
        except OSError as exc:
            try:
                if sock is not None:
                    sock.close()
                else:
                    connection.close()
            except OSError:
                pass
            raise RoombaSetupError(
                "provision_failed",
                "Connexion MQTT/TLS à la Roomba interrompue.",
            ) from exc

    def provision_wifi(
        self,
        host: str,
        blid: str,
        password: str,
        ssid: str,
        wifi_psk: str,
        *,
        protocol_version: Any = "3",
        timezone: str = "Europe/Paris",
        password_encoding: str = "auto",
        pause: float = 1.5,
    ) -> None:
        try:
            messages = build_provision_messages(
                ssid,
                wifi_psk,
                protocol_version=protocol_version,
                password_encoding=password_encoding,
                timezone=timezone,
            )
        except RoombaSetupError:
            raise
        except ValueError as exc:
            raise RoombaSetupError(
                "wifi_config_invalid", "Paramètres Wi-Fi invalides pour la Roomba."
            ) from exc
        sock = self._open_setup_mqtt(host, blid, password)
        try:
            for message in messages:
                payload = json.dumps(
                    {"state": message.state}, separators=(",", ":"), ensure_ascii=False
                )
                try:
                    sock.sendall(roomba.mqtt_publish_packet(message.topic, payload))
                except OSError as exc:
                    raise RoombaSetupError(
                        "provision_failed",
                        "Envoi des réglages Wi-Fi à la Roomba interrompu.",
                    ) from exc
                if pause > 0:
                    self._sleeper(pause)
            try:
                sock.sendall(b"\xe0\x00")  # DISCONNECT
            except OSError:
                pass
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def verify_local(
        self, host: str, blid: str, password: str, *, timeout: float = 6.0
    ) -> dict[str, Any]:
        if not host:
            raise RoombaSetupError("local_login_failed", "Adresse IP de la Roomba absente.")
        client = roomba.RoombaLocalClient(host, blid, password, timeout=max(1.0, float(timeout)))
        try:
            state = client.get_state(timeout=min(4.0, max(1.0, float(timeout))))
        except Exception as exc:  # noqa: BLE001 - message générique, aucune fuite
            raise RoombaSetupError(
                "local_login_failed",
                "Connexion locale MQTT/TLS à la Roomba refusée ou impossible.",
            ) from exc
        return state if isinstance(state, dict) else {}


def detect_timezone_name() -> str:
    """Nom de fuseau IANA probable de la box (repli Europe/Paris)."""
    env_tz = os.environ.get("TZ", "").strip().lstrip(":")
    if env_tz and _TZ_RE.match(env_tz):
        return env_tz
    try:
        text = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if text and _TZ_RE.match(text):
            return text
    except OSError:
        pass
    try:
        target = os.path.realpath("/etc/localtime")
        marker = "zoneinfo/"
        if marker in target:
            name = target.split(marker, 1)[1].strip("/")
            if name and _TZ_RE.match(name):
                return name
    except OSError:
        pass
    return "Europe/Paris"


# ---------------------------------------------------------------------------
# Machine à états
# ---------------------------------------------------------------------------


class SetupState(str, Enum):
    IDLE = "idle"
    LAN_SCAN = "lan_scan"
    LAN_VERIFY = "lan_verify"
    NEEDS_SETUP_MODE = "needs_setup_mode"
    NEEDS_CREDENTIALS = "needs_credentials"
    ENTER_SETUP_AP = "enter_setup_ap"
    SETUP_DISCOVERY = "setup_discovery"
    COMPATIBILITY = "compatibility"
    PROVISION_PASSWORD = "provision_password"
    PROVISION_WIFI = "provision_wifi"
    RESTORE_HOME = "restore_home"
    HOME_REDISCOVERY = "home_rediscovery"
    VERIFY_LOCAL = "verify_local"
    DRY_RUN = "dry_run"
    DONE = "done"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


@dataclass
class OnboardingConfig:
    dry_run: bool = False
    lan_timeout: float = 8.0
    setup_ap_wait_seconds: float = 0.0
    setup_ap_poll_interval: float = 2.0
    setup_discovery_timeout: float = 8.0
    home_rediscovery_timeout: float = 120.0
    home_rediscovery_poll_interval: float = 3.0
    home_restore_attempts: int = 3
    home_restore_retry_interval: float = 3.0
    verify_timeout: float = 6.0
    provisioning_pause: float = 1.5
    timezone_name: str = ""
    wifi_password_encoding: str = "auto"
    target_blid: str = ""


@dataclass
class OnboardingReport:
    state: SetupState
    ok: bool
    dry_run: bool
    simulated: bool
    events: list[dict[str, Any]] = field(default_factory=list)
    device: Optional[dict[str, Any]] = None
    provisioned: bool = False
    reason_code: str = ""
    message: str = ""
    action_required: str = ""
    next_step: str = ""
    planned_steps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "ok": self.ok,
            "dry_run": self.dry_run,
            "simulated": self.simulated,
            "provisioned": self.provisioned,
            "reason_code": self.reason_code,
            "message": self.message,
            "action_required": self.action_required,
            "next_step": self.next_step,
            "planned_steps": list(self.planned_steps),
            "device": self.device,
            "warnings": list(self.warnings),
            "events": list(self.events),
        }


class _UnsupportedDeviceError(RoombaSetupError):
    pass


class RoombaOnboarding:
    """Machine à états de mise en service, adaptateurs injectables."""

    def __init__(
        self,
        adapters: RoombaAdapters,
        config: Optional[OnboardingConfig] = None,
        *,
        event_sink: Optional[Callable[[dict[str, Any]], None]] = None,
        clock: Callable[[], float] = time.time,
        sleeper: Callable[[float], None] = time.sleep,
        simulated: bool = False,
    ) -> None:
        self.adapters = adapters
        self.config = config or OnboardingConfig()
        self._event_sink = event_sink
        self._clock = clock
        self._sleep = sleeper
        self._simulated = bool(simulated)
        self._state = SetupState.IDLE
        self._events: list[dict[str, Any]] = []
        self._warnings: list[str] = []
        self._secrets: list[str] = []

    # -- journalisation expurgée -------------------------------------------

    def _add_secret(self, value: str) -> None:
        if value and value not in self._secrets:
            self._secrets.append(value)

    def _emit(self, kind: str, **fields: Any) -> None:
        event: dict[str, Any] = {
            "event": kind,
            "state": self._state.value,
        }
        event.update(_sanitize(fields, self._secrets))
        self._events.append(event)
        if self._event_sink is not None:
            try:
                self._event_sink(dict(event))
            except Exception:  # noqa: BLE001 - un observateur ne doit pas casser la mise en service
                pass

    def _transition(self, state: SetupState) -> None:
        self._state = state
        self._emit("state", state=state.value)

    def _warn(self, message: str) -> None:
        clean = redact(message, self._secrets)
        if clean not in self._warnings:
            self._warnings.append(clean)
        self._emit("warning", message=clean)

    def _report(
        self,
        state: SetupState,
        *,
        ok: bool = False,
        provisioned: bool = False,
        reason_code: str = "",
        message: str = "",
        action_required: str = "",
        next_step: str = "",
        planned_steps: Sequence[str] = (),
        device: Optional[dict[str, Any]] = None,
    ) -> OnboardingReport:
        return OnboardingReport(
            state=state,
            ok=ok,
            dry_run=bool(self.config.dry_run),
            simulated=self._simulated,
            events=list(self._events),
            device=public_device(device) if device is not None else None,
            provisioned=provisioned,
            reason_code=reason_code,
            message=redact(message, self._secrets),
            action_required=redact(action_required, self._secrets),
            next_step=next_step,
            planned_steps=list(planned_steps),
            warnings=list(self._warnings),
        )

    # -- helpers -----------------------------------------------------------

    def _select_lan_device(self, devices: Sequence[dict[str, Any]]) -> Optional[dict[str, Any]]:
        if not devices:
            return None
        target = self.config.target_blid.strip().lower()
        matching = list(devices)
        if target:
            matching = [
                item
                for item in devices
                if str(item.get("blid") or "").lower() == target
                or str(item.get("id") or "").lower() == target
            ]
            if not matching:
                return None
        if len(matching) > 1:
            self._warn(f"{len(matching)} Roomba détectées sur le réseau local ; la première est utilisée.")
        return sorted(matching, key=lambda item: str(item.get("id") or ""))[0]

    @staticmethod
    def _unsupported_reason(device: dict[str, Any]) -> Optional[tuple[str, str]]:
        hardware = str(device.get("hardware") or "").strip()
        proto = str(device.get("proto") or "").strip().lower()
        control = str(device.get("control") or "").strip().lower()
        if control == "unsupported" or hardware == "4" or proto in ("matter", "v4"):
            return (
                "v4_matter_unsupported",
                "Cette Roomba utilise le protocole Matter/v4 : la configuration Wi-Fi locale MILES V1 n'est pas prise en charge pour ce modèle.",
            )
        if control == "http-v1" or proto == "http" or hardware == "1":
            return (
                "protocol_not_supported",
                "Cette Roomba utilise l'ancien protocole local v1/HTTP, non pris en charge par MILES V1.",
            )
        return None

    def _scan_setup_ap(self) -> Optional[WifiNetwork]:
        target = self.config.target_blid.strip().lower()
        deadline = self._clock() + max(0.0, float(self.config.setup_ap_wait_seconds))
        while True:
            try:
                networks = self.adapters.wifi.scan()
            except RoombaSetupError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise RoombaSetupError(
                    "wifi_scan_unavailable", "Scan Wi-Fi de la box indisponible."
                ) from exc
            candidates: list[WifiNetwork] = []
            for network in networks or []:
                ssid = str(getattr(network, "ssid", "") or "")
                if not is_setup_ap_ssid(ssid):
                    continue
                if target and ssid.split("-", 1)[1].strip().lower() != target:
                    continue
                candidates.append(network)
            if candidates:
                return max(candidates, key=lambda item: (int(item.signal), item.ssid))
            now = self._clock()
            if now >= deadline:
                return None
            self._sleep(min(max(0.0, float(self.config.setup_ap_poll_interval)), max(0.0, deadline - now)))

    def _restore_home_with_retries(self, home_ssid: str) -> bool:
        self._transition(SetupState.RESTORE_HOME)
        attempts = max(1, int(self.config.home_restore_attempts))
        for attempt in range(1, attempts + 1):
            try:
                status = self.adapters.wifi.restore_home(home_ssid)
                if status.wifi_connected and status.wifi_ssid == home_ssid:
                    self._emit("home_restored", ssid=home_ssid, attempt=attempt)
                    return True
                self._emit(
                    "home_restore_retry",
                    attempt=attempt,
                    ssid=home_ssid,
                    wifi_ssid=status.wifi_ssid,
                )
            except Exception as exc:  # noqa: BLE001
                self._emit("home_restore_retry", attempt=attempt, error=type(exc).__name__)
            if attempt < attempts:
                self._sleep(max(0.0, float(self.config.home_restore_retry_interval)))
        return False

    def _wait_for_home_robot(self, blid: str, *, timeout: float, poll: float) -> Optional[dict[str, Any]]:
        self._transition(SetupState.HOME_REDISCOVERY)
        deadline = self._clock() + max(0.0, float(timeout))
        wanted = blid.lower()
        while True:
            remaining = deadline - self._clock()
            scan_timeout = max(0.05, min(float(self.config.lan_timeout), remaining if remaining > 0 else 0.05))
            try:
                scan = self.adapters.scanner.scan(timeout=scan_timeout)
                devices = list(scan.devices) if scan is not None else []
            except Exception as exc:  # noqa: BLE001
                self._emit("home_scan_retry", error=type(exc).__name__)
                devices = []
            for device in devices:
                candidate = str(device.get("blid") or device.get("id") or "").lower()
                if candidate == wanted:
                    return device
            now = self._clock()
            if now >= deadline:
                return None
            self._sleep(min(max(0.0, float(poll)), max(0.0, deadline - now)))

    # -- machine à états ----------------------------------------------------

    def run(
        self,
        *,
        home_ssid: str = "",
        home_psk: str = "",
        confirm: bool = False,
    ) -> OnboardingReport:
        """Exécuter la mise en service ; aucun secret dans le rapport."""
        self._state = SetupState.IDLE
        self._events = []
        self._warnings = []
        self._secrets = []
        if home_psk:
            self._add_secret(home_psk)

        if not self.config.dry_run and not confirm:
            self._emit("blocked", reason="confirmation_required")
            return self._report(
                SetupState.FAILED,
                reason_code="confirmation_required",
                message="Confirmation administrateur requise avant de modifier le réseau de la box.",
            )

        try:
            return self._run_inner(home_ssid=home_ssid, home_psk=home_psk)
        except RoombaSetupError as exc:
            self._emit("failed", reason_code=exc.code)
            return self._report(SetupState.FAILED, reason_code=exc.code, message=exc.message)
        except Exception as exc:  # noqa: BLE001 - jamais de détail brut dans le rapport
            self._emit("failed", reason_code="internal_error", error=type(exc).__name__)
            return self._report(
                SetupState.FAILED,
                reason_code="internal_error",
                message=f"Erreur interne pendant la mise en service ({type(exc).__name__}).",
            )

    def _run_inner(self, *, home_ssid: str, home_psk: str) -> OnboardingReport:
        self._transition(SetupState.LAN_SCAN)
        scan_error = ""
        try:
            scan = self.adapters.scanner.scan(timeout=float(self.config.lan_timeout))
        except Exception as exc:  # noqa: BLE001
            scan = LanScanReport()
            scan_error = type(exc).__name__
            self._warn(f"scan LAN indisponible ({scan_error})")
        devices = list(scan.devices) if scan is not None else []
        self._emit(
            "lan_scan_result",
            devices=len(devices),
            probed=len(scan.probed) if scan is not None else 0,
            arp_candidates=list(scan.arp_candidates) if scan is not None else [],
            notes=list(scan.notes) if scan is not None else [],
            targets_udp=int(scan.targets_udp) if scan is not None else 0,
        )
        for note in (scan.notes if scan is not None else []):
            if note not in self._warnings:
                self._warnings.append(redact(note, self._secrets))

        device = self._select_lan_device(devices)
        if device is not None:
            return self._handle_lan_device(device)

        return self._run_setup_path(home_ssid=home_ssid, home_psk=home_psk)

    def _handle_lan_device(self, device: dict[str, Any]) -> OnboardingReport:
        public = public_device(device)
        self._emit("device_found", source="lan", device=public, control=public.get("control", ""))
        unsupported = self._unsupported_reason(device)
        if unsupported is not None:
            code, message = unsupported
            self._emit("unsupported", reason_code=code)
            return self._report(
                SetupState.UNSUPPORTED,
                reason_code=code,
                message=message,
                action_required="Utiliser l'application iRobot (ou Matter) pour ce modèle ; MILES ne le contrôle pas en local.",
                device=public,
            )
        blid = str(device.get("blid") or device.get("id") or "").strip()
        ip = str(device.get("ip") or "").strip()
        if not blid or not ip:
            return self._report(
                SetupState.FAILED,
                reason_code="invalid_announcement",
                message="Annonce Roomba incomplète (identifiant ou adresse IP manquant).",
            )
        try:
            stored = self.adapters.store.load(blid)
        except RoombaSetupError as exc:
            self._warn(exc.message)
            stored = None
        if not stored or not str(stored.get("password") or ""):
            self._emit("local_password_missing", blid=blid)
            return self._report(
                SetupState.NEEDS_CREDENTIALS,
                reason_code="local_password_missing",
                message=(
                    "Roomba détectée sur le réseau local, mais aucun mot de passe local n'est "
                    "enregistré sur la box pour cet appareil."
                ),
                action_required=(
                    "Réinitialiser la Roomba (maintenir CLEAN environ 20 s), puis la remettre "
                    "en mode configuration (HOME+SPOT) pour que la box crée son propre mot de passe local."
                ),
                device=public,
            )
        password = str(stored["password"])
        self._add_secret(password)
        self._transition(SetupState.LAN_VERIFY)
        try:
            state_data = self.adapters.transport.verify_local(
                ip, blid, password, timeout=float(self.config.verify_timeout)
            )
        except RoombaSetupError as exc:
            self._emit("local_verify_failed", reason_code=exc.code)
            return self._report(
                SetupState.FAILED,
                reason_code=exc.code,
                message=exc.message,
                action_required=(
                    "Fermer l'application iRobot ou tout autre contrôleur (une seule connexion "
                    "MQTT à la fois), puis réessayer. Si le mot de passe local est perdu, "
                    "réinitialiser la Roomba (maintenir CLEAN environ 20 s) et relancer la mise en service."
                ),
                device=public,
            )
        except Exception as exc:  # noqa: BLE001
            self._emit("local_verify_failed", reason_code="local_login_failed")
            return self._report(
                SetupState.FAILED,
                reason_code="local_login_failed",
                message="Connexion locale MQTT/TLS à la Roomba refusée ou impossible.",
                action_required=(
                    "Fermer l'application iRobot ou tout autre contrôleur (une seule connexion "
                    "MQTT à la fois), puis réessayer."
                ),
                device=public,
            )
        fields = len(state_data) if isinstance(state_data, dict) else 0
        if self.config.dry_run:
            self._emit("verified", blid=blid, state_fields=fields, dry_run=True)
            self._transition(SetupState.DONE)
            self._emit("done", provisioned=False, dry_run=True)
            return self._report(
                SetupState.DONE,
                ok=True,
                provisioned=False,
                message="Roomba vérifiée localement (mode dry-run, aucune modification).",
                device=public,
            )
        try:
            self.adapters.store.save(blid, password, ip=ip)
        except RoombaSetupError as exc:
            return self._report(
                SetupState.FAILED,
                reason_code=exc.code,
                message=exc.message,
                device=public,
            )
        self._emit("verified", blid=blid, state_fields=fields)
        self._transition(SetupState.DONE)
        self._emit("done", provisioned=False)
        return self._report(
            SetupState.DONE,
            ok=True,
            provisioned=False,
            message="Roomba déjà configurée et vérifiée localement.",
            device=public,
        )

    def _run_setup_path(self, *, home_ssid: str, home_psk: str) -> OnboardingReport:
        self._transition(SetupState.NEEDS_SETUP_MODE)
        self._emit("action_required", action=DEFAULT_SETUP_ACTION)
        try:
            setup_network = self._scan_setup_ap()
        except RoombaSetupError as exc:
            self._emit("wifi_scan_failed", reason_code=exc.code)
            return self._report(
                SetupState.FAILED,
                reason_code=exc.code,
                message=exc.message,
            )
        if setup_network is None:
            self._emit("wifi_setup_ap_not_found")
            return self._report(
                SetupState.NEEDS_SETUP_MODE,
                reason_code="setup_mode_required",
                message="Roomba absente du réseau local et aucun réseau de configuration détecté.",
                action_required=DEFAULT_SETUP_ACTION,
            )
        self._emit(
            "setup_ap_found",
            ssid=setup_network.ssid,
            signal=int(setup_network.signal),
            security=setup_network.security,
        )
        if self.config.dry_run:
            self._emit("would_execute", step="enter_setup_ap", ssid=setup_network.ssid)
            self._transition(SetupState.DRY_RUN)
            return self._report(
                SetupState.DRY_RUN,
                reason_code="dry_run",
                next_step="enter_setup_ap",
                planned_steps=SETUP_PLANNED_STEPS,
                message=(
                    "Réseau de configuration Roomba détecté ; mode dry-run : aucune bascule "
                    "Wi-Fi ni modification n'a été effectuée."
                ),
                action_required=(
                    "Relancer la mise en service sans dry-run, avec confirmation administrateur, "
                    "pour configurer la Roomba."
                ),
            )
        return self._provision_via_setup_ap(
            setup_network, home_ssid=home_ssid, home_psk=home_psk
        )

    def _provision_via_setup_ap(
        self, setup_network: WifiNetwork, *, home_ssid: str, home_psk: str
    ) -> OnboardingReport:
        self._transition(SetupState.ENTER_SETUP_AP)
        try:
            baseline = self.adapters.wifi.status()
        except Exception as exc:  # noqa: BLE001
            return self._report(
                SetupState.FAILED,
                reason_code="wifi_status_unavailable",
                message="État Wi-Fi de la box illisible (helper Wi-Fi indisponible).",
            )
        if not baseline.wifi_connected or not baseline.wifi_ssid:
            return self._report(
                SetupState.FAILED,
                reason_code="not_on_home_wifi",
                message=(
                    "La box n'est pas connectée en Wi-Fi au réseau maison : basculer vers l'AP "
                    "de configuration Roomba est impossible sans risquer de perdre l'accès."
                ),
                action_required="Connecter la box au Wi-Fi maison (ou vérifier le helper Wi-Fi), puis relancer.",
            )
        effective_home_ssid = str(home_ssid or "").strip() or baseline.wifi_ssid
        if baseline.wifi_ssid != effective_home_ssid:
            return self._report(
                SetupState.FAILED,
                reason_code="home_ssid_mismatch",
                message=(
                    "La box est connectée à un autre Wi-Fi que le réseau maison fourni ; "
                    "bascule annulée par sécurité."
                ),
            )
        self._emit("baseline_wifi", ssid=baseline.wifi_ssid)
        entered = False
        try:
            status = self.adapters.wifi.enter_setup_ap(setup_network.ssid)
            if not (status.wifi_connected and status.wifi_ssid == setup_network.ssid):
                raise RoombaSetupError(
                    "setup_ap_join_failed",
                    "La box n'a pas rejoint le réseau de configuration de la Roomba.",
                )
            entered = True
        except RoombaSetupError as exc:
            self._emit("setup_ap_join_failed", reason_code=exc.code)
            return self._report(
                SetupState.FAILED,
                reason_code=exc.code,
                message=exc.message,
                device=None,
            )
        except Exception as exc:  # noqa: BLE001
            self._emit("setup_ap_join_failed", reason_code="setup_ap_join_failed")
            return self._report(
                SetupState.FAILED,
                reason_code="setup_ap_join_failed",
                message="Impossible de basculer la box sur le réseau de configuration de la Roomba.",
            )
        self._emit("setup_ap_joined", ssid=setup_network.ssid)

        failure: Optional[RoombaSetupError] = None
        unsupported: Optional[_UnsupportedDeviceError] = None
        restore_failed = False
        public: Optional[dict[str, Any]] = None
        blid = ""
        password: Optional[str] = None
        provisioned_requested = False

        try:
            self._transition(SetupState.SETUP_DISCOVERY)
            try:
                announce = self.adapters.transport.discover_setup_robot(
                    timeout=float(self.config.setup_discovery_timeout)
                )
            except RoombaSetupError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise RoombaSetupError(
                    "setup_discovery_failed",
                    "La Roomba n'a pas répondu sur son réseau de configuration.",
                ) from exc
            if not announce or not str(announce.get("id") or "").strip():
                raise RoombaSetupError(
                    "roomba_not_found_on_setup_ap",
                    "Aucune Roomba détectée sur le réseau de configuration. Maintenir HOME+SPOT jusqu'à la mélodie, puis réessayer.",
                )
            public = public_device(announce)
            blid = str(announce.get("blid") or announce.get("id") or "").strip()
            if not blid:
                raise RoombaSetupError(
                    "roomba_not_found_on_setup_ap", "Identifiant BLID absent de l'annonce Roomba."
                )
            self._emit("setup_robot_found", device=public)

            self._transition(SetupState.COMPATIBILITY)
            unsupported_info = self._unsupported_reason(announce)
            if unsupported_info is not None:
                code, message = unsupported_info
                raise _UnsupportedDeviceError(code, message)

            self._transition(SetupState.PROVISION_PASSWORD)
            try:
                stored = self.adapters.store.load(blid)
            except RoombaSetupError:
                stored = None
            if stored and str(stored.get("password") or ""):
                password = str(stored["password"])
                self._add_secret(password)
                self._emit("local_password_reused", blid=blid)
            else:
                password = generate_roomba_password(int(self._clock()))
                self._add_secret(password)
                try:
                    accepted = self.adapters.transport.exchange_password(SETUP_AP_HOST, password)
                except RoombaSetupError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    raise RoombaSetupError(
                        "password_exchange_failed",
                        "Échange du mot de passe local impossible avec la Roomba en mode configuration.",
                    ) from exc
                if not accepted:
                    raise RoombaSetupError(
                        "password_refused",
                        "La Roomba a refusé un nouveau mot de passe local : elle en possède déjà un.",
                    )
                try:
                    self.adapters.store.save(blid, password, ip="")
                except RoombaSetupError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    raise RoombaSetupError(
                        "credential_store_failed",
                        "Mot de passe local accepté par la Roomba mais impossible à enregistrer sur la box.",
                    ) from exc
                self._emit("local_password_configured", blid=blid, stored=True)

            validate_home_wifi(effective_home_ssid, home_psk)
            self._add_secret(home_psk)
            timezone_name = str(self.config.timezone_name or "").strip()
            if not timezone_name or not _TZ_RE.match(timezone_name):
                timezone_name = detect_timezone_name()
            protocol_version = str(announce.get("hardware") or "3").strip() or "3"
            encoding = wifi_password_encoding(
                protocol_version, self.config.wifi_password_encoding
            )
            self._transition(SetupState.PROVISION_WIFI)
            self._emit(
                "wifi_credentials_sending",
                ssid=effective_home_ssid,
                blid=blid,
                encoding=encoding,
            )
            try:
                self.adapters.transport.provision_wifi(
                    SETUP_AP_HOST,
                    blid,
                    password,
                    effective_home_ssid,
                    home_psk,
                    protocol_version=protocol_version,
                    timezone=timezone_name,
                    password_encoding=self.config.wifi_password_encoding,
                    pause=float(self.config.provisioning_pause),
                )
            except RoombaSetupError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise RoombaSetupError(
                    "provision_failed",
                    "Envoi des réglages Wi-Fi à la Roomba impossible.",
                ) from exc
            provisioned_requested = True
            self._emit("wifi_credentials_sent", ssid=effective_home_ssid, blid=blid)
        except _UnsupportedDeviceError as exc:
            unsupported = exc
        except RoombaSetupError as exc:
            failure = exc
        except Exception as exc:  # noqa: BLE001 - aucun détail brut
            failure = RoombaSetupError(
                "internal_error",
                f"Erreur interne pendant la configuration de la Roomba ({type(exc).__name__}).",
            )
        finally:
            restore_ok = self._restore_home_with_retries(effective_home_ssid)
            if not restore_ok:
                restore_failed = True
                self._emit("home_restore_failed", ssid=effective_home_ssid)

        if restore_failed:
            return self._report(
                SetupState.FAILED,
                reason_code="home_network_not_restored",
                message=(
                    f"La box n'a pas pu revenir automatiquement sur le Wi-Fi maison « {effective_home_ssid} »."
                ),
                action_required=(
                    "Reprendre la main sur la box (Wi-Fi ou câble Ethernet), vérifier le Wi-Fi "
                    "maison, puis relancer MILES."
                ),
                device=public,
            )
        if unsupported is not None:
            self._emit("unsupported", reason_code=unsupported.code)
            return self._report(
                SetupState.UNSUPPORTED,
                reason_code=unsupported.code,
                message=unsupported.message,
                action_required=(
                    "Utiliser l'application iRobot (ou Matter) pour ce modèle ; MILES ne le "
                    "contrôle pas en local."
                ),
                device=public,
            )
        if failure is not None:
            self._emit("failed", reason_code=failure.code)
            action = ""
            if failure.code == "password_refused":
                action = (
                    "Réinitialiser la Roomba (maintenir CLEAN environ 20 s), puis maintenir "
                    "HOME+SPOT jusqu'à la mélodie et relancer la mise en service."
                )
            elif failure.code in ("credential_store_failed",):
                action = (
                    "Vérifier l'espace disque et les droits de /var/lib/miles-data, puis "
                    "réinitialiser la Roomba (CLEAN ~20 s) avant de réessayer."
                )
            elif failure.code in ("wifi_config_invalid", "wifi_psk_invalid", "wifi_ssid_invalid"):
                action = "Corriger le nom ou le mot de passe du Wi-Fi maison (WPA2 2,4 GHz) puis relancer."
            elif failure.code in ("provision_auth_refused", "password_exchange_failed"):
                action = (
                    "Remettre la Roomba en mode configuration (HOME+SPOT) et réessayer ; "
                    "si l'échec persiste, la réinitialiser (CLEAN ~20 s)."
                )
            return self._report(
                SetupState.FAILED,
                reason_code=failure.code,
                message=failure.message,
                action_required=action,
                device=public,
            )
        if not provisioned_requested or password is None:
            return self._report(
                SetupState.FAILED,
                reason_code="internal_error",
                message="La configuration Wi-Fi n'a pas été envoyée à la Roomba.",
                device=public,
            )

        robot = self._wait_for_home_robot(
            blid,
            timeout=float(self.config.home_rediscovery_timeout),
            poll=float(self.config.home_rediscovery_poll_interval),
        )
        if robot is None:
            self._emit("home_robot_not_found", blid=blid)
            return self._report(
                SetupState.FAILED,
                reason_code="robot_not_found_after_provisioning",
                message=(
                    "Les réglages Wi-Fi ont été envoyés et la box est revenue sur le réseau "
                    "maison, mais la Roomba ne s'y est pas connectée."
                ),
                action_required=(
                    "Vérifier que le Wi-Fi maison est en 2,4 GHz WPA2 (pas 5 GHz/WPA3), puis "
                    "remettre la Roomba en mode configuration (HOME+SPOT) et relancer. Le mot "
                    "de passe local déjà créé est conservé sur la box."
                ),
                device=public,
            )
        ip = str(robot.get("ip") or "").strip()
        if not ip:
            return self._report(
                SetupState.FAILED,
                reason_code="missing_robot_ip",
                message="Roomba détectée sur le réseau maison sans adresse IP exploitable.",
                device=public_device(robot),
            )
        self._transition(SetupState.VERIFY_LOCAL)
        try:
            state_data = self.adapters.transport.verify_local(
                ip, blid, password, timeout=float(self.config.verify_timeout)
            )
        except RoombaSetupError as exc:
            self._emit("local_verify_failed", reason_code=exc.code)
            return self._report(
                SetupState.FAILED,
                reason_code=exc.code,
                message=exc.message,
                action_required=(
                    "Fermer l'application iRobot ou tout autre contrôleur (une seule connexion "
                    "MQTT à la fois), puis réessayer la vérification."
                ),
                device=public_device(robot),
            )
        except Exception as exc:  # noqa: BLE001
            self._emit("local_verify_failed", reason_code="local_login_failed")
            return self._report(
                SetupState.FAILED,
                reason_code="local_login_failed",
                message="La Roomba est sur le réseau maison mais la connexion locale MQTT/TLS a échoué.",
                action_required=(
                    "Fermer l'application iRobot ou tout autre contrôleur (une seule connexion "
                    "MQTT à la fois), puis réessayer."
                ),
                device=public_device(robot),
            )
        try:
            self.adapters.store.save(blid, password, ip=ip)
        except RoombaSetupError as exc:
            return self._report(
                SetupState.FAILED,
                reason_code=exc.code,
                message=exc.message,
                device=public_device(robot),
            )
        final_public = public_device(robot)
        fields = len(state_data) if isinstance(state_data, dict) else 0
        self._emit("verified", blid=blid, state_fields=fields, ip=ip)
        self._transition(SetupState.DONE)
        self._emit("done", provisioned=True)
        return self._report(
            SetupState.DONE,
            ok=True,
            provisioned=True,
            message="Roomba configurée sur le Wi-Fi maison et vérifiée localement.",
            device=final_public,
        )


# ---------------------------------------------------------------------------
# Simulation (tests unitaires et CLI simulate, aucun accès réseau réel)
# ---------------------------------------------------------------------------


@dataclass
class SimulatedRobot:
    blid: str = "SIMBLID42"
    sku: str = "R960060"
    name: str = "Roomba simulation"
    firmware: str = "2.4.6-3"
    version: str = "3"
    proto: str = "mqtt"
    setup_ssid: str = ""
    home_ip: str = "192.168.1.42"
    mac: str = "50:14:79:00:00:42"

    def setup_ap_ssid(self) -> str:
        return self.setup_ssid or f"Roomba-{self.blid}"


def _simulated_device(robot: SimulatedRobot, ip: str) -> dict[str, Any]:
    payload = json.dumps(
        {
            "ver": robot.version,
            "hostname": f"Roomba-{robot.blid}",
            "robotname": robot.name,
            "ip": ip,
            "mac": robot.mac,
            "sw": robot.firmware,
            "sku": robot.sku,
            "proto": robot.proto,
        }
    )
    parsed = roomba.parse_announcement(payload, ip)
    return parsed or {"id": robot.blid, "blid": robot.blid, "ip": ip, "control": "unknown"}


@dataclass
class SimulatedWorld:
    robot: SimulatedRobot = field(default_factory=SimulatedRobot)
    home_ssid: str = "Maison-2.4G"
    current_network: str = ""
    setup_ap_visible: bool = True
    robot_on_home: bool = False
    robot_password: str = ""
    joined_home: bool = False
    wifi_join_succeeds: bool = True
    wifi_join_raises: bool = False
    restore_failures_remaining: int = 0
    fail_restore_always: bool = False
    enter_failure: bool = False
    discovery_failure: bool = False
    provision_failure: bool = False
    wifi_scan_error: bool = False
    scanner_calls: int = 0
    wifi_enter_calls: int = 0
    wifi_restore_calls: int = 0
    exchange_calls: int = 0
    provision_calls: int = 0
    provision_messages: list[ProvisionMessage] = field(default_factory=list)
    provision_error_text: str = ""

    def __post_init__(self) -> None:
        if not self.current_network:
            self.current_network = self.home_ssid


class SimulatedLanScanner:
    def __init__(self, world: SimulatedWorld) -> None:
        self.world = world

    def scan(self, *, timeout: float = 8.0) -> LanScanReport:
        self.world.scanner_calls += 1
        devices: list[dict[str, Any]] = []
        on_home = self.world.current_network == self.world.home_ssid
        if on_home and (self.world.robot_on_home or self.world.joined_home):
            devices.append(_simulated_device(self.world.robot, self.world.robot.home_ip))
        return LanScanReport(
            devices=devices,
            probed={self.world.robot.home_ip: [8883]} if devices else {},
            arp_candidates=[self.world.robot.home_ip] if devices else [],
            targets_udp=0,
        )


class SimulatedWifiControl:
    def __init__(self, world: SimulatedWorld) -> None:
        self.world = world

    def status(self) -> WifiStatus:
        current = self.world.current_network
        home = current == self.world.home_ssid
        setup = current == self.world.robot.setup_ap_ssid()
        return WifiStatus(
            wifi_connected=bool(current),
            wifi_ssid=current,
            wifi_ipv4=("192.168.1.50/24",) if home else (("192.168.10.50/24",) if setup else ()),
            ethernet_connected=False,
        )

    def scan(self) -> list[WifiNetwork]:
        if self.world.wifi_scan_error:
            raise RoombaSetupError("wifi_scan_unavailable", "Scan Wi-Fi simulé en échec.")
        networks = [
            WifiNetwork(
                ssid=self.world.home_ssid,
                signal=80,
                security="WPA2",
                in_use=self.world.current_network == self.world.home_ssid,
                key_mgmt="wpa-psk",
            )
        ]
        if self.world.setup_ap_visible and not self.world.joined_home:
            setup_ssid = self.world.robot.setup_ap_ssid()
            networks.append(
                WifiNetwork(
                    ssid=setup_ssid,
                    signal=90,
                    security="",
                    in_use=self.world.current_network == setup_ssid,
                    key_mgmt="wpa-psk",
                )
            )
        return networks

    def enter_setup_ap(self, ssid: str) -> WifiStatus:
        self.world.wifi_enter_calls += 1
        if self.world.enter_failure:
            raise RoombaSetupError("setup_ap_join_failed", "Bascule Wi-Fi simulée en échec.")
        if not is_setup_ap_ssid(ssid) or ssid != self.world.robot.setup_ap_ssid():
            raise RoombaSetupError("setup_ap_join_failed", "AP de configuration simulé introuvable.")
        if not self.world.setup_ap_visible:
            raise RoombaSetupError("setup_ap_join_failed", "AP de configuration simulé invisible.")
        self.world.current_network = ssid
        return self.status()

    def restore_home(self, home_ssid: str) -> WifiStatus:
        self.world.wifi_restore_calls += 1
        if self.world.fail_restore_always:
            raise RoombaSetupError("home_restore_failed", "Retour Wi-Fi simulé en échec.")
        if self.world.restore_failures_remaining > 0:
            self.world.restore_failures_remaining -= 1
            return WifiStatus(wifi_connected=False, wifi_ssid="", wifi_ipv4=(), ethernet_connected=False)
        self.world.current_network = home_ssid
        return self.status()


class SimulatedSetupTransport:
    def __init__(self, world: SimulatedWorld) -> None:
        self.world = world

    def discover_setup_robot(self, *, timeout: float = 8.0) -> Optional[dict[str, Any]]:
        if self.world.discovery_failure:
            raise RoombaSetupError("setup_discovery_failed", "Découverte simulée en échec.")
        if self.world.current_network != self.world.robot.setup_ap_ssid():
            return None
        if not self.world.setup_ap_visible:
            return None
        return _simulated_device(self.world.robot, SETUP_AP_HOST)

    def exchange_password(self, host: str, password: str) -> bool:
        self.world.exchange_calls += 1
        if self.world.robot_password:
            return False
        self.world.robot_password = password
        return True

    def provision_wifi(
        self,
        host: str,
        blid: str,
        password: str,
        ssid: str,
        wifi_psk: str,
        *,
        protocol_version: Any = "3",
        timezone: str = "Europe/Paris",
        password_encoding: str = "auto",
        pause: float = 1.5,
    ) -> None:
        self.world.provision_calls += 1
        if self.world.provision_failure:
            raise RoombaSetupError("provision_failed", "Envoi Wi-Fi simulé en échec.")
        if blid != self.world.robot.blid or password != self.world.robot_password:
            raise RoombaSetupError("provision_auth_refused", "Authentification simulée refusée.")
        self.world.provision_messages = build_provision_messages(
            ssid,
            wifi_psk,
            protocol_version=protocol_version,
            password_encoding=password_encoding,
            timezone=timezone,
            utctime=1700000000,
            localtime_offset_minutes=0,
        )
        if self.world.wifi_join_succeeds:
            self.world.joined_home = True

    def verify_local(
        self, host: str, blid: str, password: str, *, timeout: float = 6.0
    ) -> dict[str, Any]:
        if blid != self.world.robot.blid or password != self.world.robot_password:
            raise RoombaSetupError("local_login_failed", "Authentification locale simulée refusée.")
        if host != self.world.robot.home_ip or not (
            self.world.joined_home or self.world.robot_on_home
        ):
            raise RoombaSetupError("local_login_failed", "Roomba simulée absente du réseau maison.")
        if self.world.current_network != self.world.home_ssid:
            raise RoombaSetupError("local_login_failed", "Box simulée hors du réseau maison.")
        return {"batPct": 100, "name": self.world.robot.name}


class SimulatedCredentialStore:
    def __init__(self, entries: Optional[dict[str, dict[str, str]]] = None) -> None:
        self.entries: dict[str, dict[str, str]] = {
            str(key): dict(value) for key, value in (entries or {}).items()
        }
        self.save_calls = 0

    def load(self, blid: str) -> Optional[dict[str, str]]:
        entry = self.entries.get(blid)
        return dict(entry) if isinstance(entry, dict) else None

    def save(self, blid: str, password: str, *, ip: str = "") -> None:
        self.save_calls += 1
        entry = dict(self.entries.get(blid) or {})
        entry.update({"blid": blid, "password": password})
        if ip:
            entry["ip"] = ip
        self.entries[blid] = entry


@dataclass
class SimulatedSetup:
    adapters: RoombaAdapters
    world: SimulatedWorld
    store: SimulatedCredentialStore
    scanner: SimulatedLanScanner
    wifi: SimulatedWifiControl
    transport: SimulatedSetupTransport


def build_simulated_setup(
    world: Optional[SimulatedWorld] = None,
    *,
    stored_credentials: Optional[dict[str, dict[str, str]]] = None,
) -> SimulatedSetup:
    world = world or SimulatedWorld()
    store = SimulatedCredentialStore(stored_credentials)
    scanner = SimulatedLanScanner(world)
    wifi = SimulatedWifiControl(world)
    transport = SimulatedSetupTransport(world)
    adapters = RoombaAdapters(scanner=scanner, wifi=wifi, transport=transport, store=store)
    return SimulatedSetup(
        adapters=adapters,
        world=world,
        store=store,
        scanner=scanner,
        wifi=wifi,
        transport=transport,
    )


def run_simulated_scenario(scenario: str = "fresh") -> OnboardingReport:
    """Exécuter un scénario simulé complet, sans aucun accès réseau."""
    fake_home_psk = "MotDePasseWiFiSimule-123"
    fake_home_ssid = "Maison-2.4G"
    config = OnboardingConfig(
        lan_timeout=0.01,
        setup_ap_wait_seconds=0.0,
        setup_discovery_timeout=0.01,
        home_rediscovery_timeout=0.02,
        home_rediscovery_poll_interval=0.005,
        home_restore_attempts=2,
        home_restore_retry_interval=0.0,
        verify_timeout=0.1,
        provisioning_pause=0.0,
        timezone_name="Europe/Paris",
    )
    world = SimulatedWorld(home_ssid=fake_home_ssid)
    stored: Optional[dict[str, dict[str, str]]] = None
    if scenario == "fresh":
        pass
    elif scenario == "needs_button":
        world.setup_ap_visible = False
    elif scenario == "already_on_lan":
        world.setup_ap_visible = False
        world.robot_on_home = True
        world.robot_password = ":1:1700000000:SimuLocalPass0001"
        stored = {
            world.robot.blid: {
                "blid": world.robot.blid,
                "password": world.robot_password,
                "ip": world.robot.home_ip,
            }
        }
    elif scenario == "unsupported_v4":
        world.robot.version = "4"
        world.robot.proto = "matter"
        world.robot.sku = "j7558"
    elif scenario == "wifi_join_failure":
        world.wifi_join_succeeds = False
    else:
        raise ValueError(f"scénario simulé inconnu : {scenario}")
    env = build_simulated_setup(world, stored_credentials=stored)
    onboarding = RoombaOnboarding(
        env.adapters,
        config,
        sleeper=lambda _seconds: None,
        simulated=True,
    )
    return onboarding.run(
        home_ssid=fake_home_ssid,
        home_psk=fake_home_psk,
        confirm=True,
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _production_adapters() -> RoombaAdapters:
    wifi_control = CompanionWifiControl()
    scanner = SocketLanScanner(
        subnet_provider=lambda: list(wifi_control.status().wifi_ipv4) or local_ipv4_subnets()
    )
    return RoombaAdapters(
        scanner=scanner,
        wifi=wifi_control,
        transport=TlsSetupTransport(),
        store=FileCredentialStore(),
    )


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Mise en service automatique d'une Roomba par la box MILES"
    )
    sub = parser.add_subparsers(dest="action", required=True)

    sim = sub.add_parser("simulate", help="Simulation complète sans réseau réel")
    sim.add_argument(
        "--scenario",
        choices=("fresh", "needs_button", "already_on_lan", "unsupported_v4", "wifi_join_failure"),
        default="fresh",
    )

    dry = sub.add_parser("dry-run", help="Lecture seule : scan LAN + plan sans bascule Wi-Fi")
    dry.add_argument("--ssid", default="", help="Nom du Wi-Fi maison (optionnel en dry-run)")
    dry.add_argument("--target-blid", default="")
    dry.add_argument("--timezone", default="")

    scan_cmd = sub.add_parser("scan", help="Scan LAN renforcé (lecture seule, sans secret)")
    scan_cmd.add_argument("--timeout", type=float, default=8.0)

    prov = sub.add_parser(
        "provision",
        help="Mise en service réelle (confirmation admin requise ; mot de passe Wi-Fi demandé masqué)",
    )
    prov.add_argument("--ssid", required=True, help="Nom du Wi-Fi maison (2,4 GHz WPA2)")
    prov.add_argument("--confirm", action="store_true", help="Confirmation administrateur explicite")
    prov.add_argument("--target-blid", default="")
    prov.add_argument("--timezone", default="")
    prov.add_argument(
        "--password-encoding",
        choices=("auto", "plain", "hex"),
        default="auto",
        help="Encodage du mot de passe Wi-Fi dans wlcfg.pass (auto par défaut)",
    )

    args = parser.parse_args(argv)

    if args.action == "simulate":
        report = run_simulated_scenario(args.scenario)
        _print_json(report.to_public_dict())
        return 0 if report.ok or report.state in (
            SetupState.NEEDS_SETUP_MODE,
            SetupState.NEEDS_CREDENTIALS,
            SetupState.UNSUPPORTED,
        ) else 1

    if args.action == "scan":
        scanner = SocketLanScanner(
            subnet_provider=lambda: local_ipv4_subnets(),
        )
        try:
            result = scanner.scan(timeout=args.timeout)
        except Exception as exc:  # noqa: BLE001
            _print_json({"ok": False, "error": type(exc).__name__})
            return 1
        _print_json({"ok": True, **result.to_public_dict()})
        return 0

    if args.action == "dry-run":
        adapters = _production_adapters()
        config = OnboardingConfig(
            dry_run=True,
            timezone_name=args.timezone,
            target_blid=args.target_blid,
        )
        report = RoombaOnboarding(adapters, config).run(home_ssid=args.ssid)
        _print_json(report.to_public_dict())
        return 0 if report.state in (
            SetupState.DONE,
            SetupState.NEEDS_SETUP_MODE,
            SetupState.NEEDS_CREDENTIALS,
            SetupState.DRY_RUN,
            SetupState.UNSUPPORTED,
        ) else 1

    if args.action == "provision":
        if not args.confirm:
            _print_json(
                {
                    "ok": False,
                    "reason_code": "confirmation_required",
                    "message": "Confirmation administrateur requise : ajouter --confirm.",
                }
            )
            return 2
        psk = getpass.getpass("Mot de passe du Wi-Fi maison (non affiché) : ")
        if not psk:
            _print_json({"ok": False, "reason_code": "wifi_psk_missing", "message": "Mot de passe Wi-Fi manquant."})
            return 2
        adapters = _production_adapters()
        config = OnboardingConfig(
            dry_run=False,
            timezone_name=args.timezone,
            target_blid=args.target_blid,
            wifi_password_encoding=args.password_encoding,
        )
        report = RoombaOnboarding(adapters, config).run(
            home_ssid=args.ssid, home_psk=psk, confirm=True
        )
        _print_json(report.to_public_dict())
        return 0 if report.ok else 1

    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrompu par l'utilisateur.", file=sys.stderr)
        raise SystemExit(130)
