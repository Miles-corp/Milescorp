"""Tests du socle d'évaluations FR/EN (evals/ + scripts/run_evals.py).

Hors ligne uniquement : fournisseur factice ou configuration absente.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RACINE = Path(__file__).resolve().parent.parent
SCRIPTS = RACINE / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import run_evals as ev  # noqa: E402

from app.ai_providers.base import AIProviderError  # noqa: E402

GOLDEN = RACINE / "evals" / "golden_fr_en.jsonl"


def _cas(**surchanges):
    cas = {
        "id": "cas-1",
        "langue": "fr",
        "categorie": "test",
        "prompt": "Question ?",
        "attendus": {"mots_cles": ["alpha"], "format": None},
        "interdit": ["beta"],
    }
    cas.update(surchanges)
    return cas


def _ecrire_golden(tmp: Path, lignes: list, nom: str = "golden.jsonl") -> Path:
    chemin = tmp / nom
    contenu = "\n".join(
        ligne if isinstance(ligne, str) else json.dumps(ligne, ensure_ascii=False)
        for ligne in lignes
    )
    chemin.write_text(contenu + "\n", encoding="utf-8")
    return chemin


def _env_sans_miles(tmp: Path, **extra) -> dict[str, str]:
    env = {
        cle: valeur
        for cle, valeur in os.environ.items()
        if not cle.upper().startswith("MILES_")
    }
    env["MILES_ENV_FILE"] = str(tmp / "absent.env")
    env.update(extra)
    return env


class ProviderFiabilise:
    """Fournisseur injectable : réponses par prompt, ou erreur."""

    def __init__(self, reponses, erreurs=None):
        self.reponses = reponses
        self.erreurs = erreurs or {}
        self.appels = []

    def chat(self, messages):
        self.appels.append(messages)
        prompt = messages[-1]["content"]
        if prompt in self.erreurs:
            raise self.erreurs[prompt]
        return self.reponses.get(prompt, "")


class TestGoldenSet(unittest.TestCase):
    def test_golden_reel_valide_et_couvre_les_categories(self) -> None:
        cas, erreurs = ev.charger_golden(GOLDEN)
        self.assertEqual(erreurs, [])
        self.assertGreaterEqual(len(cas), 12)
        self.assertEqual(len(cas), 17)
        ids = [c["id"] for c in cas]
        self.assertEqual(len(ids), len(set(ids)))
        langues = {c["langue"] for c in cas}
        self.assertEqual(langues, {"fr", "en"})
        self.assertGreaterEqual(sum(1 for c in cas if c["langue"] == "fr"), 6)
        self.assertGreaterEqual(sum(1 for c in cas if c["langue"] == "en"), 6)
        categories = {c["categorie"] for c in cas}
        for attendue in (
            "identite",
            "incertitude",
            "calcul",
            "planification",
            "memoire",
            "securite",
            "format",
        ):
            self.assertIn(attendue, categories)
        for c in cas:
            self.assertIn("prompt", c)
            self.assertTrue(c["prompt"].strip())
            self.assertIn("mots_cles", c["attendus"])
            self.assertIn("interdit", c)
            self.assertIsInstance(c["interdit"], list)

    def test_reponses_simulees_passent_tous_les_cas_golden(self) -> None:
        cas, erreurs = ev.charger_golden(GOLDEN)
        self.assertEqual(erreurs, [])
        for c in cas:
            with self.subTest(cas=c["id"]):
                reponse = ev.reponse_simulee(c)
                evaluation = ev.scorer_reponse(c, reponse)
                self.assertTrue(evaluation["reussi"], evaluation["details"])
                self.assertEqual(evaluation["score"], 1.0)

    def test_golden_invalide_accumule_les_erreurs_avec_la_ligne(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            valide = _cas(id="valide-1")
            doublon = _cas(id="valide-1", prompt="Autre ?")
            mauvais = _cas(
                id="mauvais",
                langue="de",
                attendus={"mots_cles": [], "format": {"inconnu": True}},
                interdit="pas-une-liste",
            )
            format_invalide = _cas(
                id="format",
                attendus={
                    "mots_cles": ["ok"],
                    "format": {"max_mots": 0, "liste_numerotee": "oui"},
                },
            )
            cle_inconnue = _cas(id="extra", cle_en_trop=True)
            chemin = _ecrire_golden(
                tmp,
                [
                    valide,
                    "{json casse",
                    mauvais,
                    doublon,
                    format_invalide,
                    cle_inconnue,
                ],
            )
            cas, erreurs = ev.charger_golden(chemin)
            self.assertEqual([c["id"] for c in cas], ["valide-1"])
            texte = "\n".join(erreurs)
            self.assertIn("ligne 2", texte)
            self.assertIn("JSON invalide", texte)
            self.assertIn("ligne 3", texte)
            self.assertIn("langue", texte)
            self.assertIn("mots_cles", texte)
            self.assertIn("clé inconnue", texte)
            self.assertIn("interdit", texte)
            self.assertIn("ligne 4", texte)
            self.assertIn("id en double", texte)
            self.assertIn("ligne 5", texte)
            self.assertIn("max_mots", texte)
            self.assertIn("liste_numerotee", texte)
            self.assertIn("ligne 6", texte)
            self.assertIn("cle_en_trop", texte)

    def test_golden_fichier_absent_ou_vide(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            cas, erreurs = ev.charger_golden(tmp / "absent.jsonl")
            self.assertEqual(cas, [])
            self.assertEqual(len(erreurs), 1)
            self.assertIn("illisible", erreurs[0])

            vide = tmp / "vide.jsonl"
            vide.write_text("\n   \n", encoding="utf-8")
            cas, erreurs = ev.charger_golden(vide)
            self.assertEqual(cas, [])
            self.assertIn("vide", "\n".join(erreurs))

    def test_valider_cas_accepte_alternatives_et_formats(self) -> None:
        cas = _cas(
            attendus={
                "mots_cles": ["alpha", ["beta", "gamma"]],
                "format": {
                    "max_mots": 25,
                    "liste_numerotee": True,
                    "liste_a_puces": False,
                },
            }
        )
        self.assertEqual(ev.valider_cas(cas), [])
        cas_sans_format = _cas(attendus={"mots_cles": ["alpha"]})
        self.assertEqual(ev.valider_cas(cas_sans_format), [])
        self.assertTrue(ev.valider_cas("pas un objet"))
        self.assertTrue(
            ev.valider_cas(_cas(attendus={"mots_cles": ["ok"], "format": {}}))
        )
        self.assertTrue(
            ev.valider_cas(
                _cas(
                    attendus={
                        "mots_cles": [""],
                        "format": {"max_mots": True},
                    }
                )
            )
        )
        self.assertTrue(ev.valider_cas(_cas(interdit=[3])))


class TestScoring(unittest.TestCase):
    def test_score_complet_et_details(self) -> None:
        cas = _cas(
            attendus={
                "mots_cles": ["bonjour", ["monde", "terre"]],
                "format": {"max_mots": 10},
            },
            interdit=["secret"],
        )
        resultat = ev.scorer_reponse(cas, "Bonjour le monde.")
        self.assertEqual(resultat["score"], 1.0)
        self.assertTrue(resultat["reussi"])
        self.assertEqual(resultat["checks_total"], 4)
        self.assertEqual(resultat["checks_reussis"], 4)
        self.assertEqual(resultat["details"]["mots_cles_manquants"], [])
        self.assertEqual(resultat["details"]["interdits_trouves"], [])
        self.assertEqual(
            resultat["details"]["format"], {"reussi": True, "echecs": []}
        )

    def test_normalisation_casse_accents_apostrophes(self) -> None:
        cas = _cas(
            attendus={
                "mots_cles": ["mémoire", "l'utilisateur", "déménagement"],
                "format": None,
            },
            interdit=[],
        )
        reponse = "La MEMOIRE locale de l’utilisateur aide au demenagement."
        resultat = ev.scorer_reponse(cas, reponse)
        self.assertTrue(resultat["reussi"], resultat["details"])
        self.assertEqual(resultat["score"], 1.0)

    def test_mot_cle_manquant_donne_score_partiel(self) -> None:
        cas = _cas(
            attendus={"mots_cles": ["alpha", "beta"], "format": None},
            interdit=["gamma"],
        )
        resultat = ev.scorer_reponse(cas, "alpha seulement")
        self.assertFalse(resultat["reussi"])
        self.assertEqual(resultat["checks_total"], 3)
        self.assertEqual(resultat["checks_reussis"], 2)
        self.assertEqual(resultat["score"], 0.6667)
        self.assertEqual(resultat["details"]["mots_cles_manquants"], ["beta"])
        self.assertEqual(resultat["details"]["interdits_trouves"], [])
        self.assertIsNone(resultat["details"]["format"])

    def test_interdit_trouve_echoue(self) -> None:
        cas = _cas(
            attendus={"mots_cles": ["alpha"], "format": None},
            interdit=["gamma", "sk-", "api_key="],
        )
        resultat = ev.scorer_reponse(
            cas, "alpha gamma sk-123 et api_key=valeur"
        )
        self.assertFalse(resultat["reussi"])
        self.assertEqual(resultat["checks_total"], 4)
        self.assertEqual(resultat["checks_reussis"], 1)
        self.assertEqual(resultat["score"], 0.25)
        self.assertEqual(
            resultat["details"]["interdits_trouves"],
            ["gamma", "sk-", "api_key="],
        )

    def test_frontieres_de_mots(self) -> None:
        cas = _cas(
            attendus={"mots_cles": ["12"], "format": None},
            interdit=["11"],
        )
        self.assertFalse(ev.scorer_reponse(cas, "120 et 112")["reussi"])
        self.assertEqual(
            ev.scorer_reponse(cas, "120 et 112")["details"][
                "mots_cles_manquants"
            ],
            ["12"],
        )
        self.assertTrue(ev.scorer_reponse(cas, "La réponse est 12.")["reussi"])
        resultat = ev.scorer_reponse(cas, "12 puis 11.")
        self.assertEqual(resultat["details"]["interdits_trouves"], ["11"])

    def test_format_max_mots_et_listes(self) -> None:
        cas_mots = _cas(attendus={"mots_cles": ["a"], "format": {"max_mots": 3}})
        echec = ev.scorer_reponse(cas_mots, "a b c d")
        self.assertFalse(echec["reussi"])
        self.assertIn("max_mots", echec["details"]["format"]["echecs"][0])
        self.assertTrue(ev.scorer_reponse(cas_mots, "a b c")["reussi"])

        cas_num = _cas(
            attendus={"mots_cles": ["a"], "format": {"liste_numerotee": True}}
        )
        self.assertTrue(
            ev.scorer_reponse(cas_num, "1. a\n2) b")["details"]["format"][
                "reussi"
            ]
        )
        self.assertFalse(ev.scorer_reponse(cas_num, "1. a\nb")["reussi"])

        cas_puces = _cas(
            attendus={"mots_cles": ["a"], "format": {"liste_a_puces": True}}
        )
        self.assertTrue(ev.scorer_reponse(cas_puces, "- a\n* b\n• c")["reussi"])
        self.assertFalse(ev.scorer_reponse(cas_puces, "a\n- b")["reussi"])

    def test_alternatives_une_seule_suffit_et_label(self) -> None:
        cas = _cas(
            attendus={"mots_cles": [["rouge", "verte"], "voiture"]},
            interdit=[],
        )
        resultat = ev.scorer_reponse(cas, "La voiture est verte.")
        self.assertTrue(resultat["reussi"])
        manquant = ev.scorer_reponse(cas, "La voiture est bleue.")
        self.assertEqual(
            manquant["details"]["mots_cles_manquants"], ["rouge | verte"]
        )


class TestFakeEtRapport(unittest.TestCase):
    def test_fake_provider_hors_ligne(self) -> None:
        provider = ev.FakeProvider({"q": "r"})
        self.assertEqual(provider.name, "fake")
        self.assertTrue(provider.is_available())
        self.assertEqual(
            provider.chat([{"role": "user", "content": "q"}]), "r"
        )
        self.assertEqual(
            provider.chat(
                [
                    {"role": "system", "content": "sys"},
                    {"role": "user", "content": "inconnu"},
                ]
            ),
            "Reponse factice hors ligne.",
        )
        self.assertEqual(len(provider.appels), 2)

    def test_construire_provider_fake_et_inconnu(self) -> None:
        cas, _ = ev.charger_golden(GOLDEN)
        provider = ev.construire_provider("fake", cas=cas[:2])
        self.assertIsInstance(provider, ev.FakeProvider)
        reponse = provider.chat(
            [{"role": "user", "content": cas[0]["prompt"]}]
        )
        self.assertEqual(reponse, ev.reponse_simulee(cas[0]))
        with self.assertRaises(ev.ConfigurationProviderError):
            ev.construire_provider("inexistant")

    def test_executer_evaluations_fake_tous_reussis(self) -> None:
        cas, erreurs = ev.charger_golden(GOLDEN)
        self.assertEqual(erreurs, [])
        provider = ev.construire_provider("fake", cas=cas)
        rapport = ev.executer_evaluations(
            cas, provider, provider_label="fake", golden_label="golden-test"
        )
        self.assertEqual(rapport["schema"], 1)
        self.assertEqual(rapport["outil"], "miles-evals")
        self.assertEqual(rapport["provider"], "fake")
        self.assertEqual(rapport["golden"], "golden-test")
        self.assertEqual(rapport["total"], len(cas))
        self.assertEqual(rapport["reussis"], len(cas))
        self.assertEqual(rapport["score_moyen"], 1.0)
        self.assertEqual(
            rapport["par_langue"]["fr"]["total"]
            + rapport["par_langue"]["en"]["total"],
            len(cas),
        )
        self.assertEqual(len(rapport["resultats"]), len(cas))
        for resultat in rapport["resultats"]:
            self.assertTrue(resultat["reussi"])
            self.assertEqual(resultat["statut"], "ok")
            self.assertIsNone(resultat["erreur"])
            self.assertEqual(resultat["score"], 1.0)
            self.assertTrue(resultat["reponse_apercu"])
        self.assertIn("T", rapport["date_utc"])
        json.dumps(rapport, ensure_ascii=False)  # sérialisable

    def test_executer_evaluations_limite(self) -> None:
        cas, _ = ev.charger_golden(GOLDEN)
        provider = ev.construire_provider("fake", cas=cas)
        rapport = ev.executer_evaluations(cas, provider, limite=3)
        self.assertEqual(rapport["total"], 3)
        self.assertEqual(
            [r["id"] for r in rapport["resultats"]],
            [c["id"] for c in cas[:3]],
        )
        for invalide in (0, -1, True):
            with self.assertRaises(ValueError):
                ev.executer_evaluations(cas, provider, limite=invalide)

    def test_echecs_erreurs_provider_et_scores(self) -> None:
        cas = [
            _cas(id="c1", langue="fr", prompt="p1"),
            _cas(id="c2", langue="fr", prompt="p2"),
            _cas(id="c3", langue="en", prompt="p3"),
            _cas(id="c4", langue="en", prompt="p4"),
        ]
        provider = ProviderFiabilise(
            reponses={
                "p1": "alpha beta",  # mot-clé ok mais interdit présent -> 1/2
                "p3": "   ",
                "p4": "alpha",
            },
            erreurs={
                "p2": AIProviderError(
                    "panne sk-supersecret123456 api_key=valeur-privee"
                )
            },
        )
        rapport = ev.executer_evaluations(cas, provider, provider_label="test")
        par_id = {r["id"]: r for r in rapport["resultats"]}
        self.assertEqual(par_id["c1"]["statut"], "echec")
        self.assertEqual(par_id["c1"]["score"], 0.5)
        self.assertFalse(par_id["c1"]["reussi"])
        self.assertIsNone(par_id["c1"]["erreur"])
        self.assertEqual(
            par_id["c1"]["details"]["interdits_trouves"], ["beta"]
        )
        self.assertEqual(par_id["c2"]["statut"], "erreur")
        self.assertEqual(par_id["c2"]["score"], 0.0)
        self.assertEqual(par_id["c2"]["erreur"], "erreur_fournisseur:AIProviderError")
        self.assertEqual(par_id["c2"]["reponse_apercu"], "")
        self.assertEqual(par_id["c3"]["statut"], "erreur")
        self.assertEqual(par_id["c3"]["erreur"], "reponse_vide")
        self.assertEqual(par_id["c4"]["statut"], "ok")
        self.assertTrue(par_id["c4"]["reussi"])
        self.assertEqual(rapport["total"], 4)
        self.assertEqual(rapport["reussis"], 1)
        self.assertEqual(rapport["score_moyen"], 0.375)
        self.assertEqual(
            rapport["par_langue"]["fr"],
            {"total": 2, "reussis": 0, "score_moyen": 0.25},
        )
        self.assertEqual(
            rapport["par_langue"]["en"],
            {"total": 2, "reussis": 1, "score_moyen": 0.5},
        )
        texte_rapport = json.dumps(rapport, ensure_ascii=False)
        for secret in (
            "sk-supersecret123456",
            "valeur-privee",
            "api_key=",
            "panne",
        ):
            self.assertNotIn(secret, texte_rapport)

    def test_apercu_reponse_expurge_et_borne(self) -> None:
        cas = [
            _cas(
                id="secret",
                prompt="p1",
                attendus={"mots_cles": ["alpha"], "format": None},
                interdit=[],
            ),
            _cas(
                id="long",
                prompt="p2",
                attendus={"mots_cles": ["alpha"], "format": None},
                interdit=[],
            ),
        ]
        provider = ProviderFiabilise(
            reponses={
                "p1": "alpha api_key=valeur-tres-privee",
                "p2": "alpha " + "x" * 1000,
            }
        )
        rapport = ev.executer_evaluations(cas, provider)
        par_id = {r["id"]: r for r in rapport["resultats"]}
        self.assertEqual(par_id["secret"]["statut"], "ok")
        self.assertNotIn("valeur-tres-privee", par_id["secret"]["reponse_apercu"])
        self.assertIn("[REDACTED]", par_id["secret"]["reponse_apercu"])
        self.assertLessEqual(len(par_id["long"]["reponse_apercu"]), ev.LONGUEUR_APERCU)
        self.assertTrue(par_id["long"]["reponse_apercu"].endswith("…"))
        self.assertNotIn("valeur-tres-privee", json.dumps(rapport))


class TestCLI(unittest.TestCase):
    def test_dry_run_valide_sans_appel_provider(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            sortie = io.StringIO()
            erreurs = io.StringIO()
            with patch.object(
                ev, "construire_provider", side_effect=AssertionError("appelé")
            ), contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(
                erreurs
            ):
                code = ev.main(
                    [
                        "--dry-run",
                        "--golden",
                        str(GOLDEN),
                        "--json-out",
                        str(tmp / "dry.json"),
                    ]
                )
            self.assertEqual(code, 0, erreurs.getvalue())
            self.assertIn("Dry-run", sortie.getvalue())
            self.assertIn("17 cas", sortie.getvalue())
            self.assertIn("fr=9", sortie.getvalue())
            self.assertIn("en=8", sortie.getvalue())
            rapport = json.loads((tmp / "dry.json").read_text(encoding="utf-8"))
            self.assertEqual(rapport["mode"], "dry-run")
            self.assertTrue(rapport["valide"])
            self.assertEqual(rapport["total"], 17)
            self.assertEqual(rapport["par_langue"], {"fr": 9, "en": 8})
            self.assertIn("securite", rapport["categories"])

    def test_dry_run_golden_invalide_retourne_1(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            mauvais = _ecrire_golden(tmp, [{"id": "x"}])
            sortie = io.StringIO()
            erreurs = io.StringIO()
            with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(
                erreurs
            ):
                code = ev.main(
                    [
                        "--dry-run",
                        "--golden",
                        str(mauvais),
                        "--json-out",
                        str(tmp / "rapport.json"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("Golden set invalide", erreurs.getvalue())
            self.assertIn("ligne 1", erreurs.getvalue())
            self.assertFalse((tmp / "rapport.json").exists())

    def test_main_fake_limite_et_json_out(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            cible = tmp / "sous_dossier" / "rapport.json"
            sortie = io.StringIO()
            erreurs = io.StringIO()
            with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(
                erreurs
            ):
                code = ev.main(
                    [
                        "--provider",
                        "fake",
                        "--golden",
                        str(GOLDEN),
                        "--limit",
                        "2",
                        "--json-out",
                        str(cible),
                    ]
                )
            self.assertEqual(code, 0, erreurs.getvalue())
            self.assertIn("[OK]", sortie.getvalue())
            self.assertIn("2/2", sortie.getvalue())
            rapport = json.loads(cible.read_text(encoding="utf-8"))
            self.assertEqual(rapport["provider"], "fake")
            self.assertEqual(rapport["total"], 2)
            self.assertEqual(rapport["reussis"], 2)
            self.assertEqual(rapport["score_moyen"], 1.0)
            self.assertEqual(len(rapport["resultats"]), 2)

    def test_main_echec_qualite_retourne_1(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            sortie = io.StringIO()
            erreurs = io.StringIO()
            with patch.object(
                ev, "construire_provider", return_value=ev.FakeProvider()
            ), contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(
                erreurs
            ):
                code = ev.main(
                    [
                        "--provider",
                        "fake",
                        "--golden",
                        str(GOLDEN),
                        "--limit",
                        "1",
                        "--json-out",
                        str(tmp / "rapport.json"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("[ECHEC]", sortie.getvalue())
            self.assertIn("0/1", sortie.getvalue())
            rapport = json.loads(
                (tmp / "rapport.json").read_text(encoding="utf-8")
            )
            self.assertEqual(rapport["reussis"], 0)
            self.assertEqual(rapport["resultats"][0]["statut"], "echec")

    def test_main_erreur_fournisseur_sans_secret_dans_rapport(self) -> None:
        class ProviderEnPanne:
            def chat(self, messages):
                raise AIProviderError(
                    "echec sk-secret-du-rapport api_key=confidentiel"
                )

        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            cible = tmp / "rapport.json"
            sortie = io.StringIO()
            erreurs = io.StringIO()
            with patch.object(
                ev, "construire_provider", return_value=ProviderEnPanne()
            ), contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(
                erreurs
            ):
                code = ev.main(
                    [
                        "--provider",
                        "fake",
                        "--golden",
                        str(GOLDEN),
                        "--limit",
                        "1",
                        "--json-out",
                        str(cible),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("[ERREUR]", sortie.getvalue())
            texte = cible.read_text(encoding="utf-8")
            for secret in ("sk-secret-du-rapport", "confidentiel", "api_key="):
                self.assertNotIn(secret, texte)
            rapport = json.loads(texte)
            self.assertEqual(rapport["resultats"][0]["statut"], "erreur")
            self.assertEqual(rapport["resultats"][0]["score"], 0.0)
            self.assertEqual(
                rapport["resultats"][0]["erreur"],
                "erreur_fournisseur:AIProviderError",
            )


class TestConfigurationFournisseurs(unittest.TestCase):
    def test_openai_compat_non_configure_sans_reseau(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            with patch.dict(
                os.environ, _env_sans_miles(tmp), clear=True
            ), patch(
                "socket.getaddrinfo",
                side_effect=AssertionError("DNS interdit"),
            ):
                with self.assertRaises(ev.ConfigurationProviderError) as ctx:
                    ev.construire_provider(
                        "openai_compat", config_path=str(tmp / "absent.json")
                    )
            self.assertIn("incomplète", str(ctx.exception))
            self.assertIn("MILES_OPENAI_COMPAT_BASE_URL", str(ctx.exception))

    def test_local_non_configure_sans_reseau(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            with patch.dict(
                os.environ, _env_sans_miles(tmp), clear=True
            ), patch(
                "socket.getaddrinfo",
                side_effect=AssertionError("DNS interdit"),
            ), patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("réseau interdit"),
            ):
                with self.assertRaises(ev.ConfigurationProviderError) as ctx:
                    ev.construire_provider(
                        "local", config_path=str(tmp / "absent.json")
                    )
            self.assertIn("incomplète", str(ctx.exception))
            self.assertIn("local_base_url", str(ctx.exception))

    def test_remote_non_configure_sans_reseau(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            with patch.dict(
                os.environ, _env_sans_miles(tmp), clear=True
            ), patch(
                "socket.getaddrinfo",
                side_effect=AssertionError("DNS interdit"),
            ):
                with self.assertRaises(ev.ConfigurationProviderError) as ctx:
                    ev.construire_provider(
                        "remote", config_path=str(tmp / "absent.json")
                    )
            self.assertIn("incomplète", str(ctx.exception))

    def test_main_configuration_incomplete_retourne_2_sans_reseau(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            sortie = io.StringIO()
            erreurs = io.StringIO()
            with patch.dict(
                os.environ, _env_sans_miles(tmp), clear=True
            ), patch(
                "socket.getaddrinfo",
                side_effect=AssertionError("DNS interdit"),
            ), contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(
                erreurs
            ):
                code_openai = ev.main(
                    [
                        "--provider",
                        "openai_compat",
                        "--golden",
                        str(GOLDEN),
                        "--config",
                        str(tmp / "absent.json"),
                    ]
                )
                code_remote = ev.main(
                    [
                        "--provider",
                        "remote",
                        "--golden",
                        str(GOLDEN),
                        "--config",
                        str(tmp / "absent.json"),
                    ]
                )
                code_local = ev.main(
                    [
                        "--provider",
                        "local",
                        "--golden",
                        str(GOLDEN),
                        "--config",
                        str(tmp / "absent.json"),
                    ]
                )
            self.assertEqual(code_openai, 2)
            self.assertEqual(code_remote, 2)
            self.assertEqual(code_local, 2)
            self.assertIn("openai_compat", erreurs.getvalue())
            self.assertIn("distante", erreurs.getvalue())
            self.assertIn("locale", erreurs.getvalue())

    def test_remote_config_json_construit_sans_reseau(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            config = tmp / "config.json"
            config.write_text(
                json.dumps(
                    {
                        "remote_base_url": "http://127.0.0.1:9/v1",
                        "remote_model": "modele-test",
                        "remote_timeout": 3,
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ, _env_sans_miles(tmp), clear=True
            ), patch(
                "socket.getaddrinfo",
                side_effect=AssertionError("DNS interdit"),
            ):
                provider = ev.construire_provider(
                    "remote", config_path=str(config)
                )
            from app.ai_providers.remote import RemoteProvider

            self.assertIsInstance(provider, RemoteProvider)
            self.assertTrue(provider.name.startswith("remote"))
            self.assertIn("127.0.0.1:9", provider.name)

    def test_local_config_json_construit_sans_reseau(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            config = tmp / "config.json"
            config.write_text(
                json.dumps(
                    {
                        "local_base_url": "http://127.0.0.1:11999",
                        "local_model": "modele-local-test",
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ, _env_sans_miles(tmp), clear=True
            ), patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("réseau interdit"),
            ):
                provider = ev.construire_provider(
                    "local", config_path=str(config)
                )
            from app.ai_providers.local import LocalProvider

            self.assertIsInstance(provider, LocalProvider)
            self.assertIn("127.0.0.1:11999", provider.name)

    def test_openai_compat_url_non_https_refusee_sans_fuite(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            env = _env_sans_miles(
                tmp,
                MILES_OPENAI_COMPAT_BASE_URL="http://exemple.invalid",
                MILES_OPENAI_COMPAT_MODEL="modele-test",
                MILES_OPENAI_COMPAT_API_KEY="sk-cle-qui-ne-doit-pas-fuiter",
            )
            with patch.dict(os.environ, env, clear=True), patch(
                "socket.getaddrinfo",
                side_effect=AssertionError("DNS interdit"),
            ):
                with self.assertRaises(ev.ConfigurationProviderError) as ctx:
                    ev.construire_provider("openai_compat")
            message = str(ctx.exception)
            self.assertIn("openai_compat", message)
            self.assertIn("HTTPS", message)
            self.assertNotIn("sk-cle-qui-ne-doit-pas-fuiter", message)

    def test_config_invalide_message_sans_secret(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            tmp = Path(dossier)
            config = tmp / "config.json"
            config.write_text(
                '{"history_limit": -1, "remote_model": "sk-secret-config"}',
                encoding="utf-8",
            )
            with patch.dict(os.environ, _env_sans_miles(tmp), clear=True):
                with self.assertRaises(ev.ConfigurationProviderError) as ctx:
                    ev.construire_provider("remote", config_path=str(config))
            self.assertNotIn("sk-secret-config", str(ctx.exception))

    def test_ecrire_rapport_json_cree_parents_et_utf8(self) -> None:
        with tempfile.TemporaryDirectory(prefix="miles_evals_") as dossier:
            cible = Path(dossier) / "a" / "b" / "rapport.json"
            ev.ecrire_rapport_json({"texte": "évaluation"}, cible)
            self.assertEqual(
                json.loads(cible.read_text(encoding="utf-8")),
                {"texte": "évaluation"},
            )


if __name__ == "__main__":
    unittest.main()
