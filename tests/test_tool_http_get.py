"""Tests de l'outil contrôlé action_http_get (priorité B — outils web).

Aucun réseau réel : la résolution DNS et la connexion HTTP sont simulés
(avec, pour l'épinglage DNS, une vraie ``_ConnexionHTTP``/``_ConnexionHTTPS``
au-dessus d'un socket factice).
Couvre :
- validation d'URL (schémas, HTTPS, identifiants, fragment, ports) ;
- résolution DNS obligatoire et refus des adresses privées/locales/non
  globales, sauf allowlist explicite de test ;
- épinglage DNS (TOCTOU / rebinding) : une seule résolution, connexion vers
  l'IP publique validée, Host et SNI/TLS sur le nom d'hôte d'origine ;
- HTTP en clair sur boucle locale uniquement avec option explicite ;
- GET seul, sans cookie ni authentification, redirections 3xx refusées ;
- délai global (borne de getaddrinfo incluse) et erreur publique fixe ;
- lecture en flux bornée, troncature propre APRÈS expurgation des secrets,
  taille finale UTF-8 toujours <= max_bytes ;
- erreurs publiques fixes sans corps ni exception brute ni ``__cause__`` ;
- permissions (`reseau_lecture`), confirmation, grants et audit ;
- limite documentée : la politique par sous-chaîne (policy.py) refuse les
  URLs dont le chemin contient « run », « script » ou « token ».
"""

from __future__ import annotations

import http.client
import io
import json
import os
import socket
import ssl
import time
import unittest
import urllib.error
import urllib.request
from contextlib import contextmanager
from unittest import mock

from app.tools import http_get
from app.tools.builtin import (
    KNOWN_PERMISSIONS,
    READ_ONLY_TOOLS,
    build_default_registry,
)
from app.tools.grants import GrantRegistry
from app.tools.http_get import (
    ALLOWED_HOSTS_ENV,
    ALLOW_INSECURE_LOOPBACK_ENV,
    HARD_MAX_BYTES,
    MAX_TIMEOUT,
    MIN_MAX_BYTES,
    MIN_TIMEOUT,
    HttpGetError,
    action_http_get,
)
from app.tools.service import ToolService


def _addrinfo(ip: str, port: int = 443) -> list[tuple]:
    """Fabriquer une réponse getaddrinfo minimale pour une adresse IP."""
    if ":" in ip:
        return [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                6,
                "",
                (ip, port, 0, 0),
            )
        ]
    return [
        (
            socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            (ip, port),
        )
    ]


class _FakeResponse:
    """Réponse HTTP simulée (lecture en flux, fermeture par context manager)."""

    def __init__(self, body: bytes = b"", status: int = 200) -> None:
        self._body = bytes(body)
        self.status = status
        self.closed = False

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = len(self._body)
        chunk = self._body[:size]
        self._body = self._body[size:]
        return chunk

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args: object) -> bool:
        self.closed = True
        return False


class _FakeConnexion:
    """Connexion HTTP simulée : enregistre la requête, le délai et la cible."""

    def __init__(
        self,
        response: _FakeResponse | None = None,
        exc: BaseException | None = None,
    ) -> None:
        self.response = response
        self.exc = exc
        self.request_method: str | None = None
        self.request_url: str | None = None
        self.request_headers: dict[str, str] = {}
        self.deadline: float | None = None
        self.cible = None
        self.sock = None
        self.calls = 0
        self.closed = False

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.request_method = method
        self.request_url = url
        self.request_headers = dict(headers or {})
        if self.exc is not None:
            raise self.exc

    def getresponse(self):
        assert self.response is not None
        return self.response

    def close(self) -> None:
        self.closed = True


@contextmanager
def _reseau_simule(
    *,
    ip: str = "93.184.216.34",
    body: bytes = b"contenu",
    status: int = 200,
    exc: BaseException | None = None,
    response: _FakeResponse | None = None,
):
    """Simuler la résolution DNS et l'ouverture de connexion (aucun réseau)."""
    reponse = response
    if reponse is None and exc is None:
        reponse = _FakeResponse(body, status)
    connexion = _FakeConnexion(reponse, exc)

    def fabrique(cible, deadline):
        connexion.cible = cible
        connexion.deadline = deadline
        connexion.calls += 1
        return connexion

    with mock.patch.object(
        http_get.socket, "getaddrinfo", return_value=_addrinfo(ip)
    ) as dns:
        with mock.patch.object(
            http_get, "_ouvrir_connexion", side_effect=fabrique
        ):
            yield connexion, dns


def _reponse_http(corps: bytes, status: int = 200) -> bytes:
    """Construire une réponse HTTP/1.1 brute pour un socket factice."""
    raison = "OK" if status == 200 else "Found"
    entetes = (
        f"HTTP/1.1 {status} {raison}\r\n"
        f"Content-Length: {len(corps)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("ascii")
    return entetes + corps


class _FakeSocketHTTP:
    """Socket TCP factice minimal pour exercer la vraie ConnexionHTTP(S)."""

    def __init__(self, reponse_brute: bytes, journal: dict) -> None:
        self._reponse_brute = reponse_brute
        self._journal = journal
        self.timeouts: list[float] = []
        self.closed = False

    def settimeout(self, valeur: float) -> None:
        self.timeouts.append(valeur)
        self._journal["timeouts"].append(valeur)

    def connect(self, adresse) -> None:
        self._journal["connect"].append(adresse)

    def sendall(self, data: bytes) -> None:
        self._journal["envoyes"].append(bytes(data))

    def makefile(self, mode: str = "rb"):
        return io.BytesIO(self._reponse_brute)

    def close(self) -> None:
        self.closed = True


class _FakeContexteSSL:
    """Contexte TLS factice qui enregistre le server_hostname (SNI) reçu."""

    def __init__(self) -> None:
        self.server_hostnames: list[str | None] = []
        self.check_hostname = True
        self.verify_mode = ssl.CERT_REQUIRED

    def wrap_socket(self, sock, server_hostname=None):
        self.server_hostnames.append(server_hostname)
        return sock


class _HttpGetTestBase(unittest.TestCase):
    """Base : neutralise les variables d'environnement d'allowlist de test."""

    def setUp(self) -> None:
        patcher = mock.patch.dict("os.environ", {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in (ALLOWED_HOSTS_ENV, ALLOW_INSECURE_LOOPBACK_ENV):
            os.environ.pop(name, None)


class TestValidationUrl(_HttpGetTestBase):
    """Validation stricte de l'URL avant toute résolution ou requête."""

    def test_schemas_non_http_refuses(self) -> None:
        for url in (
            "ftp://exemple.test/page",
            "file:///etc/passwd",
            "data:text/plain,bonjour",
            "javascript:alert(1)",
            "",
            "   ",
        ):
            with self.subTest(url=url):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError) as ctx:
                        action_http_get(url)
                self.assertNotIn("passwd", str(ctx.exception))
                self.assertIsNone(ctx.exception.__cause__)

    def test_identifiants_dans_url_refuses(self) -> None:
        for url in (
            "https://user:pass@exemple.test/page",
            "https://user@exemple.test/page",
        ):
            with self.subTest(url=url):
                with self.assertRaises(HttpGetError) as ctx:
                    action_http_get(url)
                message = str(ctx.exception)
                self.assertIn("identifiants interdits", message)
                self.assertNotIn("user", message)
                self.assertNotIn("pass", message)

    def test_http_hors_boucle_locale_refuse_meme_avec_option(self) -> None:
        for kwargs in (
            {},
            {"allowed_hosts": ("exemple.test",)},
            {"allow_insecure_loopback": True},
        ):
            with self.subTest(kwargs=kwargs):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError) as ctx:
                        action_http_get("http://exemple.test/page", **kwargs)
                self.assertIn("HTTPS obligatoire", str(ctx.exception))

    def test_http_boucle_locale_exige_option_explicite_et_allowlist(self) -> None:
        for kwargs in (
            {},
            {"allowed_hosts": ("127.0.0.1",)},
            {"allow_insecure_loopback": True},
        ):
            with self.subTest(kwargs=kwargs):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError):
                        action_http_get("http://localhost:8080/page", **kwargs)

    def test_http_boucle_locale_autorise_en_test_explicite(self) -> None:
        connexion = _FakeConnexion(_FakeResponse(b"boucle locale"))
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            return_value=_addrinfo("127.0.0.1", 8080),
        ) as dns:
            with mock.patch.object(
                http_get, "_ouvrir_connexion", return_value=connexion
            ):
                resultat = action_http_get(
                    "http://localhost:8080/page",
                    allowed_hosts=("localhost",),
                    allow_insecure_loopback=True,
                )
        self.assertEqual(resultat, "boucle locale")
        dns.assert_called_once_with(
            "localhost", 8080, type=socket.SOCK_STREAM
        )
        self.assertEqual(connexion.request_url, "/page")

    def test_http_boucle_locale_autorise_par_environnement(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                ALLOWED_HOSTS_ENV: "localhost",
                ALLOW_INSECURE_LOOPBACK_ENV: "1",
            },
        ):
            connexion = _FakeConnexion(_FakeResponse(b"env ok"))
            with mock.patch.object(
                http_get.socket,
                "getaddrinfo",
                return_value=_addrinfo("127.0.0.1", 8080),
            ):
                with mock.patch.object(
                    http_get, "_ouvrir_connexion", return_value=connexion
                ):
                    resultat = action_http_get("http://localhost:8080/page")
        self.assertEqual(resultat, "env ok")

    def test_ports_exotiques_et_invalides_refuses(self) -> None:
        for url in (
            "https://exemple.test:8443/page",
            "https://exemple.test:80/page",
            "https://exemple.test:99999/page",
            "https://exemple.test:0/page",
        ):
            with self.subTest(url=url):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError) as ctx:
                        action_http_get(url)
                self.assertIn("port", str(ctx.exception).lower())

    def test_fragment_et_hote_local_refuses(self) -> None:
        with self.assertRaises(HttpGetError) as ctx:
            action_http_get("https://exemple.test/page#fragment")
        self.assertIn("fragment", str(ctx.exception).lower())
        for url in (
            "https://service.internal/page",
            "https://machine.local/page",
        ):
            with self.subTest(url=url):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError) as ctx:
                        action_http_get(url)
                self.assertIn("hôte local interdit", str(ctx.exception))

    def test_resolution_dns_obligatoire_meme_avec_allowlist(self) -> None:
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            side_effect=socket.gaierror("detail-interne-secret"),
        ) as dns:
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get(
                    "https://exemple.test/page",
                    allowed_hosts=("exemple.test",),
                )
        dns.assert_called_once_with(
            "exemple.test", 443, type=socket.SOCK_STREAM
        )
        self.assertEqual(
            str(ctx.exception), "URL refusée : hôte impossible à résoudre."
        )
        self.assertNotIn("detail-interne-secret", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_reponse_dns_vide_refusee(self) -> None:
        with mock.patch.object(
            http_get.socket, "getaddrinfo", return_value=[]
        ):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page")
        self.assertIn("impossible à résoudre", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_adresses_non_publiques_refusees_sans_allowlist(self) -> None:
        adresses = (
            "127.0.0.1",
            "10.0.0.1",
            "172.16.0.1",
            "192.168.1.10",
            "169.254.169.254",
            "0.0.0.0",
            "224.0.0.1",
            "240.0.0.1",
            "255.255.255.255",
            "100.64.0.1",
            "::1",
            "fe80::1",
            "::ffff:127.0.0.1",
        )
        for ip in adresses:
            with self.subTest(ip=ip):
                fabrique = mock.Mock(
                    side_effect=AssertionError("connexion ouverte")
                )
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    return_value=_addrinfo(ip),
                ):
                    with mock.patch.object(
                        http_get, "_ouvrir_connexion", fabrique
                    ):
                        with self.assertRaises(HttpGetError) as ctx:
                            action_http_get(
                                "https://exemple.test/page",
                                allow_insecure_loopback=False,
                            )
                self.assertIn(
                    "adresse privée ou non publique interdite",
                    str(ctx.exception),
                )
                self.assertIsNone(ctx.exception.__cause__)
                fabrique.assert_not_called()

    def test_ip_litterales_privees_refusees_sans_resolution(self) -> None:
        for url in (
            "https://127.0.0.1/page",
            "https://10.0.0.1/page",
            "https://[::1]/page",
            "https://169.254.169.254/latest/meta-data",
        ):
            with self.subTest(url=url):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError):
                        action_http_get(url)

    def test_allowlist_explicite_autorise_adresse_locale(self) -> None:
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            return_value=_addrinfo("127.0.0.1"),
        ) as dns:
            connexion = _FakeConnexion(_FakeResponse(b"allowlist"))
            with mock.patch.object(
                http_get, "_ouvrir_connexion", return_value=connexion
            ):
                resultat = action_http_get(
                    "https://exemple.test/page",
                    allowed_hosts="exemple.test",
                )
        self.assertEqual(resultat, "allowlist")
        dns.assert_called_once_with(
            "exemple.test", 443, type=socket.SOCK_STREAM
        )

    def test_allowlist_joker_et_hote_hors_liste(self) -> None:
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            return_value=_addrinfo("127.0.0.1"),
        ):
            connexion = _FakeConnexion(_FakeResponse(b"joker"))
            with mock.patch.object(
                http_get, "_ouvrir_connexion", return_value=connexion
            ):
                self.assertEqual(
                    action_http_get(
                        "https://api.exemple.test/page",
                        allowed_hosts=("*.exemple.test",),
                    ),
                    "joker",
                )
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            side_effect=AssertionError("DNS appelé"),
        ):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get(
                    "https://exemple.test/page",
                    allowed_hosts=("*.exemple.test",),
                )
        self.assertIn("hors de la liste autorisée", str(ctx.exception))

    def test_allowlist_environnement(self) -> None:
        with mock.patch.dict(os.environ, {ALLOWED_HOSTS_ENV: "exemple.test"}):
            with mock.patch.object(
                http_get.socket,
                "getaddrinfo",
                return_value=_addrinfo("127.0.0.1"),
            ):
                connexion = _FakeConnexion(_FakeResponse(b"env"))
                with mock.patch.object(
                    http_get, "_ouvrir_connexion", return_value=connexion
                ):
                    self.assertEqual(
                        action_http_get("https://exemple.test/page"), "env"
                    )

    def test_une_seule_reponse_dns_privee_suffit_a_refuser(self) -> None:
        infos = _addrinfo("93.184.216.34") + _addrinfo("10.0.0.1")
        with mock.patch.object(
            http_get.socket, "getaddrinfo", return_value=infos
        ):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page")
        self.assertIn("privée ou non publique", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)


class TestEpinglageDns(_HttpGetTestBase):
    """TOCTOU DNS rebinding : l'IP validée est réellement celle contactée."""

    def test_http_une_seule_resolution_et_connexion_sur_l_ip_validee(self) -> None:
        journal = {"connect": [], "envoyes": [], "timeouts": []}
        def fabrique_socket(famille, type_socket):
            return _FakeSocketHTTP(_reponse_http(b"bonjour pin"), journal)

        reponses_dns = [
            _addrinfo("93.184.216.34", 8080),
            _addrinfo("127.0.0.1", 8080),
        ]
        with mock.patch.object(
            http_get.socket, "getaddrinfo", side_effect=reponses_dns
        ) as dns:
            with mock.patch.object(
                http_get.socket, "socket", side_effect=fabrique_socket
            ):
                resultat = action_http_get(
                    "http://localhost:8080/page?x=1",
                    allowed_hosts=("localhost",),
                    allow_insecure_loopback=True,
                )
        self.assertEqual(resultat, "bonjour pin")
        # Une seule résolution : le 2e appel (IP privée) n'a jamais lieu.
        self.assertEqual(dns.call_count, 1)
        # La connexion TCP réelle part vers l'IP publique validée.
        self.assertEqual(journal["connect"], [("93.184.216.34", 8080)])
        requete = b"".join(journal["envoyes"])
        self.assertIn(b"GET /page?x=1 HTTP/1.1\r\n", requete)
        # L'en-tête Host conserve le nom d'hôte d'origine, pas l'IP épinglée.
        self.assertIn(b"Host: localhost:8080\r\n", requete)

    def test_https_epinglage_sni_et_host_sur_hote_origine(self) -> None:
        journal = {"connect": [], "envoyes": [], "timeouts": []}

        def fabrique_socket(famille, type_socket):
            return _FakeSocketHTTP(_reponse_http(b"ok tls"), journal)

        contexte = _FakeContexteSSL()
        reponses_dns = [
            _addrinfo("93.184.216.34", 443),
            _addrinfo("10.0.0.1", 443),
        ]
        with mock.patch.object(
            http_get.socket, "getaddrinfo", side_effect=reponses_dns
        ) as dns:
            with mock.patch.object(
                http_get.socket, "socket", side_effect=fabrique_socket
            ):
                with mock.patch.object(
                    http_get, "_creer_contexte_ssl", return_value=contexte
                ):
                    resultat = action_http_get("https://exemple.test/page")
        self.assertEqual(resultat, "ok tls")
        self.assertEqual(dns.call_count, 1)
        self.assertEqual(journal["connect"], [("93.184.216.34", 443)])
        self.assertEqual(contexte.server_hostnames, ["exemple.test"])
        requete = b"".join(journal["envoyes"])
        self.assertIn(b"Host: exemple.test\r\n", requete)
        self.assertNotIn(b"Host: 93.184.216.34", requete)

    def test_https_ip_litterale_publique_sans_resolution_dns(self) -> None:
        journal = {"connect": [], "envoyes": [], "timeouts": []}

        def fabrique_socket(famille, type_socket):
            return _FakeSocketHTTP(_reponse_http(b"ip directe"), journal)

        contexte = _FakeContexteSSL()
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            side_effect=AssertionError("DNS appelé"),
        ):
            with mock.patch.object(
                http_get.socket, "socket", side_effect=fabrique_socket
            ):
                with mock.patch.object(
                    http_get, "_creer_contexte_ssl", return_value=contexte
                ):
                    resultat = action_http_get(
                        "https://93.184.216.34/page"
                    )
        self.assertEqual(resultat, "ip directe")
        self.assertEqual(
            journal["connect"], [("93.184.216.34", 443)]
        )
        self.assertEqual(contexte.server_hostnames, ["93.184.216.34"])
        requete = b"".join(journal["envoyes"])
        self.assertIn(b"Host: 93.184.216.34\r\n", requete)


class TestHttpGetSucces(_HttpGetTestBase):
    """Succès simulés : bornes, GET seul, troncature, expurgation."""

    def test_get_borne_sans_cookie_ni_auth(self) -> None:
        avant = time.monotonic()
        with _reseau_simule(body=b"bonjour le monde") as (connexion, dns):
            resultat = action_http_get(
                "https://exemple.test/page?q=bonjour",
                max_bytes=2048,
                timeout=7,
            )
        self.assertEqual(resultat, "bonjour le monde")
        self.assertEqual(connexion.request_method, "GET")
        self.assertEqual(connexion.request_url, "/page?q=bonjour")
        entetes = {
            k.lower(): v for k, v in connexion.request_headers.items()
        }
        self.assertNotIn("authorization", entetes)
        self.assertNotIn("cookie", entetes)
        self.assertEqual(entetes.get("accept-encoding"), "identity")
        self.assertTrue(connexion.response.closed)
        self.assertTrue(connexion.closed)
        self.assertEqual(connexion.cible.hote, "exemple.test")
        self.assertEqual(connexion.cible.port, 443)
        self.assertEqual(connexion.cible.chemin, "/page?q=bonjour")
        self.assertEqual(connexion.cible.ip_pin, "93.184.216.34")
        self.assertIsNotNone(connexion.deadline)
        self.assertGreater(connexion.deadline, avant)
        self.assertLessEqual(
            connexion.deadline - time.monotonic(), 7.5
        )
        dns.assert_called_once_with(
            "exemple.test", 443, type=socket.SOCK_STREAM
        )

    def test_contenu_tronque_proprement(self) -> None:
        corps = ("DÉBUT-" + "a" * 5000 + "-FIN").encode("utf-8")
        with _reseau_simule(body=corps):
            resultat = action_http_get(
                "https://exemple.test/page", max_bytes=1024
            )
        self.assertTrue(resultat.startswith("DÉBUT-"))
        self.assertNotIn("-FIN", resultat)
        self.assertIn("tronqué", resultat)
        # La borne finale (marqueur compris) ne dépasse jamais max_bytes.
        self.assertLessEqual(len(resultat.encode("utf-8")), 1024)

    def test_troncature_caractere_multioctet_propre(self) -> None:
        corps = ("a" + "é" * 1000).encode("utf-8")
        with _reseau_simule(body=corps):
            resultat = action_http_get(
                "https://exemple.test/page", max_bytes=1024
            )
        self.assertNotIn("\ufffd", resultat)
        self.assertIn("tronqué", resultat)
        self.assertLessEqual(len(resultat.encode("utf-8")), 1024)

    def test_taille_finale_bornee_apres_expurgation_des_secrets(self) -> None:
        cas = (
            ("flux_depasse", b"token=a " * 400, "token=a"),
            ("expansion_au_dela_de_la_borne", b"token=a " * 128, "token=a"),
            ("cles_sk", b"sk-abcdefghij " * 200, "sk-abcdefghij"),
        )
        for nom, corps, secret in cas:
            with self.subTest(cas=nom):
                with _reseau_simule(body=corps):
                    resultat = action_http_get(
                        "https://exemple.test/page", max_bytes=1024
                    )
                self.assertLessEqual(
                    len(resultat.encode("utf-8")), 1024
                )
                self.assertNotIn(secret, resultat)
                self.assertIn("[REDACTED]", resultat)
                self.assertIn("tronqué", resultat)

    def test_contenu_expurge_des_secrets(self) -> None:
        corps = (
            b"cle sk-abcdef1234567890 "
            b"Bearer supersecrettoken123 "
            b"password=hunter2hunter"
        )
        with _reseau_simule(body=corps):
            resultat = action_http_get("https://exemple.test/page")
        self.assertNotIn("sk-abcdef1234567890", resultat)
        self.assertNotIn("supersecrettoken123", resultat)
        self.assertNotIn("hunter2hunter", resultat)
        self.assertIn("[REDACTED]", resultat)

    def test_reponse_vide(self) -> None:
        with _reseau_simule(body=b""):
            self.assertEqual(
                action_http_get("https://exemple.test/page"), ""
            )

    def test_bornes_taille_et_delai_refusees(self) -> None:
        cas_taille = (
            0,
            MIN_MAX_BYTES - 1,
            HARD_MAX_BYTES + 1,
            "1024",
            1024.0,
            True,
        )
        for valeur in cas_taille:
            with self.subTest(max_bytes=valeur):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError):
                        action_http_get(
                            "https://exemple.test/page", max_bytes=valeur  # type: ignore[arg-type]
                        )
        cas_delai = (0, MIN_TIMEOUT - 1, MAX_TIMEOUT + 1, "10", 1.5, True)
        for valeur in cas_delai:
            with self.subTest(timeout=valeur):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé"),
                ):
                    with self.assertRaises(HttpGetError):
                        action_http_get(
                            "https://exemple.test/page", timeout=valeur  # type: ignore[arg-type]
                        )


class TestHttpGetErreurs(_HttpGetTestBase):
    """Erreurs publiques fixes : aucun corps, en-tête ni exception brute."""

    def test_redirection_3xx_refusee_sans_fuite(self) -> None:
        erreur = urllib.error.HTTPError(
            "https://exemple.test/page",
            302,
            "Found",
            {"Location": "https://interne.secret/chemin"},
            io.BytesIO(b"corps-secret-redirection"),
        )
        with _reseau_simule(exc=erreur):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page")
        message = str(ctx.exception)
        self.assertIn("Redirection refusée (HTTP 302).", message)
        self.assertIsNone(ctx.exception.__cause__)
        for secret in (
            "corps-secret-redirection",
            "interne.secret",
            "Location",
        ):
            self.assertNotIn(secret, message)

    def test_statut_3xx_dans_reponse_refuse(self) -> None:
        with _reseau_simule(body=b"corps secret", status=302) as (
            connexion,
            _dns,
        ):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page")
        self.assertIn("Redirection refusée", str(ctx.exception))
        self.assertNotIn("corps secret", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(connexion.response.closed)
        self.assertTrue(connexion.closed)

    def test_http_500_sans_corps_dans_erreur(self) -> None:
        erreur = urllib.error.HTTPError(
            "https://exemple.test/page",
            500,
            "Server Error",
            {},
            io.BytesIO(b"trace interne tres secrete"),
        )
        with _reseau_simule(exc=erreur):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page")
        self.assertEqual(
            str(ctx.exception), "Réponse HTTP refusée (HTTP 500)."
        )
        self.assertIsNone(ctx.exception.__cause__)

    def test_timeout_public_fixe(self) -> None:
        for exc in (
            TimeoutError("detail-interne-secret"),
            urllib.error.URLError(TimeoutError("detail-interne-secret")),
            socket.timeout("detail-interne-secret"),
        ):
            with self.subTest(exc=type(exc).__name__):
                with _reseau_simule(exc=exc):
                    with self.assertRaises(HttpGetError) as ctx:
                        action_http_get("https://exemple.test/page")
                self.assertEqual(
                    str(ctx.exception), "Délai d'attente dépassé."
                )
                self.assertNotIn("detail-interne-secret", str(ctx.exception))
                self.assertIsNone(ctx.exception.__cause__)

    def test_erreur_reseau_sans_fuite(self) -> None:
        with _reseau_simule(
            exc=urllib.error.URLError("hote-interne-secret")
        ):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page")
        self.assertEqual(
            str(ctx.exception), "Impossible de joindre le serveur."
        )
        self.assertNotIn("hote-interne-secret", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_erreur_de_lecture_sans_fuite(self) -> None:
        class _ReponseEnPanne(_FakeResponse):
            def read(self, size: int = -1) -> bytes:
                raise OSError("disque-interne-secret")

        connexion = _FakeConnexion(_ReponseEnPanne())
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            return_value=_addrinfo("93.184.216.34"),
        ):
            with mock.patch.object(
                http_get, "_ouvrir_connexion", return_value=connexion
            ):
                with self.assertRaises(HttpGetError) as ctx:
                    action_http_get("https://exemple.test/page")
        self.assertEqual(
            str(ctx.exception), "Impossible de joindre le serveur."
        )
        self.assertNotIn("disque-interne-secret", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_delai_global_borne_getaddrinfo(self) -> None:
        def dns_lent(*args, **kwargs):
            time.sleep(2.0)
            return _addrinfo("93.184.216.34")

        with mock.patch.object(
            http_get.socket, "getaddrinfo", side_effect=dns_lent
        ):
            debut = time.monotonic()
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get("https://exemple.test/page", timeout=1)
            duree = time.monotonic() - debut
        self.assertEqual(
            str(ctx.exception), "Délai d'attente dépassé."
        )
        self.assertIsNone(ctx.exception.__cause__)
        self.assertLess(duree, 1.8)

    def test_delai_global_couvre_toute_la_lecture(self) -> None:
        class _ReponseLente(_FakeResponse):
            def __init__(self) -> None:
                super().__init__(b"")
                self.appels = 0

            def read(self, size: int = -1) -> bytes:
                self.appels += 1
                time.sleep(0.6)
                return b"x" * 8

        reponse = _ReponseLente()
        with mock.patch.object(
            http_get.socket,
            "getaddrinfo",
            return_value=_addrinfo("93.184.216.34"),
        ):
            with mock.patch.object(
                http_get,
                "_ouvrir_connexion",
                return_value=_FakeConnexion(reponse),
            ):
                debut = time.monotonic()
                with self.assertRaises(HttpGetError) as ctx:
                    action_http_get(
                        "https://exemple.test/page",
                        max_bytes=1024,
                        timeout=1,
                    )
                duree = time.monotonic() - debut
        self.assertEqual(
            str(ctx.exception), "Délai d'attente dépassé."
        )
        self.assertIsNone(ctx.exception.__cause__)
        self.assertLess(duree, 2.0)
        self.assertLessEqual(reponse.appels, 2)

    def test_contexte_tls_verifie_hote_et_certificat(self) -> None:
        contexte = http_get._creer_contexte_ssl()
        self.assertTrue(contexte.check_hostname)
        self.assertEqual(contexte.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(
            issubclass(
                http_get._ConnexionHTTP, http.client.HTTPConnection
            )
        )
        self.assertTrue(
            issubclass(
                http_get._ConnexionHTTPS, http.client.HTTPSConnection
            )
        )
        # Les classes surchargent connect() : jamais de socket.create_connection
        # (qui re-résoudrait l'hôte).
        self.assertIsNot(
            http_get._ConnexionHTTP.connect,
            http.client.HTTPConnection.connect,
        )
        self.assertIsNot(
            http_get._ConnexionHTTPS.connect,
            http.client.HTTPSConnection.connect,
        )

    def test_aucune_exception_brute_chainee(self) -> None:
        scenarios = (
            "https://exemple.test/page",
        )
        for url in scenarios:
            with mock.patch.object(
                http_get.socket,
                "getaddrinfo",
                side_effect=socket.gaierror("brut"),
            ):
                with self.assertRaises(HttpGetError) as ctx:
                    action_http_get(url)
            self.assertIsNone(ctx.exception.__cause__)
        with _reseau_simule(body=b"", status=500):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get(scenarios[0])
        self.assertIsNone(ctx.exception.__cause__)
        with _reseau_simule(exc=OSError("brut")):
            with self.assertRaises(HttpGetError) as ctx:
                action_http_get(scenarios[0])
        self.assertIsNone(ctx.exception.__cause__)


class TestActionHttpGetEngine(_HttpGetTestBase):
    """Enregistrement, permission, confirmation, grant et audit."""

    def test_enregistrement_et_metadonnees(self) -> None:
        registry = build_default_registry()
        tool = registry.get_tool("action_http_get")
        self.assertIsNotNone(tool)
        self.assertEqual(tool.risk_level, "MEDIUM")
        self.assertEqual(tool.required_permissions, ("reseau_lecture",))
        self.assertTrue(tool.read_only)
        self.assertGreater(tool.timeout_seconds, MAX_TIMEOUT)
        self.assertIn("reseau_lecture", KNOWN_PERMISSIONS)
        self.assertNotIn("action_http_get", READ_ONLY_TOOLS)
        parametres = {p.name: p for p in tool.parameters}
        self.assertEqual(set(parametres), {"url", "max_bytes", "timeout"})
        self.assertTrue(parametres["url"].required)
        self.assertEqual(parametres["url"].type, str)
        self.assertFalse(parametres["max_bytes"].required)
        self.assertEqual(parametres["max_bytes"].min_value, MIN_MAX_BYTES)
        self.assertEqual(parametres["max_bytes"].max_value, HARD_MAX_BYTES)
        self.assertEqual(parametres["timeout"].min_value, MIN_TIMEOUT)
        self.assertEqual(parametres["timeout"].max_value, MAX_TIMEOUT)

    def test_permission_reseau_lecture_exigee_et_auditee(self) -> None:
        service = ToolService()  # lecture_systeme uniquement
        resultat = service.request_tool(
            "action_http_get", {"url": "https://exemple.test/page"}
        )
        self.assertFalse(resultat.success)
        self.assertFalse(resultat.confirmation_required)
        self.assertIn("Permissions manquantes", resultat.error_message)
        self.assertIn("reseau_lecture", resultat.error_message)
        entrees = service.audit.get_entries()
        self.assertEqual(len(entrees), 1)
        entree = entrees[-1]
        self.assertEqual(entree.tool_id, "action_http_get")
        self.assertEqual(entree.result, "refused")
        self.assertFalse(entree.permission_granted)
        self.assertFalse(entree.user_confirmed)
        self.assertIn("Permissions manquantes", entree.error_message)
        self.assertNotIn("exemple.test", entree.error_message)
        self.assertTrue(entree.parameters_hash)

    def test_confirmation_obligatoire_avant_execution_et_audit(self) -> None:
        service = ToolService(
            granted_permissions={"lecture_systeme", "reseau_lecture"}
        )
        url = "https://exemple.test/page"
        premier = service.request_tool("action_http_get", {"url": url})
        self.assertFalse(premier.success)
        self.assertTrue(premier.confirmation_required)
        self.assertTrue(premier.confirmation_token)
        # Sans jeton ni confirmation, l'outil n'est jamais exécuté.
        second = service.request_tool("action_http_get", {"url": url})
        self.assertTrue(second.confirmation_required)
        self.assertFalse(second.success)
        entrees = service.audit.get_entries()
        self.assertEqual(len(entrees), 2)
        for entree in entrees:
            self.assertEqual(entree.tool_id, "action_http_get")
            self.assertEqual(entree.result, "confirmation_required")
            self.assertTrue(entree.permission_granted)
            self.assertFalse(entree.user_confirmed)
            self.assertEqual(
                entree.error_message, "Confirmation humaine requise"
            )
            self.assertEqual(len(entree.parameters_hash), 64)
            self.assertNotIn(url, entree.error_message)
            self.assertNotIn("exemple.test", entree.error_message)

    def test_bornes_invalides_refusees_par_le_schema(self) -> None:
        service = ToolService(
            granted_permissions={"lecture_systeme", "reseau_lecture"}
        )
        cas = (
            (
                {"url": "https://exemple.test/page", "max_bytes": HARD_MAX_BYTES + 1},
                "max_bytes",
            ),
            (
                {"url": "https://exemple.test/page", "max_bytes": MIN_MAX_BYTES - 1},
                "max_bytes",
            ),
            (
                {"url": "https://exemple.test/page", "timeout": MAX_TIMEOUT + 1},
                "timeout",
            ),
            (
                {"url": "https://exemple.test/page", "timeout": MIN_TIMEOUT - 1},
                "timeout",
            ),
        )
        for parametres, motif in cas:
            with self.subTest(parametres=parametres):
                resultat = service.request_tool("action_http_get", parametres)
                self.assertFalse(resultat.success)
                self.assertFalse(resultat.confirmation_required)
                self.assertIn(motif, resultat.error_message)

    def test_url_avec_secret_refusee_par_politique_sans_fuite_audit(self) -> None:
        service = ToolService(
            granted_permissions={"lecture_systeme", "reseau_lecture"}
        )
        resultat = service.request_tool(
            "action_http_get",
            {"url": "https://exemple.test/page?token=topsecret123"},
        )
        self.assertFalse(resultat.success)
        self.assertIn(
            "politique de sécurité", resultat.error_message.lower()
        )
        for entree in service.audit.get_entries():
            self.assertNotIn("topsecret123", str(entree))
            self.assertNotIn("exemple.test", str(entree))

    def test_limite_documentee_politique_sous_chaine_sur_url_legitime(
        self,
    ) -> None:
        """Limite connue hors périmètre : policy.py contrôle par sous-chaîne.

        Des URLs légitimes dont le chemin contient « run », « script » ou
        « token » (ex. /runbook, /script/notes, /tokenizer) sont refusées par
        ``ToolPolicy`` (mots interdits shell/code/secrets) dans le moteur,
        avant même l'exécution du handler. ``action_http_get`` lui-même ne
        bloque pas ces chemins. La politique globale n'est pas modifiée ici
        (hors périmètre de ce correctif) : ce test documente la limite.
        """
        service = ToolService(
            granted_permissions={"lecture_systeme", "reseau_lecture"}
        )
        urls = (
            "https://exemple.test/runbook",
            "https://exemple.test/script/notes",
            "https://exemple.test/tokenizer",
        )
        for url in urls:
            with self.subTest(url=url):
                with mock.patch.object(
                    http_get.socket,
                    "getaddrinfo",
                    side_effect=AssertionError("DNS appelé par le moteur"),
                ):
                    resultat = service.request_tool(
                        "action_http_get", {"url": url}
                    )
                self.assertFalse(resultat.success)
                self.assertFalse(resultat.confirmation_required)
                self.assertIn(
                    "politique de sécurité",
                    resultat.error_message.lower(),
                )
                # Le handler direct, lui, accepte et lit ce même chemin.
                with _reseau_simule(body=b"ok chemin"):
                    self.assertEqual(
                        action_http_get(url), "ok chemin"
                    )

    def test_confirmation_valide_execute_sans_reseau_reel(self) -> None:
        service = ToolService(
            granted_permissions={"lecture_systeme", "reseau_lecture"}
        )
        # URL invalide (schéma refusé) : le handler échoue avant tout réseau.
        url = "ftp://exemple.test/page"
        premier = service.request_tool("action_http_get", {"url": url})
        self.assertTrue(premier.confirmation_required)
        resultat = service.request_tool(
            "action_http_get",
            {"url": url},
            user_confirmed=True,
            confirmation_token=premier.confirmation_token,
        )
        self.assertFalse(resultat.success)
        self.assertIn("Erreur", resultat.error_message)
        entrees = service.audit.get_entries()
        self.assertTrue(
            any(
                e.tool_id == "action_http_get"
                and e.result == "error"
                and e.user_confirmed
                and e.permission_granted
                for e in entrees
            )
        )
        self.assertNotIn(
            "exemple.test", json.dumps([str(e) for e in entrees])
        )

    def test_grant_lie_session_mission_remplace_confirmation(self) -> None:
        grants = GrantRegistry()
        grant = grants.issue(
            session_id="session-http",
            mission_id="mission-http",
            tool_ids={"action_http_get"},
        )
        service = ToolService(
            granted_permissions={"lecture_systeme", "reseau_lecture"},
            grant_checker=grants,
        )
        resultat = service.request_tool(
            "action_http_get",
            {"url": "ftp://exemple.test/page"},
            context_id="mission-http",
            actor_id="session-http",
        )
        # Le grant autorise l'exécution ; le handler refuse ftp sans réseau.
        self.assertFalse(resultat.success)
        self.assertFalse(resultat.confirmation_required)
        grant_mis_a_jour = grants.get(grant.grant_id)
        self.assertIsNotNone(grant_mis_a_jour)
        self.assertEqual(grant_mis_a_jour.uses, 1)
        entrees = service.audit.get_entries()
        self.assertTrue(
            any(
                e.tool_id == "action_http_get"
                and e.result == "authorized"
                and e.user_confirmed
                for e in entrees
            )
        )


if __name__ == "__main__":
    unittest.main()
