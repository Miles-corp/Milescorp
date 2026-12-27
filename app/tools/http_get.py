"""Outil MILES de lecture HTTP(S) bornée (``action_http_get``).

Première brique des outils web : lecture **strictement contrôlée** d'une URL
publique, sans navigateur ni exécution de HTML/JavaScript.

Contrôles appliqués :

- schéma ``http`` ou ``https`` uniquement ; HTTPS obligatoire hors boucle
  locale ; ``http://127.0.0.1`` / ``http://localhost`` n'est accepté que si
  l'option de test explicite ``allow_insecure_loopback`` ou
  ``MILES_HTTP_GET_ALLOW_INSECURE_LOOPBACK=1`` est activée **et** l'hôte est
  dans la liste blanche explicite ;
- aucun identifiant dans l'URL (``user:pass@``), aucun fragment, caractères
  ASCII imprimables uniquement ;
- ports bornés : 443 pour HTTPS public (80/443 seulement), ports libres
  uniquement sur la boucle locale ;
- résolution DNS obligatoire (:func:`socket.getaddrinfo`) et refus de toute
  adresse privée, boucle locale, lien-local, réservée, multicast, non
  spécifiée ou non globale — sauf hôte présent dans l'allowlist explicite de
  test (``MILES_HTTP_GET_ALLOWED_HOSTS`` ou paramètre ``allowed_hosts``) ;
- **épinglage DNS** : l'hôte est résolu une seule fois, l'adresse publique
  validée est retenue et la connexion TCP est ouverte directement vers cette
  IP littérale. L'en-tête ``Host`` conserve le nom d'hôte d'origine et la
  validation TLS/SNI porte sur ce nom d'origine : une ré-résolution DNS
  hostile (rebinding) ne peut pas détourner la connexion ;
- GET uniquement, aucun cookie ni en-tête d'authentification transféré ;
- redirections automatiques désactivées : toute réponse 3xx est refusée ;
- délai **global** (1 à 30 s, échéance murale depuis le début de l'appel :
  résolution DNS bornée par thread, connexion, TLS, envoi et lecture) et
  lecture en flux bornée (1 Kio à 256 Kio), troncature propre avec marqueur ;
- réponse retournée en texte brut (UTF-8 avec remplacement), expurgée des
  motifs de secrets par :func:`app.utilities.redaction.sanitize_text`, avec
  garantie que la taille finale encodée reste ``<= max_bytes`` ;
- erreurs **publiques fixes** : jamais le corps de réponse, l'en-tête
  ``Location``, l'exception brute ni un secret ; aucune exception brute n'est
  chaînée (``raise ... from None``).

Le handler est une fonction de niveau module (picklable) car le moteur
d'outils l'exécute dans un sous-processus.
"""

from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass
from typing import Iterable

from app.utilities.redaction import sanitize_text

#: Taille maximale lue par défaut (octets).
DEFAULT_MAX_BYTES = 16 * 1024

#: Taille minimale acceptée (octets).
MIN_MAX_BYTES = 1024

#: Taille maximale absolue lue (octets), plafond de sécurité.
HARD_MAX_BYTES = 256 * 1024

#: Délai par défaut (secondes).
DEFAULT_TIMEOUT = 10

#: Bornes du délai réseau (secondes).
MIN_TIMEOUT = 1
MAX_TIMEOUT = 30

#: Longueur maximale d'une URL acceptée (caractères).
MAX_URL_LENGTH = 2048

#: Variable d'environnement : allowlist d'hôtes de test (séparés par virgules).
ALLOWED_HOSTS_ENV = "MILES_HTTP_GET_ALLOWED_HOSTS"

#: Variable d'environnement : autorise HTTP en clair sur la boucle locale
#: (uniquement en test, conjointement à l'allowlist d'hôtes).
ALLOW_INSECURE_LOOPBACK_ENV = "MILES_HTTP_GET_ALLOW_INSECURE_LOOPBACK"

_LOCAL_HOSTNAMES = ("localhost", "localhost.localdomain")
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal")
_READ_CHUNK = 8192
_USER_AGENT = "MILES/1.0"
_MARQUEUR_TRONCATURE = "\n…[tronqué]"
_ACCEPT = "text/plain, text/html;q=0.9, */*;q=0.1"


class HttpGetError(RuntimeError):
    """Erreur publique de l'outil HTTP GET (message fixe, sans détail brut)."""


@dataclass(frozen=True)
class _Cible:
    """Cible validée et épinglée : hôte d'origine + IP résolue retenue."""

    url: str
    scheme: str
    hote: str
    port: int
    chemin: str
    ip_pin: str
    famille: int


def _normaliser_hotes(allowed_hosts: Iterable[str] | str | None) -> tuple[str, ...]:
    """Normaliser une allowlist d'hôtes (ou lire la variable d'environnement)."""
    if allowed_hosts is None:
        allowed_hosts = os.environ.get(ALLOWED_HOSTS_ENV, "")
    if isinstance(allowed_hosts, str):
        brut = allowed_hosts.split(",")
    else:
        brut = list(allowed_hosts)
    hotes: list[str] = []
    for item in brut:
        hote = str(item or "").strip().lower().rstrip(".")
        if hote and hote not in hotes:
            hotes.append(hote)
    return tuple(hotes)


def _hote_autorise(hote: str, hotes_autorises: tuple[str, ...]) -> bool:
    """Indiquer si un hôte figure dans l'allowlist (suffixe ``*.`` accepté)."""
    for entree in hotes_autorises:
        if entree == hote:
            return True
        if entree.startswith("*."):
            suffixe = entree[1:]
            if hote.endswith(suffixe) and hote != suffixe[1:]:
                return True
    return False


def _option_vrai(valeur: object) -> bool:
    return str(valeur or "").strip().lower() in ("1", "true", "yes", "on")


def _insecure_loopback_autorise(allow_insecure_loopback: bool | None) -> bool:
    if allow_insecure_loopback is None:
        return _option_vrai(os.environ.get(ALLOW_INSECURE_LOOPBACK_ENV, ""))
    return allow_insecure_loopback is True


def _adresse_interdite(
    adresse: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    return (
        adresse.is_private
        or adresse.is_loopback
        or adresse.is_link_local
        or adresse.is_multicast
        or adresse.is_unspecified
        or adresse.is_reserved
        or not adresse.is_global
    )


def _hote_local(hote: str) -> bool:
    return hote in _LOCAL_HOSTNAMES or any(
        hote.endswith(suffixe) for suffixe in _LOCAL_SUFFIXES
    )


def _hote_boucle_locale(hote: str) -> bool:
    if hote in _LOCAL_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(hote).is_loopback
    except ValueError:
        return False


def _valider_max_bytes(max_bytes: int) -> int:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
        raise HttpGetError("Taille demandée invalide.")
    if max_bytes < MIN_MAX_BYTES or max_bytes > HARD_MAX_BYTES:
        raise HttpGetError(
            f"Taille demandée hors limites ({MIN_MAX_BYTES} à "
            f"{HARD_MAX_BYTES} octets)."
        )
    return max_bytes


def _valider_timeout(timeout: int) -> int:
    if isinstance(timeout, bool) or not isinstance(timeout, int):
        raise HttpGetError("Délai demandé invalide.")
    if timeout < MIN_TIMEOUT or timeout > MAX_TIMEOUT:
        raise HttpGetError(
            f"Délai demandé hors limites ({MIN_TIMEOUT} à {MAX_TIMEOUT} secondes)."
        )
    return timeout


def _temps_restant(deadline: float) -> float:
    """Retourner le temps restant avant l'échéance murale, ou lever TimeoutError."""
    restant = deadline - time.monotonic()
    if restant <= 0:
        raise TimeoutError("délai global dépassé")
    return restant


def _resoudre_et_controler_hote(
    hote: str,
    port: int,
    *,
    hote_autorise: bool,
    deadline: float,
) -> tuple[int, str]:
    """Résoudre l'hôte une seule fois (borné), valider et retourner l'IP épinglée.

    Toutes les adresses retournées doivent être publiques (sauf allowlist
    explicite de test). L'adresse retenue est une IP littérale validée, ce qui
    empêche toute ré-résolution DNS entre le contrôle et la connexion.
    """
    resultat: dict[str, object] = {}

    def _resoudre() -> None:
        try:
            resultat["infos"] = socket.getaddrinfo(
                hote, port, type=socket.SOCK_STREAM
            )
        except Exception as exc:  # noqa: BLE001 — erreur traduite en message fixe
            resultat["erreur"] = exc

    fil = threading.Thread(
        target=_resoudre, name="miles-http-get-dns", daemon=True
    )
    fil.start()
    try:
        restant = _temps_restant(deadline)
    except TimeoutError:
        raise HttpGetError("Délai d'attente dépassé.") from None
    fil.join(restant)
    if fil.is_alive():
        raise HttpGetError("Délai d'attente dépassé.") from None
    if "erreur" in resultat:
        raise HttpGetError("URL refusée : hôte impossible à résoudre.") from None
    infos = resultat.get("infos")
    if not infos:
        raise HttpGetError("URL refusée : hôte impossible à résoudre.") from None

    candidats: list[tuple[int, str]] = []
    for info in infos:  # type: ignore[union-attr]
        try:
            brut = str(info[4][0])
        except (IndexError, TypeError, ValueError):
            raise HttpGetError(
                "URL refusée : adresse résolue invalide."
            ) from None
        if brut.lower().startswith("::ffff:"):
            brut = brut[7:]
        brut = brut.split("%", 1)[0]
        try:
            adresse = ipaddress.ip_address(brut)
        except ValueError:
            raise HttpGetError(
                "URL refusée : adresse résolue invalide."
            ) from None
        if _adresse_interdite(adresse) and not hote_autorise:
            raise HttpGetError(
                "URL refusée : adresse privée ou non publique interdite."
            ) from None
        famille = socket.AF_INET if adresse.version == 4 else socket.AF_INET6
        candidats.append((famille, str(adresse)))

    # Préférer IPv4 (plus robuste sur les hôtes sans route IPv6), sinon la
    # première adresse validée. L'IP choisie ici est celle qui sera contactée.
    for famille, ip in candidats:
        if famille == socket.AF_INET:
            return famille, ip
    return candidats[0]


def _valider_url(
    url: str,
    *,
    hotes_autorises: tuple[str, ...],
    insecure_loopback: bool,
    deadline: float,
) -> _Cible:
    """Valider une URL, résoudre/contrôler l'hôte et retourner la cible épinglée."""
    if not isinstance(url, str):
        raise HttpGetError("URL refusée : format invalide.")
    cible = url.strip()
    if not cible or len(cible) > MAX_URL_LENGTH:
        raise HttpGetError("URL refusée : format invalide.")
    if any(
        not ch.isprintable() or ch.isspace() or ord(ch) > 127 or ch == "\\"
        for ch in cible
    ):
        raise HttpGetError("URL refusée : caractères interdits.")
    try:
        split = urllib.parse.urlsplit(cible)
    except ValueError:
        raise HttpGetError("URL refusée : format invalide.") from None
    scheme = split.scheme.lower()
    if scheme not in ("http", "https"):
        raise HttpGetError("URL refusée : seuls http et https sont autorisés.")
    if split.username is not None or split.password is not None or "@" in split.netloc:
        raise HttpGetError("URL refusée : identifiants interdits dans l'URL.")
    if split.fragment or "#" in cible:
        raise HttpGetError("URL refusée : fragment interdit.")
    try:
        hote = (split.hostname or "").strip().lower().rstrip(".")
    except ValueError:
        raise HttpGetError("URL refusée : hôte absent ou invalide.") from None
    if not hote or "%" in hote:
        raise HttpGetError("URL refusée : hôte absent ou invalide.")
    try:
        port = split.port
    except ValueError:
        raise HttpGetError("URL refusée : port invalide.") from None
    if port is None:
        port = 443 if scheme == "https" else 80
    if port < 1 or port > 65535:
        raise HttpGetError("URL refusée : port invalide.")
    boucle_locale = _hote_boucle_locale(hote)
    if not boucle_locale and port != (443 if scheme == "https" else 80):
        raise HttpGetError("URL refusée : port interdit.")
    if scheme == "http":
        if not boucle_locale:
            raise HttpGetError("URL refusée : HTTPS obligatoire.")
        if not insecure_loopback:
            raise HttpGetError(
                "URL refusée : HTTP en clair interdit sur la boucle locale."
            )
    hote_autorise = _hote_autorise(hote, hotes_autorises)
    if hotes_autorises and not hote_autorise:
        raise HttpGetError("URL refusée : hôte hors de la liste autorisée.")
    try:
        adresse = ipaddress.ip_address(hote)
    except ValueError:
        adresse = None
    if adresse is not None:
        if _adresse_interdite(adresse) and not hote_autorise:
            raise HttpGetError(
                "URL refusée : adresse privée ou non publique interdite."
            )
        ip_pin = str(adresse)
        famille = socket.AF_INET if adresse.version == 4 else socket.AF_INET6
    else:
        if _hote_local(hote) and not hote_autorise:
            raise HttpGetError("URL refusée : hôte local interdit.")
        famille, ip_pin = _resoudre_et_controler_hote(
            hote, port, hote_autorise=hote_autorise, deadline=deadline
        )
    chemin = split.path or "/"
    if split.query:
        chemin = f"{chemin}?{split.query}"
    return _Cible(
        url=cible,
        scheme=scheme,
        hote=hote,
        port=port,
        chemin=chemin,
        ip_pin=ip_pin,
        famille=famille,
    )


def _creer_contexte_ssl() -> ssl.SSLContext:
    """Contexte TLS par défaut : certificat et nom d'hôte vérifiés."""
    contexte = ssl.create_default_context()
    contexte.check_hostname = True
    contexte.verify_mode = ssl.CERT_REQUIRED
    return contexte


class _ConnexionEpingleeMixin:
    """Connexion TCP vers l'IP épinglée uniquement (jamais de DNS implicite)."""

    _deadline: float
    _ip_pin: str
    _famille: int

    def _configurer_epinglage(
        self, *, ip_pin: str, famille: int, deadline: float
    ) -> None:
        self._ip_pin = ip_pin
        self._famille = famille
        self._deadline = deadline

    def _regler_delai_socket(self) -> None:
        if self.sock is not None:
            self.sock.settimeout(_temps_restant(self._deadline))

    def _ouvrir_socket(self) -> socket.socket:
        restant = _temps_restant(self._deadline)
        sock = socket.socket(self._famille, socket.SOCK_STREAM)
        try:
            sock.settimeout(restant)
            if self._famille == socket.AF_INET:
                adresse: tuple = (self._ip_pin, self.port)
            else:
                adresse = (self._ip_pin, self.port, 0, 0)
            sock.connect(adresse)
        except BaseException:
            try:
                sock.close()
            except Exception:  # noqa: BLE001 — fermeture best-effort
                pass
            raise
        return sock

    def send(self, data):  # type: ignore[no-untyped-def]
        if self.sock is None and getattr(self, "auto_open", True):
            self.connect()
        self._regler_delai_socket()
        return super().send(data)  # type: ignore[misc]


class _ConnexionHTTP(_ConnexionEpingleeMixin, http.client.HTTPConnection):
    """HTTP en clair connecté à l'IP validée, en-tête Host d'origine conservé."""

    def __init__(
        self,
        hote: str,
        port: int,
        *,
        ip_pin: str,
        famille: int,
        deadline: float,
    ) -> None:
        super().__init__(
            hote, port, timeout=_temps_restant(deadline)
        )
        self._configurer_epinglage(
            ip_pin=ip_pin, famille=famille, deadline=deadline
        )

    def connect(self) -> None:
        self.sock = self._ouvrir_socket()
        self._regler_delai_socket()


class _ConnexionHTTPS(_ConnexionEpingleeMixin, http.client.HTTPSConnection):
    """HTTPS connecté à l'IP validée, SNI et vérification TLS sur l'hôte d'origine."""

    def __init__(
        self,
        hote: str,
        port: int,
        *,
        ip_pin: str,
        famille: int,
        deadline: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(
            hote, port, timeout=_temps_restant(deadline), context=context
        )
        self._configurer_epinglage(
            ip_pin=ip_pin, famille=famille, deadline=deadline
        )

    def connect(self) -> None:
        sock = self._ouvrir_socket()
        try:
            sock.settimeout(_temps_restant(self._deadline))
            self.sock = self._context.wrap_socket(
                sock, server_hostname=self.host
            )
        except BaseException:
            try:
                sock.close()
            except Exception:  # noqa: BLE001 — fermeture best-effort
                pass
            raise
        self._regler_delai_socket()


def _ouvrir_connexion(
    cible: _Cible, deadline: float
) -> _ConnexionHTTP | _ConnexionHTTPS:
    """Créer la connexion épinglée vers l'IP validée de la cible."""
    if cible.scheme == "https":
        return _ConnexionHTTPS(
            cible.hote,
            cible.port,
            ip_pin=cible.ip_pin,
            famille=cible.famille,
            deadline=deadline,
            context=_creer_contexte_ssl(),
        )
    return _ConnexionHTTP(
        cible.hote,
        cible.port,
        ip_pin=cible.ip_pin,
        famille=cible.famille,
        deadline=deadline,
    )


def _entetes_requete() -> dict[str, str]:
    return {
        "User-Agent": _USER_AGENT,
        "Accept": _ACCEPT,
        "Accept-Encoding": "identity",
    }


def _regler_delai_connexion(connexion, deadline: float) -> None:
    """Réappliquer le délai restant à la connexion (ou à son socket)."""
    if connexion is None:
        return
    regler = getattr(connexion, "_regler_delai_socket", None)
    if callable(regler):
        regler()
        return
    sock = getattr(connexion, "sock", None)
    if sock is not None and hasattr(sock, "settimeout"):
        sock.settimeout(_temps_restant(deadline))


def _couper_utf8(texte: str, max_octets: int) -> str:
    """Tronquer un texte pour que sa forme UTF-8 tienne dans ``max_octets``."""
    if max_octets <= 0:
        return ""
    encode = texte.encode("utf-8")
    if len(encode) <= max_octets:
        return texte
    return encode[:max_octets].decode("utf-8", errors="ignore")


def _lire_corps_borne(
    response,
    limite: int,
    deadline: float,
    connexion=None,
) -> str:
    """Lire au plus ``limite`` octets, décoder, expurger et garantir la borne."""
    morceaux: list[bytes] = []
    restant = limite + 1
    while restant > 0:
        _temps_restant(deadline)
        _regler_delai_connexion(connexion, deadline)
        bloc = response.read(min(_READ_CHUNK, restant))
        if not bloc:
            break
        if not isinstance(bloc, (bytes, bytearray)):
            raise HttpGetError("Réponse invalide.")
        morceaux.append(bytes(bloc))
        restant -= len(bloc)
    _temps_restant(deadline)
    brut = b"".join(morceaux)
    tronque = len(brut) > limite
    if tronque:
        brut = brut[:limite]
    texte = brut.decode("utf-8", errors="replace")
    if tronque:
        # Retire un éventuel caractère multi-octets coupé à la frontière.
        texte = texte.rstrip("\ufffd")
    # Expurgation AVANT le calcul de taille final : le remplacement d'un
    # secret par « [REDACTED] » peut agrandir le texte.
    texte = sanitize_text(texte)
    if not tronque and len(texte.encode("utf-8")) > limite:
        tronque = True
    if tronque:
        marqueur = _MARQUEUR_TRONCATURE
        marge = limite - len(marqueur.encode("utf-8"))
        if marge > 0:
            texte = _couper_utf8(texte, marge).rstrip() + marqueur
        else:
            texte = _couper_utf8(texte, limite)
    # Ceinture de sécurité : la taille finale encodée ne dépasse jamais la borne.
    if len(texte.encode("utf-8")) > limite:
        texte = _couper_utf8(texte, limite)
    return texte


def action_http_get(
    url: str,
    max_bytes: int = DEFAULT_MAX_BYTES,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    allowed_hosts: Iterable[str] | str | None = None,
    allow_insecure_loopback: bool | None = None,
) -> str:
    """Lire de façon bornée le contenu texte d'une URL publique (GET seul).

    Args:
        url: URL publique ``https`` (ou ``http`` sur boucle locale avec
            option explicite de test).
        max_bytes: taille maximale lue en octets (1 Kio à 256 Kio).
        timeout: délai maximal en secondes (1 à 30).
        allowed_hosts: allowlist explicite de test (remplace
            ``MILES_HTTP_GET_ALLOWED_HOSTS`` si fournie).
        allow_insecure_loopback: autorisation explicite de test pour HTTP en
            clair sur la boucle locale (remplace
            ``MILES_HTTP_GET_ALLOW_INSECURE_LOOPBACK`` si fournie).

    Returns:
        Le contenu texte borné (``<= max_bytes`` octets en UTF-8), expurgé
        des secrets, ou un marqueur de troncature ``…[tronqué]``.

    Raises:
        HttpGetError: refus ou erreur réseau avec un message public fixe,
            sans exception brute chaînée (``__cause__ is None``).
    """
    limite = _valider_max_bytes(max_bytes)
    delai = _valider_timeout(timeout)
    deadline = time.monotonic() + delai
    hotes_autorises = _normaliser_hotes(allowed_hosts)
    insecure_loopback = _insecure_loopback_autorise(allow_insecure_loopback)
    cible = _valider_url(
        url,
        hotes_autorises=hotes_autorises,
        insecure_loopback=insecure_loopback,
        deadline=deadline,
    )
    connexion = None
    reponse = None
    try:
        try:
            connexion = _ouvrir_connexion(cible, deadline)
            _regler_delai_connexion(connexion, deadline)
            connexion.request("GET", cible.chemin, headers=_entetes_requete())
            _regler_delai_connexion(connexion, deadline)
            reponse = connexion.getresponse()
            statut = getattr(reponse, "status", None)
            if statut is None:
                getcode = getattr(reponse, "getcode", None)
                statut = getcode() if callable(getcode) else 200
            if isinstance(statut, int):
                if 300 <= statut < 400:
                    raise HttpGetError(f"Redirection refusée (HTTP {statut}).")
                if not (200 <= statut < 300):
                    raise HttpGetError(f"Réponse HTTP refusée (HTTP {statut}).")
            return _lire_corps_borne(reponse, limite, deadline, connexion)
        finally:
            if reponse is not None:
                fermer = getattr(reponse, "close", None)
                if callable(fermer):
                    try:
                        fermer()
                    except Exception:  # noqa: BLE001 — fermeture best-effort
                        pass
            if connexion is not None:
                try:
                    connexion.close()
                except Exception:  # noqa: BLE001 — fermeture best-effort
                    pass
    except HttpGetError:
        raise
    except urllib.error.HTTPError as exc:
        code = exc.code if isinstance(exc.code, int) else 0
        try:
            exc.close()
        except Exception:  # noqa: BLE001 — fermeture best-effort
            pass
        if 300 <= code < 400:
            raise HttpGetError(f"Redirection refusée (HTTP {code}).") from None
        raise HttpGetError(f"Réponse HTTP refusée (HTTP {code}).") from None
    except (TimeoutError, socket.timeout):
        raise HttpGetError("Délai d'attente dépassé.") from None
    except urllib.error.URLError as exc:
        raison = getattr(exc, "reason", None)
        if isinstance(raison, (TimeoutError, socket.timeout)):
            raise HttpGetError("Délai d'attente dépassé.") from None
        raise HttpGetError("Impossible de joindre le serveur.") from None
    except (http.client.HTTPException, OSError, ssl.SSLError, ValueError):
        raise HttpGetError("Impossible de joindre le serveur.") from None


__all__ = [
    "ALLOWED_HOSTS_ENV",
    "ALLOW_INSECURE_LOOPBACK_ENV",
    "DEFAULT_MAX_BYTES",
    "DEFAULT_TIMEOUT",
    "HARD_MAX_BYTES",
    "MAX_TIMEOUT",
    "MAX_URL_LENGTH",
    "MIN_MAX_BYTES",
    "MIN_TIMEOUT",
    "HttpGetError",
    "action_http_get",
]
