"""Identité de la box et appairage d'un appareil par QR code.

Le QR est imprimé au dos du boîtier. Il contient une URL d'appairage :

    http://<box>:8787/appairer#t=<jeton>

Le jeton est placé dans le **fragment** (`#…`) : il n'est donc jamais envoyé
au serveur dans l'URL, jamais écrit dans le journal d'accès et jamais transmis
par l'en-tête `Referer`. Il est comparé à temps constant par le serveur.

Appairer un appareil ne donne **aucun accès au compte** : le serveur délivre
seulement un cookie d'appareil (révocable depuis la box), et la connexion à
l'interface reste protégée par le nom d'utilisateur et le mot de passe.

L'identité (dont le jeton) vit dans `data/box_identity.json`, ignoré par Git
et lisible par le seul compte qui fait tourner la box. La CLI permet de
regénérer le QR ou de révoquer l'ancien jeton :

    python -m app.interface.companion.pairing show
    python -m app.interface.companion.pairing qr --out data/box-001-qr.png
    python -m app.interface.companion.pairing rotate
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent
DEFAULT_IDENTITY = ROOT.parents[2] / "data" / "box_identity.json"
PAIR_PATH = "/appairer"
DEFAULT_PORT = 8787
DEFAULT_NAME = "Miles Box"
TOKEN_BYTES = 32
BOX_ID_BYTES = 6

_IDENTITY: Optional[dict[str, Any]] = None
_IDENTITY_LOCK = threading.RLock()


def identity_path() -> Path:
    override = os.environ.get("COMPANION_IDENTITY", "").strip()
    return Path(override) if override else DEFAULT_IDENTITY


def _new_identity(name: str) -> dict[str, Any]:
    return {
        "box_id": secrets.token_hex(BOX_ID_BYTES),
        "name": (name or DEFAULT_NAME).strip()[:60] or DEFAULT_NAME,
        "token": secrets.token_urlsafe(TOKEN_BYTES),
        "created_at": time.time(),
    }


def _write(identity: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(identity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:  # Windows : le mode POSIX n'existe pas
        pass
    temporary.replace(path)


def load_identity() -> Optional[dict[str, Any]]:
    path = identity_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if not payload.get("token") or not payload.get("box_id"):
        return None
    payload.setdefault("name", DEFAULT_NAME)
    return payload


def get_identity() -> dict[str, Any]:
    """Identité partagée ; créée au premier démarrage de la box."""
    global _IDENTITY
    with _IDENTITY_LOCK:
        if _IDENTITY is not None:
            return _IDENTITY
        existing = load_identity()
        if existing is None:
            existing = _new_identity(os.environ.get("COMPANION_BOX_NAME", DEFAULT_NAME))
            _write(existing, identity_path())
            existing["_created"] = True
        _IDENTITY = existing
        return _IDENTITY


def reset_identity() -> None:
    """Oublier l'identité en mémoire (tests, changement de chemin)."""
    global _IDENTITY
    with _IDENTITY_LOCK:
        _IDENTITY = None


def rotate() -> dict[str, Any]:
    """Révoquer l'ancien jeton d'appairage et en émettre un neuf."""
    global _IDENTITY
    with _IDENTITY_LOCK:
        identity = dict(get_identity())
        identity.pop("_created", None)
        identity["token"] = secrets.token_urlsafe(TOKEN_BYTES)
        identity["rotated_at"] = time.time()
        _write(identity, identity_path())
        _IDENTITY = identity
        return identity


def token_matches(candidate: str, identity: dict[str, Any]) -> bool:
    expected = str(identity.get("token") or "")
    if not candidate or not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def gate_code(identity: dict[str, Any]) -> str:
    """Code court affiché à l'utilisateur (fichier d'identifiants + QR).

    Dérivé du jeton d'appairage : le même code sert à entrer sur le site et à
    vérifier l'appareil, sans jamais exposer le jeton lui-même.
    """
    token = str(identity.get("token") or "")
    if not token:
        return ""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:8].upper()


def gate_matches(candidate: str, identity: dict[str, Any]) -> bool:
    expected = gate_code(identity)
    if not candidate or not expected:
        return False
    return hmac.compare_digest(
        candidate.strip().upper().encode("utf-8"), expected.encode("utf-8")
    )


def gate_cookie(identity: dict[str, Any]) -> str:
    """Valeur du cookie de porte : HMAC du jeton, non forgeable sans lui."""
    token = str(identity.get("token") or "")
    return hmac.new(token.encode("utf-8"), b"miles-gate", hashlib.sha256).hexdigest()


def gate_cookie_matches(value: str, identity: dict[str, Any]) -> bool:
    expected = gate_cookie(identity)
    if not value or not expected:
        return False
    return hmac.compare_digest(value.encode("utf-8"), expected.encode("utf-8"))


def pairing_url(
    identity: dict[str, Any],
    host: str,
    port: int = DEFAULT_PORT,
    scheme: str = "http",
) -> str:
    return "%s://%s:%d%s#t=%s" % (scheme, host, port, PAIR_PATH, identity["token"])


def detect_lan_host() -> str:
    """Adresse privée de la box, sans émettre de paquet."""
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if is_lan_address(address):
                return address
    except OSError:
        pass
    return "127.0.0.1"


def write_qr(payload: str, out: Path) -> Path:
    """Écrire le QR en PNG ou SVG (bibliothèque `qrcode` déjà installée)."""
    import qrcode

    out.parent.mkdir(parents=True, exist_ok=True)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(payload)
    qr.make(fit=True)
    if out.suffix.lower() == ".svg":
        from qrcode.image.svg import SvgPathImage

        image = qr.make_image(image_factory=SvgPathImage)
    else:
        image = qr.make_image(fill_color="black", back_color="white")
    image.save(str(out))
    return out


def startup_lines(host: str, port: int, scheme: str = "http") -> list[str]:
    """Lignes affichées au démarrage : le jeton n'apparaît qu'à la création."""
    identity = get_identity()
    lines = ["[appairage] box %s — %s" % (identity["box_id"], identity["name"])]
    if identity.get("_created"):
        lines.append("[appairage] QR : %s" % pairing_url(identity, host, port, scheme))
        lines.append("[appairage] à imprimer et coller au dos du boîtier.")
        identity.pop("_created", None)
    else:
        lines.append(
            "[appairage] QR à régénérer : python -m app.interface.companion.pairing qr "
            "--out data/box-qr.png --host %s --port %d" % (host, port)
        )
    return lines


# ------------------------------------------------ jumelage local V1 (code court)
#
# Code à 6 chiffres affiché par la box, valable 2 minutes, à usage unique ;
# comparaison à temps constant, tentatives limitées, jeton d'appareil
# révocable (seul son hachage SHA-256 est stocké dans `paired_devices`).
# Aucune socket n'est ouverte : cette logique ne produit aucun paquet.

LOCAL_CODE_DIGITS = 6
LOCAL_CODE_TTL_S = 120.0
LOCAL_CODE_MAX_ATTEMPTS = 5
LOCAL_CODE_LOCKOUT_S = 120.0
LOCAL_DEVICE_TOKEN_BYTES = 32
LOCAL_DEVICE_LABEL_MAX = 40
LOCAL_TOKEN_MAX_LEN = 512

# Verrouillage des essais : le compteur (5 essais) et le verrou (120 s) sont
# volontairement GLOBAUX à la box et non par client. C'est un choix assumé
# anti-force-brute : un seul code actif à la fois (6 chiffres, 10^6
# combinaisons, 2 min), aucun état par adresse à stocker, et un attaquant ne
# peut pas multiplier les essais en changeant d'adresse. Conséquence connue :
# un tiers sur le réseau local peut bloquer le code 120 s ; il suffit alors de
# générer un nouveau code depuis la box elle-même (boucle locale) pour réarmer.
_LOCAL_LOOPBACK_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
)
_LOCAL_LAN_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)


def _now() -> float:
    return time.time()


def _parse_ip_address(address: str) -> Optional[Any]:
    raw = str(address or "").strip()
    if raw.startswith("::ffff:"):
        raw = raw[7:]
    try:
        return ipaddress.ip_address(raw)
    except ValueError:
        return None


def _ip_in_networks(addr: Any, networks: tuple[Any, ...]) -> bool:
    return any(addr.version == net.version and addr in net for net in networks)


def is_loopback_address(address: str) -> bool:
    """Boucle locale uniquement : 127.0.0.0/8 ou ::1."""
    addr = _parse_ip_address(address)
    return addr is not None and _ip_in_networks(addr, _LOCAL_LOOPBACK_NETWORKS)


def is_lan_address(address: str) -> bool:
    """LAN explicitement défini : RFC1918 ou fc00::/7 (jamais link-local/doc)."""
    addr = _parse_ip_address(address)
    return addr is not None and _ip_in_networks(addr, _LOCAL_LAN_NETWORKS)


def _code_bytes(value: str) -> bytes:
    """Représentation fixe (6 octets) pour une comparaison à temps constant."""
    raw = str(value if value is not None else "").encode("utf-8", "replace")
    return raw[:LOCAL_CODE_DIGITS].ljust(LOCAL_CODE_DIGITS, b"\x00")


class LocalCodeManager:
    """Codes courts de jumelage local (mémoire de la box uniquement)."""

    def __init__(self, now: Optional[Callable[[], float]] = None) -> None:
        self._lock = threading.Lock()
        self._now = now or (lambda: _now())
        self._code = ""
        self._expires_at = 0.0
        self._attempts = 0
        self._locked_until = 0.0

    def _clear_locked(self) -> None:
        self._code = ""
        self._expires_at = 0.0
        self._attempts = 0
        self._locked_until = 0.0

    def generate(self) -> dict[str, Any]:
        """Émettre un nouveau code ; l'ancien code devient immédiatement invalide."""
        with self._lock:
            current = self._now()
            value = secrets.randbelow(10 ** LOCAL_CODE_DIGITS)
            self._code = ("%0*d" % (LOCAL_CODE_DIGITS, value))[:LOCAL_CODE_DIGITS]
            self._expires_at = current + LOCAL_CODE_TTL_S
            self._attempts = 0
            self._locked_until = 0.0
            return {
                "code": self._code,
                "created_at": current,
                "expires_at": self._expires_at,
                "ttl_s": int(LOCAL_CODE_TTL_S),
            }

    def verify(self, candidate: str) -> dict[str, Any]:
        """Vérifier et consommer un code (usage unique, temps constant)."""
        with self._lock:
            current = self._now()
            if current < self._locked_until:
                return {"ok": False, "reason": "limited"}
            if not self._code:
                return {"ok": False, "reason": "absent"}
            if current >= self._expires_at:
                self._clear_locked()
                return {"ok": False, "reason": "expired"}
            text = candidate if isinstance(candidate, str) else ""
            matches = hmac.compare_digest(_code_bytes(text), self._code.encode("ascii"))
            valid_format = len(text) == LOCAL_CODE_DIGITS and text.isascii() and text.isdigit()
            if valid_format and matches:
                self._clear_locked()
                return {"ok": True, "reason": "ok"}
            # Compteur global volontaire (5 essais / 120 s) : voir le
            # commentaire des constantes LOCAL_CODE_* ci-dessus.
            self._attempts += 1
            if self._attempts >= LOCAL_CODE_MAX_ATTEMPTS:
                self._clear_locked()
                self._locked_until = current + LOCAL_CODE_LOCKOUT_S
                return {"ok": False, "reason": "limited"}
            return {"ok": False, "reason": "incorrect"}

    def reset(self) -> None:
        with self._lock:
            self._clear_locked()


_LOCAL_CODE_MANAGER = LocalCodeManager()


def local_code_manager() -> LocalCodeManager:
    return _LOCAL_CODE_MANAGER


def reset_local_pairing() -> None:
    """Effacer le code et le verrou en mémoire (tests, changement de config)."""
    _LOCAL_CODE_MANAGER.reset()


def is_local_client_address(address: str) -> bool:
    """Boucle locale (127/8, ::1) ou LAN explicite (RFC1918, fc00::/7).

    Volontairement hors de cette liste : link-local (169.254/16, fe80::/10),
    adresses de documentation/test (192.0.2/24, 198.51.100/24, 203.0.113/24,
    2001:db8::/32), non spécifiées, multicast et adresses publiques.
    """
    return is_loopback_address(address) or is_lan_address(address)


def hash_device_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def _device_store(store: Any = None) -> Any:
    if store is not None:
        return store
    from app.interface.companion import store as store_module

    return store_module.get_store()


def _device_payload(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "label": row["label"],
        "paired_at": row["created_at"],
        "last_seen_at": row["last_seen_at"],
    }


def create_paired_device(
    label: str,
    *,
    ip: str = "",
    user_agent: str = "",
    store: Any = None,
) -> tuple[dict[str, Any], str]:
    """Créer un jeton de jumelage propre à l'appareil ; seul son hachage est stocké."""
    token = secrets.token_urlsafe(LOCAL_DEVICE_TOKEN_BYTES)
    device_id = secrets.token_hex(8)
    now = _now()
    clean_label = str(label or "").strip()[:LOCAL_DEVICE_LABEL_MAX] or "Appareil"
    db = _device_store(store)
    db.execute(
        "INSERT INTO paired_devices "
        "(id, label, token_hash, created_at, last_seen_at, ip_hash, ua_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            device_id,
            clean_label,
            hash_device_token(token),
            now,
            now,
            hashlib.sha256(ip.encode("utf-8")).hexdigest() if ip else "",
            hashlib.sha256(user_agent.encode("utf-8")).hexdigest() if user_agent else "",
        ),
    )
    return (
        {
            "id": device_id,
            "label": clean_label,
            "paired_at": now,
            "last_seen_at": now,
        },
        token,
    )


def resolve_paired_device(
    token: str, *, store: Any = None, touch: bool = True
) -> Optional[dict[str, Any]]:
    """Résoudre un jeton d'appareil ; None si inconnu ou révoqué."""
    if not isinstance(token, str) or not token or len(token) > LOCAL_TOKEN_MAX_LEN:
        return None
    db = _device_store(store)
    row = db.query_one(
        "SELECT * FROM paired_devices WHERE token_hash = ?",
        (hash_device_token(token),),
    )
    if row is None:
        return None
    payload = _device_payload(row)
    now = _now()
    if touch and now - float(row["last_seen_at"]) > 60:
        db.execute(
            "UPDATE paired_devices SET last_seen_at = ? WHERE id = ?",
            (now, row["id"]),
        )
        payload["last_seen_at"] = now
    return payload


def list_paired_devices(store: Any = None) -> list[dict[str, Any]]:
    db = _device_store(store)
    rows = db.query("SELECT * FROM paired_devices ORDER BY created_at DESC")
    return [_device_payload(row) for row in rows]


def revoke_paired_device(device_id: str, store: Any = None) -> Optional[dict[str, Any]]:
    """Révoquer un jeton ; retourne l'appareil retiré, ou None s'il est inconnu."""
    clean = str(device_id or "").strip()
    if not clean or len(clean) > 64:
        return None
    db = _device_store(store)
    row = db.query_one("SELECT * FROM paired_devices WHERE id = ?", (clean,))
    if row is None:
        return None
    db.execute("DELETE FROM paired_devices WHERE id = ?", (clean,))
    return _device_payload(row)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Identité et QR d'appairage de la box.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("show", help="afficher l'identité et l'URL d'appairage")

    qr_parser = sub.add_parser("qr", help="écrire le QR (PNG ou SVG)")
    qr_parser.add_argument("--out", required=True, help="fichier de sortie (.png ou .svg)")
    qr_parser.add_argument("--host", default="", help="adresse vue par le téléphone")
    qr_parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    qr_parser.add_argument("--scheme", default="http", choices=("http", "https"))

    sub.add_parser("rotate", help="révoquer l'ancien jeton d'appairage")

    args = parser.parse_args(argv)
    identity = get_identity()

    if args.command == "show":
        print("box     : %s — %s" % (identity["box_id"], identity["name"]))
        print("jeton   : %s… (masqué)" % identity["token"][:6])
        print("URL     : %s" % pairing_url(identity, detect_lan_host(), DEFAULT_PORT))
        return 0

    if args.command == "rotate":
        identity = rotate()
        print("Nouveau jeton émis ; l'ancien QR ne fonctionne plus.")
        print("URL     : %s" % pairing_url(identity, detect_lan_host(), DEFAULT_PORT))
        return 0

    host = args.host.strip() or detect_lan_host()
    payload = pairing_url(identity, host, args.port, args.scheme)
    out = Path(args.out)
    try:
        write_qr(payload, out)
    except Exception as exc:  # noqa: BLE001 - message clair pour la CLI
        print("Échec de génération du QR : %s" % exc, file=sys.stderr)
        return 1
    print("QR écrit : %s" % out)
    print("URL     : %s" % payload)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
