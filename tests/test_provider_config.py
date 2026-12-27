"""Tests du gestionnaire de configuration multi-fournisseurs (mission L1).

Section « Configuration » de la spec : lecture, ajout, remplacement,
suppression, preservation, protection des secrets, priorite environnement,
configuration invalide, conservation sur echec. ZONE RESEAU INTERDITE.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from app.config import provider_config as pc


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._dossier = tempfile.mkdtemp(prefix="miles-cfg-")
        self.env = os.path.join(self._dossier, ".env")

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self._dossier, ignore_errors=True)

    def _lire(self) -> str:
        with open(self.env, encoding="utf-8") as fh:
            return fh.read()


class TestLectureEtEtat(_Base):
    def test_statut_sans_secret(self) -> None:
        pc.set_key("groq", "gsk-super-cle-123456", self.env)
        lignes = pc.statut(self.env)
        # 5 fournisseurs depuis l'ajout de openai_compat (fournisseur générique
        # compatible OpenAI) à PROVIDERS_SUPPORTES.
        self.assertEqual(len(lignes), 5)
        self.assertIn("configuree (n=", lignes[0]["cle"])
        brut = repr(lignes)
        self.assertNotIn("gsk-super-cle", brut)
        self.assertNotIn("gsk-super-cle", self._lire().split("MILES_API_KEY_GROQ=", 1)[0])  # journal jamais

    def test_statut_configuration_initiale(self) -> None:
        lignes = pc.statut(self.env)
        for entree in lignes:
            self.assertIsNone(entree["cle"])
        # actif par defaut : groq (retrocompat historique)
        self.assertTrue([e for e in lignes if e["provider"] == "groq"][0]["actif"])


class TestCles(_Base):
    def test_ajout_puis_remplacement(self) -> None:
        self.assertEqual(pc.set_key("openai", "sk-aaaa1111", self.env), "nouvelle")
        self.assertEqual(pc.set_key("openai", "sk-bbbb2222", self.env), "remplacee")
        self.assertIn("MILES_API_KEY_OPENAI=sk-bbbb2222", self._lire())
        self.assertNotIn("sk-aaaa1111", self._lire())

    def test_preservation_des_parametres(self) -> None:
        with open(self.env, "w", encoding="utf-8") as fh:
            fh.write("# mon commentaire\nMILES_MISSION_MAX_STEPS=7\nHISTORIQUE=x\n")
        pc.set_key("gemini", "AIza-fake-cle-999", self.env)
        contenu = self._lire()
        self.assertIn("# mon commentaire", contenu)
        self.assertIn("MILES_MISSION_MAX_STEPS=7", contenu)
        self.assertIn("HISTORIQUE=x", contenu)
        self.assertIn("MILES_API_KEY_GEMINI=AIza-fake-cle-999", contenu)

    def test_cle_invalide(self) -> None:
        for mauvaise in (
            "",
            'avec"guillemet',
            "avec\nsaut",
            "x" * 600,
            # Controle : ecrits tels quels dans le `.env`, ils le corrompent
            # pour tout autre consommateur. Regressions mesurees le 2026-10-28.
            "a\x00b",
            "a\x08b",
            "a\tb",
            "a\x7fb",
            "cle avec espace",
        ):
            with self.subTest(cle=repr(mauvaise)[:20]):
                with self.assertRaises(ValueError):
                    pc.set_key("anthropic", mauvaise, self.env)

    def test_cle_unicode_printable_acceptee(self) -> None:
        """Les accents restent valides ; seuls les caracteres de controle sortent."""
        cle = "clé-éàü+/=="
        pc.set_key("gemini", cle, self.env)
        self.assertIn(f"MILES_API_KEY_GEMINI={cle}", self._lire())
        self.assertEqual(pc._lire_env(self.env).get("MILES_API_KEY_GEMINI"), cle)

    def test_fournisseur_inconnu(self) -> None:
        with self.assertRaises(ValueError):
            pc.set_key("mistral-inconnu-ici", "cle", self.env)

    def test_suppression_clé(self) -> None:
        pc.set_key("groq", "gsk-abcdef", self.env)
        self.assertTrue(pc.remove_key("groq", self.env))
        self.assertNotIn("MILES_API_KEY_GROQ", self._lire())
        self.assertFalse(pc.remove_key("groq", self.env))  # deja absente

    def test_suppression_fournisseur_actif_retire_aussi_remote(self) -> None:
        pc.set_key("groq", "gsk-abcdef", self.env)
        pc.activate("groq", self.env)
        self.assertIn("MILES_REMOTE_API_KEY=gsk-abcdef", self._lire())
        pc.remove_key("groq", self.env)
        contenu = self._lire()
        self.assertNotIn("MILES_API_KEY_GROQ", contenu)
        self.assertNotIn("MILES_REMOTE_API_KEY", contenu)
        # les autres parametres restent
        self.assertIn("MILES_REMOTE_PROVIDER=groq", contenu)


class TestActivation(_Base):
    def test_activation_recopie_vers_remote(self) -> None:
        pc.set_key("anthropic", "sk-ant-fake-000", self.env)
        pc.set_model("anthropic", "claude-3-5-haiku", self.env)
        info = pc.activate("anthropic", self.env)
        self.assertEqual(info["provider"], "anthropic")
        self.assertNotIn("sk-ant", repr(info))  # jamais de secret dans le retour
        contenu = self._lire()
        self.assertIn("MILES_REMOTE_PROVIDER=anthropic", contenu)
        self.assertIn("MILES_REMOTE_API_KEY=sk-ant-fake-000", contenu)
        self.assertIn("MILES_REMOTE_MODEL=claude-3-5-haiku", contenu)

    def test_activation_sans_cle_echoue_et_preserve(self) -> None:
        pc.set_key("groq", "gsk-avant", self.env)
        pc.activate("groq", self.env)
        avant = self._lire()
        # Environnement neutralise pour ce test (aucune cle artificielle).
        with patch.dict(os.environ, {"MILES_API_KEY_OPENAI": ""}):
            with self.assertRaises(ValueError):
                pc.activate("openai", self.env)  # aucune cle openai
        self.assertEqual(self._lire(), avant)  # configuration precedente intacte


class TestOpenAICompatConfig(_Base):
    """Configuration du fournisseur générique compatible OpenAI."""

    def test_cle_canonique_et_alias_lus(self) -> None:
        action = pc.set_key("openai_compat", "sk-compat-123456", self.env)
        self.assertEqual(action, "nouvelle")
        contenu = self._lire()
        self.assertIn("MILES_OPENAI_COMPAT_API_KEY=sk-compat-123456", contenu)
        self.assertNotIn("MILES_API_KEY_OPENAI_COMPAT=", contenu)
        self.assertEqual(pc.cle_pour("openai_compat", self.env), "sk-compat-123456")
        statut = {e["provider"]: e for e in pc.statut(self.env)}
        self.assertIn("configuree (n=", statut["openai_compat"]["cle"])
        self.assertNotIn("sk-compat", repr(statut))

        # Alias historique relu, puis remplacé par la forme canonique.
        with open(self.env, "w", encoding="utf-8") as fh:
            fh.write(
                "MILES_API_KEY_OPENAI_COMPAT=sk-alias-999\n"
                "MILES_MODEL_OPENAI_COMPAT=modele-alias\n"
            )
        self.assertEqual(pc.cle_pour("openai_compat", self.env), "sk-alias-999")
        self.assertEqual(pc.modele_fournisseur("openai_compat", self.env), "modele-alias")
        self.assertEqual(pc.set_key("openai_compat", "sk-nouvelle-111", self.env), "remplacee")
        contenu = self._lire()
        self.assertIn("MILES_OPENAI_COMPAT_API_KEY=sk-nouvelle-111", contenu)
        self.assertNotIn("MILES_API_KEY_OPENAI_COMPAT=", contenu)

    def test_modele_et_url_canoniques(self) -> None:
        pc.set_model("openai_compat", "modele-compat", self.env)
        pc.set_base_url("openai_compat", "https://api.exemple.tld/v1/", self.env)
        contenu = self._lire()
        self.assertIn("MILES_OPENAI_COMPAT_MODEL=modele-compat", contenu)
        self.assertIn("MILES_OPENAI_COMPAT_BASE_URL=https://api.exemple.tld/v1", contenu)
        self.assertEqual(pc.variable("MILES_OPENAI_COMPAT_BASE_URL", self.env), "https://api.exemple.tld/v1")
        with self.assertRaises(ValueError):
            pc.set_base_url("groq", "https://api.groq.com/openai/v1", self.env)

    def test_url_refusee_https_identifiants_et_sans_secret_dans_erreur(self) -> None:
        avant = self._lire() if os.path.isfile(self.env) else None
        mauvaises = (
            "",
            "http://api.exemple.tld/v1",
            "https://user:motdepasse-secret@api.exemple.tld/v1",
            "https://api.exemple.tld/v1?cle=motdepasse-secret",
            "https://localhost/v1",
            "https://192.168.1.10/v1",
            "https://127.0.0.1/v1",
            "https://api.exemple.tld/v1#fragment",
            "https://api.exemple.tld:99999/v1",
            "https://api.exemple.tld:0/v1",
            "https://api.exemple.tld:00/v1",
            "https://127.1/v1",
            "https://0x7f000001/v1",
            "https://2130706433/v1",
            "https://0177.0.0.1/v1",
        )
        for url in mauvaises:
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as ctx:
                    pc.set_base_url("openai_compat", url, self.env)
                message = str(ctx.exception)
                self.assertNotIn("motdepasse-secret", message)
                self.assertNotIn("api.exemple.tld", message)
        apres = self._lire() if os.path.isfile(self.env) else None
        self.assertEqual(avant, apres)

    def test_port_zero_et_hotes_numeriques_ambigus_refuses(self) -> None:
        for url in (
            "https://api.exemple.tld:0/v1",
            "https://127.1/v1",
            "https://0x7f000001/v1",
            "https://2130706433/v1",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    pc.valider_base_url(url)
        # Les formes légitimes restent acceptées.
        self.assertEqual(
            pc.valider_base_url("https://api.exemple.tld/v1/"),
            "https://api.exemple.tld/v1",
        )
        self.assertEqual(
            pc.valider_base_url("https://api.exemple.tld:8443/v1"),
            "https://api.exemple.tld:8443/v1",
        )

    def test_configurer_atomique_sur_echec_preserve_env(self) -> None:
        pc.set_key("openai_compat", "sk-ancienne-123456", self.env)
        pc.set_model("openai_compat", "ancien-modele", self.env)
        pc.set_base_url("openai_compat", "https://ancien.exemple.tld/v1", self.env)
        avant = self._lire()
        with patch.object(pc, "write_env", side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                pc.configurer(
                    "openai_compat",
                    api_key="sk-nouvelle-123456",
                    model="nouveau-modele",
                    base_url="https://nouveau.exemple.tld/v1",
                    env_path=self.env,
                )
        self.assertEqual(self._lire(), avant)

    def test_activation_openai_compat_exige_config_complete(self) -> None:
        pc.set_key("openai_compat", "sk-compat-123456", self.env)
        avant = self._lire()
        with self.assertRaises(ValueError):
            pc.activate("openai_compat", self.env)  # modele + URL absents
        self.assertEqual(self._lire(), avant)
        pc.set_model("openai_compat", "modele-compat", self.env)
        avec_modele = self._lire()
        with self.assertRaises(ValueError):
            pc.activate("openai_compat", self.env)  # URL absente
        self.assertEqual(self._lire(), avec_modele)
        pc.set_base_url("openai_compat", "https://api.exemple.tld/v1", self.env)
        info = pc.activate("openai_compat", self.env)
        self.assertEqual(info["provider"], "openai_compat")
        self.assertEqual(info["modele"], "modele-compat")
        self.assertNotIn("sk-compat", repr(info))
        contenu = self._lire()
        self.assertIn("MILES_PROVIDER=remote", contenu)
        self.assertIn("MILES_REMOTE_PROVIDER=openai_compat", contenu)
        self.assertIn("MILES_REMOTE_API_KEY=sk-compat-123456", contenu)
        self.assertIn("MILES_REMOTE_MODEL=modele-compat", contenu)
        self.assertIn("MILES_REMOTE_BASE_URL=https://api.exemple.tld/v1", contenu)

    def test_activation_url_invalide_preserve_et_sans_secret(self) -> None:
        pc.set_key("groq", "gsk-avant", self.env)
        pc.activate("groq", self.env)
        pc.set_key("openai_compat", "sk-compat-123456", self.env)
        pc.set_model("openai_compat", "modele-compat", self.env)
        with self.assertRaises(ValueError) as ctx:
            pc.activate(
                "openai_compat",
                self.env,
                base_url="https://user:secret-url-pass@api.exemple.tld/v1",
            )
        self.assertNotIn("secret-url-pass", str(ctx.exception))
        self.assertNotIn("sk-compat", str(ctx.exception))
        # La configuration precedente (groq actif) reste intacte.
        self.assertIn("MILES_REMOTE_PROVIDER=groq", self._lire())
        self.assertNotIn("MILES_REMOTE_BASE_URL=", self._lire())

    def test_suppression_retire_alias_et_remote(self) -> None:
        with open(self.env, "w", encoding="utf-8") as fh:
            fh.write(
                "MILES_API_KEY_OPENAI_COMPAT=sk-alias-999\n"
                "MILES_OPENAI_COMPAT_MODEL=modele-compat\n"
                "MILES_OPENAI_COMPAT_BASE_URL=https://api.exemple.tld/v1\n"
            )
        pc.activate("openai_compat", self.env)
        self.assertTrue(pc.remove_key("openai_compat", self.env))
        contenu = self._lire()
        self.assertNotIn("MILES_API_KEY_OPENAI_COMPAT=", contenu)
        self.assertNotIn("MILES_OPENAI_COMPAT_API_KEY=", contenu)
        self.assertNotIn("MILES_REMOTE_API_KEY=", contenu)
        self.assertIn("MILES_REMOTE_PROVIDER=openai_compat", contenu)
        self.assertFalse(pc.remove_key("openai_compat", self.env))


class TestPrioriteEnvironnement(_Base):
    def test_variables_environnement_signalees(self) -> None:
        with patch.dict(os.environ, {"MILES_API_KEY_GEMINI": "AIza-env"}):
            self.assertIn("MILES_API_KEY_GEMINI", pc.environnement_prioritaire("gemini"))
        self.assertEqual(pc.environnement_prioritaire("anthropic"), [])

    def test_env_masque_le_fichier(self) -> None:
        # Une cle en environnement prime sur .env : le statut doit la voir.
        with patch.dict(os.environ, {"MILES_API_KEY_OPENAI": "sk-env-123456"}):
            statut = pc.statut(self.env)
            openai = [e for e in statut if e["provider"] == "openai"][0]
            self.assertIsNotNone(openai["cle"])
        statut_sans = pc.statut(self.env)
        openai_sans = [e for e in statut_sans if e["provider"] == "openai"][0]
        self.assertIsNone(openai_sans["cle"])


if __name__ == "__main__":
    unittest.main()
