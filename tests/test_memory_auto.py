"""Tests de la mémoire automatique (heuristiques locales, hors ligne).

Invariants vérifiés :
- résumé de session extractif, compact, borné et déterministe ;
- extraction prudente de faits/préférences durables, avec confiance,
  déduplication (normalisation + similarité), plafond par session ;
- aucun secret (clé API, mot de passe, jeton) n'est extrait ni stocké ;
- les candidats sont TOUJOURS des hypothèses (jamais des faits) et ne
  deviennent des faits que par confirmation humaine explicite ;
- TTL des candidats en attente, persistance après redémarrage ;
- commandes CLI `/resume`, `/souvenirs-auto`, `/confirmer-auto`, `/quit`.
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock

from app.config.settings import Settings
from app.interface.cli import CLI
from app.memory.auto_memory import (
    MARQUEUR_SECRET_MASQUE,
    MAX_CANDIDATS_SESSION,
    TTL_DEFAUT_JOURS,
    analyser_session,
    confirmer_candidat_auto,
    contient_secret,
    enregistrer_candidats,
    extraire_candidats,
    lister_candidats_auto,
    masquer_secrets_fr,
    normaliser_texte,
    purger_candidats_expires,
    resume_session,
    similarite_texte,
)
from app.memory.persistent import PersistentMemory


def _run(cli: CLI, command: str) -> str:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        cli._handle_command(command)
    return buffer.getvalue()


class _EchoProvider:
    """Fournisseur factice minimal pour simuler une session complète."""

    name = "echo-test"

    def chat(self, messages: list[dict[str, str]]) -> str:
        return "Décision : on continue."


class _BaseMemoireAuto(unittest.TestCase):
    def setUp(self) -> None:
        self._dossier = tempfile.mkdtemp(prefix="miles-auto-memoire-")
        self.addCleanup(shutil.rmtree, self._dossier, True)
        self.db_path = os.path.join(self._dossier, "memory.db")
        self.memoire = PersistentMemory(enabled=True, db_path=self.db_path)
        self.addCleanup(self.memoire.close)


# ---------------------------------------------------------------------------
# Résumé de session
# ---------------------------------------------------------------------------


class TestResumeSession(unittest.TestCase):
    def test_resume_vide(self) -> None:
        self.assertEqual(resume_session([]), "")
        self.assertEqual(resume_session(None), "")
        self.assertEqual(resume_session([{"role": "system", "content": "sys"}]), "")

    def test_resume_sections_sujets_decisions_actions(self) -> None:
        messages = [
            {"role": "user", "content": "Je veux organiser le voyage à Lyon."},
            {"role": "assistant", "content": "Décision : nous partons vendredi."},
            {"role": "user", "content": "Il faut réserver le train et préparer les valises."},
        ]
        resume = resume_session(messages)
        self.assertIn("Sujets récents", resume)
        self.assertIn("Lyon", resume)
        self.assertIn("Décisions", resume)
        self.assertIn("vendredi", resume)
        self.assertIn("Actions", resume)
        self.assertIn("réserver le train", resume)

    def test_resume_deterministe(self) -> None:
        messages = [
            {"role": "user", "content": "Je préfère le thé vert."},
            {"role": "assistant", "content": "Décision : on garde le plan A."},
            {"role": "user", "content": "Je dois tester le module demain."},
        ]
        self.assertEqual(resume_session(messages), resume_session(messages))

    def test_resume_borne_en_taille(self) -> None:
        messages = [
            {"role": "user", "content": "Sujet très long " + "x" * 500},
            {"role": "assistant", "content": "Décision : " + "y" * 500},
        ]
        for max_chars in (0, 10, 60, 150, 600):
            resume = resume_session(messages, max_chars=max_chars)
            self.assertLessEqual(len(resume), max_chars)

    def test_resume_expurge_les_secrets(self) -> None:
        messages = [
            {
                "role": "user",
                "content": "Mon mot de passe est sk-abcdef1234567890.",
            }
        ]
        resume = resume_session(messages)
        self.assertNotIn("sk-abcdef1234567890", resume)
        self.assertIn(MARQUEUR_SECRET_MASQUE, resume)

    def test_resume_masque_secrets_fr(self) -> None:
        cas = [
            ("Mon mot de passe est Hunter2!", "Hunter2"),
            ("Mon jeton est abcdef123", "abcdef123"),
            ("Ma clé API est abcdef123456", "abcdef123456"),
        ]
        for texte, secret in cas:
            with self.subTest(texte=texte):
                resume = resume_session([{"role": "user", "content": texte}])
                self.assertNotIn(secret, resume)
                self.assertIn(MARQUEUR_SECRET_MASQUE, resume)
                # Aucun fragment du secret ne doit subsister.
                self.assertNotIn(secret.lower(), resume.lower())

    def test_resume_masque_secrets_fr_assistant_et_phrases_mélangées(self) -> None:
        messages = [
            {
                "role": "user",
                "content": (
                    "Je veux organiser le voyage à Lyon. "
                    "Mon mot de passe est Hunter2!"
                ),
            },
            {
                "role": "assistant",
                "content": "Décision : mon jeton est abcdef123.",
            },
        ]
        resume = resume_session(messages)
        self.assertIn("Lyon", resume)
        self.assertNotIn("Hunter2", resume)
        self.assertNotIn("abcdef123", resume)
        self.assertIn(MARQUEUR_SECRET_MASQUE, resume)

    def test_masquer_secrets_fr_phrase_sure_inchangee(self) -> None:
        self.assertEqual(
            masquer_secrets_fr("Je préfère le thé vert."),
            "Je préfère le thé vert.",
        )
        masque = masquer_secrets_fr("Mon mot de passe est Hunter2!")
        self.assertNotIn("Hunter2", masque)
        self.assertEqual(masque, MARQUEUR_SECRET_MASQUE)

    def test_resume_accepte_des_objets_message(self) -> None:
        from app.core.conversation import Message

        messages = [
            Message(role="user", content="Je veux tester la mémoire."),
            Message(role="assistant", content="Décision : on teste hors ligne."),
        ]
        resume = resume_session(messages)
        self.assertIn("tester la mémoire", resume)
        self.assertIn("hors ligne", resume)


# ---------------------------------------------------------------------------
# Extraction de candidats
# ---------------------------------------------------------------------------


class TestExtractionCandidats(unittest.TestCase):
    def test_detecte_identite_preference_projet_explicite(self) -> None:
        messages = [
            {"role": "user", "content": "Je m'appelle Alice."},
            {"role": "user", "content": "Je préfère le thé vert."},
            {"role": "user", "content": "Mon projet MILES est un assistant local."},
            {"role": "user", "content": "Souviens-toi que je travaille le lundi."},
        ]
        candidats = extraire_candidats(messages)
        contenus = [c["content"] for c in candidats]
        self.assertIn("Je m'appelle Alice.", contenus)
        self.assertIn("Je préfère le thé vert.", contenus)
        self.assertIn("Mon projet MILES est un assistant local.", contenus)
        self.assertIn("Je travaille le lundi.", contenus)
        for candidat in candidats:
            self.assertEqual(candidat["kind"], "hypothese")
            self.assertEqual(candidat["source"], "auto")
            self.assertEqual(candidat["status"], "pending")
            self.assertTrue(candidat["category"].startswith("auto:"))
            self.assertGreater(candidat["confidence"], 0.0)
            self.assertLessEqual(candidat["confidence"], 1.0)
        # Tri par confiance décroissante.
        scores = [c["confidence"] for c in candidats]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_detecte_mon_nom_est(self) -> None:
        candidats = extraire_candidats(
            [{"role": "user", "content": "Mon nom est Bob."}]
        )
        self.assertEqual(len(candidats), 1)
        self.assertEqual(candidats[0]["content"], "Je m'appelle Bob.")
        self.assertEqual(candidats[0]["category"], "auto:identite")

    def test_ignore_assistant_questions_et_bruit(self) -> None:
        messages = [
            {"role": "assistant", "content": "Je m'appelle MILES."},
            {"role": "user", "content": "Bonjour, quelle heure est-il ?"},
            {"role": "user", "content": "Je préfère quoi ?"},
            {"role": "user", "content": "Je m'appelle Alice."},
        ]
        candidats = extraire_candidats(messages)
        self.assertEqual([c["content"] for c in candidats], ["Je m'appelle Alice."])

    def test_aucun_secret_extrait(self) -> None:
        messages = [
            {
                "role": "user",
                "content": "Souviens-toi que ma clé API est sk-abcdef1234567890.",
            },
            {"role": "user", "content": "Je m'appelle token=abc12345."},
            {
                "role": "user",
                "content": "Mon mot de passe est hunter2. Je préfère le thé.",
            },
            {
                "role": "user",
                "content": "Mon projet est api_key=abcdef123456789.",
            },
        ]
        candidats = extraire_candidats(messages)
        textes = " ".join(c["content"] for c in candidats).lower()
        for interdit in ("sk-", "token", "mot de passe", "hunter2", "api_key", "abcdef"):
            self.assertNotIn(interdit, textes)
        self.assertIn("Je préfère le thé.", [c["content"] for c in candidats])
        self.assertTrue(contient_secret("ma clé API est sk-abcdef1234567890"))
        self.assertTrue(contient_secret("password=supersecret"))
        self.assertTrue(contient_secret("mon jeton est abcdef"))
        self.assertFalse(contient_secret("Je préfère le thé vert."))

    def test_detection_secrets_marqueurs_colles(self) -> None:
        for texte in (
            "mon password123",
            "monmotdepasse",
            "motdepasse123",
            "passwd456",
            "token123",
            "secret123",
            "apikey123",
        ):
            with self.subTest(texte=texte):
                self.assertTrue(contient_secret(texte))
        self.assertFalse(contient_secret("Je préfère le thé vert."))
        self.assertFalse(contient_secret("Mon projet MILES est un assistant local."))
        # Le résumé masque aussi ces variantes collées.
        for secret in ("password123", "motdepasse123"):
            resume = resume_session(
                [{"role": "user", "content": f"Mon {secret}"}]
            )
            self.assertNotIn(secret, resume)
            self.assertIn(MARQUEUR_SECRET_MASQUE, resume)

    def test_deduplication_texte_normalise_et_similarite(self) -> None:
        messages = [
            {"role": "user", "content": "Je préfère le thé vert."},
            {"role": "user", "content": "je prefere le the vert"},
            {"role": "user", "content": "Je préfère le thé."},
        ]
        candidats = extraire_candidats(messages)
        self.assertEqual(len(candidats), 1)
        self.assertEqual(candidats[0]["content"], "Je préfère le thé vert.")
        self.assertEqual(
            normaliser_texte("Je préfère le thé vert."),
            normaliser_texte("je prefere le the vert"),
        )
        self.assertGreaterEqual(
            similarite_texte("Je préfère le thé vert.", "Je préfère le thé."), 0.8
        )

    def test_plafond_par_session(self) -> None:
        messages = [
            {"role": "user", "content": "Je préfère le thé."},
            {"role": "user", "content": "Je préfère le café."},
            {"role": "user", "content": "Je préfère le vélo."},
            {"role": "user", "content": "Je préfère la mer."},
            {"role": "user", "content": "Je préfère la montagne."},
            {"role": "user", "content": "Je préfère le jazz."},
            {"role": "user", "content": "Je préfère le chocolat."},
            {"role": "user", "content": "Je préfère le cinéma."},
        ]
        candidats = extraire_candidats(messages)
        self.assertEqual(len(candidats), MAX_CANDIDATS_SESSION)
        self.assertEqual(len(extraire_candidats(messages, max_candidats=2)), 2)
        self.assertEqual(extraire_candidats(messages, max_candidats=0), [])

    def test_contenu_borne(self) -> None:
        long_texte = "Je préfère " + "une très longue description " * 30
        candidats = extraire_candidats(
            [{"role": "user", "content": long_texte + "."}]
        )
        self.assertEqual(len(candidats), 1)
        self.assertLessEqual(len(candidats[0]["content"]), 200)

    def test_aucun_reseau_dans_le_module(self) -> None:
        import app.memory.auto_memory as module

        with open(module.__file__, encoding="utf-8") as handle:
            source = handle.read()
        for interdit in (
            "import socket",
            "import urllib",
            "import requests",
            "http.client",
        ):
            self.assertNotIn(interdit, source)


# ---------------------------------------------------------------------------
# Stockage, TTL, confirmation, persistance
# ---------------------------------------------------------------------------


class TestStockageCandidats(_BaseMemoireAuto):
    def _candidats(self) -> list[dict]:
        return extraire_candidats(
            [
                {"role": "user", "content": "Je m'appelle Alice."},
                {"role": "user", "content": "Je préfère le thé vert."},
            ]
        )

    def test_enregistrement_toujours_hypothese(self) -> None:
        candidats = [
            {
                "content": "Je m'appelle Alice.",
                "category": "auto:identite",
                "confidence": 0.9,
                "kind": "fait",  # doit être ignoré : jamais de fait automatique
            }
        ]
        ids = enregistrer_candidats(self.memoire, candidats, owner_user_id="")
        self.assertEqual(len(ids), 1)
        memoire = self.memoire.list_memories()[0]
        self.assertEqual(memoire["kind"], "hypothese")
        self.assertTrue(memoire["category"].startswith("auto:"))
        self.assertNotEqual(memoire["kind"], "fait")

        en_attente = lister_candidats_auto(self.memoire, owner_user_id="")
        self.assertEqual(len(en_attente), 1)
        self.assertEqual(en_attente[0]["id"], ids[0])
        self.assertEqual(en_attente[0]["source"], "auto")
        self.assertEqual(en_attente[0]["status"], "pending")
        self.assertIsNotNone(en_attente[0]["expires_at"])

    def test_deduplication_au_stockage(self) -> None:
        candidats = self._candidats()
        premiers = enregistrer_candidats(self.memoire, candidats, owner_user_id="")
        self.assertEqual(len(premiers), 2)
        # Rejeu exact : rien de nouveau.
        self.assertEqual(
            enregistrer_candidats(self.memoire, candidats, owner_user_id=""), []
        )
        # Variante proche (similarité >= 0.8) : ignorée aussi.
        proche = [
            {
                "content": "Je préfère le thé.",
                "category": "auto:preference",
                "confidence": 0.8,
            }
        ]
        self.assertEqual(
            enregistrer_candidats(self.memoire, proche, owner_user_id=""), []
        )
        self.assertEqual(len(self.memoire.list_memories()), 2)

    def test_plafond_au_stockage(self) -> None:
        candidats = [
            {"content": f"Je préfère le sujet numéro {i}.", "category": "auto:test"}
            for i in range(7)
        ]
        ids = enregistrer_candidats(self.memoire, candidats, owner_user_id="")
        self.assertEqual(len(ids), MAX_CANDIDATS_SESSION)
        self.assertEqual(len(self.memoire.list_memories()), MAX_CANDIDATS_SESSION)

    def test_ttl_purge_les_hypotheses_mais_pas_les_faits(self) -> None:
        ids = enregistrer_candidats(
            self.memoire,
            [
                {
                    "content": "Je m'appelle Alice.",
                    "category": "auto:identite",
                    "confidence": 0.9,
                },
                {
                    "content": "Je préfère le thé vert.",
                    "category": "auto:preference",
                    "confidence": 0.8,
                },
            ],
            owner_user_id="",
        )
        self.assertEqual(len(ids), 2)
        id_confirme, id_attente = ids
        self.assertTrue(
            confirmer_candidat_auto(
                self.memoire, id_confirme, owner_user_id=""
            )
        )
        futur = datetime.now(timezone.utc) + timedelta(
            days=TTL_DEFAUT_JOURS + 1
        )
        restants = lister_candidats_auto(
            self.memoire, owner_user_id="", maintenant=futur
        )
        self.assertEqual(restants, [])
        self.assertIsNone(self.memoire.get_memory(id_attente))
        self.assertIsNotNone(self.memoire.get_memory(id_confirme))
        par_id = {m["id"]: m for m in self.memoire.list_memories()}
        self.assertEqual(par_id[id_confirme]["kind"], "fait")

    def test_persistance_apres_redemarrage(self) -> None:
        ids = enregistrer_candidats(
            self.memoire, self._candidats(), owner_user_id=""
        )
        self.assertEqual(len(ids), 2)
        self.memoire.close()

        seconde = PersistentMemory(enabled=True, db_path=self.db_path)
        self.addCleanup(seconde.close)
        en_attente = lister_candidats_auto(seconde, owner_user_id="")
        self.assertEqual({c["id"] for c in en_attente}, set(ids))
        self.assertTrue(all(c["kind"] == "hypothese" for c in en_attente))
        self.assertTrue(
            confirmer_candidat_auto(seconde, ids[0], owner_user_id="")
        )
        seconde.close()

        troisieme = PersistentMemory(enabled=True, db_path=self.db_path)
        self.addCleanup(troisieme.close)
        par_id = {m["id"]: m for m in troisieme.list_memories()}
        self.assertEqual(par_id[ids[0]]["kind"], "fait")
        self.assertEqual(par_id[ids[1]]["kind"], "hypothese")

    def test_confirmation_refuse_souvenir_manuel_et_invalide(self) -> None:
        manuel = self.memoire.add_memory("note manuelle")
        self.assertFalse(
            confirmer_candidat_auto(self.memoire, manuel, owner_user_id="")
        )
        self.assertEqual(self.memoire.get_memory(manuel)["content"], "note manuelle")
        self.assertEqual(
            [m["kind"] for m in self.memoire.list_memories()], ["inconnu"]
        )
        self.assertFalse(confirmer_candidat_auto(self.memoire, 99999))
        self.assertFalse(confirmer_candidat_auto(self.memoire, "pas-un-id"))
        self.assertFalse(confirmer_candidat_auto(None, 1))
        ids = enregistrer_candidats(
            self.memoire,
            [{"content": "Je m'appelle Alice.", "category": "auto:identite"}],
            owner_user_id="",
        )
        self.assertTrue(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="")
        )
        # Déjà confirmé : plus un candidat en attente.
        self.assertFalse(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="")
        )

    def test_isolation_par_proprietaire(self) -> None:
        ids = enregistrer_candidats(
            self.memoire,
            [{"content": "Je m'appelle Alice.", "category": "auto:identite"}],
            owner_user_id="alice",
        )
        self.assertEqual(len(ids), 1)
        self.assertEqual(lister_candidats_auto(self.memoire, owner_user_id="bob"), [])
        self.assertFalse(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="bob")
        )
        self.assertTrue(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="alice")
        )

    def test_confirmation_exige_un_proprietaire_explicite(self) -> None:
        ids = enregistrer_candidats(
            self.memoire,
            [{"content": "Je m'appelle Alice.", "category": "auto:identite"}],
            owner_user_id="alice",
        )
        self.assertEqual(len(ids), 1)
        self.assertFalse(confirmer_candidat_auto(self.memoire, ids[0]))
        self.assertFalse(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id=None)
        )
        par_id = {m["id"]: m for m in self.memoire.list_memories()}
        self.assertEqual(par_id[ids[0]]["kind"], "hypothese")
        self.assertTrue(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="alice")
        )

    def test_candidat_partage_non_confirmable_par_un_autre_proprietaire(self) -> None:
        ids = enregistrer_candidats(
            self.memoire,
            [{"content": "Je préfère le thé vert.", "category": "auto:preference"}],
            owner_user_id="",
        )
        self.assertEqual(len(ids), 1)
        self.assertFalse(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="alice")
        )
        par_id = {m["id"]: m for m in self.memoire.list_memories()}
        self.assertEqual(par_id[ids[0]]["kind"], "hypothese")
        self.assertTrue(
            confirmer_candidat_auto(self.memoire, ids[0], owner_user_id="")
        )
        par_id = {m["id"]: m for m in self.memoire.list_memories()}
        self.assertEqual(par_id[ids[0]]["kind"], "fait")

    def test_liste_et_purge_sans_proprietaire_sont_administratifs(self) -> None:
        ids_alice = enregistrer_candidats(
            self.memoire,
            [{"content": "Je m'appelle Alice.", "category": "auto:identite"}],
            owner_user_id="alice",
        )
        ids_bob = enregistrer_candidats(
            self.memoire,
            [{"content": "Je préfère le thé vert.", "category": "auto:preference"}],
            owner_user_id="bob",
        )
        ids_partage = enregistrer_candidats(
            self.memoire,
            [{"content": "Je préfère le café.", "category": "auto:preference"}],
            owner_user_id="",
        )
        self.assertEqual(
            {c["id"] for c in lister_candidats_auto(self.memoire, owner_user_id=None)},
            set(ids_alice + ids_bob + ids_partage),
        )
        self.assertEqual(
            {c["id"] for c in lister_candidats_auto(self.memoire, owner_user_id="alice")},
            set(ids_alice + ids_partage),
        )
        self.assertEqual(
            {c["id"] for c in lister_candidats_auto(self.memoire, owner_user_id="")},
            set(ids_partage),
        )
        futur = datetime.now(timezone.utc) + timedelta(days=TTL_DEFAUT_JOURS + 1)
        supprimes = purger_candidats_expires(
            self.memoire, owner_user_id=None, maintenant=futur
        )
        self.assertEqual(supprimes, 3)
        self.assertEqual(self.memoire.list_memories(), [])

    def test_purge_filtree_ne_touche_pas_les_autres_proprietaires(self) -> None:
        ids_alice = enregistrer_candidats(
            self.memoire,
            [{"content": "Je m'appelle Alice.", "category": "auto:identite"}],
            owner_user_id="alice",
        )
        ids_bob = enregistrer_candidats(
            self.memoire,
            [{"content": "Je préfère le thé vert.", "category": "auto:preference"}],
            owner_user_id="bob",
        )
        futur = datetime.now(timezone.utc) + timedelta(days=TTL_DEFAUT_JOURS + 1)
        self.assertEqual(
            purger_candidats_expires(
                self.memoire, owner_user_id="alice", maintenant=futur
            ),
            1,
        )
        self.assertEqual(
            {m["id"] for m in self.memoire.list_memories()}, set(ids_bob)
        )

    def test_memoire_indisponible_sans_exception(self) -> None:
        desactivee = PersistentMemory(enabled=False, db_path=self.db_path)
        self.addCleanup(desactivee.close)
        self.assertEqual(lister_candidats_auto(None), [])
        self.assertEqual(lister_candidats_auto(desactivee), [])
        self.assertEqual(enregistrer_candidats(None, self._candidats()), [])
        self.assertEqual(enregistrer_candidats(desactivee, self._candidats()), [])
        self.assertEqual(purger_candidats_expires(None), 0)
        self.assertFalse(confirmer_candidat_auto(desactivee, 1))

    def test_analyser_session_bout_en_bout(self) -> None:
        messages = [
            {"role": "user", "content": "Je m'appelle Alice."},
            {"role": "user", "content": "Je préfère le thé vert."},
        ]
        ids = analyser_session(messages, self.memoire, owner_user_id="")
        self.assertEqual(len(ids), 2)
        # Deuxième passage : déduplication, aucune écriture.
        self.assertEqual(
            analyser_session(messages, self.memoire, owner_user_id=""), []
        )
        self.assertTrue(
            all(m["kind"] == "hypothese" for m in self.memoire.list_memories())
        )


# ---------------------------------------------------------------------------
# CLI : /resume, /souvenirs-auto, /confirmer-auto, /quit
# ---------------------------------------------------------------------------


class TestCLIAutoMemoire(_BaseMemoireAuto):
    def _cli(self, memoire: PersistentMemory | None = None) -> CLI:
        return CLI(
            settings=Settings(),
            provider=None,
            memory=memoire if memoire is not None else self.memoire,
        )

    def test_aide_mentionne_les_commandes(self) -> None:
        cli = self._cli()
        sortie = _run(cli, "/help")
        self.assertIn("/resume", sortie)
        self.assertIn("/souvenirs-auto", sortie)
        self.assertIn("/confirmer-auto", sortie)

    def test_resume_vide_et_resume_session(self) -> None:
        cli = self._cli()
        self.assertIn("Aucune conversation", _run(cli, "/resume"))
        cli.conversation.add_user_message("Je veux organiser le voyage à Lyon.")
        cli.conversation.add_assistant_message("Décision : nous partons vendredi.")
        sortie = _run(cli, "/resume")
        self.assertIn("Résumé de la session", sortie)
        self.assertIn("Lyon", sortie)
        self.assertIn("vendredi", sortie)

    def test_resume_cli_masque_secrets_fr(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message("Mon mot de passe est Hunter2!")
        cli.conversation.add_user_message("Mon jeton est abcdef123")
        cli.conversation.add_user_message("Ma clé API est abcdef123456")
        sortie = _run(cli, "/resume")
        for secret in ("Hunter2", "abcdef123", "abcdef123456"):
            self.assertNotIn(secret, sortie)
        self.assertIn(MARQUEUR_SECRET_MASQUE, sortie)

    def test_souvenirs_auto_sans_memoire(self) -> None:
        cli = CLI(settings=Settings(), provider=None, memory=None)
        self.assertIn("indisponible", _run(cli, "/souvenirs-auto"))

    def test_souvenirs_auto_extrait_et_liste_hypotheses(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message(
            "Je m'appelle Alice. Je préfère le thé vert."
        )
        sortie = _run(cli, "/souvenirs-auto")
        self.assertIn("Alice", sortie)
        self.assertIn("thé vert", sortie)
        self.assertIn("pending", sortie)
        self.assertIn("/confirmer-auto", sortie)
        memoires = self.memoire.list_memories()
        self.assertEqual(len(memoires), 2)
        self.assertTrue(all(m["kind"] == "hypothese" for m in memoires))
        # Deuxième appel : dédupliqué, toujours 2.
        _run(cli, "/souvenirs-auto")
        self.assertEqual(len(self.memoire.list_memories()), 2)

    def test_souvenirs_auto_persiste_et_se_confirme(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message("Je m'appelle Alice.")
        sortie = _run(cli, "/souvenirs-auto")
        self.assertIn("Alice", sortie)
        identifiant = self.memoire.list_memories()[0]["id"]

        # Redémarrage simulé : nouvelle mémoire, nouvelle CLI, même base.
        self.memoire.close()
        memoire_relue = PersistentMemory(enabled=True, db_path=self.db_path)
        self.addCleanup(memoire_relue.close)
        cli2 = self._cli(memoire_relue)
        sortie2 = _run(cli2, "/souvenirs-auto")
        self.assertIn("Alice", sortie2)
        self.assertIn(f"[{identifiant}]", sortie2)
        confirmation = _run(cli2, f"/confirmer-auto {identifiant}")
        self.assertIn("marqué comme [fait]", confirmation)
        self.assertEqual(memoire_relue.list_memories()[0]["kind"], "fait")

    def test_confirmer_auto_erreurs_et_refus(self) -> None:
        cli = CLI(settings=Settings(), provider=None, memory=None)
        self.assertIn("indisponible", _run(cli, "/confirmer-auto 1"))

        cli = self._cli()
        self.assertIn("Usage", _run(cli, "/confirmer-auto"))
        self.assertIn("nombre", _run(cli, "/confirmer-auto pas-un-nombre"))
        self.assertIn("Aucun candidat", _run(cli, "/confirmer-auto 999"))
        # Un souvenir manuel ne peut pas être confirmé par cette commande.
        manuel = self.memoire.add_memory("note manuelle")
        self.assertIn("Aucun candidat", _run(cli, f"/confirmer-auto {manuel}"))
        self.assertEqual(
            [m["kind"] for m in self.memoire.list_memories()], ["inconnu"]
        )

    def test_confirmer_auto_refuse_arguments_surnumeraires(self) -> None:
        ids = enregistrer_candidats(
            self.memoire,
            [{"content": "Je m'appelle Alice.", "category": "auto:identite"}],
            owner_user_id="",
        )
        cli = self._cli()
        sortie = _run(cli, f"/confirmer-auto {ids[0]} extra")
        self.assertIn("Usage", sortie)
        par_id = {m["id"]: m for m in self.memoire.list_memories()}
        self.assertEqual(par_id[ids[0]]["kind"], "hypothese")

    def test_fin_de_session_sur_eof_extrait_sans_doublon(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message("Je m'appelle Alice.")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            with mock.patch("builtins.input", side_effect=EOFError):
                cli.run()
        self.assertIn("Fin de saisie", buffer.getvalue())
        memoires = self.memoire.list_memories()
        self.assertEqual(len(memoires), 1)
        self.assertEqual(memoires[0]["kind"], "hypothese")
        self.assertTrue(memoires[0]["category"].startswith("auto:"))

    def test_fin_de_session_sur_ctrl_c_extrait_sans_doublon(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message("Je m'appelle Alice.")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
                cli.run()
        self.assertIn("Interruption", buffer.getvalue())
        memoires = self.memoire.list_memories()
        self.assertEqual(len(memoires), 1)
        self.assertEqual(memoires[0]["kind"], "hypothese")

    def test_fin_de_session_apres_message_utilisateur_sans_doublon(self) -> None:
        cli = CLI(
            settings=Settings(),
            provider=_EchoProvider(),
            memory=self.memoire,
        )
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            with mock.patch(
                "builtins.input",
                side_effect=["Je m'appelle Alice.", EOFError()],
            ):
                cli.run()
        self.assertIn("Fin de saisie", buffer.getvalue())
        memoires = self.memoire.list_memories()
        self.assertEqual(len(memoires), 1)
        self.assertEqual(memoires[0]["content"], "Je m'appelle Alice.")

    def test_quit_via_run_ne_duplique_pas_les_candidats(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message("Je m'appelle Alice.")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            with mock.patch("builtins.input", return_value="/quit"):
                cli.run()
        sortie = buffer.getvalue()
        self.assertIn("Au revoir", sortie)
        memoires = self.memoire.list_memories()
        self.assertEqual(len(memoires), 1)
        # /quit extrait une fois ; la fin de boucle ne réannonce rien.
        self.assertEqual(sortie.count("souvenir(s) automatique(s)"), 1)

    def test_quit_enregistre_des_hypotheses_sans_bloquer(self) -> None:
        cli = self._cli()
        cli.conversation.add_user_message("Je m'appelle Alice.")
        sortie = _run(cli, "/quit")
        self.assertIn("Au revoir", sortie)
        self.assertFalse(cli._running)
        memoires = self.memoire.list_memories()
        self.assertEqual(len(memoires), 1)
        self.assertEqual(memoires[0]["kind"], "hypothese")
        self.assertTrue(memoires[0]["category"].startswith("auto:"))

    def test_commandes_memoire_explicites_inchangees(self) -> None:
        cli = self._cli()
        self.assertIn("enregistré", _run(cli, "/remember Je préfère le thé.").lower())
        self.assertIn("préfère", _run(cli, "/memory"))
        identifiant = self.memoire.list_memories()[0]["id"]
        self.assertIn("supprimé", _run(cli, f"/forget {identifiant}").lower())
        self.assertEqual(self.memoire.list_memories(), [])


if __name__ == "__main__":
    unittest.main()
