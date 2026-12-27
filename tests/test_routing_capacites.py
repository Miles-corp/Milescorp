"""Tests de la politique de routage hybride par capacité (local/cloud).

Aucun fournisseur réel, aucun appel réseau, aucune clé : fournisseurs
simulés uniquement.
"""

from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from app.ai_providers.base import AIProvider, AIProviderError
from app.config.settings import Settings
from app.interface.cli import CLI
from app.routing import (
    APPROFONDI_ROLE,
    MODE_API,
    MODE_LOCAL,
    RAPIDE_ROLE,
    RoutingProvider,
    capacites_detectees,
    choisir_route,
    classifier,
    rendre_compte_route,
)


class _FakeProvider(AIProvider):
    def __init__(self, nom: str, reponse: str = "ok") -> None:
        self._nom = nom
        self._reponse = reponse
        self.appels: list[list[dict[str, str]]] = []

    @property
    def name(self) -> str:
        return self._nom

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list[dict[str, str]]) -> str:
        self.appels.append(list(messages))
        return self._reponse


class TestCapacites(unittest.TestCase):
    def test_detection_des_capacites(self) -> None:
        self.assertEqual(capacites_detectees("bonjour, quelle heure est-il"), [])
        self.assertIn("code", capacites_detectees("corrige ce bug python"))
        self.assertNotIn("code", capacites_detectees("décoder un message"))
        self.assertIn("outils", capacites_detectees("ouvre le fichier et exécute la commande"))
        self.assertIn("raisonnement", capacites_detectees("analyse et compare les options"))
        self.assertIn(
            "multitache", capacites_detectees("planifie plusieurs tâches en parallèle")
        )
        self.assertIn(
            "multitache", capacites_detectees("Fais A ? puis B ? et C ?")
        )

    def test_classifier_enrichi_sans_regression(self) -> None:
        simple = classifier("bonjour")
        self.assertEqual(simple["choice"], RAPIDE_ROLE)
        self.assertFalse(simple["complexe"])
        self.assertEqual(simple["capacites"], [])

        code = classifier("corrige ce bug python")
        self.assertEqual(code["choice"], APPROFONDI_ROLE)
        self.assertTrue(code["complexe"])
        self.assertIn("code", code["capacites"])

        # Les options existantes /fast et /deep (et leurs alias /f et /d)
        # priment toujours.
        self.assertEqual(classifier("/fast analyse ce code")["choice"], RAPIDE_ROLE)
        self.assertEqual(classifier("/deep bonjour")["choice"], APPROFONDI_ROLE)
        alias_f = classifier("/f analyse ce code")
        alias_d = classifier("/d bonjour")
        self.assertEqual(alias_f["choice"], RAPIDE_ROLE)
        self.assertEqual(alias_f["clean"], "analyse ce code")
        self.assertEqual(alias_d["choice"], APPROFONDI_ROLE)
        self.assertEqual(alias_d["clean"], "bonjour")

        # Expression rapide ambiguë : « code postal » ne doit pas être
        # classée approfondie à cause du marqueur de capacité « code ».
        self.assertEqual(
            classifier("donne-moi le code postal de Paris")["choice"], RAPIDE_ROLE
        )
        self.assertNotIn("code", capacites_detectees("donne-moi le code postal"))


class TestPolitiqueRoutage(unittest.TestCase):
    def test_simple_va_au_local(self) -> None:
        route = choisir_route(
            "bonjour", local_disponible=True, cloud_disponibles=["groq", "gemini"]
        )
        self.assertEqual((route["cible"], route["fournisseur"]), ("local", "local"))
        self.assertFalse(route["forced"])
        self.assertFalse(route["fallback"])
        self.assertEqual(route["reason_code"], "local_simple")

    def test_code_outils_raisonnement_multitache_vers_cloud(self) -> None:
        cas = {
            "corrige ce bug python": "cloud_code",
            "ouvre le fichier et exécute la commande": "cloud_outils",
            "analyse et compare les options": "cloud_raisonnement",
            "plusieurs tâches en parallèle": "cloud_multitache",
        }
        for texte, code in cas.items():
            with self.subTest(texte=texte):
                route = choisir_route(
                    texte, local_disponible=True, cloud_disponibles=["groq"]
                )
                self.assertEqual(route["cible"], "cloud")
                self.assertEqual(route["fournisseur"], "groq")
                self.assertEqual(route["reason_code"], code)

    def test_texte_long_vers_cloud(self) -> None:
        route = choisir_route(
            "mot " * 150, local_disponible=True, cloud_disponibles=["openai"]
        )
        self.assertEqual(route["cible"], "cloud")
        self.assertTrue(route["complexe"])

    def test_cloud_prefere_dans_l_ordre_fourni(self) -> None:
        route = choisir_route(
            "corrige ce bug python",
            local_disponible=True,
            cloud_disponibles=["gemini", "groq"],
        )
        self.assertEqual(route["fournisseur"], "gemini")

    def test_repli_local_si_aucun_cloud(self) -> None:
        route = choisir_route(
            "corrige ce bug python", local_disponible=True, cloud_disponibles=[]
        )
        self.assertEqual(route["cible"], "local")
        self.assertTrue(route["fallback"])
        self.assertEqual(route["reason_code"], "repli_local_sans_cloud")

    def test_repli_local_si_quota_epuise(self) -> None:
        pour_zero = choisir_route(
            "corrige ce bug python",
            local_disponible=True,
            cloud_disponibles=["groq"],
            quota_restant=0,
        )
        self.assertEqual(pour_zero["cible"], "local")
        self.assertTrue(pour_zero["fallback"])
        self.assertEqual(pour_zero["reason_code"], "repli_local_quota")

        insuffisant = choisir_route(
            "corrige ce bug python",
            local_disponible=True,
            cloud_disponibles=["groq"],
            quota_restant=10,
            tokens_requis=20,
        )
        self.assertEqual(insuffisant["cible"], "local")
        self.assertEqual(insuffisant["reason_code"], "repli_local_quota")

        suffisant = choisir_route(
            "corrige ce bug python",
            local_disponible=True,
            cloud_disponibles=["groq"],
            quota_restant=20,
            tokens_requis=20,
        )
        self.assertEqual(suffisant["cible"], "cloud")

    def test_mode_local_force_respecte(self) -> None:
        route = choisir_route(
            "corrige ce bug python",
            mode=MODE_LOCAL,
            local_disponible=True,
            cloud_disponibles=["groq"],
        )
        self.assertEqual(route["cible"], "local")
        self.assertTrue(route["forced"])
        self.assertEqual(route["reason_code"], "force_local")

    def test_mode_local_force_sans_local_ne_bascule_pas(self) -> None:
        route = choisir_route(
            "bonjour",
            mode=MODE_LOCAL,
            local_disponible=False,
            cloud_disponibles=["groq"],
        )
        self.assertIsNone(route["cible"])
        self.assertFalse(route["fallback"])
        self.assertEqual(route["reason_code"], "force_local_indisponible")

    def test_mode_api_force_respecte(self) -> None:
        route = choisir_route(
            "bonjour",
            mode=MODE_API,
            local_disponible=True,
            cloud_disponibles=["groq"],
        )
        self.assertEqual((route["cible"], route["fournisseur"]), ("cloud", "groq"))
        self.assertTrue(route["forced"])
        self.assertEqual(route["reason_code"], "force_api")

        repli = choisir_route(
            "bonjour", mode=MODE_API, local_disponible=True, cloud_disponibles=[]
        )
        self.assertEqual(repli["cible"], "local")
        self.assertTrue(repli["forced"])
        self.assertTrue(repli["fallback"])
        self.assertEqual(repli["reason_code"], "repli_local_sans_cloud")

    def test_fournisseur_force_nomme(self) -> None:
        route = choisir_route(
            "bonjour",
            fournisseur_force="gemini",
            local_disponible=True,
            cloud_disponibles=["groq", "gemini"],
        )
        self.assertEqual(route["fournisseur"], "gemini")
        self.assertTrue(route["forced"])
        self.assertEqual(route["reason_code"], "force_fournisseur")

        indispo = choisir_route(
            "bonjour",
            fournisseur_force="gemini",
            local_disponible=True,
            cloud_disponibles=["groq"],
        )
        self.assertEqual(indispo["cible"], "local")
        self.assertTrue(indispo["fallback"])
        self.assertEqual(
            indispo["reason_code"], "repli_local_fournisseur_indisponible"
        )

        quota = choisir_route(
            "bonjour",
            fournisseur_force="groq",
            local_disponible=True,
            cloud_disponibles=["groq"],
            quota_restant=0,
        )
        self.assertEqual(quota["cible"], "local")
        self.assertEqual(quota["reason_code"], "repli_local_quota")

    def test_local_indisponible_repli_cloud_annonce(self) -> None:
        route = choisir_route(
            "bonjour", local_disponible=False, cloud_disponibles=["groq"]
        )
        self.assertEqual((route["cible"], route["fournisseur"]), ("cloud", "groq"))
        self.assertTrue(route["fallback"])
        self.assertEqual(route["reason_code"], "repli_cloud_local_indisponible")

        aucun = choisir_route("bonjour", local_disponible=False, cloud_disponibles=[])
        self.assertIsNone(aucun["cible"])
        self.assertEqual(aucun["reason_code"], "aucun_fournisseur")

    def test_mode_lu_dans_l_environnement(self) -> None:
        with patch.dict(os.environ, {"MILES_ROUTING_MODE": "local"}):
            route = choisir_route(
                "corrige ce bug python",
                local_disponible=True,
                cloud_disponibles=["groq"],
            )
        self.assertEqual(route["cible"], "local")
        self.assertEqual(route["mode"], MODE_LOCAL)

    def test_texte_nettoye_et_compte_rendu(self) -> None:
        route = choisir_route(
            "/deep analyse rapide",
            mode=MODE_LOCAL,
            local_disponible=True,
            cloud_disponibles=["groq"],
        )
        self.assertEqual(route["clean"], "analyse rapide")
        ligne = rendre_compte_route(route)
        self.assertIn("[routeur : local -> local", ligne)
        self.assertIn("mode local forcé", ligne)
        aucun = choisir_route(
            "bonjour", mode=MODE_LOCAL, local_disponible=False
        )
        self.assertIn("aucun fournisseur", rendre_compte_route(aucun))


class TestRoutingProvider(unittest.TestCase):
    def test_simple_local_et_complexe_cloud(self) -> None:
        local = _FakeProvider("local", "reponse-locale")
        cloud = _FakeProvider("groq", "reponse-cloud")
        routeur = RoutingProvider(
            local=local, clouds={"groq": cloud}, mode="auto"
        )
        self.assertEqual(
            routeur.chat([{"role": "user", "content": "bonjour"}]), "reponse-locale"
        )
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(len(cloud.appels), 0)
        self.assertEqual(routeur.derniere_route["cible"], "local")

        self.assertEqual(
            routeur.chat([{"role": "user", "content": "corrige ce bug python"}]),
            "reponse-cloud",
        )
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(len(cloud.appels), 1)
        self.assertEqual(routeur.derniere_route["fournisseur"], "groq")

    def test_modes_forces(self) -> None:
        local = _FakeProvider("local")
        cloud = _FakeProvider("groq")
        force_local = RoutingProvider(
            local=local, clouds={"groq": cloud}, mode="local"
        )
        force_local.chat([{"role": "user", "content": "corrige ce bug python"}])
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(len(cloud.appels), 0)

        force_api = RoutingProvider(
            local=local, clouds={"groq": cloud}, mode="api"
        )
        force_api.chat([{"role": "user", "content": "bonjour"}])
        self.assertEqual(len(cloud.appels), 1)

    def test_quota_epuise_ou_en_erreur_repli_local(self) -> None:
        local = _FakeProvider("local")
        cloud = _FakeProvider("groq")
        epuise = RoutingProvider(
            local=local, clouds={"groq": cloud}, mode="api", quota_restant=0
        )
        epuise.chat([{"role": "user", "content": "corrige ce bug python"}])
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(len(cloud.appels), 0)
        self.assertTrue(epuise.derniere_route["fallback"])

        def quota_en_panne() -> int:
            raise RuntimeError("panne quota")

        panne = RoutingProvider(
            local=local,
            clouds={"groq": cloud},
            quota_restant=quota_en_panne,
        )
        panne.chat([{"role": "user", "content": "corrige ce bug python"}])
        self.assertEqual(len(cloud.appels), 0)
        self.assertEqual(panne.derniere_route["reason_code"], "repli_local_quota")

    def test_sans_cloud_ou_sans_local(self) -> None:
        local = _FakeProvider("local")
        routeur = RoutingProvider(local=local, clouds={})
        routeur.chat([{"role": "user", "content": "corrige ce bug python"}])
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(routeur.derniere_route["reason_code"], "repli_local_sans_cloud")

        sans_local = RoutingProvider(local=None, clouds={})
        self.assertFalse(sans_local.is_available())
        with self.assertRaises(AIProviderError):
            sans_local.chat([{"role": "user", "content": "bonjour"}])

        force_local_sans_local = RoutingProvider(
            local=None, clouds={"groq": _FakeProvider("groq")}, mode="local"
        )
        with self.assertRaises(AIProviderError):
            force_local_sans_local.chat([{"role": "user", "content": "bonjour"}])

    def test_repli_local_a_l_execution_si_cloud_en_echec(self) -> None:
        class _CloudEnPanne(_FakeProvider):
            def chat(self, messages: list[dict[str, str]]) -> str:
                self.appels.append(list(messages))
                raise AIProviderError("panne cloud")

        local = _FakeProvider("local", "reponse-locale")
        cloud = _CloudEnPanne("groq", "reponse-cloud")
        routeur = RoutingProvider(local=local, clouds={"groq": cloud}, mode="auto")
        reponse = routeur.chat(
            [{"role": "user", "content": "corrige ce bug python"}]
        )
        self.assertEqual(reponse, "reponse-locale")
        self.assertEqual(len(cloud.appels), 1)
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(routeur.derniere_route["cible"], "local")
        self.assertTrue(routeur.derniere_route["fallback"])
        self.assertEqual(
            routeur.derniere_route["reason_code"], "repli_local_echec_cloud"
        )

    def test_cible_none_court_circuite_sans_appel_sous_jacent(self) -> None:
        cloud = _FakeProvider("groq", "reponse-cloud")
        routeur = RoutingProvider(
            local=None, clouds={"groq": cloud}, mode=MODE_LOCAL
        )
        with self.assertRaises(AIProviderError) as ctx:
            routeur.chat([{"role": "user", "content": "bonjour"}])
        self.assertEqual(cloud.appels, [])
        self.assertIn("Aucun appel effectué", str(ctx.exception))

        route_none = choisir_route(
            "bonjour", mode=MODE_LOCAL, local_disponible=False,
            cloud_disponibles=["groq"],
        )
        self.assertIsNone(route_none["cible"])
        routeur2 = RoutingProvider(local=None, clouds={"groq": cloud})
        with self.assertRaises(AIProviderError) as ctx2:
            routeur2.chat([{"role": "user", "content": "bonjour"}], route=route_none)
        self.assertEqual(cloud.appels, [])
        self.assertIn("Aucun appel effectué", str(ctx2.exception))


class TestCliIntegration(unittest.TestCase):
    @staticmethod
    def _lignes_routeur(texte: str) -> list[str]:
        return [ligne for ligne in texte.splitlines() if "[routeur :" in ligne]

    def test_cli_legacy_toujours_compatible(self) -> None:
        capture = _FakeProvider("fournisseur-capture", "reponse-fake")
        env = {"MILES_ROUTER": "1", "MILES_ROUTING_MODE": "auto"}
        with patch.dict(os.environ, env):
            cli = CLI(settings=Settings(), provider=capture)
            sortie = io.StringIO()
            with redirect_stdout(sortie):
                cli._process_input("bonjour simple")
            sortie_deep = io.StringIO()
            with redirect_stdout(sortie_deep):
                cli._process_input("/deep analyse rapide")
        texte = sortie.getvalue()
        lignes_simple = self._lignes_routeur(texte)
        self.assertEqual(len(lignes_simple), 1)
        self.assertIn("[routeur : cloud -> fournisseur-capture", lignes_simple[0])
        self.assertNotIn("rapide -> fournisseur-capture", texte)
        lignes_deep = self._lignes_routeur(sortie_deep.getvalue())
        self.assertEqual(len(lignes_deep), 1)
        self.assertIn("[routeur : cloud -> fournisseur-capture", lignes_deep[0])
        self.assertEqual(capture.appels[-1][-1]["content"], "analyse rapide")

    def test_cli_provider_cloud_approfondi_sans_ligne_contradictoire(self) -> None:
        groq = _FakeProvider("groq", "reponse-groq")
        env = {"MILES_ROUTER": "1", "MILES_ROUTING_MODE": "auto"}
        with patch.dict(os.environ, env):
            cli = CLI(settings=Settings(), provider=groq)
            sortie = io.StringIO()
            with redirect_stdout(sortie):
                cli._process_input("analyse ce code")
        texte = sortie.getvalue()
        lignes = self._lignes_routeur(texte)
        self.assertEqual(len(lignes), 1)
        self.assertIn("[routeur : cloud -> groq", lignes[0])
        self.assertNotIn("approfondi -> non disponible", texte)
        self.assertNotIn("ne sera présentée comme approfondie", texte)
        self.assertEqual(len(groq.appels), 1)
        self.assertIn("reponse-groq", texte)

    def test_cli_routeur_hybride_choisit_le_fournisseur(self) -> None:
        local = _FakeProvider("local", "reponse-locale")
        cloud = _FakeProvider("groq", "reponse-cloud")
        routeur = RoutingProvider(
            local=local, clouds={"groq": cloud}, mode="auto"
        )
        with patch.dict(os.environ, {"MILES_ROUTER": "1"}):
            cli = CLI(settings=Settings(), provider=routeur)
            sortie_simple = io.StringIO()
            with redirect_stdout(sortie_simple):
                cli._process_input("bonjour simple")
            sortie_complexe = io.StringIO()
            with redirect_stdout(sortie_complexe):
                cli._process_input("corrige ce bug python")
        texte_simple = sortie_simple.getvalue()
        texte_complexe = sortie_complexe.getvalue()
        self.assertIn("reponse-locale", texte_simple)
        self.assertIn("[routeur : local -> local", texte_simple)
        self.assertNotIn("rapide -> routeur hybride", texte_simple)
        self.assertEqual(len(self._lignes_routeur(texte_simple)), 1)
        self.assertIn("reponse-cloud", texte_complexe)
        self.assertIn("[routeur : cloud -> groq", texte_complexe)
        self.assertEqual(len(self._lignes_routeur(texte_complexe)), 1)
        self.assertEqual(len(local.appels), 1)
        self.assertEqual(len(cloud.appels), 1)

    def test_cli_routeur_hybride_cible_none_sans_appel_ni_historique(self) -> None:
        groq = _FakeProvider("groq", "reponse-groq")
        routeur = RoutingProvider(
            local=None, clouds={"groq": groq}, mode=MODE_LOCAL
        )
        with patch.dict(os.environ, {"MILES_ROUTER": "1"}):
            cli = CLI(settings=Settings(), provider=routeur)
            avant = len(cli.conversation)
            sortie = io.StringIO()
            with redirect_stdout(sortie):
                cli._process_input("bonjour")
        texte = sortie.getvalue()
        self.assertEqual(groq.appels, [])
        self.assertNotIn("reponse-groq", texte)
        self.assertEqual(len(cli.conversation), avant)
        self.assertIn("Aucun appel effectué", texte)
        self.assertIn("[routeur : aucun fournisseur", texte)
        self.assertEqual(len(self._lignes_routeur(texte)), 1)

    def test_cli_alias_f_et_d_acceptes(self) -> None:
        capture = _FakeProvider("fournisseur-capture", "reponse-fake")
        with patch.dict(os.environ, {"MILES_ROUTER": "1"}):
            cli = CLI(settings=Settings(), provider=capture)
            sortie_f = io.StringIO()
            with redirect_stdout(sortie_f):
                cli._process_input("/f bonjour simple")
            sortie_d = io.StringIO()
            with redirect_stdout(sortie_d):
                cli._process_input("/d analyse rapide")
        self.assertNotIn("Commande inconnue", sortie_f.getvalue())
        self.assertNotIn("Commande inconnue", sortie_d.getvalue())
        self.assertEqual(capture.appels[-2][-1]["content"], "bonjour simple")
        self.assertEqual(capture.appels[-1][-1]["content"], "analyse rapide")

    def test_cli_mode_local_force_avec_provider_cloud_n_appelle_pas(self) -> None:
        groq = _FakeProvider("groq", "reponse-groq")
        env = {"MILES_ROUTER": "1", "MILES_ROUTING_MODE": "local"}
        with patch.dict(os.environ, env):
            cli = CLI(settings=Settings(), provider=groq)
            sortie = io.StringIO()
            with redirect_stdout(sortie):
                cli._process_input("bonjour")
        texte = sortie.getvalue()
        self.assertEqual(groq.appels, [])
        self.assertNotIn("reponse-groq", texte)
        self.assertIn("aucun fournisseur", texte)
        self.assertIn("Aucun appel effectué", texte)
        self.assertIn("n'est pas exécutable", texte)


if __name__ == "__main__":
    unittest.main()
