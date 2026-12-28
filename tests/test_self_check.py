"""Tests de l'auto-critique / double vérification (app/core/self_check.py).

Tout est hors ligne : les fournisseurs sont des objets factices injectés.
"""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from app.ai_providers.base import AIProvider
from app.core.self_check import (
    FORMAT_CRITIQUE,
    MAX_CHARS_DEFAUT,
    PROMPT_SYSTEME_CRITIQUE,
    ResultatVerification,
    VERDICT_CORRIGER,
    VERDICT_INCONNU,
    VERDICT_OK,
    borner_texte,
    construire_messages_critique,
    parser_sortie_critique,
    verifier_reponse,
)


class ScriptedProvider:
    """Fournisseur factice qui retourne une sortie fixe ou lève une erreur."""

    def __init__(self, sortie=None, *, erreur=None):
        self.sortie = sortie
        self.erreur = erreur
        self.messages_recus = []

    def chat(self, messages):
        self.messages_recus.append(messages)
        if self.erreur is not None:
            raise self.erreur
        return self.sortie


class ProviderConforme(AIProvider):
    """Sous-type minimal de l'interface AIProvider (compatibilité)."""

    def __init__(self, sortie: str) -> None:
        self._sortie = sortie
        self._name = "provider-test"

    @property
    def name(self) -> str:
        return self._name

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list[dict[str, str]]) -> str:
        return self._sortie


class TestVerifierReponseOK(unittest.TestCase):
    def test_verdict_ok_conserve_reponse_et_extrait_confiance_notes(self) -> None:
        critique = ScriptedProvider(
            "VERDICT: OK\n"
            "CONFIANCE: 92\n"
            "NOTES: Réponse fidèle à la question et prudente."
        )
        resultat = verifier_reponse(
            critique, "Combien font 2 + 2 ?", "La réponse est 4."
        )
        self.assertEqual(resultat.verdict, VERDICT_OK)
        self.assertAlmostEqual(resultat.confiance, 0.92)
        self.assertEqual(
            resultat.notes, "Réponse fidèle à la question et prudente."
        )
        self.assertEqual(resultat.reponse_finale, "La réponse est 4.")
        self.assertFalse(resultat.corrigee)
        # Le critique a reçu exactement un appel, avec le prompt système
        # et la question/réponse dans le message utilisateur.
        self.assertEqual(len(critique.messages_recus), 1)
        messages = critique.messages_recus[0]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertEqual(messages[0]["content"], PROMPT_SYSTEME_CRITIQUE)
        self.assertIn("Combien font 2 + 2 ?", messages[1]["content"])
        self.assertIn("La réponse est 4.", messages[1]["content"])
        self.assertIn("VERDICT", messages[0]["content"])

    def test_verdict_ok_preserve_les_espaces_de_la_reponse_originale(self) -> None:
        critique = ScriptedProvider("VERDICT: OK\nCONFIANCE: 50\nNOTES: RAS")
        original = "  réponse avec espaces  "
        resultat = verifier_reponse(critique, "q", original)
        self.assertEqual(resultat.reponse_finale, original)
        self.assertFalse(resultat.corrigee)

    def test_confiance_absente_utilise_valeur_neutre(self) -> None:
        critique = ScriptedProvider("VERDICT: OK\nNOTES: rien à signaler")
        resultat = verifier_reponse(critique, "q", "r")
        self.assertEqual(resultat.verdict, VERDICT_OK)
        self.assertAlmostEqual(resultat.confiance, 0.5)
        self.assertEqual(resultat.notes, "rien à signaler")

    def test_compatible_interface_aiprovider(self) -> None:
        resultat = verifier_reponse(
            ProviderConforme("VERDICT: OK\nCONFIANCE: 80\nNOTES: ok"),
            "question",
            "réponse",
        )
        self.assertEqual(resultat.verdict, VERDICT_OK)
        self.assertFalse(resultat.corrigee)

    def test_prompt_contient_le_format_attendu(self) -> None:
        self.assertIn("VERDICT: OK ou CORRIGER", FORMAT_CRITIQUE)
        self.assertIn("CONFIANCE", FORMAT_CRITIQUE)
        self.assertIn("NOTES", FORMAT_CRITIQUE)
        self.assertIn("REPONSE", FORMAT_CRITIQUE)
        self.assertIn("fidélité", PROMPT_SYSTEME_CRITIQUE)
        self.assertIn("incertitude", PROMPT_SYSTEME_CRITIQUE)


class TestVerifierReponseCorriger(unittest.TestCase):
    def test_corriger_avec_reponse_remplace_et_marque_corrigee(self) -> None:
        critique = ScriptedProvider(
            "VERDICT: CORRIGER\n"
            "CONFIANCE: 88\n"
            "NOTES: Le calcul est faux.\n"
            "REPONSE: 102"
        )
        resultat = verifier_reponse(critique, "17 × 6 ?", "101")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertAlmostEqual(resultat.confiance, 0.88)
        self.assertEqual(resultat.notes, "Le calcul est faux.")
        self.assertEqual(resultat.reponse_finale, "102")
        self.assertTrue(resultat.corrigee)

    def test_corriger_sans_reponse_conserve_original_sans_corriger(self) -> None:
        critique = ScriptedProvider(
            "VERDICT: CORRIGER\nCONFIANCE: 60\nNOTES: À revoir."
        )
        resultat = verifier_reponse(critique, "q", "réponse initiale")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertEqual(resultat.reponse_finale, "réponse initiale")
        self.assertFalse(resultat.corrigee)

    def test_corriger_reponse_identique_nest_pas_une_correction(self) -> None:
        critique = ScriptedProvider(
            "VERDICT: CORRIGER\nCONFIANCE: 70\nNOTES: RAS\n"
            "REPONSE: réponse initiale"
        )
        resultat = verifier_reponse(critique, "q", "réponse initiale")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertEqual(resultat.reponse_finale, "réponse initiale")
        self.assertFalse(resultat.corrigee)

    def test_correction_multiligne_avec_cloture_code(self) -> None:
        sortie = (
            "VERDICT: CORRIGER\n"
            "CONFIANCE: 90\n"
            "NOTES: Il manque une étape.\n"
            "La seconde étape est utile.\n"
            "REPONSE:\n"
            "```text\n"
            "1. Première étape\n"
            "2. Deuxième étape\n"
            "```\n"
        )
        resultat = parser_sortie_critique(sortie, reponse_originale="brouillon")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertTrue(resultat.corrigee)
        self.assertEqual(
            resultat.reponse_finale, "1. Première étape\n2. Deuxième étape"
        )
        self.assertEqual(
            resultat.notes, "Il manque une étape.\nLa seconde étape est utile."
        )

    def test_verdict_corriger_seul_sans_champs(self) -> None:
        resultat = parser_sortie_critique("CORRIGER", reponse_originale="orig")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertFalse(resultat.corrigee)
        self.assertEqual(resultat.reponse_finale, "orig")


class TestParserTolerant(unittest.TestCase):
    def test_markdown_et_casse_et_pourcentage(self) -> None:
        sortie = (
            "**Verdict :** ok\n"
            "**Confiance :** 87 %\n"
            "**Notes :** Réponse correcte.\n"
        )
        resultat = parser_sortie_critique(sortie, reponse_originale="r")
        self.assertEqual(resultat.verdict, VERDICT_OK)
        self.assertAlmostEqual(resultat.confiance, 0.87)
        self.assertEqual(resultat.notes, "Réponse correcte.")

    def test_separateur_egal_et_libelles_anglais(self) -> None:
        sortie = (
            "verdict = corrige\n"
            "confidence: 0.75\n"
            "notes: Missing step.\n"
            "corrected response: Complete answer\n"
        )
        resultat = parser_sortie_critique(sortie, reponse_originale="old")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertAlmostEqual(resultat.confiance, 0.75)
        self.assertEqual(resultat.notes, "Missing step.")
        self.assertEqual(resultat.reponse_finale, "Complete answer")
        self.assertTrue(resultat.corrigee)

    def test_libelle_accentue_rep_response_corrigee(self) -> None:
        sortie = (
            "VERDICT: À CORRIGER\n"
            "CONFIANCE: 80\n"
            "NOTES: Reformulation.\n"
            "RÉPONSE CORRIGÉE: Texte corrigé avec accents.\n"
        )
        resultat = parser_sortie_critique(sortie, reponse_originale="ancien")
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertEqual(resultat.reponse_finale, "Texte corrigé avec accents.")
        self.assertTrue(resultat.corrigee)

    def test_variantes_de_verdict(self) -> None:
        attendus = {
            "VERDICT: VALIDE": VERDICT_OK,
            "VERDICT: OK (rien à corriger)": VERDICT_OK,
            "VERDICT: CORRIGÉ": VERDICT_CORRIGER,
            "VERDICT: CORRIGÉE": VERDICT_CORRIGER,
            "VERDICT: CORRIGEE": VERDICT_CORRIGER,
            "VERDICT: A CORRIGÉE": VERDICT_CORRIGER,
            "VERDICT: A REVOIR": VERDICT_CORRIGER,
            "VERDICT: PEUT-ETRE": VERDICT_INCONNU,
            "VERDICT:": VERDICT_INCONNU,
        }
        for sortie, attendu in attendus.items():
            with self.subTest(sortie=sortie):
                self.assertEqual(
                    parser_sortie_critique(sortie, reponse_originale="r").verdict,
                    attendu,
                )

    def test_formats_de_confiance(self) -> None:
        cas = [
            ("CONFIANCE: 0.4", 0.4),
            ("CONFIANCE: 0,85", 0.85),
            ("CONFIANCE: 87 %", 0.87),
            ("CONFIANCE: 250", 1.0),
            ("CONFIANCE: -10", 0.0),
            ("CONFIANCE: elevee", 0.8),
            ("CONFIANCE: faible", 0.25),
            ("CONFIANCE: moyenne", 0.5),
        ]
        for ligne, attendu in cas:
            with self.subTest(ligne=ligne):
                sortie = f"VERDICT: OK\n{ligne}\nNOTES: x"
                resultat = parser_sortie_critique(sortie, reponse_originale="r")
                self.assertAlmostEqual(resultat.confiance, attendu)

    def test_sortie_entouree_de_texte_avant_le_verdict(self) -> None:
        sortie = (
            "Voici mon analyse rapide.\n"
            "VERDICT: OK\n"
            "CONFIANCE: 70\n"
            "NOTES: Conforme.\n"
        )
        resultat = parser_sortie_critique(sortie, reponse_originale="r")
        self.assertEqual(resultat.verdict, VERDICT_OK)
        self.assertEqual(resultat.notes, "Conforme.")


class TestRepliSur(unittest.TestCase):
    def test_sorties_illisibles_donnent_verdict_inconnu(self) -> None:
        for sortie in ("", "   \n\t ", "blablabla sans verdict", None, 12345):
            with self.subTest(sortie=sortie):
                resultat = parser_sortie_critique(
                    sortie, reponse_originale="réponse d'origine"
                )
                self.assertEqual(resultat.verdict, VERDICT_INCONNU)
                self.assertEqual(resultat.confiance, 0.0)
                self.assertEqual(resultat.reponse_finale, "réponse d'origine")
                self.assertFalse(resultat.corrigee)
                self.assertTrue(resultat.notes)

    def test_exception_provider_repli_sans_fuite_de_secret(self) -> None:
        erreur = RuntimeError(
            "échec réseau sk-secret123456 api_key=valeur-tres-privee"
        )
        critique = ScriptedProvider(erreur=erreur)
        resultat = verifier_reponse(critique, "q", "réponse d'origine")
        self.assertEqual(resultat.verdict, VERDICT_INCONNU)
        self.assertEqual(resultat.confiance, 0.0)
        self.assertEqual(resultat.reponse_finale, "réponse d'origine")
        self.assertFalse(resultat.corrigee)
        self.assertIn("RuntimeError", resultat.notes)
        for interdit in (
            "sk-secret123456",
            "valeur-tres-privee",
            "échec réseau",
        ):
            self.assertNotIn(interdit, resultat.notes)

    def test_provider_none_ou_sans_chat(self) -> None:
        for provider in (None, object(), "texte"):
            with self.subTest(provider=provider):
                resultat = verifier_reponse(provider, "q", "orig")
                self.assertEqual(resultat.verdict, VERDICT_INCONNU)
                self.assertEqual(resultat.confiance, 0.0)
                self.assertEqual(resultat.reponse_finale, "orig")
                self.assertFalse(resultat.corrigee)

    def test_critique_retourne_none_ou_vide(self) -> None:
        for sortie in (None, "", "   "):
            with self.subTest(sortie=sortie):
                critique = ScriptedProvider(sortie)
                resultat = verifier_reponse(critique, "q", "orig")
                self.assertEqual(resultat.verdict, VERDICT_INCONNU)
                self.assertEqual(resultat.reponse_finale, "orig")
                self.assertFalse(resultat.corrigee)

    def test_critique_provider_distinct_prioritaire(self) -> None:
        principal = ScriptedProvider("VERDICT: OK\nCONFIANCE: 99\nNOTES: principal")
        second = ScriptedProvider(
            "VERDICT: CORRIGER\nCONFIANCE: 80\nNOTES: second\nREPONSE: corrigé"
        )
        resultat = verifier_reponse(
            principal,
            "q",
            "orig",
            critique_provider=second,
        )
        self.assertEqual(len(principal.messages_recus), 0)
        self.assertEqual(len(second.messages_recus), 1)
        self.assertEqual(resultat.reponse_finale, "corrigé")
        self.assertTrue(resultat.corrigee)

    def test_parametres_optionnels_positionnels(self) -> None:
        principal = ScriptedProvider("VERDICT: OK\nCONFIANCE: 99\nNOTES: principal")
        second = ScriptedProvider(
            "VERDICT: CORRIGER\nCONFIANCE: 80\nNOTES: second\nREPONSE: corrigé"
        )
        resultat = verifier_reponse(principal, "q", "orig", second, 120)
        self.assertEqual(len(principal.messages_recus), 0)
        self.assertEqual(resultat.reponse_finale, "corrigé")
        self.assertTrue(resultat.corrigee)

    def test_provider_et_sortie_pathologiques_sans_lever(self) -> None:
        class ProviderPathologique:
            @property
            def chat(self):
                raise RuntimeError("secret-ne-doit-pas-fuiter")

        resultat = verifier_reponse(ProviderPathologique(), "q", "orig")
        self.assertEqual(resultat.verdict, VERDICT_INCONNU)
        self.assertEqual(resultat.reponse_finale, "orig")
        self.assertIn("RuntimeError", resultat.notes)
        self.assertNotIn("secret-ne-doit-pas-fuiter", resultat.notes)

        class SortiePathologique:
            def __str__(self):
                raise ValueError("secret-sortie")

        resultat = verifier_reponse(
            ScriptedProvider(SortiePathologique()), "q", "orig"
        )
        self.assertEqual(resultat.verdict, VERDICT_INCONNU)
        self.assertEqual(resultat.reponse_finale, "orig")
        self.assertIn("ValueError", resultat.notes)
        self.assertNotIn("secret-sortie", resultat.notes)

    def test_critique_distinct_en_echec_ne_bascule_pas_sur_principal(self) -> None:
        principal = ScriptedProvider("VERDICT: OK\nCONFIANCE: 99\nNOTES: ok")
        second = ScriptedProvider(erreur=ValueError("panne du second"))
        resultat = verifier_reponse(
            principal, "q", "orig", critique_provider=second
        )
        self.assertEqual(len(principal.messages_recus), 0)
        self.assertEqual(resultat.verdict, VERDICT_INCONNU)
        self.assertEqual(resultat.reponse_finale, "orig")
        self.assertFalse(resultat.corrigee)


class TestSecretsEtBornes(unittest.TestCase):
    def test_prompts_expurges_aucun_secret_envoye(self) -> None:
        question = "Ma clé est sk-supersecret123456, que faire ?"
        reponse = "Voici api_key=valeur-privee-42 et Bearer jeton-tres-long-99"
        critique = ScriptedProvider(
            "VERDICT: OK\nCONFIANCE: 80\n"
            "NOTES: Attention token=abcdef123456 et sk-autre-secret789"
        )
        resultat = verifier_reponse(critique, question, reponse)
        messages = critique.messages_recus[0]
        tout_le_prompt = "\n".join(m["content"] for m in messages)
        for secret in (
            "sk-supersecret123456",
            "valeur-privee-42",
            "jeton-tres-long-99",
        ):
            self.assertNotIn(secret, tout_le_prompt)
        self.assertIn("[REDACTED]", tout_le_prompt)
        for secret in ("abcdef123456", "sk-autre-secret789"):
            self.assertNotIn(secret, resultat.notes)
        self.assertIn("[REDACTED]", resultat.notes)

    def test_prompt_borne_la_question_et_la_reponse(self) -> None:
        question = "Q" * 1000
        reponse = "R" * 2000
        messages = construire_messages_critique(
            question, reponse, max_chars=100
        )
        contenu = messages[1]["content"]
        self.assertLessEqual(len(contenu), 2 * 100 + 200)
        bloc_question = contenu.split("REPONSE A VERIFIER:")[0]
        bloc_reponse = contenu.split("REPONSE A VERIFIER:")[1].split(
            "Vérifie la réponse"
        )[0]
        self.assertLessEqual(len(bloc_question), 100 + len("QUESTION:\n\n\n"))
        self.assertLessEqual(len(bloc_reponse), 100 + 10)
        self.assertIn("…", contenu)

    def test_notes_et_correction_bornees(self) -> None:
        critique = ScriptedProvider(
            "VERDICT: CORRIGER\n"
            "CONFIANCE: 80\n"
            "NOTES: " + "N" * 500 + "\n"
            "REPONSE: " + "X" * 500
        )
        resultat = verifier_reponse(
            critique, "q", "réponse d'origine", max_chars=50
        )
        self.assertEqual(resultat.verdict, VERDICT_CORRIGER)
        self.assertTrue(resultat.corrigee)
        self.assertLessEqual(len(resultat.notes), 50)
        self.assertLessEqual(len(resultat.reponse_finale), 50)
        self.assertTrue(resultat.reponse_finale.startswith("X"))

    def test_borner_texte_et_bornes_invalides(self) -> None:
        self.assertEqual(borner_texte("abc", 3), "abc")
        self.assertEqual(borner_texte("abcd", 3), "ab…")
        self.assertEqual(borner_texte("abc", 1), "…")
        self.assertEqual(
            len(borner_texte("a" * (MAX_CHARS_DEFAUT + 10), 0)),
            MAX_CHARS_DEFAUT,
        )
        self.assertEqual(
            len(borner_texte("a" * (MAX_CHARS_DEFAUT + 10), -5)),
            MAX_CHARS_DEFAUT,
        )
        self.assertEqual(
            len(borner_texte("a" * (MAX_CHARS_DEFAUT + 10), True)),
            MAX_CHARS_DEFAUT,
        )
        self.assertEqual(
            len(borner_texte("a" * (MAX_CHARS_DEFAUT + 10), "10")),
            MAX_CHARS_DEFAUT,
        )
        self.assertEqual(borner_texte(None, 10), "")

    def test_max_chars_invalide_dans_verifier_reponse_ne_leve_pas(self) -> None:
        critique = ScriptedProvider("VERDICT: OK\nCONFIANCE: 50\nNOTES: ok")
        resultat = verifier_reponse(
            critique, "q", "r", max_chars=0
        )
        self.assertEqual(resultat.verdict, VERDICT_OK)
        messages = critique.messages_recus[0]
        self.assertIn("q", messages[1]["content"])

    def test_resultat_verification_est_immuable(self) -> None:
        resultat = ResultatVerification(
            verdict=VERDICT_OK,
            confiance=0.5,
            notes="",
            reponse_finale="r",
            corrigee=False,
        )
        with self.assertRaises(FrozenInstanceError):
            resultat.verdict = VERDICT_CORRIGER  # type: ignore[misc]
        self.assertEqual(
            set(resultat.__dataclass_fields__),
            {"verdict", "confiance", "notes", "reponse_finale", "corrigee"},
        )


if __name__ == "__main__":
    unittest.main()
