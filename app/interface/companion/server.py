"""Serveur local du site Miles Companion.

Le site est servi par la box, sur `127.0.0.1` par défaut. Il assure :

- la coque React (`dist/`) et les ressources locales (`assets/`) ;
- les comptes, rôles, sessions et le CSRF du site ;
- les mesures réelles (`/api/companion/sensors`) ;
- un relais **borné** vers MILES, avec une session ouverte côté serveur ;
- la page locale `/setup` (boucle locale uniquement) pour la clé d'un
  fournisseur.

Ce qui a changé par rapport au pont Readdy :

- plus de relais générique `/api/*` ni de `/api/box` public ;
- plus de jeton MILES demandé dans le navigateur ;
- plus de page pré-rendue : la coque est notre code.

Usage :
    python -m app.interface.companion.server
    python app/interface/companion/server.py --port 8787

Variables :
    COMPANION_HOST / COMPANION_PORT  écoute (défaut 127.0.0.1:8787)
    COMPANION_MILES_URL              MILES (défaut http://127.0.0.1:8080)
    COMPANION_BOX_URL                backend boîtier (défaut http://127.0.0.1:8095)
    COMPANION_MILES_TOKEN            jeton MILES (sinon MILES_WEB_AUTH_TOKEN)
    COMPANION_DB                     base SQLite (défaut data/companion.db)
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import http.server
import ipaddress
import json
import os
import re
import secrets
import socketserver
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

# Exécution directe (`python app/interface/companion/server.py`) : la racine
# du dépôt doit être importable pour `app.*`.
if __package__ in (None, ""):  # pragma: no cover - dépend du mode d'appel
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.config import keyvault, provider_config
from app.interface.companion import (
    ab_status,
    applets,
    audit,
    auth,
    camera,
    devtools,
    pairing,
    plans,
    providers,
    roomba_api,
    routines,
    sensors,
    store as store_module,
    tunnel,
    updates,
    voice_local,
    wifi,
)
from app.interface.companion.miles_client import MilesClient, MilesError, get_client, reset_client
from app.version import VERSION

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]
_BUNDLED_DIST_DIR = ROOT / "dist"
# Le site public peut être servi depuis la partition persistante MILES_SITE
# (MILES_SITE_DIR=/var/lib/miles-data/site/www). Si le dossier n'est pas encore
# déployé (premier boot, QEMU), on retombe sur le build embarqué dans le slot.
_SITE_OVERRIDE = os.environ.get("MILES_SITE_DIR", "").strip()
DIST_DIR = (
    Path(_SITE_OVERRIDE)
    if _SITE_OVERRIDE and (Path(_SITE_OVERRIDE) / "index.html").is_file()
    else _BUNDLED_DIST_DIR
)
ASSETS_DIR = ROOT / "assets"
COCKPIT_DIR = REPO_ROOT / "assets" / "web"
COCKPIT_PREFIX = "/cockpit/"
COCKPIT_FILES = frozenset({"index.html", "app.css", "app.js", "miles.svg"})
SETUP_TEMPLATE = ROOT / "setup.html"
SETUP_CSS = ROOT / "setup.css"

MILES_DEFAULT = "http://127.0.0.1:8080"
BOX_DEFAULT = "http://127.0.0.1:8095"
PORT_DEFAULT = 8787
COOKIE_NAME = "miles_companion_session"
COOKIE_DEVICE = "miles_companion_device"
COOKIE_GATE = "miles_companion_gate"
DEVICE_TTL_S = 15_552_000  # 180 jours
PAIR_WINDOW_S = 300.0
PAIR_MAX_ATTEMPTS = 10
_PAIR_ATTEMPTS: dict[str, list[float]] = {}
_PAIR_LOCK = threading.Lock()
MAX_BODY = 1_048_576
# Un corps refusé pour taille reste dans la socket : on le vide jusqu'à cette
# limite pour garder la connexion keep-alive correctement tramée. Au-delà, on
# ferme la connexion et on l'annonce, plutôt que de lire sans borne.
MAX_DRAIN_BODY = 8 * MAX_BODY
SETUP_TOKEN_TTL_S = 600.0
CONFIRM_TTL_S = 60.0

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".mp4": "video/mp4",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
}

#: Anciennes routes du cockpit `assets/web` (DEC-015). Elles gardent leur
#: propre session MILES ; elles ne sont accessibles qu'en boucle locale dans
#: cette phase et disparaîtront derrière l'authentification du site avant
#: toute ouverture LAN.
LEGACY_GET = re.compile(
    r"^/(session|status|provider|memory|tools|log|missions|mission/[A-Za-z0-9_-]{1,80}"
    r"|api/project|api/tasks)$"
)
LEGACY_POST = re.compile(
    r"^/(session|logout|message|remember|forget|tool|mission"
    r"|mission/[A-Za-z0-9_-]{1,80}/(answer|authorize|cancel)"
    r"|api/tasks/[A-Za-z0-9_-]{1,80}/status)$"
)

_SETUP_LOCK = threading.Lock()
_SETUP_TOKENS: dict[str, float] = {}


def _now() -> float:
    return time.time()


def _json_dumps(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def miles_url() -> str:
    return _env("COMPANION_MILES_URL", MILES_DEFAULT).rstrip("/")


def box_url() -> str:
    return _env("COMPANION_BOX_URL", BOX_DEFAULT).rstrip("/")


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "")


def _is_private_host(host: str) -> bool:
    return pairing.is_lan_address(host)


def _safe_join(base: Path, relative: str) -> Optional[Path]:
    candidate = (base / relative).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError:
        return None
    return candidate


def _hash_payload(payload: Any) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _pair_attempt(ip: str) -> bool:
    """Limiter les essais d'appairage : dix par fenêtre de cinq minutes."""
    now = time.time()
    with _PAIR_LOCK:
        recent = [item for item in _PAIR_ATTEMPTS.get(ip, []) if now - item < PAIR_WINDOW_S]
        if len(recent) >= PAIR_MAX_ATTEMPTS:
            _PAIR_ATTEMPTS[ip] = recent
            return False
        recent.append(now)
        _PAIR_ATTEMPTS[ip] = recent
        return True


def _device_label(user_agent: str) -> str:
    """Nom par défaut d'un appareil, déduit de son agent utilisateur."""
    ua = (user_agent or "").lower()
    if "android" in ua:
        return "Téléphone Android"
    if "iphone" in ua:
        return "iPhone"
    if "ipad" in ua:
        return "iPad"
    return "Navigateur"


_LOCAL_PAIR_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def _is_local_pair_suffix(suffix: str) -> bool:
    return suffix == "pair/local" or suffix.startswith("pair/local/")


def _is_local_pair_path(path: str) -> bool:
    clean = str(path or "").split("?", 1)[0]
    return clean == "/api/companion/pair/local" or clean.startswith(
        "/api/companion/pair/local/"
    )


def _host_header_parts(value: str) -> tuple[str, str]:
    """Décompose un en-tête Host en (hôte normalisé, hôte:port normalisé)."""
    raw = str(value or "").strip().lower()
    if not raw or any(char in raw for char in " \t/@\\"):
        return "", ""
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0:
            return "", ""
        host = raw[: end + 1]
        rest = raw[end + 1 :]
        if rest:
            if not rest.startswith(":"):
                return "", ""
            port = rest[1:]
            if not port.isdigit() or not 0 < int(port) <= 65535:
                return "", ""
        return host, raw
    if raw.count(":") == 1:
        host, port = raw.split(":", 1)
        if not host or not port.isdigit() or not 0 < int(port) <= 65535:
            return "", ""
        return host, raw
    if ":" in raw:
        return "", ""
    return raw, raw


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "MilesCompanion/2"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------- cycle
    def do_GET(self) -> None:  # noqa: N802
        self._started = time.monotonic()
        self._status_sent = 0
        self._session_cache: Optional[dict[str, Any]] = None
        self._session_loaded = False
        self._device_cache: Optional[dict[str, Any]] = None
        self._device_loaded = False
        try:
            self._route_get(self.path.split("?", 1)[0])
        except Exception as exc:  # noqa: BLE001 - jamais de trace au client
            self._send_json(500, {"error": "Erreur interne (%s)." % type(exc).__name__})
        finally:
            self._finish_access("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        self._started = time.monotonic()
        self._status_sent = 0
        self._session_cache = None
        self._session_loaded = False
        self._body_read = False
        try:
            self._route_post(self.path.split("?", 1)[0])
        except Exception as exc:  # noqa: BLE001
            self._send_json(500, {"error": "Erreur interne (%s)." % type(exc).__name__})
        finally:
            self._drain_unread_body()
            self._finish_access("POST")

    def do_PATCH(self) -> None:  # noqa: N802
        self._started = time.monotonic()
        self._status_sent = 0
        self._session_cache = None
        self._session_loaded = False
        self._body_read = False
        try:
            self._route_patch(self.path.split("?", 1)[0])
        except Exception as exc:  # noqa: BLE001
            self._send_json(500, {"error": "Erreur interne (%s)." % type(exc).__name__})
        finally:
            self._drain_unread_body()
            self._finish_access("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._started = time.monotonic()
        self._status_sent = 0
        self._session_cache = None
        self._session_loaded = False
        self._body_read = False
        try:
            self._route_delete(self.path.split("?", 1)[0])
        except Exception as exc:  # noqa: BLE001
            self._send_json(500, {"error": "Erreur interne (%s)." % type(exc).__name__})
        finally:
            self._drain_unread_body()
            self._finish_access("DELETE")

    def log_message(self, fmt: str, *args: Any) -> None:
        # Pas de journal verbeux sur stderr : le journal d'accès est en mémoire
        # (mode développeur) et ne contient ni cookie ni corps de requête.
        return

    def _finish_access(self, method: str) -> None:
        try:
            account = ""
            if self._session_loaded and self._session_cache:
                account = str(self._session_cache.get("username") or "")
            audit.record_access(
                method=method,
                path=self.path,
                status=self._status_sent or 0,
                account=account,
                duration_ms=(time.monotonic() - getattr(self, "_started", time.monotonic())) * 1000,
                client=self.client_address[0] if self.client_address else "",
            )
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------- réponses
    def _wants_html(self) -> bool:
        """Le client est-il un navigateur qui attend une page ?"""
        accept = (self.headers.get("Accept") or "").lower()
        return "text/html" in accept or "application/xhtml+xml" in accept

    def _security_headers(self) -> None:
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; media-src 'self'; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    def _send_json(self, status: int, payload: Any) -> None:
        body = _json_dumps(payload)
        self._status_sent = int(status)
        try:
            self.send_response(int(status))
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if self.close_connection:
                self.send_header("Connection", "close")
            for key, value in self._cors_headers().items():
                self.send_header(key, value)
            self._security_headers()
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Le navigateur a fermé l'onglet pendant la réponse : ce n'est pas
            # une erreur serveur, et la trace ne doit pas polluer le journal.
            self.close_connection = True

    def _send_body(
        self,
        body: bytes,
        status: int = 200,
        ctype: str = "text/plain; charset=utf-8",
        cache: str = "no-store",
        extra: Optional[dict[str, str]] = None,
    ) -> None:
        self._status_sent = int(status)
        try:
            self.send_response(int(status))
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            if self.close_connection:
                self.send_header("Connection", "close")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            for key, value in self._cors_headers().items():
                self.send_header(key, value)
            self._security_headers()
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def _send_file(self, path: Path, *, cache: str = "no-store") -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self._send_json(404, {"error": "Fichier introuvable."})
            return
        ctype = MIME.get(path.suffix.lower(), "application/octet-stream")
        self._send_body(body, 200, ctype, cache)

    def _redirect(self, location: str) -> None:
        self._status_sent = 302
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()

    def _error(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    # ------------------------------------------------------------ session
    def _cookie(self, name: str) -> str:
        header = self.headers.get("Cookie") or ""
        for part in header.split(";"):
            if "=" not in part:
                continue
            key, value = part.strip().split("=", 1)
            if key == name:
                return value
        return ""

    def _cookie_token(self) -> str:
        return self._cookie(COOKIE_NAME)

    def _gate_ok(self) -> bool:
        """Le visiteur a saisi le code de la box (cookie HMAC non forgeable)."""
        return pairing.gate_cookie_matches(self._cookie(COOKIE_GATE), pairing.get_identity())

    def _client_is_loopback(self) -> bool:
        """Le premier compte ne peut être créé que depuis la box elle-même."""
        if not self.client_address:
            return False
        raw = str(self.client_address[0])
        if raw.startswith("::ffff:"):
            raw = raw[7:]
        try:
            return ipaddress.ip_address(raw).is_loopback
        except ValueError:
            return False

    def _device(self) -> Optional[dict[str, Any]]:
        """Appareil appairé par QR code, s'il est encore autorisé."""
        if self._device_loaded:
            return self._device_cache
        self._device_loaded = True
        token = self._cookie(COOKIE_DEVICE)
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        row = store_module.get_store().query_one(
            "SELECT * FROM paired_devices WHERE token_hash = ?", (token_hash,)
        )
        if row is None:
            return None
        self._device_cache = {
            "id": row["id"],
            "label": row["label"],
            "paired_at": row["created_at"],
            "last_seen_at": row["last_seen_at"],
        }
        if _now() - float(row["last_seen_at"]) > 60:
            store_module.get_store().execute(
                "UPDATE paired_devices SET last_seen_at = ? WHERE id = ?",
                (_now(), row["id"]),
            )
        return self._device_cache

    def _session(self) -> Optional[dict[str, Any]]:
        if self._session_loaded:
            return self._session_cache
        self._session_loaded = True
        self._session_cache = auth.resolve_session(self._cookie_token())
        return self._session_cache

    def _require_session(self) -> Optional[dict[str, Any]]:
        session = self._session()
        if session is None:
            self._error(401, "Session requise.")
            return None
        return session

    def _require_admin(self) -> Optional[dict[str, Any]]:
        session = self._require_session()
        if session is None:
            return None
        if session.get("role") != "admin":
            self._error(403, "Action réservée aux administrateurs.")
            return None
        return session

    def _require_dev(self, session: dict[str, Any]) -> bool:
        """Admin **et** mode développeur actif pour cet utilisateur.

        Le mode développeur est un choix explicite et journalisé : il ne
        suffit pas d'être administrateur pour lire les journaux système ou
        exécuter une commande MILES depuis le navigateur.
        """
        if session.get("role") != "admin":
            self._error(403, "Action réservée aux administrateurs.")
            return False
        prefs = auth.get_preferences(session["account_id"])
        if not prefs.get("dev_mode"):
            self._error(403, "Activez le mode développeur dans les Réglages.")
            return False
        return True

    def _origin_ok(self) -> bool:
        """Origine autorisée : boucle locale, origine configurée, ou même hôte.

        La comparaison avec l'en-tête `Host` est ce qui permet au site d'être
        utilisé depuis un téléphone sur le réseau local (`http://192.168.x:8787`)
        sans accepter une origine étrangère : un site attaquant présente une
        origine différente de l'hôte visé.
        """
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        allowed = {
            "http://127.0.0.1:%d" % self.server.server_address[1],
            "http://localhost:%d" % self.server.server_address[1],
        }
        configured = _env("COMPANION_ORIGIN")
        if configured:
            allowed.add(configured.rstrip("/"))
        # Site public (Netlify, tunnel) : liste d'origines explicites.
        extra = _env("COMPANION_ALLOWED_ORIGINS")
        for item in extra.split(","):
            if item.strip():
                allowed.add(item.strip().rstrip("/"))
        normalized = origin.rstrip("/")
        if normalized in {item.rstrip("/") for item in allowed}:
            return True
        parsed = urllib.parse.urlsplit(normalized)
        host_header = (self.headers.get("Host") or "").strip().lower()
        return bool(host_header) and parsed.scheme in ("http", "https") and parsed.netloc.lower() == host_header

    def _csrf_ok(self, session: dict[str, Any]) -> bool:
        token = self.headers.get("X-CSRF-Token") or ""
        return bool(token) and hmac.compare_digest(token, str(session.get("csrf_token") or ""))

    # ------------------------------------------------------- CORS (site public)
    def _cors_origin(self) -> str:
        """Origine autorisée à lire l'API depuis un autre domaine.

        Ne renvoie une origine que si elle figure explicitement dans
        `COMPANION_ALLOWED_ORIGINS` (ou l'ancien `COMPANION_ORIGIN`).
        """
        origin = (self.headers.get("Origin") or "").strip().rstrip("/")
        if not origin:
            return ""
        candidates = _env("COMPANION_ALLOWED_ORIGINS").split(",")
        legacy = _env("COMPANION_ORIGIN")
        if legacy:
            candidates.append(legacy)
        for item in candidates:
            if item.strip() and item.strip().rstrip("/") == origin:
                return origin
        return ""

    def _cors_headers(self) -> dict[str, str]:
        if _is_local_pair_path(self.path):
            # Les routes de jumelage local V1 ne renvoient jamais d'en-tête CORS.
            return {}
        origin = self._cors_origin()
        if not origin:
            return {}
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",
            "Vary": "Origin",
            "Access-Control-Allow-Headers": (
                "Content-Type, X-CSRF-Token, ngrok-skip-browser-warning"
            ),
            "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, OPTIONS",
        }

    def _cookie_attrs(self, default: str = "Strict") -> str:
        """Cookies cross-site quand le site public passe par un tunnel.

        `SameSite=None` exige `Secure` : ngrok et Netlify servent en HTTPS.
        On le déduit de la requête (`X-Forwarded-Proto` posé par ngrok) pour
        ne pas casser l'accès LAN en HTTP, où un cookie `Secure` serait rejeté.
        """
        forwarded = (self.headers.get("X-Forwarded-Proto") or "").strip().lower()
        if _env("COMPANION_CROSS_SITE") == "1" or forwarded == "https":
            return "SameSite=None; Secure"
        return "SameSite=%s" % default

    def do_OPTIONS(self) -> None:
        headers = self._cors_headers()
        if not headers:
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(204)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _drain_unread_body(self) -> None:
        """Consommer un corps que la route n'a pas lu.

        En HTTP/1.1 keep-alive, un corps laissé dans la socket devient le
        début de la requête suivante : la méthode lue serait « {}GET » et le
        serveur répondrait 501 après une déconnexion suivie d'un
        rechargement. On vide donc ce qui reste, ou on ferme la connexion.
        """
        if getattr(self, "_body_read", True):
            return
        self._body_read = True
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            return
        if length <= 0:
            return
        if length > MAX_DRAIN_BODY:
            self.close_connection = True
            return
        try:
            self.rfile.read(length)
        except OSError:
            self.close_connection = True

    def _updates_reply(self, command: str) -> None:
        try:
            reply = updates.call(command)
        except updates.UpdateError as exc:
            self._send_json(503, {"error": str(exc)})
            return
        if not reply.get("ok"):
            self._send_json(
                502,
                {
                    "error": str(reply.get("error") or "Mise à jour impossible."),
                    "detail": str(reply.get("detail") or "")[:200],
                },
            )
            return
        self._send_json(200, reply)

    def _read_json(self) -> Optional[dict[str, Any]]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            self._error(400, "Corps JSON manquant.")
            return None
        if length > MAX_BODY:
            # Le corps n'a pas été lu : `_drain_unread_body` s'en charge en fin
            # de requête. Une taille au-delà de la limite de drainage ferme la
            # connexion, et la réponse doit le dire.
            if length > MAX_DRAIN_BODY:
                self.close_connection = True
            self._error(413, "Corps de requête trop volumineux.")
            return None
        self._body_read = True
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._error(400, "JSON invalide.")
            return None
        if not isinstance(payload, dict):
            self._error(400, "Objet JSON attendu.")
            return None
        return payload

    def _read_form(self) -> Optional[dict[str, str]]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 64_000:
            if length > MAX_DRAIN_BODY:
                self.close_connection = True
            return None
        self._body_read = True
        raw = self.rfile.read(length).decode("utf-8", "replace")
        parsed = urllib.parse.parse_qs(raw, keep_blank_values=True)
        return {key: values[0] for key, values in parsed.items()}

    def _proxy_legacy(self, method: str) -> None:
        """Relais du cockpit historique (boucle locale uniquement)."""
        if not _is_loopback(self.client_address[0]):
            self._error(404, "Route inconnue.")
            return
        length = int(self.headers.get("Content-Length") or 0)
        self._body_read = True
        body = self.rfile.read(length) if length else None
        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() in ("content-type", "cookie", "x-miles-session", "x-miles-csrf")
        }
        req = urllib.request.Request(
            miles_url() + self.path, data=body, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload, status = resp.read(), resp.status
                ctype = resp.headers.get("Content-Type", "application/json")
                cookies = resp.headers.get_all("Set-Cookie") or []
        except urllib.error.HTTPError as exc:
            payload, status = exc.read(), exc.code
            ctype = exc.headers.get("Content-Type", "application/json")
            cookies = exc.headers.get_all("Set-Cookie") or []
        except Exception as exc:  # noqa: BLE001
            self._send_json(
                502,
                {"error": "MILES injoignable", "detail": type(exc).__name__},
            )
            return
        self._status_sent = int(status)
        self.send_response(int(status))
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        for cookie in cookies:
            self.send_header("Set-Cookie", cookie)
        self._security_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    # ------------------------------------------------------------ routage
    def _route_get(self, path: str) -> None:
        if path == "/healthz":
            self._send_json(200, {"status": "ok", "version": VERSION})
            return
        if path == "/setup":
            self._serve_setup()
            return
        if path == "/setup.css":
            self._send_file(SETUP_CSS, cache="no-store")
            return
        if path == "/manifest.webmanifest":
            self._serve_dist_file("manifest.webmanifest")
            return
        if path == "/sw.js":
            self._serve_dist_file("sw.js", extra={"Service-Worker-Allowed": "/"})
            return
        if path.startswith("/icons/"):
            self._serve_icon(path)
            return
        if path.startswith("/api/companion/"):
            self._api_get(path)
            return
        if path.startswith("/assets/"):
            self._serve_shared_asset(path)
            return
        if path.startswith("/app/"):
            self._serve_dist_asset(path)
            return
        if path in ("/cockpit", "/projet", "/projet/"):
            self._redirect(COCKPIT_PREFIX)
            return
        if path.startswith(COCKPIT_PREFIX):
            self._serve_cockpit(path)
            return
        # `/missions` existe aussi comme page de l'application : un navigateur
        # qui demande du HTML reçoit la coque, un client d'API garde le relais.
        if (
            LEGACY_GET.match(path)
            and _is_loopback(self.client_address[0])
            and not self._wants_html()
        ):
            self._proxy_legacy("GET")
            return
        if path.startswith("/api/"):
            self._error(404, "Route API inconnue.")
            return
        if path == "/" or not Path(path).suffix:
            self._serve_app_shell()
            return
        self._error(404, "Ressource introuvable.")

    def _route_post(self, path: str) -> None:
        if path == "/setup":
            self._post_setup()
            return
        if path.startswith("/api/companion/"):
            self._api_post(path)
            return
        if LEGACY_POST.match(path) and _is_loopback(self.client_address[0]):
            self._proxy_legacy("POST")
            return
        self._error(404, "Route inconnue.")

    def _route_patch(self, path: str) -> None:
        if path.startswith("/api/companion/"):
            if not self._origin_ok():
                self._error(403, "Origine refusée.")
                return
            suffix = path[len("/api/companion/"):]
            if suffix.startswith("routines/"):
                if not self._gate_ok():
                    self._send_json(
                        403, {"error": "Code de la box requis.", "gate": True}
                    )
                    return
                session = self._require_session()
            else:
                session = self._require_admin()
            if session is None:
                return
            if not self._csrf_ok(session):
                self._error(403, "Jeton CSRF absent ou invalide.")
                return
            self._api_patch(path, session)
            return
        self._error(404, "Route inconnue.")

    def _route_delete(self, path: str) -> None:
        if path.startswith("/api/companion/"):
            if not self._origin_ok():
                self._error(403, "Origine refusée.")
                return
            suffix = path[len("/api/companion/"):]
            if suffix.startswith("routines/"):
                if not self._gate_ok():
                    self._send_json(
                        403, {"error": "Code de la box requis.", "gate": True}
                    )
                    return
                session = self._require_session()
            else:
                session = self._require_admin()
            if session is None:
                return
            if not self._csrf_ok(session):
                self._error(403, "Jeton CSRF absent ou invalide.")
                return
            self._api_delete(path, session)
            return
        self._error(404, "Route inconnue.")

    # ------------------------------------------------------------ statique
    def _serve_shared_asset(self, path: str) -> None:
        relative = path[len("/assets/"):]
        target = _safe_join(ASSETS_DIR, relative)
        if target is None or not target.is_file():
            # Le build Vite copie aussi les images et le film dans dist/assets.
            target = _safe_join(DIST_DIR / "assets", relative)
        if target is None or not target.is_file() or target.suffix.lower() not in MIME:
            self._error(404, "Ressource introuvable.")
            return
        cache = "public, max-age=86400" if target.suffix.lower() in (".woff2", ".woff", ".ttf", ".mp4", ".jpg", ".png", ".webp") else "no-store"
        self._send_file(target, cache=cache)

    def _serve_dist_asset(self, path: str) -> None:
        relative = path[len("/app/"):]
        target = _safe_join(DIST_DIR / "app", relative)
        if target is None or not target.is_file() or target.suffix.lower() not in MIME:
            self._error(404, "Ressource introuvable.")
            return
        self._send_file(target, cache="public, max-age=31536000, immutable")

    def _serve_dist_file(
        self, name: str, *, cache: str = "no-store", extra: Optional[dict[str, str]] = None
    ) -> None:
        target = DIST_DIR / name
        if not target.is_file():
            self._error(404, "Ressource introuvable.")
            return
        try:
            body = target.read_bytes()
        except OSError:
            self._error(404, "Ressource introuvable.")
            return
        ctype = MIME.get(target.suffix.lower(), "application/octet-stream")
        self._send_body(body, 200, ctype, cache, extra=extra)

    def _serve_icon(self, path: str) -> None:
        relative = path[len("/icons/"):]
        target = _safe_join(DIST_DIR / "icons", relative)
        if target is None or not target.is_file() or target.suffix.lower() != ".png":
            self._error(404, "Ressource introuvable.")
            return
        self._send_file(target, cache="public, max-age=604800")

    def _serve_app_shell(self) -> None:
        index = DIST_DIR / "index.html"
        if not index.is_file():
            self._send_body(
                (
                    "<!DOCTYPE html><html lang='fr'><meta charset='utf-8'>"
                    "<title>Miles Companion — build absent</title>"
                    "<body style='font:16px system-ui;padding:40px;background:#f5f7fa;color:#141a22'>"
                    "<h1>Build absent</h1><p>Exécutez <code>npm ci &amp;&amp; npm run build</code> "
                    "dans <code>app/interface/companion/frontend</code>.</p></body></html>"
                ).encode("utf-8"),
                503,
                "text/html; charset=utf-8",
            )
            return
        self._send_file(index, cache="no-store")

    def _serve_cockpit(self, path: str) -> None:
        name = path[len(COCKPIT_PREFIX):] or "index.html"
        if name not in COCKPIT_FILES:
            self._error(404, "Ressource introuvable.")
            return
        target = COCKPIT_DIR / name
        if not target.is_file():
            self._error(404, "Cockpit absent du dépôt.")
            return
        self._send_file(target, cache="no-store")

    # -------------------------------------------------------------- setup
    def _serve_setup(self) -> None:
        if not self._setup_is_direct_loopback():
            self._error(
                403,
                "La connexion d'un fournisseur se fait directement sur la box "
                "(127.0.0.1), pas via un tunnel ou un proxy.",
            )
            return
        self._send_body(
            self._render_setup(self._new_setup_token(), "").encode("utf-8"),
            200,
            "text/html; charset=utf-8",
        )

    def _setup_is_direct_loopback(self) -> bool:
        """Les secrets fournisseur ne sont acceptés que sur une connexion directe.

        Un reverse-proxy local (ngrok, par exemple) apparaît dans
        ``client_address`` comme 127.0.0.1. Les en-têtes Forwarded/X-Forwarded
        signalent que le navigateur d'origine n'est pas le navigateur local
        de la box. Cette vérification protège GET /setup et POST /setup même
        si la policy du tunnel est absente ou mal configurée.
        """
        if not self.client_address:
            return False
        raw = str(self.client_address[0] or "").strip().lower()
        # Refus explicite des adresses IPv4-mappées en IPv6 : elles ne sont
        # jamais produites par un navigateur local sur 127.0.0.1 et peuvent
        # masquer une connexion relayée.
        if not raw or raw.startswith("::ffff:"):
            return False
        if not _is_loopback(raw):
            return False
        proxy_headers = (
            "Forwarded",
            "X-Forwarded-For",
            "X-Forwarded-Host",
            "X-Forwarded-Proto",
            "X-Forwarded-Port",
            "X-Original-Host",
            "X-Real-IP",
            "CF-Connecting-IP",
            "CF-Ray",
            "True-Client-IP",
            "X-Client-IP",
            "Via",
        )
        if any((self.headers.get(name) or "").strip() for name in proxy_headers):
            return False
        host, _normalized = _host_header_parts(self.headers.get("Host") or "")
        if not host:
            return False
        host_clean = host[1:-1] if host.startswith("[") and host.endswith("]") else host
        if host_clean == "localhost":
            return True
        if host_clean == "::1":
            return True
        try:
            return ipaddress.ip_address(host_clean).is_loopback
        except ValueError:
            return False

    def _new_setup_token(self) -> str:
        token = secrets.token_urlsafe(32)
        with _SETUP_LOCK:
            for key, expires in list(_SETUP_TOKENS.items()):
                if expires <= _now():
                    _SETUP_TOKENS.pop(key, None)
            _SETUP_TOKENS[token] = _now() + SETUP_TOKEN_TTL_S
        return token

    def _render_setup(self, token: str, message: str) -> str:
        template = SETUP_TEMPLATE.read_text(encoding="utf-8")
        options = "".join(
            '<option value="%s">%s</option>' % (item["id"], item["label"])
            for item in providers.catalog()
            if item["requires_key"]
        )
        return (
            template.replace("{{CSRF}}", token)
            .replace("{{PROVIDERS}}", options)
            .replace("{{MODEL}}", "")
            .replace("{{MESSAGE}}", message)
        )

    def _post_setup(self) -> None:
        if not self._setup_is_direct_loopback():
            self._error(
                403,
                "La connexion d'un fournisseur se fait directement sur la box "
                "(127.0.0.1), pas via un tunnel ou un proxy.",
            )
            return
        if not self._origin_ok():
            self._error(403, "Origine refusée.")
            return
        form = self._read_form()
        if form is None:
            self._error(400, "Formulaire invalide.")
            return
        token = form.get("csrf", "")
        with _SETUP_LOCK:
            expires = _SETUP_TOKENS.pop(token, None)
        if expires is None or expires <= _now():
            self._send_body(
                self._render_setup(
                    self._new_setup_token(),
                    "Jeton de formulaire expiré : recommencez.",
                ).encode(),
                400,
                "text/html; charset=utf-8",
            )
            return
        provider = form.get("provider", "")
        api_key = form.get("api_key", "")
        model = form.get("model", "")
        base_url = form.get("base_url", "")
        try:
            result = providers.save_key(provider, api_key, model, base_url=base_url)
        except (ValueError, OSError) as exc:
            audit.log_event(
                "provider.key",
                target=provider,
                outcome="refus",
                detail={"raison": str(exc)},
            )
            self._send_body(
                self._render_setup(self._new_setup_token(), "Refus : %s" % exc).encode(),
                400,
                "text/html; charset=utf-8",
            )
            return
        audit.log_event(
            "provider.key",
            target=provider,
            outcome="ok",
            detail={"action": result.get("action")},
        )
        self._send_body(
            self._render_setup(
                self._new_setup_token(),
                "Clé enregistrée pour %s. Redémarrez miles.py pour l'activer."
                % providers.LABELS.get(provider, provider),
            ).encode(),
            200,
            "text/html; charset=utf-8",
        )

    # ---------------------------------------------------------------- API
    def _box_status_token_ok(self) -> bool:
        """Jeton de lecture dédié pour `/api/companion/ab-status` (X-Miles-Box-Token)."""
        expected = ab_status.read_status_token()
        if not expected:
            return False
        provided = str(self.headers.get("X-Miles-Box-Token") or "").strip()
        if not provided:
            return False
        return secrets.compare_digest(provided, expected)

    def _box_control_token_ok(self) -> bool:
        """Jeton de contrôle dédié pour `/api/companion/box/action` (X-Miles-Box-Control)."""
        expected = ab_status.read_control_token()
        if not expected:
            return False
        provided = str(self.headers.get("X-Miles-Box-Control") or "").strip()
        if not provided:
            return False
        return secrets.compare_digest(provided, expected)

    def _post_box_action(self) -> None:
        """Actions bornées demandées par le parc de box de Miles Updates."""
        data = self._read_json()
        if data is None:
            return
        action = str(data.get("action") or "").strip()
        allowed = {"ota_check", "ota_install", "reboot", "rollback", "restart_services", "tunnel_stop", "mission"}
        if action not in allowed:
            self._error(400, "Action de contrôle inconnue.")
            return
        audit.log_event("box.action", target=action, outcome="demande")
        try:
            if action == "ota_check":
                try:
                    result = ab_status.call_controller("check", timeout=120.0)
                except ab_status.BoxStatusError as exc:
                    text = str(exc)
                    if "déjà à jour" in text or "plus récente" in text:
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "action": action,
                                "message": "Version déjà à jour.",
                                "data": {"up_to_date": True},
                            },
                        )
                        return
                    raise
                message = "Vérification terminée."
                if isinstance(result, dict):
                    last = result.get("last_result")
                    if isinstance(last, dict) and last.get("outcome") == "up_to_date":
                        message = str(last.get("message") or "Version déjà à jour.")
                self._send_json(
                    200, {"ok": True, "action": action, "message": message, "data": result}
                )
                return
            if action == "ota_install":
                def worker() -> None:
                    try:
                        ab_status.call_controller("auto_now", timeout=3600.0)
                    except Exception:  # noqa: BLE001
                        pass

                threading.Thread(target=worker, daemon=True).start()
                self._send_json(202, {"ok": True, "action": action, "started": True})
                return
            if action == "reboot":
                result = ab_status.call_controller("reboot_now", timeout=30.0)
                self._send_json(200, {"ok": True, "action": action, "data": result})
                return
            if action == "rollback":
                try:
                    result = ab_status.call_controller("rollback", timeout=45.0)
                except ab_status.BoxStatusError as exc:
                    self._send_json(503, {"ok": False, "action": action, "error": str(exc)[:160]})
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "action": action,
                        "message": "Retour au slot précédent planifié ; la box redémarre dans quelques secondes.",
                        "data": result,
                    },
                )
                return
            if action == "restart_services":
                result = ab_status.call_controller("restart_services", timeout=30.0)
                self._send_json(200, {"ok": True, "action": action, "data": result})
                return
            if action == "tunnel_stop":
                result = tunnel.call("stop")
                self._send_json(200, {"ok": True, "action": action, "data": result})
                return
            # mission
            prompt = str(data.get("prompt") or "").strip()
            if not prompt or len(prompt) > 2000:
                self._error(400, "Mission vide ou trop longue.")
                return
            client = get_client()
            if not client.available:
                self._send_json(503, {"ok": False, "error": "MILES non configuré sur la box."})
                return
            status_code, result = client.request("POST", "/mission", {"objective": prompt})
            self._send_json(
                200 if status_code < 400 else int(status_code),
                {"ok": status_code < 400, "action": action, "data": result},
            )
        except ab_status.BoxStatusError as exc:
            self._send_json(503, {"ok": False, "error": str(exc)[:160]})
        except tunnel.TunnelError as exc:
            self._send_json(503, {"ok": False, "error": str(exc)[:160]})
        except MilesError as exc:
            self._send_json(int(getattr(exc, "status", 502) or 502), {"ok": False, "error": str(exc)[:160]})

    def _api_get(self, path: str) -> None:
        suffix = path[len("/api/companion/"):]

        # Suivi A/B en lecture seule : jeton dédié (application Miles Updates)
        # ou session Companion authentifiée. Route sans effet de bord.
        if suffix == "ab-status":
            if not self._box_status_token_ok():
                session = self._require_session()
                if session is None:
                    return
            try:
                status_payload = ab_status.call_status()
            except ab_status.BoxStatusError as exc:
                self._error(503, str(exc))
                return
            self._send_json(200, status_payload)
            return

        # Jumelage local V1 (code court) : joignable sans porte ni compte,
        # mais uniquement depuis le réseau local direct de la box.
        if suffix == "pair/local/status":
            self._get_local_pair_status()
            return

        if suffix == "pair/local/devices":
            self._get_local_pair_devices()
            return

        # Porte d'entrée : le code de la box est exigé avant tout le reste
        # (sauf la porte elle-même et le health check de supervision).
        if suffix not in ("gate", "health") and not self._gate_ok():
            self._send_json(403, {"error": "Code de la box requis.", "gate": True})
            return

        if suffix == "gate":
            identity = pairing.get_identity()
            self._send_json(
                200,
                {
                    "required": not self._gate_ok(),
                    "box_name": identity.get("name"),
                    "box_id": identity.get("box_id"),
                },
            )
            return

        if suffix == "auth/bootstrap":
            accounts = auth.list_accounts()
            self._send_json(
                200,
                {
                    "needs_admin": not accounts,
                    "can_bootstrap": not accounts and self._client_is_loopback(),
                },
            )
            return

        if suffix in ("auth/me", "me"):
            session = self._require_session()
            if session is None:
                return
            plans.ensure_free_subscription(session["account_id"])
            account = auth.get_account(session["account_id"]) or {}
            prefs = auth.get_preferences(session["account_id"])
            self._send_json(
                200,
                {
                    "account": account,
                    "preferences": prefs,
                    "csrf_token": session["csrf_token"],
                    "miles_configured": get_client().available,
                    "device": self._device(),
                    "box_name": pairing.get_identity()["name"],
                },
            )
            return

        if suffix == "health":
            session = self._require_session()
            if session is None:
                return
            client = get_client()
            result: dict[str, Any] = {
                "site": "ok",
                "version": VERSION,
                "miles_configured": client.available,
                "miles": None,
            }
            if client.available:
                try:
                    result["miles"] = client.status()
                except MilesError as exc:
                    result["miles"] = {"error": exc.message}
            self._send_json(200, result)
            return

        session = self._require_session()
        if session is None:
            return

        if suffix == "sensors":
            prefs = auth.get_preferences(session["account_id"])
            self._send_json(
                200,
                sensors.build_snapshot(dev_mode=bool(prefs["dev_mode"]), box_url=box_url()),
            )
            return

        if suffix == "applets":
            prefs = auth.get_preferences(session["account_id"])
            self._send_json(
                200,
                {"applets": applets.visible(session["role"], bool(prefs["dev_mode"]))},
            )
            return

        if suffix == "camera/status":
            self._send_json(200, camera.status())
            return

        if suffix == "camera/clips":
            self._send_json(200, {"clips": camera.list_clips()})
            return

        if suffix == "camera/live":
            self._serve_camera_live()
            return

        if suffix.startswith("camera/clips/") and suffix.endswith("/download"):
            clip_id = suffix[len("camera/clips/") : -len("/download")]
            found = camera.get_clip(clip_id)
            if found is None:
                self._error(404, "Clip introuvable.")
                return
            clip_path, _meta = found
            try:
                clip_bytes = clip_path.read_bytes()
            except OSError:
                self._error(404, "Clip illisible.")
                return
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header(
                "Content-Disposition",
                'attachment; filename="miles-camera-%s.mp4"' % clip_id,
            )
            self.send_header("Content-Length", str(len(clip_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(clip_bytes)
            return

        if suffix == "providers":
            self._send_json(
                200,
                {"providers": providers.catalog(), "status": providers.status()},
            )
            return

        if suffix == "plans":
            summary = plans.plan_summary(session["account_id"])
            env_providers = [
                str(item.get("id"))
                for item in providers.catalog()
                if item.get("configured")
            ]
            payload: dict[str, Any] = {
                "plans": plans.list_plans(),
                "subscription": summary["subscription"],
                "usage": summary["usage"],
                "providers_available": plans.configured_providers(env_providers),
                "identity": "miles",
                "is_admin": session["role"] == "admin",
            }
            if session["role"] == "admin":
                payload["provider_keys"] = keyvault.list_provider_keys()
                payload["admin_plans"] = plans.list_plans(include_inactive=True)
                accounts_payload = []
                for account in auth.list_accounts():
                    accounts_payload.append(
                        {
                            "account_id": account.get("id"),
                            "username": account.get("username"),
                            "display_name": account.get("display_name"),
                            "role": account.get("role"),
                            "subscription": plans.get_subscription(str(account.get("id") or "")),
                        }
                    )
                payload["accounts"] = accounts_payload
            self._send_json(200, payload)
            return

        if suffix == "status":
            client = get_client()
            payload: dict[str, Any] = {
                "provider": providers.status(),
                "miles": None,
                "box": sensors.fetch_box(box_url()),
            }
            if client.available:
                try:
                    payload["miles"] = client.status()
                except MilesError as exc:
                    payload["miles"] = {"error": exc.message}
            self._send_json(200, payload)
            return

        if suffix == "missions":
            client = get_client()
            if not client.available:
                self._send_json(503, {"available": False, "error": "MILES non configuré sur la box."})
                return
            try:
                payload = client.missions()
            except MilesError as exc:
                self._send_json(exc.status, {"available": False, "error": exc.message})
                return
            self._send_json(200, {"available": True, **payload})
            return

        if suffix.startswith("missions/"):
            mission_id = suffix[len("missions/"):].strip("/")
            if not re.match(r"^[A-Za-z0-9_-]{1,80}$", mission_id):
                self._error(404, "Mission inconnue.")
                return
            client = get_client()
            if not client.available:
                self._send_json(503, {"available": False, "error": "MILES non configuré sur la box."})
                return
            try:
                payload = client.mission(mission_id)
            except MilesError as exc:
                self._send_json(exc.status, {"available": False, "error": exc.message})
                return
            self._send_json(200, {"available": True, "mission": payload})
            return

        if suffix == "memory":
            client = get_client()
            if not client.available:
                self._send_json(503, {"available": False, "error": "MILES non configuré sur la box."})
                return
            try:
                payload = client.request("GET", "/memory")[1]
            except MilesError as exc:
                self._send_json(exc.status, {"available": False, "error": exc.message})
                return
            memories = payload.get("memories") if isinstance(payload, dict) else None
            if memories is None and isinstance(payload, dict):
                memories = payload.get("value")
            self._send_json(200, {"available": True, "memories": memories or []})
            return

        if suffix == "routines":
            # Chacun voit ses propres routines ; un administrateur voit tout.
            if session["role"] == "admin":
                visible = routines.list_routines()
            else:
                visible = routines.list_routines(created_by=session["account_id"])
            self._send_json(200, {"routines": visible})
            return

        if suffix == "devices":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            rows = store_module.get_store().query(
                "SELECT * FROM paired_devices ORDER BY created_at DESC"
            )
            self._send_json(
                200,
                {
                    "devices": [
                        {
                            "id": row["id"],
                            "label": row["label"],
                            "paired_at": row["created_at"],
                            "last_seen_at": row["last_seen_at"],
                        }
                        for row in rows
                    ]
                },
            )
            return

        if suffix == "journal":
            prefs = auth.get_preferences(session["account_id"])
            if not prefs["dev_mode"]:
                self._send_json(403, {"error": "Le journal est accessible en mode développeur."})
                return
            limit = 100
            events = audit.list_events(
                limit=limit,
                account_id=None if session["role"] == "admin" else session["account_id"],
            )
            self._send_json(200, {"events": events, "limit": limit})
            return

        if suffix == "access-log":
            prefs = auth.get_preferences(session["account_id"])
            if not prefs["dev_mode"]:
                self._send_json(403, {"error": "Le journal est accessible en mode développeur."})
                return
            self._send_json(200, {"entries": audit.list_access(200)})
            return

        if suffix == "dev/system":
            if not self._require_dev(session):
                return
            self._send_json(
                200,
                {
                    "logs": devtools.system_logs(150),
                    "commands": devtools.commands_catalog(),
                },
            )
            return

        if suffix == "dev/network":
            if not self._require_dev(session):
                return
            self._send_json(200, devtools.network_state())
            return

        if suffix == "dev/data":
            if not self._require_dev(session):
                return
            self._send_json(200, devtools.data_state(store_module.db_path().parent))
            return

        if suffix == "wifi/status":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            try:
                self._send_json(200, wifi.call("status"))
            except wifi.WifiError as exc:
                self._send_json(503, {"error": str(exc)})
            return

        if suffix == "roomba/status":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            self._send_json(200, roomba_api.get_status())
            return

        if suffix == "roomba/onboarding":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            self._send_json(200, {"job": roomba_api.get_onboarding_job()})
            return

        if suffix == "tunnel/status":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            try:
                self._send_json(200, tunnel.call("status"))
            except tunnel.TunnelError as exc:
                self._send_json(503, {"error": str(exc)})
            return

        if suffix == "voice/status":
            self._send_json(200, voice_local.status())
            return

        if suffix == "updates/status":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            self._updates_reply("status")
            return

        if suffix == "updates/system/status":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            self._updates_reply("system-status")
            return

        if suffix == "accounts":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            self._send_json(200, {"accounts": auth.list_accounts()})
            return

        self._error(404, "Route inconnue.")

    def _serve_camera_live(self) -> None:
        """Relayer le flux MJPEG du worker (127.0.0.1) après authentification."""
        status_payload = camera.status()
        if not status_payload.get("enabled") or not status_payload.get("running"):
            self._error(503, "Caméra désactivée ou indisponible.")
            return
        port = int(status_payload.get("live_port") or 8791)
        try:
            upstream = urllib.request.urlopen("http://127.0.0.1:%d/stream" % port, timeout=8)
        except Exception:  # noqa: BLE001
            self._error(503, "Flux caméra indisponible.")
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            while True:
                chunk = upstream.read(16384)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                upstream.close()
            except Exception:  # noqa: BLE001
                pass
        self.close_connection = True

    def _api_post(self, path: str) -> None:
        suffix = path[len("/api/companion/"):]
        # Les routes de jumelage local V1 valident elles-mêmes Host et Origin
        # (origine locale stricte ou absente), hors origines distantes CORS.
        if not _is_local_pair_suffix(suffix) and not self._origin_ok():
            self._error(403, "Origine refusée.")
            return

        # Parc de box (Miles Updates) : jeton de contrôle dédié, sans session ni porte.
        if suffix == "box/action":
            if not self._box_control_token_ok():
                audit.log_event("box.action.refus", outcome="refus")
                self._send_json(401, {"ok": False, "error": "Jeton de contrôle requis ou invalide."})
                return
            self._post_box_action()
            return

        if suffix == "gate":
            data = self._read_json()
            if data is None:
                return
            identity = pairing.get_identity()
            code = str(data.get("code") or "")
            if not pairing.gate_matches(code, identity):
                audit.log_event("gate.refus", outcome="refus")
                self._error(403, "Code de la box invalide.")
                return
            audit.log_event("gate.ok", outcome="ok")
            self._send_body(
                _json_dumps({"ok": True}),
                200,
                "application/json; charset=utf-8",
                extra={
                    "Set-Cookie": "%s=%s; HttpOnly; %s; Path=/; Max-Age=%d"
                    % (
                        COOKIE_GATE,
                        pairing.gate_cookie(identity),
                        self._cookie_attrs(),
                        10 * 365 * 24 * 3600,
                    )
                },
            )
            return

        # Jumelage local V1 : le code court (6 chiffres, 2 min) est généré et
        # révoqué sur la box (boucle locale directe), puis consommé depuis le
        # réseau local direct. Aucun paquet hors réseau local.
        if suffix == "pair/local/code":
            self._post_local_pair_code()
            return

        if suffix == "pair/local/revoke":
            self._post_local_pair_revoke()
            return

        if suffix == "pair/local":
            self._post_local_pair()
            return

        if not self._gate_ok() and suffix != "pair":
            # Le POST /pair reste ouvert : il exige déjà le jeton complet du QR
            # (32 octets, comparaison à temps constant), plus fort que le code.
            self._send_json(403, {"error": "Code de la box requis.", "gate": True})
            return

        if suffix == "auth/bootstrap":
            self._post_bootstrap()
            return

        if suffix == "auth/login":
            self._post_login()
            return

        if suffix == "pair":
            self._post_pair()
            return

        session = self._require_session()
        if session is None:
            return
        if not self._csrf_ok(session):
            self._error(403, "Jeton CSRF absent ou invalide.")
            return

        if suffix == "roomba/scan":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            try:
                payload = roomba_api.run_scan(account=session)
            except roomba_api.RoombaApiError as exc:
                self._error(exc.status, exc.message)
                return
            self._send_json(200, payload)
            return

        if suffix == "roomba/plan":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > 0:
                data = self._read_json()
                if data is None:
                    return
            else:
                data = {}
            try:
                payload = roomba_api.run_plan(data, account=session)
            except roomba_api.RoombaApiError as exc:
                self._error(exc.status, exc.message)
                return
            self._send_json(200, payload)
            return

        if suffix == "roomba/onboarding":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            try:
                result = roomba_api.start_onboarding(data, account=session)
            except roomba_api.RoombaApiError as exc:
                self._error(exc.status, exc.message)
                return
            self._send_json(202, result)
            return

        if suffix == "voice/transcribe":
            data = self._read_json()
            if data is None:
                return
            encoded = data.get("audio_base64")
            if not isinstance(encoded, str) or not encoded:
                self._error(400, "Audio manquant.")
                return
            try:
                raw_audio = base64.b64decode(encoded, validate=True)
            except Exception:  # noqa: BLE001
                self._error(400, "Audio invalide.")
                return
            try:
                text = voice_local.transcribe_wav_bytes(raw_audio)
            except voice_local.VoiceLocalError as exc:
                self._send_json(503, {"ok": False, "error": str(exc)[:160]})
                return
            audit.log_event("voice.transcribe", account=session, outcome="ok")
            self._send_json(200, {"ok": True, "text": text})
            return

        if suffix == "voice/synthesize":
            data = self._read_json()
            if data is None:
                return
            text = str(data.get("text") or "").strip()
            if not text:
                self._error(400, "Texte vide.")
                return
            try:
                audio = voice_local.synthesize_wav_bytes(text)
            except voice_local.VoiceLocalError as exc:
                self._send_json(503, {"ok": False, "error": str(exc)[:160]})
                return
            audit.log_event("voice.synthesize", account=session, outcome="ok")
            self._send_json(
                200,
                {
                    "ok": True,
                    "mime": "audio/wav",
                    "audio_base64": base64.b64encode(audio).decode("ascii"),
                },
            )
            return

        if suffix == "auth/logout":
            auth.revoke_session(self._cookie_token())
            audit.log_event("auth.logout", account=session, outcome="ok")
            self._send_body(
                _json_dumps({"ok": True}),
                200,
                "application/json; charset=utf-8",
                extra={
                    "Set-Cookie": "%s=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                    % COOKIE_NAME
                },
            )
            return

        if suffix == "password":
            data = self._read_json()
            if data is None:
                return
            self._post_password(session, data)
            return

        if suffix == "dev-mode":
            data = self._read_json()
            if data is None:
                return
            enabled = bool(data.get("enabled"))
            prefs = auth.set_dev_mode(session["account_id"], enabled)
            audit.log_event(
                "dev_mode",
                account=session,
                target="actif" if enabled else "inactif",
                outcome="ok",
            )
            self._send_json(200, {"ok": True, "preferences": prefs})
            return

        if suffix == "theme":
            data = self._read_json()
            if data is None:
                return
            theme = str(data.get("theme") or "")
            try:
                prefs = auth.set_theme(session["account_id"], theme)
            except auth.AuthError as exc:
                self._error(400, str(exc))
                return
            audit.log_event("theme", account=session, target=theme, outcome="ok")
            self._send_json(200, {"ok": True, "preferences": prefs})
            return

        if suffix == "dev/command":
            if not self._require_dev(session):
                return
            data = self._read_json()
            if data is None:
                return
            command = str(data.get("command") or "").strip()
            result = devtools.run_miles_command(command)
            audit.log_event(
                "dev.command",
                account=session,
                target=command[:80],
                outcome="ok" if result.get("ok") else "error",
            )
            self._send_json(200, result)
            return

        if suffix == "wifi/scan":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            try:
                self._send_json(200, wifi.call("scan"))
            except wifi.WifiError as exc:
                self._send_json(503, {"error": str(exc)})
            return

        if suffix == "wifi/connect":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            ssid = str(data.get("ssid") or "").strip()
            psk = str(data.get("psk") or "")
            key_mgmt = str(data.get("key_mgmt") or "wpa-psk")
            hidden = bool(data.get("hidden", False))
            if not ssid:
                self._error(400, "SSID manquant.")
                return
            # Le PSK n'est JAMAIS journalisé : ni cible, ni détail, ni erreur.
            audit.log_event(
                "wifi.connect",
                account=session,
                target=ssid[:64],
                outcome="ok",
            )
            try:
                self._send_json(
                    200,
                    wifi.call(
                        "connect", ssid=ssid, psk=psk, key_mgmt=key_mgmt, hidden=hidden
                    ),
                )
            except wifi.WifiError as exc:
                self._send_json(502, {"error": str(exc)})
            return

        if suffix == "wifi/disconnect":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            audit.log_event("wifi.disconnect", account=session, outcome="ok")
            try:
                self._send_json(200, wifi.call("disconnect"))
            except wifi.WifiError as exc:
                self._send_json(502, {"error": str(exc)})
            return

        if suffix == "tunnel/set":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            provider = str(data.get("provider") or "cloudflare").strip().lower()
            if provider not in ("cloudflare", "ngrok"):
                self._error(400, "Fournisseur de tunnel invalide (cloudflare ou ngrok).")
                return
            domain = str(data.get("domain") or "").strip()
            token = str(data.get("token") or "").strip()
            if not domain:
                self._error(400, "Domaine du tunnel requis.")
                return
            # Le jeton n'est JAMAIS journalisé : ni cible, ni détail, ni erreur.
            audit.log_event(
                "tunnel.set",
                account=session,
                target=domain[:253],
                outcome="ok",
            )
            fields: dict[str, Any] = {"provider": provider, "domain": domain}
            if token:
                fields["token"] = token
            try:
                self._send_json(200, tunnel.call("set", **fields))
            except tunnel.TunnelError as exc:
                self._send_json(502, {"error": str(exc)})
            return

        if suffix in ("tunnel/start", "tunnel/stop", "tunnel/restart"):
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            action = suffix.split("/", 1)[1]
            audit.log_event("tunnel." + action, account=session, outcome="ok")
            try:
                self._send_json(200, tunnel.call(action))
            except tunnel.TunnelError as exc:
                self._send_json(502, {"error": str(exc)})
            return

        if suffix in ("updates/check", "updates/apply", "updates/rollback"):
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            action = suffix.split("/", 1)[1]
            audit.log_event("update." + action, account=session, outcome="ok")
            self._updates_reply(action)
            return

        if suffix in (
            "updates/system/check",
            "updates/system/apply",
            "updates/system/rollback",
        ):
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            action = suffix.rsplit("/", 1)[1]
            audit.log_event("update.system." + action, account=session, outcome="ok")
            self._updates_reply("system-" + action)
            return

        if suffix == "camera/settings":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            try:
                result = camera.update_settings(data)
            except camera.CameraError as exc:
                self._send_json(503 if "non installé" in str(exc) else 400, {"ok": False, "error": str(exc)[:160]})
                return
            audit.log_event(
                "camera.settings",
                account=session,
                target="enabled" if result.get("enabled") else "disabled",
                outcome="ok",
            )
            self._send_json(200, {"ok": True, **result})
            return

        if suffix == "camera/clips/delete":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            removed = camera.delete_clip(str(data.get("clip_id") or ""))
            audit.log_event("camera.clip.delete", account=session, target=str(data.get("clip_id") or "")[:32], outcome="ok" if removed else "absent")
            self._send_json(200, {"ok": True, "removed": removed, "clips": camera.list_clips()})
            return

        if suffix == "plans/select":
            data = self._read_json()
            if data is None:
                return
            try:
                result = plans.select_plan(session["account_id"], str(data.get("plan_id") or ""))
            except ValueError as exc:
                self._error(400, str(exc))
                return
            audit.log_event("plan.select", account=session, target=str(result["plan"]["id"]), outcome=str(result["status"]))
            summary = plans.plan_summary(session["account_id"])
            self._send_json(200, {"ok": True, **result, "subscription": summary["subscription"], "usage": summary["usage"]})
            return

        if suffix == "admin/providers/key":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            # Saisie de clé : jamais via tunnel/proxy, uniquement en direct
            # sur la box (même contrôle que la page locale /setup).
            if not self._setup_is_direct_loopback():
                audit.log_event(
                    "provider.key.set",
                    account=session,
                    target="hors_box",
                    outcome="refus",
                )
                self._error(
                    403,
                    "L'enregistrement d'une clé se fait directement sur la box "
                    "(127.0.0.1), pas via un tunnel ou un proxy.",
                )
                return
            data = self._read_json()
            if data is None:
                return
            provider_name = str(data.get("provider") or "").strip().lower()
            api_key = str(data.get("api_key") or "").strip()
            model = str(data.get("model") or "").strip()
            base_url = str(data.get("base_url") or "").strip()
            skip_test = bool(data.get("skip_test", False))
            try:
                provider_name = keyvault.normalize_provider(provider_name)
                keyvault.validate_key(api_key)
            except keyvault.KeyVaultError as exc:
                self._error(400, str(exc))
                return
            if not providers.est_dans_catalogue(provider_name):
                self._error(400, "Fournisseur non soutenu par MILES.")
                return
            if provider_name == "openai_compat":
                if not model:
                    self._error(400, "Modèle requis pour Compatible OpenAI.")
                    return
                if not base_url:
                    base_url = providers.configured_base_url(provider_name)
                try:
                    model = provider_config.valider_modele(model)
                    base_url = provider_config.valider_base_url(base_url)
                except ValueError as exc:
                    self._error(400, str(exc))
                    return
            tested = False
            if not skip_test:
                probe = providers.test_credentials(
                    provider_name, api_key, model, base_url=base_url
                )
                tested = bool(probe.get("available"))
                if not tested:
                    self._send_json(
                        400,
                        {
                            "ok": False,
                            "error": "Clé refusée : " + str(probe.get("reason") or "test impossible"),
                            "provider": provider_name,
                        },
                    )
                    return
            snapshot: Optional[tuple[str, Optional[str]]] = None
            url_written = False
            try:
                # Pour openai_compat, l'URL (.env) est écrite AVANT le coffre :
                # un échec d'écriture de l'URL laisse le coffre intact.
                if provider_name == "openai_compat":
                    snapshot = providers.snapshot_env()
                    providers.save_base_url(provider_name, base_url)
                    url_written = True
                saved = keyvault.set_provider_key(provider_name, api_key, model, tested_ok=tested)
            except keyvault.KeyVaultError as exc:
                if url_written and snapshot is not None:
                    providers.rollback_env(snapshot)
                self._error(400, str(exc))
                return
            except ValueError as exc:
                if url_written and snapshot is not None:
                    providers.rollback_env(snapshot)
                self._error(400, str(exc))
                return
            except OSError:
                if url_written and snapshot is not None:
                    providers.rollback_env(snapshot)
                self._error(500, "Écriture de la configuration impossible.")
                return
            audit.log_event("provider.key.set", account=session, target=provider_name, outcome="ok")
            response: dict[str, Any] = {
                "ok": True,
                "provider": saved["provider"],
                "model": saved["model"],
                "tested_ok": saved["tested_ok"],
                "provider_keys": keyvault.list_provider_keys(),
            }
            if provider_name == "openai_compat":
                response["base_url_configured"] = True
            self._send_json(200, response)
            return

        if suffix == "admin/providers/key/delete":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            try:
                provider_name = keyvault.normalize_provider(str(data.get("provider") or ""))
            except keyvault.KeyVaultError as exc:
                self._error(400, str(exc))
                return
            removed = keyvault.delete_provider_key(provider_name)
            audit.log_event("provider.key.delete", account=session, target=provider_name, outcome="ok" if removed else "absent")
            self._send_json(200, {"ok": True, "removed": removed, "provider_keys": keyvault.list_provider_keys()})
            return

        if suffix == "admin/plans/save":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            try:
                saved_plan = plans.save_plan(data)
            except ValueError as exc:
                self._error(400, str(exc))
                return
            audit.log_event("plan.save", account=session, target=str(saved_plan.get("id")), outcome="ok")
            self._send_json(200, {"ok": True, "plan": saved_plan, "plans": plans.list_plans(include_inactive=True)})
            return

        if suffix == "admin/plans/deactivate":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            ok = plans.deactivate_plan(str(data.get("plan_id") or ""))
            audit.log_event("plan.deactivate", account=session, target=str(data.get("plan_id") or ""), outcome="ok" if ok else "absent")
            self._send_json(200, {"ok": ok, "plans": plans.list_plans(include_inactive=True)})
            return

        if suffix == "admin/subscriptions":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            account_id = str(data.get("account_id") or "").strip()
            if not account_id or auth.get_account(account_id) is None:
                self._error(404, "Compte introuvable.")
                return
            days = data.get("days")
            try:
                result = plans.admin_assign_plan(account_id, str(data.get("plan_id") or ""), int(days) if days is not None else None)
            except (ValueError, TypeError) as exc:
                self._error(400, str(exc))
                return
            audit.log_event("plan.assign", account=session, target=account_id + ":" + str(result["plan"]["id"]), outcome="ok")
            self._send_json(200, {"ok": True, **result})
            return

        if suffix == "message":
            data = self._read_json()
            if data is None:
                return
            message = str(data.get("message") or "").strip()
            if not message:
                self._error(400, "Message vide.")
                return
            client = get_client()
            if not client.available:
                self._send_json(503, {"error": "MILES non configuré sur la box."})
                return
            account_id = session["account_id"]
            subscription = plans.get_subscription(account_id)
            if not subscription or subscription["status"] != "active":
                status_value = subscription["status"] if subscription else "none"
                if status_value == "pending":
                    text_error = "Votre forfait est en attente d'activation par un administrateur."
                elif status_value == "expired":
                    text_error = "Votre forfait a expiré. Choisissez un nouveau forfait pour continuer."
                else:
                    text_error = "Choisissez d'abord un forfait pour utiliser MILES."
                self._send_json(
                    402,
                    {"error": text_error, "code": "plan_required", "plan_status": status_value},
                )
                return
            plan = subscription["plan"]
            usage = plans.get_usage_today(account_id)
            estimated = plans.estimate_tokens(message)
            env_providers = [
                str(item.get("id"))
                for item in providers.catalog()
                if item.get("configured")
            ]
            available = plans.configured_providers(env_providers)
            chosen = plans.pick_provider(plan, available)
            if not chosen:
                self._send_json(
                    503,
                    {
                        "error": (
                            "Aucun fournisseur disponible pour le forfait %s. "
                            "Activez l'IA locale (Ollama) ou ajoutez une clé API."
                            % plan["name"]
                        ),
                        "code": "no_provider",
                    },
                )
                return
            # Contrôle unique (global + autorisation + plafond fournisseur).
            quota = plans.verifier_quota_compte(
                account_id, estimation=estimated, fournisseur=chosen
            )
            if not quota["autorise"]:
                raison = quota.get("raison")
                if raison == "fournisseur_non_autorise":
                    self._send_json(
                        403,
                        {
                            "error": (
                                "Le fournisseur %s n'est pas autorisé par le forfait %s."
                                % (chosen, plan["name"])
                            ),
                            "code": "provider_not_allowed",
                            "provider": chosen,
                        },
                    )
                    return
                if raison == "abonnement_inactif":
                    self._send_json(
                        402,
                        {
                            "error": "Choisissez d'abord un forfait pour utiliser MILES.",
                            "code": "plan_required",
                        },
                    )
                    return
                if raison == "quota_fournisseur":
                    self._send_json(
                        429,
                        {
                            "error": (
                                "Quota quotidien atteint pour le fournisseur %s (forfait %s)."
                                % (chosen, plan["name"])
                            ),
                            "code": "quota_exceeded",
                            "usage": {
                                "tokens_today": usage["tokens"],
                                "daily_token_limit": plan["daily_token_limit"],
                                "provider": chosen,
                            },
                        },
                    )
                    return
                self._send_json(
                    429,
                    {
                        "error": (
                            "Quota quotidien atteint (%d / %d tokens) pour le forfait %s. "
                            "Revenez demain ou passez à un forfait supérieur."
                            % (usage["tokens"], plan["daily_token_limit"], plan["name"])
                        ),
                        "code": "quota_exceeded",
                        "usage": {
                            "tokens_today": usage["tokens"],
                            "daily_token_limit": plan["daily_token_limit"],
                        },
                    },
                )
                return
            try:
                status, payload = client.request(
                    "POST",
                    "/message",
                    {"message": message[:4000], "provider": chosen, "identity": True},
                )
            except MilesError as exc:
                self._send_json(exc.status, {"error": exc.message})
                return
            if status == 200 and isinstance(payload, dict) and "response" in payload:
                response_text = str(payload.get("response") or "")
                tokens = plans.estimate_tokens(message) + plans.estimate_tokens(response_text)
                usage_after = plans.add_usage(account_id, tokens, 1, provider=chosen)
                payload.pop("provider", None)
                payload["plan"] = {
                    "id": plan["id"],
                    "name": plan["name"],
                    "tokens_today": usage_after["tokens"],
                    "daily_token_limit": plan["daily_token_limit"],
                }
                audit.log_event("chat.message", account=session, target=plan["id"], outcome="ok")
            self._send_json(status, payload)
            return

        if suffix == "routines":
            data = self._read_json()
            if data is None:
                return
            try:
                routine = routines.create(
                    data.get("name"),
                    data.get("objective"),
                    frequency=data.get("frequency", routines.DEFAULT_FREQUENCY),
                    interval_minutes=data.get("interval_minutes"),
                    enabled=data["enabled"] if "enabled" in data else True,
                    created_by=session["account_id"],
                    hour=data.get("hour", data.get("at_hour")),
                    minute=data.get("minute", data.get("at_minute")),
                    weekday=data.get("weekday"),
                    now=_now(),
                )
            except routines.RoutineError as exc:
                audit.log_event(
                    "routine.create",
                    account=session,
                    outcome="refus",
                    detail={"raison": str(exc)},
                )
                self._error(400, str(exc))
                return
            audit.log_event(
                "routine.create",
                account=session,
                target=routine["id"],
                outcome="ok",
            )
            self._send_json(201, {"id": routine["id"], "routine": routine})
            return

        match = re.match(
            r"^routines/([a-f0-9]{8,40})(?:/(update|toggle|run))?$", suffix
        )
        if match:
            routine_id = match.group(1)
            action = match.group(2)
            if action == "run":
                self._post_routine_run(session, routine_id)
                return
            if action == "toggle":
                data = {}
                if int(self.headers.get("Content-Length") or 0) > 0:
                    parsed = self._read_json()
                    if parsed is None:
                        return
                    data = parsed
                self._routine_toggle(session, routine_id, data)
                return
            data = self._read_json()
            if data is None:
                return
            self._routine_update(session, routine_id, data)
            return

        if suffix == "actions/prepare":
            data = self._read_json()
            if data is None:
                return
            self._action_prepare(session, data)
            return

        if suffix == "actions/execute":
            data = self._read_json()
            if data is None:
                return
            self._action_execute(session, data)
            return

        if suffix == "accounts":
            if session["role"] != "admin":
                self._error(403, "Action réservée aux administrateurs.")
                return
            data = self._read_json()
            if data is None:
                return
            self._post_account(data, session)
            return

        self._error(404, "Route inconnue.")

    def _api_patch(self, path: str, session: dict[str, Any]) -> None:
        suffix = path[len("/api/companion/"):]
        routine_match = re.match(r"^routines/([a-f0-9]{8,40})$", suffix)
        if routine_match:
            data = self._read_json()
            if data is None:
                return
            self._routine_update(session, routine_match.group(1), data)
            return
        match = re.match(r"^accounts/([a-f0-9]{8,40})$", suffix)
        if not match:
            self._error(404, "Route inconnue.")
            return
        data = self._read_json()
        if data is None:
            return
        account_id = match.group(1)
        try:
            account = auth.update_account(
                account_id,
                role=data.get("role"),
                disabled=data.get("disabled"),
                display_name=data.get("display_name"),
            )
        except auth.AuthError as exc:
            self._error(400, str(exc))
            return
        audit.log_event(
            "account.update",
            account=session,
            target=account["username"],
            outcome="ok",
            detail={"role": account["role"], "disabled": account["disabled"]},
        )
        self._send_json(200, {"account": account})

    def _api_delete(self, path: str, session: dict[str, Any]) -> None:
        suffix = path[len("/api/companion/"):]
        match = re.match(r"^accounts/([a-f0-9]{8,40})$", suffix)
        if match:
            account_id = match.group(1)
            if account_id == session["account_id"]:
                self._error(400, "Impossible de supprimer son propre compte.")
                return
            target = auth.get_account(account_id)
            try:
                auth.delete_account(account_id)
            except auth.AuthError as exc:
                self._error(400, str(exc))
                return
            audit.log_event(
                "account.delete",
                account=session,
                target=(target or {}).get("username", account_id),
                outcome="ok",
            )
            self._send_json(200, {"ok": True})
            return
        match = re.match(r"^routines/([a-f0-9]{8,40})$", suffix)
        if match:
            routine_id = match.group(1)
            existing = routines.get(routine_id)
            if existing is None:
                audit.log_event(
                    "routine.delete",
                    account=session,
                    target=routine_id,
                    outcome="absent",
                )
                self._error(404, "Routine inconnue.")
                return
            if not self._routine_allowed(session, existing):
                audit.log_event(
                    "routine.delete",
                    account=session,
                    target=routine_id,
                    outcome="refus",
                    detail={"raison": "propriétaire ou admin requis"},
                )
                self._error(
                    403,
                    "Suppression réservée au créateur de la routine ou à un administrateur.",
                )
                return
            removed = routines.delete(routine_id)
            audit.log_event(
                "routine.delete",
                account=session,
                target=routine_id,
                outcome="ok" if removed else "absent",
            )
            if not removed:
                self._error(404, "Routine inconnue.")
                return
            self._send_json(200, {"ok": True})
            return
        match = re.match(r"^devices/([a-f0-9]{8,40})$", suffix)
        if match:
            device_id = match.group(1)
            row = store_module.get_store().query_one(
                "SELECT * FROM paired_devices WHERE id = ?", (device_id,)
            )
            if row is None:
                self._error(404, "Appareil inconnu.")
                return
            store_module.get_store().execute(
                "DELETE FROM paired_devices WHERE id = ?", (device_id,)
            )
            audit.log_event(
                "device.revoke", account=session, target=row["label"], outcome="ok"
            )
            self._send_json(200, {"ok": True})
            return
        self._error(404, "Route inconnue.")

    # ------------------------------------------------------------- routines
    @staticmethod
    def _routine_allowed(
        session: dict[str, Any], routine: dict[str, Any]
    ) -> bool:
        """Modification/suppression/exécution : créateur ou administrateur."""
        if session.get("role") == "admin":
            return True
        owner = routine.get("created_by")
        return bool(owner) and owner == session.get("account_id")

    def _routine_actor_check(
        self,
        session: dict[str, Any],
        routine_id: str,
        action: str,
    ) -> Optional[dict[str, Any]]:
        """Vérifier l'existence et le droit d'agir, sinon répondre 404/403."""
        routine = routines.get(routine_id)
        if routine is None:
            audit.log_event(
                "routine.%s" % action,
                account=session,
                target=routine_id,
                outcome="absent",
            )
            self._error(404, "Routine inconnue.")
            return None
        if not self._routine_allowed(session, routine):
            audit.log_event(
                "routine.%s" % action,
                account=session,
                target=routine_id,
                outcome="refus",
                detail={"raison": "propriétaire ou admin requis"},
            )
            self._error(
                403,
                "Action réservée au créateur de la routine ou à un administrateur.",
            )
            return None
        return routine

    def _routine_mission_refus(
        self, session: dict[str, Any], objective: str
    ) -> Optional[dict[str, Any]]:
        """Contrôles forfait/fournisseur/quota avant l'appel à MILES /mission.

        Reprend les contrôles de ``POST /api/companion/message``. Retourne le
        corps d'erreur (HTTP 403) si l'appel doit être refusé, sinon None.
        """
        account_id = session["account_id"]
        subscription = plans.get_subscription(account_id)
        if not subscription or subscription["status"] != "active":
            status_value = subscription["status"] if subscription else "none"
            if status_value == "pending":
                text = "Votre forfait est en attente d'activation par un administrateur."
            elif status_value == "expired":
                text = "Votre forfait a expiré. Choisissez un nouveau forfait pour continuer."
            else:
                text = "Choisissez d'abord un forfait pour utiliser MILES."
            return {
                "error": text,
                "code": "plan_required",
                "plan_status": status_value,
            }
        plan = subscription["plan"]
        env_providers = [
            str(item.get("id"))
            for item in providers.catalog()
            if item.get("configured")
        ]
        available = plans.configured_providers(env_providers)
        chosen = plans.pick_provider(plan, available)
        if not chosen:
            return {
                "error": (
                    "Aucun fournisseur disponible pour le forfait %s. "
                    "Activez l'IA locale (Ollama) ou ajoutez une clé API."
                    % plan["name"]
                ),
                "code": "no_provider",
            }
        quota = plans.verifier_quota_compte(
            account_id,
            estimation=plans.estimate_tokens(objective),
            fournisseur=chosen,
        )
        if not quota["autorise"]:
            raison = quota.get("raison")
            if raison == "fournisseur_non_autorise":
                return {
                    "error": (
                        "Le fournisseur %s n'est pas autorisé par le forfait %s."
                        % (chosen, plan["name"])
                    ),
                    "code": "provider_not_allowed",
                    "provider": chosen,
                }
            if raison == "abonnement_inactif":
                return {
                    "error": "Choisissez d'abord un forfait pour utiliser MILES.",
                    "code": "plan_required",
                }
            if raison == "quota_fournisseur":
                return {
                    "error": (
                        "Quota quotidien atteint pour le fournisseur %s (forfait %s)."
                        % (chosen, plan["name"])
                    ),
                    "code": "quota_exceeded",
                    "provider": chosen,
                }
            usage = plans.get_usage_today(account_id)
            return {
                "error": (
                    "Quota quotidien atteint (%d / %d tokens) pour le forfait %s. "
                    "Revenez demain ou passez à un forfait supérieur."
                    % (usage["tokens"], plan["daily_token_limit"], plan["name"])
                ),
                "code": "quota_exceeded",
            }
        return None

    def _routine_update(
        self,
        session: dict[str, Any],
        routine_id: str,
        data: dict[str, Any],
    ) -> None:
        if self._routine_actor_check(session, routine_id, "update") is None:
            return
        fields: dict[str, Any] = {}
        for source, target in (
            ("name", "name"),
            ("objective", "objective"),
            ("frequency", "frequency"),
            ("interval_minutes", "interval_minutes"),
            ("enabled", "enabled"),
            ("hour", "hour"),
            ("minute", "minute"),
            ("weekday", "weekday"),
            ("at_hour", "hour"),
            ("at_minute", "minute"),
        ):
            if source not in data:
                continue
            if source in ("at_hour", "at_minute") and target in data:
                continue
            fields[target] = data[source]
        try:
            routine = routines.update(
                routine_id, now=_now(), **fields
            )
        except routines.RoutineNotFound as exc:
            audit.log_event(
                "routine.update",
                account=session,
                target=routine_id,
                outcome="absent",
            )
            self._error(404, str(exc))
            return
        except routines.RoutineError as exc:
            audit.log_event(
                "routine.update",
                account=session,
                target=routine_id,
                outcome="refus",
                detail={"raison": str(exc)},
            )
            self._error(400, str(exc))
            return
        audit.log_event(
            "routine.update",
            account=session,
            target=routine_id,
            outcome="ok",
        )
        self._send_json(
            200, {"ok": True, "id": routine_id, "routine": routine}
        )

    def _routine_toggle(
        self,
        session: dict[str, Any],
        routine_id: str,
        data: dict[str, Any],
    ) -> None:
        if self._routine_actor_check(session, routine_id, "toggle") is None:
            return
        try:
            routine = routines.toggle(
                routine_id,
                enabled=data.get("enabled") if "enabled" in data else None,
                now=_now(),
            )
        except routines.RoutineNotFound as exc:
            audit.log_event(
                "routine.toggle",
                account=session,
                target=routine_id,
                outcome="absent",
            )
            self._error(404, str(exc))
            return
        except routines.RoutineError as exc:
            audit.log_event(
                "routine.toggle",
                account=session,
                target=routine_id,
                outcome="refus",
                detail={"raison": str(exc)},
            )
            self._error(400, str(exc))
            return
        audit.log_event(
            "routine.toggle",
            account=session,
            target=routine_id,
            outcome="ok",
            detail={"enabled": routine["enabled"]},
        )
        self._send_json(
            200, {"ok": True, "id": routine_id, "routine": routine}
        )

    def _post_routine_run(self, session: dict[str, Any], routine_id: str) -> None:
        row = self._routine_actor_check(session, routine_id, "run")
        if row is None:
            return
        if not row["enabled"]:
            audit.log_event(
                "routine.run",
                account=session,
                target=routine_id,
                outcome="refus",
                detail={"raison": "désactivée"},
            )
            self._error(409, "Routine désactivée.")
            return
        client = get_client()
        launcher = None
        if client.available:
            # Même contrôle d'accès à MILES que POST /message (forfait actif,
            # fournisseur autorisé/configuré, quota) : en cas de refus, aucune
            # exécution n'est marquée et /mission n'est pas appelé.
            refus = self._routine_mission_refus(session, row["objective"])
            if refus is not None:
                audit.log_event(
                    "routine.run",
                    account=session,
                    target=routine_id,
                    outcome="refus",
                    detail={"raison": str(refus.get("code") or "forfait/quota")},
                )
                self._send_json(
                    403, {"ok": False, "status": "refus", **refus}
                )
                return

            def launcher(routine: dict[str, Any]) -> Any:
                self._require_miles(client)
                return client.request(
                    "POST", "/mission", {"objective": routine["objective"]}
                )[1]
        try:
            outcome = routines.run_routine(
                routine_id, now=_now(), launcher=launcher
            )
        except routines.RoutineNotFound as exc:
            audit.log_event(
                "routine.run",
                account=session,
                target=routine_id,
                outcome="absent",
            )
            self._error(404, str(exc))
            return
        except routines.RoutineError as exc:
            audit.log_event(
                "routine.run",
                account=session,
                target=routine_id,
                outcome="refus",
                detail={"raison": str(exc)},
            )
            self._error(400, str(exc))
            return
        except MilesError as exc:
            audit.log_event(
                "routine.run",
                account=session,
                target=routine_id,
                outcome="error",
            )
            self._send_json(
                exc.status,
                {"ok": False, "status": "error", "error": exc.message},
            )
            return
        except Exception:  # noqa: BLE001 - pas de détail interne au client
            audit.log_event(
                "routine.run",
                account=session,
                target=routine_id,
                outcome="error",
            )
            self._send_json(
                502,
                {
                    "ok": False,
                    "status": "error",
                    "error": "Lancement de la routine impossible.",
                },
            )
            return
        status = outcome["status"]
        audit.log_event(
            "routine.run",
            account=session,
            target=routine_id,
            outcome="ok",
            detail={"status": status},
        )
        payload: dict[str, Any] = {"ok": True, **outcome}
        if status == "launched" and "result" in outcome:
            payload["mission"] = outcome["result"]
        self._send_json(200, payload)

    # ------------------------------------------------------------- comptes
    def _post_login(self) -> None:
        data = self._read_json()
        if data is None:
            return
        username = str(data.get("username") or "").strip().lower()
        password = str(data.get("password") or "")
        ip = self.client_address[0] if self.client_address else ""
        if auth.login_locked(username, ip):
            audit.log_event("auth.login", target=username, outcome="verrouillé")
            self._send_json(429, {"error": "Trop de tentatives : réessayez dans 15 minutes."})
            return
        account = auth.authenticate(username, password)
        if account is None:
            auth.record_login_failure(username, ip)
            audit.log_event("auth.login", target=username, outcome="refus")
            self._send_json(401, {"error": "Identifiant ou mot de passe incorrect."})
            return
        auth.clear_login_failures(username, ip)
        audit.log_event("auth.login", account=account, outcome="ok")
        self._start_session(account)

    def _post_bootstrap(self) -> None:
        """Créer le premier administrateur, uniquement depuis la box."""
        if auth.list_accounts():
            self._send_json(409, {"error": "Un compte existe déjà sur cette box."})
            return
        if not self._client_is_loopback():
            self._send_json(
                403,
                {
                    "error": "Le premier compte doit être créé sur la box elle-même "
                    "(127.0.0.1)."
                },
            )
            return
        data = self._read_json()
        if data is None:
            return
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "")
        try:
            account = auth.create_account(username, password, role="admin")
        except auth.AuthError as exc:
            audit.log_event("auth.bootstrap", target=username, outcome="refus")
            self._send_json(400, {"error": str(exc)})
            return
        audit.log_event("auth.bootstrap", account=account, outcome="ok")
        self._start_session(account)

    def _start_session(self, account: dict[str, Any]) -> None:
        plans.ensure_free_subscription(account["id"])
        ip = self.client_address[0] if self.client_address else ""
        token, csrf, expires = auth.create_session(
            account["id"],
            ip=ip,
            user_agent=self.headers.get("User-Agent") or "",
        )
        secure = _env("COMPANION_SECURE_COOKIES") == "1"
        cookie = "%s=%s; HttpOnly; %s; Path=/; Max-Age=%d%s" % (
            COOKIE_NAME,
            token,
            self._cookie_attrs(),
            int(expires - _now()),
            "; Secure" if secure else "",
        )
        self._send_body(
            _json_dumps(
                {
                    "ok": True,
                    "account": account,
                    "csrf_token": csrf,
                    "expires_at": expires,
                }
            ),
            200,
            "application/json; charset=utf-8",
            extra={"Set-Cookie": cookie},
        )

    def _post_password(self, session: dict[str, Any], data: dict[str, Any]) -> None:
        current = str(data.get("current_password") or "")
        new = str(data.get("new_password") or "")
        row = store_module.get_store().query_one(
            "SELECT password_hash FROM accounts WHERE id = ?",
            (session["account_id"],),
        )
        if row is None or not auth.verify_password(current, row["password_hash"]):
            audit.log_event("account.password", account=session, outcome="refus")
            self._error(400, "Mot de passe actuel incorrect.")
            return
        try:
            auth.set_password(session["account_id"], new)
        except auth.AuthError as exc:
            self._error(400, str(exc))
            return
        audit.log_event("account.password", account=session, outcome="ok")
        self._send_json(200, {"ok": True, "reauth": True})

    def _post_account(self, data: dict[str, Any], session: dict[str, Any]) -> None:
        try:
            account = auth.create_account(
                str(data.get("username") or ""),
                str(data.get("password") or ""),
                role=str(data.get("role") or "user"),
                display_name=str(data.get("display_name") or ""),
            )
        except auth.AuthError as exc:
            self._error(400, str(exc))
            return
        audit.log_event(
            "account.create",
            account=session,
            target=account["username"],
            outcome="ok",
            detail={"role": account["role"]},
        )
        self._send_json(201, {"account": account})

    # ------------------------------------------------- jumelage local V1
    def _proxy_headers_present(self) -> bool:
        proxy_headers = (
            "Forwarded",
            "X-Forwarded-For",
            "X-Forwarded-Host",
            "X-Forwarded-Proto",
            "X-Original-Host",
        )
        return any((self.headers.get(name) or "").strip() for name in proxy_headers)

    def _client_is_local_network(self) -> bool:
        if not self.client_address:
            return False
        return pairing.is_local_client_address(str(self.client_address[0]))

    def _local_host_allowed(self, *, loopback_only: bool) -> str:
        """Retourne l'hôte normalisé autorisé, ou "" si l'en-tête Host est refusé."""
        host, normalized = _host_header_parts(self.headers.get("Host") or "")
        if not host:
            return ""
        if host in _LOCAL_PAIR_LOOPBACK_HOSTS:
            return normalized
        # Requête locale ou déjà sur la boucle locale : seuls 127.0.0.1,
        # localhost et [::1] sont admis (anti-DNS rebinding). Un client du LAN
        # peut viser la box par son IP LAN littérale explicite.
        if loopback_only or self._client_is_loopback():
            return ""
        literal = host[1:-1] if host.startswith("[") and host.endswith("]") else host
        if pairing.is_lan_address(literal):
            return normalized
        return ""

    def _local_origin_allowed(self, host: str, *, loopback_only: bool) -> bool:
        """Origin absente ou locale : boucle locale, ou même origine sur le LAN."""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        try:
            parsed = urllib.parse.urlsplit(origin)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https"):
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return False
        hostname = (parsed.hostname or "").lower()
        if not hostname:
            return False
        if hostname == "localhost" or pairing.is_loopback_address(hostname):
            return True
        if loopback_only:
            return False
        return parsed.netloc.lower() == host

    def _local_request_ok(self, *, loopback_only: bool = False) -> bool:
        """V1 : direct sur le réseau local, jamais via un tunnel ou un proxy.

        Exige un Host local explicite (127.0.0.1, localhost, [::1], ou une IP
        LAN littérale pour un client LAN) et une Origin locale ou absente.
        """
        if self._proxy_headers_present():
            return False
        if loopback_only:
            if not self._client_is_loopback():
                return False
        elif not self._client_is_local_network():
            return False
        host = self._local_host_allowed(loopback_only=loopback_only)
        if not host:
            return False
        return self._local_origin_allowed(host, loopback_only=loopback_only)

    def _request_device_token(self) -> str:
        token = self._cookie(COOKIE_DEVICE).strip()
        if token:
            return token
        header = (self.headers.get("Authorization") or "").strip()
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return ""

    def _get_local_pair_status(self) -> None:
        if not self._local_request_ok():
            self._error(403, "Jumelage local uniquement sur le réseau local de la box.")
            return
        token = self._request_device_token()
        device = pairing.resolve_paired_device(token) if token else None
        if device is None:
            self._send_json(
                401, {"paired": False, "error": "Jeton d'appareil absent ou révoqué."}
            )
            return
        identity = pairing.get_identity()
        self._send_json(
            200,
            {
                "paired": True,
                "device": device,
                "box": {"id": identity["box_id"], "name": identity["name"]},
            },
        )

    def _get_local_pair_devices(self) -> None:
        if not self._local_request_ok(loopback_only=True):
            self._error(403, "Gestion du jumelage réservée à la box elle-même.")
            return
        identity = pairing.get_identity()
        self._send_json(
            200,
            {
                "devices": pairing.list_paired_devices(),
                "box": {"id": identity["box_id"], "name": identity["name"]},
            },
        )

    def _post_local_pair_code(self) -> None:
        """Afficher un nouveau code court sur la box (boucle locale directe)."""
        if not self._local_request_ok(loopback_only=True):
            self._error(403, "Le code de jumelage s'affiche uniquement sur la box elle-même.")
            return
        challenge = pairing.local_code_manager().generate()
        identity = pairing.get_identity()
        audit.log_event("pair.local.code", target=identity.get("box_id"), outcome="ok")
        self._send_json(
            200,
            {
                "ok": True,
                "code": challenge["code"],
                "expires_at": challenge["expires_at"],
                "ttl_s": challenge["ttl_s"],
                "box": {"id": identity["box_id"], "name": identity["name"]},
            },
        )

    def _post_local_pair(self) -> None:
        """Jumeler l'appareil avec le code court affiché par la box."""
        if not self._local_request_ok():
            self._error(403, "Le jumelage local se fait uniquement sur le réseau local de la box.")
            return
        data = self._read_json()
        if data is None:
            return
        raw_code = data.get("code")
        code = "" if raw_code is None else str(raw_code).strip()
        if not code:
            audit.log_event("pair.local", outcome="refus")
            self._error(400, "Code de jumelage manquant.")
            return
        result = pairing.local_code_manager().verify(code)
        if not result.get("ok"):
            reason = str(result.get("reason") or "incorrect")
            if reason == "limited":
                audit.log_event("pair.local", outcome="limite")
                self._send_json(
                    429, {"error": "Trop de tentatives : demandez un nouveau code sur la box."}
                )
                return
            if reason == "expired":
                audit.log_event("pair.local", outcome="expire")
                self._send_json(
                    410,
                    {"error": "Code de jumelage expiré : demandez un nouveau code sur la box."},
                )
                return
            audit.log_event("pair.local", outcome="refus")
            self._error(401, "Code de jumelage incorrect ou expiré.")
            return
        user_agent = self.headers.get("User-Agent") or ""
        label = str(data.get("label") or "").strip()[:40] or _device_label(user_agent)
        ip = self.client_address[0] if self.client_address else ""
        device, device_token = pairing.create_paired_device(
            label, ip=ip, user_agent=user_agent
        )
        identity = pairing.get_identity()
        audit.log_event(
            "pair.local",
            target=label,
            outcome="ok",
            detail={"device_id": device["id"], "box": identity["box_id"]},
        )
        secure = _env("COMPANION_SECURE_COOKIES") == "1"
        cookie = "%s=%s; HttpOnly; %s; Path=/; Max-Age=%d%s" % (
            COOKIE_DEVICE,
            device_token,
            self._cookie_attrs("Lax"),
            DEVICE_TTL_S,
            "; Secure" if secure else "",
        )
        self._send_body(
            _json_dumps(
                {
                    "ok": True,
                    "token": device_token,
                    "box": {"id": identity["box_id"], "name": identity["name"]},
                    "device": device,
                }
            ),
            200,
            "application/json; charset=utf-8",
            extra={"Set-Cookie": cookie},
        )

    def _post_local_pair_revoke(self) -> None:
        """Révoquer un jeton d'appareil depuis la box, sans compte (V1)."""
        if not self._local_request_ok(loopback_only=True):
            self._error(403, "La révocation du jumelage se fait uniquement sur la box elle-même.")
            return
        data = self._read_json()
        if data is None:
            return
        device_id = str(data.get("device_id") or "").strip()
        if not device_id:
            self._error(400, "Appareil manquant.")
            return
        removed = pairing.revoke_paired_device(device_id)
        if removed is None:
            audit.log_event("device.revoke", target=device_id[:64], outcome="absent")
            self._error(404, "Appareil inconnu.")
            return
        audit.log_event("device.revoke", target=removed["label"], outcome="ok")
        self._send_json(200, {"ok": True, "removed": removed})

    # ----------------------------------------------------------- appairage
    def _post_pair(self) -> None:
        """Associer cet appareil à la box avec le jeton du QR code.

        Aucun compte n'est requis : le jeton ne prouve que la possession du
        boîtier physique. La session reste obligatoire pour toute action.
        """
        if not self._origin_ok():
            self._error(403, "Origine refusée.")
            return
        data = self._read_json()
        if data is None:
            return
        token = str(data.get("token") or "").strip()
        if not token or len(token) > 200:
            self._error(400, "Jeton d'appairage manquant.")
            return
        ip = self.client_address[0] if self.client_address else ""
        if not _pair_attempt(ip):
            audit.log_event("device.pair", target=ip, outcome="limite")
            self._send_json(429, {"error": "Trop de tentatives : réessayez dans 5 minutes."})
            return
        identity = pairing.get_identity()
        if not pairing.token_matches(token, identity):
            audit.log_event("device.pair", target=ip, outcome="refus")
            self._send_json(401, {"error": "QR code inconnu ou révoqué."})
            return
        user_agent = self.headers.get("User-Agent") or ""
        label = str(data.get("label") or "").strip()[:40] or _device_label(user_agent)
        device_id = secrets.token_hex(8)
        device_token = secrets.token_urlsafe(32)
        now = _now()
        store_module.get_store().execute(
            "INSERT INTO paired_devices "
            "(id, label, token_hash, created_at, last_seen_at, ip_hash, ua_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                device_id,
                label,
                hashlib.sha256(device_token.encode("utf-8")).hexdigest(),
                now,
                now,
                hashlib.sha256(ip.encode("utf-8")).hexdigest() if ip else "",
                hashlib.sha256(user_agent.encode("utf-8")).hexdigest(),
            ),
        )
        audit.log_event(
            "device.pair",
            target=label,
            outcome="ok",
            detail={"box": identity["box_id"]},
        )
        secure = _env("COMPANION_SECURE_COOKIES") == "1"
        cookie = "%s=%s; HttpOnly; %s; Path=/; Max-Age=%d%s" % (
            COOKIE_DEVICE,
            device_token,
            self._cookie_attrs("Lax"),
            DEVICE_TTL_S,
            "; Secure" if secure else "",
        )
        self._send_body(
            _json_dumps(
                {
                    "ok": True,
                    "box": {"id": identity["box_id"], "name": identity["name"]},
                    "device": {"id": device_id, "label": label, "paired_at": now},
                }
            ),
            200,
            "application/json; charset=utf-8",
            extra={"Set-Cookie": cookie},
        )

    # ------------------------------------------------------------ actions
    def _action_prepare(self, session: dict[str, Any], data: dict[str, Any]) -> None:
        action_id = str(data.get("action") or "").strip()
        payload = data.get("payload")
        if not isinstance(payload, dict):
            self._error(400, "Charge utile invalide.")
            return
        item = applets.get(action_id)
        if item is None:
            self._error(404, "Action inconnue.")
            return
        if item["role"] == "admin" and session["role"] != "admin":
            self._error(403, "Action réservée aux administrateurs.")
            return
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = _now()
        db = store_module.get_store()
        db.execute("DELETE FROM confirmation_tokens WHERE expires_at <= ?", (now,))
        db.execute(
            "INSERT INTO confirmation_tokens "
            "(token_hash, account_id, action_id, payload_hash, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                token_hash,
                session["account_id"],
                action_id,
                _hash_payload(payload),
                now,
                now + CONFIRM_TTL_S,
            ),
        )
        audit.log_event(
            "action.prepare",
            account=session,
            target=action_id,
            outcome="ok",
        )
        self._send_json(
            200,
            {
                "token": token,
                "expires_at": now + CONFIRM_TTL_S,
                "confirmation": item.get("confirmation") or "Confirmer cette action ?",
            },
        )

    def _action_execute(self, session: dict[str, Any], data: dict[str, Any]) -> None:
        token = str(data.get("token") or "")
        payload = data.get("payload")
        if not token or not isinstance(payload, dict):
            self._error(400, "Jeton ou charge utile manquant.")
            return
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        db = store_module.get_store()
        row = db.query_one(
            "SELECT * FROM confirmation_tokens WHERE token_hash = ?", (token_hash,)
        )
        if row is None:
            self._error(403, "Jeton de confirmation inconnu.")
            return
        if row["used_at"] is not None:
            self._error(403, "Jeton déjà utilisé.")
            return
        if row["account_id"] != session["account_id"]:
            self._error(403, "Jeton lié à un autre compte.")
            return
        if float(row["expires_at"]) <= _now():
            self._error(403, "Jeton expiré : recommencez.")
            return
        if row["payload_hash"] != _hash_payload(payload):
            self._error(403, "Charge utile différente de celle confirmée.")
            return
        db.execute(
            "UPDATE confirmation_tokens SET used_at = ? WHERE token_hash = ?",
            (_now(), token_hash),
        )
        action_id = row["action_id"]
        try:
            result = self._execute_action(action_id, payload, session)
        except (MilesError, ValueError, auth.AuthError) as exc:
            message = getattr(exc, "message", str(exc))
            audit.log_event("action.execute", account=session, target=action_id, outcome="refus", detail={"raison": message})
            status = getattr(exc, "status", 400)
            self._send_json(status, {"error": message})
            return
        audit.log_event("action.execute", account=session, target=action_id, outcome="ok")
        self._send_json(200, {"ok": True, "result": result})

    def _execute_action(
        self, action_id: str, payload: dict[str, Any], session: dict[str, Any]
    ) -> Any:
        client = get_client()
        if action_id == "mission.create":
            self._require_miles(client)
            objective = str(payload.get("objective") or "").strip()
            if not objective:
                raise ValueError("Objectif manquant.")
            return client.request("POST", "/mission", {"objective": objective[:2000]})[1]
        if action_id == "routine.run":
            routine_id = str(payload.get("routine_id") or "")
            row = routines.get(routine_id)
            if row is None or not row["enabled"]:
                raise ValueError("Routine inconnue ou désactivée.")
            if not self._routine_allowed(session, row):
                raise MilesError(
                    "Action réservée au créateur de la routine ou à un administrateur.",
                    403,
                )
            self._require_miles(client)
            refus = self._routine_mission_refus(session, row["objective"])
            if refus is not None:
                raise MilesError(
                    str(refus.get("error") or "Forfait ou quota insuffisant."),
                    403,
                )
            result = client.request("POST", "/mission", {"objective": row["objective"]})[1]
            routines.mark_run(routine_id, _now())
            return result
        if action_id == "mission.answer":
            self._require_miles(client)
            mission_id = self._valid_mission_id(payload)
            answer = str(payload.get("answer") or "").strip()
            if not answer:
                raise ValueError("Réponse vide.")
            return client.request(
                "POST", "/mission/%s/answer" % mission_id, {"answer": answer[:4000]}
            )[1]
        if action_id == "mission.authorize":
            self._require_miles(client)
            mission_id = self._valid_mission_id(payload)
            approval = str(payload.get("approval_token") or "")
            if not approval:
                raise ValueError("Jeton d'approbation manquant (rechargez la mission).")
            return client.request(
                "POST",
                "/mission/%s/authorize" % mission_id,
                {"approval_token": approval, "approved": bool(payload.get("approved"))},
            )[1]
        if action_id == "mission.cancel":
            self._require_miles(client)
            mission_id = self._valid_mission_id(payload)
            return client.request("POST", "/mission/%s/cancel" % mission_id, {})[1]
        if action_id == "provider.activate":
            return providers.activate(str(payload.get("provider") or ""))
        if action_id == "provider.test":
            return providers.test(str(payload.get("provider") or ""))
        raise ValueError("Action non implémentée.")

    @staticmethod
    def _valid_mission_id(payload: dict[str, Any]) -> str:
        mission_id = str(payload.get("mission_id") or "")
        if not re.match(r"^[A-Za-z0-9_-]{1,80}$", mission_id):
            raise ValueError("Identifiant de mission invalide.")
        return mission_id

    @staticmethod
    def _require_miles(client: MilesClient) -> None:
        if not client.available:
            raise MilesError("MILES non configuré sur la box.", 503)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _lan_allowed() -> bool:
    """Ouverture LAN : conditions explicites, jamais par accident.

    L'audit indépendant n'a pas encore eu lieu (DEC-019) : le mode LAN reste
    donc refusé même si les variables sont présentes, sauf preuve explicite
    `COMPANION_LAN_AUDITED=1`.

    `COMPANION_LAN_HOST=0.0.0.0` est accepté : c'est la seule valeur qui
    survit à un bail DHCP changeant (la box n'a pas d'IP fixe). L'écoute
    reste conditionnée aux deux autres drapeaux.
    """
    if _env("COMPANION_ALLOW_LAN") != "1":
        return False
    if _env("COMPANION_LAN_AUDITED") != "1":
        return False
    host = _env("COMPANION_LAN_HOST")
    if host in ("0.0.0.0", "::"):
        return True
    return _is_private_host(host)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Site local Miles Companion")
    parser.add_argument("--host", default=os.environ.get("COMPANION_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("COMPANION_PORT", PORT_DEFAULT)))
    parser.add_argument("--lan", action="store_true", help="écoute LAN (audit B exigé)")
    args = parser.parse_args(argv)

    host = args.host
    if args.lan:
        if not _lan_allowed():
            print(
                "Refus : l'écoute LAN exige COMPANION_ALLOW_LAN=1, "
                "COMPANION_LAN_HOST=<adresse privée> et COMPANION_LAN_AUDITED=1 "
                "(audit indépendant). Le défaut reste 127.0.0.1.",
                file=sys.stderr,
            )
            return 2
        host = _env("COMPANION_LAN_HOST")
    elif not _is_loopback(host):
        print("Refus : Miles Companion n'ecoute que sur 127.0.0.1 (ou --lan audite).", file=sys.stderr)
        return 2

    with Server((host, args.port), Handler) as httpd:
        client = get_client()
        print(
            "[companion] http://%s:%d · MILES %s · jeton MILES %s"
            % (host, args.port, miles_url(), "configuré" if client.available else "absent"),
            flush=True,
        )
        qr_host = pairing.detect_lan_host() if _is_loopback(host) else host
        for line in pairing.startup_lines(qr_host, args.port):
            print(line, flush=True)
        if not store_module.get_store().query_one("SELECT 1 FROM accounts LIMIT 1"):
            print(
                "[companion] aucun compte : créez le premier administrateur avec\n"
                "  python -m app.interface.companion.auth add <identifiant> --role admin",
                flush=True,
            )
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n[companion] arret demande", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
