"""Interface terminal de MILES.

Boucle de saisie/affichage, gestion des commandes intégrées,
indication de chargement et traitement propre de Ctrl+C / fin de saisie.
"""

from __future__ import annotations

import builtins
import logging
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from app.ai_providers.base import AIProvider, AIProviderError
from app.ai_providers.local import LocalProvider
from app.ai_providers.public_errors import public_provider_error, technical_detail
from app.core.conversation import Conversation
from app.memory.auto_memory import (
    confirmer_candidat,
    enregistrer_candidats,
    extraire_candidats,
    lister_candidats,
    resume_session,
)
from app.memory.persistent import PersistentMemory, PersistentMemoryError
from app.orchestration.progress import message_attente
from app.orchestration.runner import MissionAuthorizationError, MissionRunner
from app.routing import (
    RoutingProvider,
    choisir_route,
    classifier,
    journaliser,
    journaliser_route,
    rendre_compte_route,
    router_actif,
)
from app.security.validator import ActionValidator, ActionResult
from app.tools.grants import default_session_id
from app.tools.service import ToolService
from app.utilities.redaction import sanitize_text
from app.voice.base import VoiceUnavailableError, VoskPiperVoice

logger = logging.getLogger("miles.cli")
if not logger.handlers:
    # Handler neutre : l'application reste libre de configurer la
    # journalisation. N'écrit rien par défaut.
    logger.addHandler(logging.NullHandler())

_INPUT_ORIGINAL = builtins.input
#: Options de routeur acceptées (alias /f et /d compris) : ce ne sont pas
#: des commandes, elles retombent vers la classification de la demande.
_OPTIONS_ROUTEUR = ("/fast", "/deep", "/f", "/d")

HELP_TEXT = """\nCommandes disponibles :
  /help        Afficher l'aide
  /quit ou /q  Quitter le programme
  /clear       Effacer l'historique de la conversation
  /providers   Liste des fournisseurs pris en charge et leur etat
  /provider    Afficher le fournisseur IA courant (ou /provider <nom> pour changer)
  /model       Afficher ou choisir le modele (/model <nom>)
  /api         Cles API : /api add|test|status|remove (saisie masquee)
  /status      Afficher l'état du programme
  /remember    Enregistrer un souvenir explicite (usage: /remember <texte>)
  /memory      Lister les souvenirs persistants
  /memory-search Rechercher un terme dans les souvenirs (usage: /memory-search <terme>)
  /export      Exporter la conversation vers data/notes (usage: /export [nom.md])
  /forget      Supprimer un souvenir (usage: /forget <id>)
  /fait <id>   Marquer un souvenir comme [fait] (confirmation humaine)
  /hypothese <texte>  Enregistrer une hypothèse (jamais un fait)
  /contradictions     Lister les contradictions/dupliqués signalés
  /confirmer <id>     Confirmer un lien de contradiction
  /resume      Afficher le résumé extractif de la session
  /souvenirs-auto Lister les souvenirs automatiques en attente (hypothèses)
  /confirmer-auto <id> Confirmer un souvenir automatique (hypothèse -> fait)
  /conversations Lister les conversations enregistrées
  /new         Démarrer une nouvelle conversation
  /tools       Lister les outils disponibles
  /tool        Exécuter un outil (usage: /tool <id> [cle=valeur ...])
  /log [n]     Afficher les n derniers évènements du journal d'outils (défaut 10)
  /mission     Lancer une mission (usage: /mission <objectif>)
  /missions    Lister les missions
  /mission-status Consulter une mission (usage: /mission-status <id>)
  /mission-answer Répondre à une demande (usage: /mission-answer <id> <texte>)
  /mission-cancel Arrêter une mission (usage: /mission-cancel <id>)
  /mission-resume Reprendre une mission (usage: /mission-resume <id>)
  /voice on|off|status Activer/désactiver la voix locale (Vosk/Piper) ou afficher son état
  /listen [fichier.wav] Transcrire un WAV (ou le micro si disponible), voix activée requise
  /say <texte> Synthétiser un texte en fichier WAV, voix activée requise
Tapez votre message pour discuter avec l'assistant.
"""


class CLI:
    """Interface en ligne de commande pour MILES."""

    def __init__(
        self,
        settings: Any,
        provider: AIProvider | None = None,
        conversation: Conversation | None = None,
        validator: ActionValidator | None = None,
        memory: PersistentMemory | None = None,
        tool_service: ToolService | None = None,
        mission_runner: MissionRunner | None = None,
        session_id: str | None = None,
        voice: Any = None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        if conversation is None:
            conversation = Conversation(
                history_limit=settings.get("history_limit", 10)
            )
        self.conversation = conversation
        self.validator = validator or ActionValidator()
        self.memory = memory
        self.tool_service = tool_service
        self.mission_runner = mission_runner
        # Identité de session : le jeton de confirmation d'un outil sensible
        # n'est valable que dans cette session (correctif du défaut relevé
        # par le rapport de la Phase 5).
        self.session_id = session_id or default_session_id("cli")
        self._restored_message_count = 0
        self._running = True
        # Voix locale optionnelle : désactivée par défaut (mode texte inchangé).
        self._voice_enabled = self._coerce_voice_enabled(
            settings.get("voice_enabled", False)
        )
        self._voice = voice

    def run(self) -> None:
        """Lancer la boucle principale de l'interface terminal."""
        self._print_welcome()

        while self._running:
            try:
                user_input = self._read_input()
            except EOFError:
                # Fin de saisie (Ctrl+D) : message explicite, sortie propre.
                print("\nFin de saisie. Au revoir !")
                self._running = False
                break
            except KeyboardInterrupt:
                print("\nInterruption par l'utilisateur. Au revoir !")
                self._running = False
                break

            if not user_input or not user_input.strip():
                continue

            self._process_input(user_input.strip())

        # Fin de session : proposer les souvenirs automatiques (hypothèses
        # en attente uniquement, jamais de fait sans confirmation humaine).
        self._extraire_souvenirs_auto(annoncer=True)

    def set_restored_message_count(self, count: int) -> None:
        """Indiquer le nombre de messages restaurés au démarrage."""
        self._restored_message_count = count

    def _print_welcome(self) -> None:
        provider_name = self.provider.name if self.provider else "non configuré"
        print("=" * 50)
        print(" MILES — Assistant personnel intelligent (prototype)")
        print("=" * 50)
        print(f"Fournisseur IA : {provider_name}")
        if self._restored_message_count:
            print(
                f"Conversation restaurée : {self._restored_message_count} message(s)."
            )
        if self.conversation.is_persistent:
            print(f"Conversation enregistrée sous l'identifiant {self.conversation.conversation_id}.")
        print("Tapez /help pour l'aide, /quit pour sortir.")
        print("=" * 50)

    def _read_input(self) -> str:
        """Lire une ligne sans planter sur des octets UTF-8 invalides.

        Sur un terminal interactif, on conserve ``input()`` (édition de ligne).
        Sur une entrée redirigée, on lit les octets et on les décode avec
        ``surrogateescape`` : un octet invalide est conservé sous forme de
        surrogate au lieu de lever ``UnicodeDecodeError``. Les tests qui
        remplacent ``builtins.input`` gardent leur comportement simulé.
        """
        prompt = "\n> "
        if builtins.input is not _INPUT_ORIGINAL:
            return builtins.input(prompt)

        flux = getattr(sys.stdin, "buffer", None)
        est_tty = bool(getattr(sys.stdin, "isatty", lambda: False)())
        if flux is not None and not est_tty:
            return self._lire_ligne_binaire(flux, prompt)
        try:
            return _INPUT_ORIGINAL(prompt)
        except UnicodeDecodeError:
            if flux is None:
                raise
            # Certains terminaux peuvent tout de même livrer des octets
            # invalides : on bascule sur la lecture binaire pour la suite.
            return self._lire_ligne_binaire(flux, prompt)

    @staticmethod
    def _lire_ligne_binaire(flux: Any, prompt: str) -> str:
        """Lire une ligne d'octets et la décoder sans perdre les invalides."""
        print(prompt, end="", flush=True)
        brut = flux.readline()
        if not brut:
            raise EOFError
        encodage = getattr(sys.stdin, "encoding", None) or "utf-8"
        return brut.decode(encodage, errors="surrogateescape").rstrip("\r\n")

    def _process_input(self, text: str) -> None:
        # Les options de routeur /fast (/f) et /deep (/d) ne sont PAS des
        # commandes (Q1) : elles retombent vers la classification ci-dessous.
        premiere = text.lower().split(" ")[0] if text.split() else ""
        if text.startswith("/") and premiere not in _OPTIONS_ROUTEUR:
            self._handle_command(text)
            return

        # Vérifier si le fournisseur est configuré
        if self.provider is None:
            print("Erreur : aucun fournisseur IA configuré.")
            print("Définissez MILES_PROVIDER=remote ou local et les paramètres associés.")
            return

        # Routeur de demandes (Q1) : désactivé par défaut (MILES_ROUTER=1).
        # Un SEUL compte rendu est affiché : celui de la route réellement
        # exécutée (règle DEC-005 : aucun basculement silencieux et aucune
        # ligne contradictoire). Le texte nettoyé (option /fast|/f|/deep|/d
        # retirée) est celui envoyé au fournisseur.
        route = None
        if router_actif():
            texte_original = text
            decision = classifier(texte_original)
            journaliser(decision)
            if isinstance(self.provider, RoutingProvider):
                route = self.provider.choisir(texte_original)
            else:
                nom = str(getattr(self.provider, "name", "") or "").strip()
                est_local = isinstance(self.provider, LocalProvider) or nom.lower().startswith("local")
                route = choisir_route(
                    texte_original,
                    mode=self.settings.get("routing_mode"),
                    fournisseur_force=self.settings.get("routing_provider"),
                    local_disponible=est_local,
                    cloud_disponibles=[] if est_local else ([nom] if nom else []),
                )
                journaliser_route(route)
            print(rendre_compte_route(route))
            if isinstance(self.provider, RoutingProvider):
                if route.get("cible") is None:
                    # Court-circuit propre : ni appel au wrapper, ni ajout à
                    # l'historique (la conversation reste inchangée).
                    print(
                        "Aucun appel effectué : aucun fournisseur disponible (%s)."
                        % route.get("reason", "indisponible")
                    )
                    return
            else:
                executable = False
                if route.get("cible") == "local":
                    executable = est_local
                elif route.get("cible") == "cloud":
                    executable = bool(nom) and not est_local and (
                        route.get("fournisseur") == nom.lower()
                    )
                if not executable:
                    # Ne jamais appeler un fournisseur que la route n'a pas
                    # retenu : le compte rendu reflète l'action réelle.
                    print(
                        "Aucun appel effectué : la route choisie n'est pas "
                        "exécutable par le fournisseur courant (%s)."
                        % (nom or "aucun")
                    )
                    return
            text = route["clean"] or texte_original

        self.conversation.add_user_message(text)
        context = self.conversation.get_context()

        print("...", end="", flush=True)
        try:
            if route is not None and isinstance(self.provider, RoutingProvider):
                response = self.provider.chat(context, route=route)
            else:
                response = self.provider.chat(context)
        except AIProviderError as exc:
            # Message public : aucun détail technique ni secret affiché.
            # Le détail technique est conservé dans les journaux locaux,
            # expurgé de tout secret.
            logger.error(
                "Echec de l'appel au fournisseur IA : %s", technical_detail(exc)
            )
            print(f"\n{public_provider_error(exc)}")
            print("La conversation est conservée. Vous pouvez réessayer ou changer de fournisseur.")
            # Ne pas retirer le message utilisateur de l'historique : la session est préservée
            return
        except Exception as exc:  # noqa: BLE001 — ne pas faire planter l'interface
            logger.error("Erreur interne : %s", technical_detail(exc))
            print("\nErreur interne du service.")
            return

        print(f"\r{response}")
        if isinstance(self.provider, RoutingProvider):
            derniere = getattr(self.provider, "derniere_route", None)
            if derniere and derniere.get("reason_code") == "repli_local_echec_cloud":
                print(rendre_compte_route(derniere))
        if not self.conversation.add_assistant_message(response):
            print(
                "\nAvertissement : la réponse n'a pas pu être enregistrée "
                "dans l'historique persistant."
            )

    def _handle_command(self, text: str) -> None:
        cmd = text.lower().split()[0] if text.split() else ""
        args = text.split()[1:] if len(text.split()) > 1 else []

        if cmd in ("/quit", "/q", "/exit"):
            # Fin de session : les candidats éventuels sont enregistrés comme
            # hypothèses (jamais des faits) sans bloquer la sortie.
            self._extraire_souvenirs_auto(annoncer=True)
            print("Au revoir !")
            self._running = False
        elif cmd == "/help":
            print(HELP_TEXT)
        elif cmd == "/clear":
            if self.conversation.clear():
                print("Historique effacé.")
            else:
                print(
                    "Historique effacé en mémoire, mais la suppression de "
                    "l'historique persisté a échoué."
                )
        elif cmd == "/providers":
            self._handle_providers_command()
        elif cmd == "/provider":
            if args:
                self._handle_provider_select(args[0])
            else:
                if self.provider is None:
                    print("Fournisseur courant : non configure")
                    print("Mode : aucun")
                    print("URL de base : (aucune)")
                    print("Modele : (aucun)")
                    print("Disponibilite : inconnue (aucun test effectue)")
                else:
                    mode = self.settings.provider
                    if mode == "remote":
                        base_url = self.settings.get("remote_base_url")
                        model = self.settings.get("remote_model")
                    else:
                        base_url = self.settings.get("local_base_url")
                        model = self.settings.get("local_model")
                    print(f"Fournisseur courant : {self.provider.name}")
                    print(f"Mode : {mode}")
                    # Expurgation par precaution : une URL ou un nom de modele
                    # mal formes ne doivent jamais divulguer un secret.
                    print(f"URL de base : {sanitize_text(base_url)}")
                    print(f"Modele : {sanitize_text(model)}")
                    # Aucune commande d'affichage ne teste la disponibilite :
                    # sans controle explicite, l'etat reste inconnu.
                    print("Disponibilite : inconnue (aucun test effectue)")
        elif cmd == "/model":
            self._handle_model_command(args)
        elif cmd == "/api":
            self._handle_api_command(args)
        elif cmd == "/status":
            provider_name = self.provider.name if self.provider else "non configure"
            mode = self.settings.provider if self.provider else "non configure"
            print(f"Fournisseur : {provider_name}")
            print(f"Mode : {mode}")
            print("Disponibilite : non testee (aucune requete reseau effectuee)")
            print(f"Messages dans l'historique : {len(self.conversation)}")
            if self.conversation.is_persistent:
                print(f"Conversation persistee : {self.conversation.conversation_id}")
            else:
                print("Conversation persistee : non")
            if self.memory is not None:
                memory_state = (
                    "activee" if self.memory.is_available else "desactivee/indisponible"
                )
                print(f"Memoire persistante : {memory_state}")
            if self.mission_runner is not None:
                print("Orchestrateur : disponible")
            else:
                print("Orchestrateur : non configure")
        elif cmd == "/conversations":
            transcript = self.conversation.transcript
            if transcript is None or not transcript.is_available:
                print("Aucune conversation enregistrée (persistance désactivée).")
                return
            conversations = transcript.list_conversations(limit=20)
            if not conversations:
                print("Aucune conversation enregistrée.")
                return
            print("Conversations enregistrées :")
            for conv in conversations:
                marker = " (courante)" if conv["id"] == self.conversation.conversation_id else ""
                print(
                    f"  {conv['id']}  {conv['message_count']:>4} message(s){marker}"
                )
        elif cmd == "/new":
            if not self.conversation.is_persistent:
                print("Persistance désactivée : la conversation reste éphémère.")
                return
            new_id = self.conversation.new_conversation()
            if new_id:
                print(f"Nouvelle conversation : {new_id}")
            else:
                print("Impossible de créer une nouvelle conversation.")
        elif cmd == "/tools":
            self._handle_tools_command()
        elif cmd == "/log":
            self._handle_log_command(args)
        elif cmd == "/tool":
            self._handle_tool_command(args)
        elif cmd == "/mission":
            self._handle_mission_command(args)
        elif cmd == "/missions":
            self._handle_missions_command()
        elif cmd == "/mission-status":
            self._handle_mission_status_command(args)
        elif cmd == "/mission-answer":
            self._handle_mission_answer_command(args)
        elif cmd == "/mission-cancel":
            self._handle_mission_cancel_command(args)
        elif cmd == "/mission-resume":
            self._handle_mission_resume_command(args)
        elif cmd == "/voice":
            self._handle_voice_command(args)
        elif cmd == "/say":
            self._handle_say_command(args)
        elif cmd == "/listen":
            self._handle_listen_command(args)
        elif cmd == "/remember":
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            if not args:
                print("Usage : /remember <texte du souvenir>")
                return
            content = " ".join(args)
            try:
                mem_id = self.memory.add_memory(content)
                print(f"Souvenir enregistré (id {mem_id}).")
            except PersistentMemoryError as exc:
                print(f"Erreur : {exc}")
        elif cmd == "/memory":
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            memories = self.memory.list_memories()
            if not memories:
                print("Aucun souvenir enregistré.")
                return
            print("Souvenirs persistants :")
            for m in memories:
                print(f"  [{m['id']}] {m['content']} (catégorie: {m['category']}, importance: {m['importance']})")
        elif cmd == "/memory-search":
            self._handle_memory_search_command(args)
        elif cmd == "/export":
            self._handle_export_command(args)
        elif cmd == "/forget":
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            if not args:
                print("Usage : /forget <id du souvenir>")
                return
            try:
                memory_id = int(args[0])
            except ValueError:
                print("L'identifiant doit être un nombre.")
                return
            if self.memory.delete_memory(memory_id):
                print(f"Souvenir {memory_id} supprimé.")
            else:
                print(f"Aucun souvenir avec l'id {memory_id}.")
        elif cmd == "/fait":
            # Promotion en 'fait' : uniquement humaine (spéc MEMOIRE_AVANCEE §3).
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            if not args:
                print("Usage : /fait <id>")
                return
            try:
                memory_id = int(args[0])
            except ValueError:
                print("L'identifiant doit être un nombre.")
                return
            if self.memory.set_kind(memory_id, "fait", owner_user_id=self.session_id):
                print(f"Souvenir {memory_id} marqué comme [fait].")
            else:
                print(f"Souvenir {memory_id} introuvable ou non visible.")
        elif cmd == "/hypothese":
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            if not args:
                print("Usage : /hypothese <texte>")
                return
            try:
                mem_id = self.memory.add_memory(
                    " ".join(args), kind="hypothese",
                    owner_user_id=self.session_id,
                )
                print(f"Hypothèse enregistrée (id {mem_id}).")
            except PersistentMemoryError as exc:
                print(f"Erreur : {exc}")
        elif cmd == "/contradictions":
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            liens = self.memory.list_links(owner_user_id=self.session_id)
            if not liens:
                print("Aucun lien signalé (contradiction ou doublon).")
                return
            print(f"Liens signalés ({len(liens)}) :")
            for lien in liens:
                statut = lien["confidence"]
                src = str(lien.get("source_content", ""))[:40]
                tgt = str(lien.get("target_content", ""))[:40]
                print(f"  #{lien['id']} [{lien['relation']}/{statut}] {src} <-> {tgt}")
            print("Confirmer : /confirmer <id> — aucune affirmation automatique.")
        elif cmd == "/confirmer":
            if self.memory is None or not self.memory.is_available:
                print("Mémoire persistante indisponible ou désactivée.")
                return
            if not args:
                print("Usage : /confirmer <id du lien>")
                return
            try:
                link_id = int(args[0])
            except ValueError:
                print("L'identifiant doit être un nombre.")
                return
            if self.memory.confirm_link(link_id, owner_user_id=self.session_id):
                print(f"Lien {link_id} confirmé (confidence : confirme).")
            else:
                print(f"Lien {link_id} introuvable ou non visible.")
        elif cmd == "/resume":
            self._handle_resume_command()
        elif cmd == "/souvenirs-auto":
            self._handle_souvenirs_auto_command()
        elif cmd == "/confirmer-auto":
            self._handle_confirmer_auto_command(args)
        else:
            print(f"Commande inconnue : {cmd}. Tapez /help pour l'aide.")

    # --- Outils ---

    # --- Multi-IA (mission) : fournisseurs, modeles, cles API ---

    def _handle_providers_command(self) -> None:
        """Lister les fournisseurs pris en charge et leur etat (sans secret)."""
        from app.config import provider_config as cfg

        for i, entree in enumerate(cfg.statut(), 1):
            etat = "[actif] " if entree["actif"] else "        "
            cle = entree["cle"] or "pas de cle"
            modele = f" | modele : {sanitize_text(entree['modele'])}" if entree["modele"] else ""
            print(f"  {i}. {entree['provider'].capitalize():<10} {etat}| cle : {cle}{modele}")

    def _handle_provider_select(self, nom: str) -> None:
        """Choisir un fournisseur distant : configuration suffisante exigee.

        En cas d'echec, la configuration precedente est conservee (jamais
        de basculement silencieux ni de perte).
        """
        from app.config import provider_config as cfg

        nom = (nom or "").strip().lower()
        if nom not in cfg.PROVIDERS_SUPPORTES:
            print(
                f"Fournisseur non pris en charge : {nom}. "
                f"Supportes : {', '.join(cfg.PROVIDERS_SUPPORTES)}"
            )
            return
        try:
            info = cfg.activate(nom)
        except ValueError as exc:
            print(f"Selection refusee : {exc}")
            print("Aucun changement effectue.")
            return
        modele = info.get("modele") or "non defini"
        print(f"Fournisseur actif : {info['provider']} (modele : {modele})")
        print("Changement pris en compte au prochain demarrage de miles.py.")
        envs = cfg.environnement_prioritaire(nom)
        if envs:
            print("Attention : des variables d'environnement prioritaires existent deja pour ce fournisseur.")

    def _handle_model_command(self, args: list[str]) -> None:
        """Afficher ou choisir le modele du fournisseur actif."""
        from app.config import provider_config as cfg

        actif = cfg.fournisseur_actif()
        if not args:
            modele = cfg.modele_actif() or self.settings.get("remote_model")
            print(f"Fournisseur actif : {actif or '(historique)'}")
            print(f"Modele actif : {sanitize_text(modele) if modele else '(non defini)'}")
            return
        modele_saisi = args[0].strip()
        try:
            cfg.set_model(actif, modele_saisi)
        except ValueError as exc:
            print(f"Modele refuse : {exc}")
            return
        print(f"Modele retenu pour {actif} : {sanitize_text(modele_saisi)}")
        print("Pris en compte au prochain demarrage de miles.py.")

    def _handle_api_command(self, args: list[str]) -> None:
        """Gestion des cles API : status | add | test | remove (jamais de cle)."""
        import getpass

        from app.config import provider_config as cfg

        sous = args[0].lower() if args else "status"

        if sous == "status":
            for entree in cfg.statut():
                ligne = f"  {entree['provider']:<10} | cle : {entree['cle'] or 'pas de cle'}"
                if entree["modele"]:
                    ligne += f" | modele : {sanitize_text(entree['modele'])}"
                if entree["actif"]:
                    ligne += "  [actif]"
                print(ligne)
            prio = cfg.environnement_prioritaire(cfg.fournisseur_actif())
            if prio:
                print("Priorite environnement (redemarrage requis pour tout changement) :")
                for cle in prio:
                    print(f"  - {cle} (definie dans le processus)")
            return

        if sous == "add":
            if len(args) < 2:
                print("Usage : /api add <fournisseur>")
                return
            nom = args[1].strip().lower()
            if nom not in cfg.PROVIDERS_SUPPORTES:
                print(f"Fournisseur non pris en charge : {nom}. "
                      f"Supportes : {', '.join(cfg.PROVIDERS_SUPPORTES)}")
                return
            try:
                cle = getpass.getpass(f"Nouvelle cle API {nom} : ")
            except (EOFError, KeyboardInterrupt):
                print("Saisie annulee.")
                return
            try:
                etat = cfg.set_key(nom, cle)
            except ValueError as exc:
                print(f"Cle refusee : {exc}")
                return
            print(f"Cle {etat} pour {nom} (n={len(cle)}, jamais affichee).")
            print("Verification de la connexion...")
            self._tester_fournisseur(nom)
            return

        if sous == "test":
            nom = args[1].strip().lower() if len(args) > 1 else cfg.fournisseur_actif()
            if nom not in cfg.PROVIDERS_SUPPORTES:
                print(f"Fournisseur non pris en charge : {nom}.")
                return
            print(f"Verification de la connexion a {nom}...")
            self._tester_fournisseur(nom)
            return

        if sous == "remove":
            if len(args) < 2:
                print("Usage : /api remove <fournisseur>")
                return
            nom = args[1].strip().lower()
            try:
                reponse = input(f"Confirmer la suppression de la cle de {nom} ? (o/N) ")
            except (EOFError, KeyboardInterrupt):
                print("Suppression annulee.")
                return
            if reponse.strip().lower() not in ("o", "oui", "y", "yes"):
                print("Suppression annulee.")
                return
            try:
                ok = cfg.remove_key(nom)
            except ValueError as exc:
                print(f"Refus : {exc}")
                return
            print(f"Cle de {nom} supprimee." if ok else f"Aucune cle enregistree pour {nom}.")
            return

        print("Usage : /api status | /api add <fournisseur> | /api test [fournisseur] | /api remove <fournisseur>")

    def _tester_fournisseur(self, nom: str) -> None:
        """Tester la connexion d'un fournisseur (APPEL RESEAU EXPLICITE).

        Execute uniquement sur commande de l'utilisateur (/api add, /api test).
        Le resultat est un message explicite ; aucune cle n'est jamais
        affichee ni journalisee (ni dans les messages d'erreur).
        """
        from app.ai_providers.registry import build_provider, est_soutenu
        from app.config.provider_config import cle_pour, modele_fournisseur
        from app.ai_providers.base import AIProviderError

        if not est_soutenu(nom):
            print(f"Fournisseur non pris en charge : {nom}.")
            return
        cle = cle_pour(nom)
        if not cle:
            print(f"Pas de cle pour {nom} : /api add {nom}")
            return
        modele = modele_fournisseur(nom) or self.settings.get("remote_model")
        try:
            fournisseur = build_provider(nom, model=modele, api_key=cle)
        except ValueError as exc:
            print(f"Construction impossible : {exc}")
            return
        try:
            dispo = fournisseur.is_available()
        except Exception as exc:  # noqa: BLE001 — jamais de cle dans le message
            print(f"Verification impossible : {type(exc).__name__}.")
            return
        if dispo:
            print("Connexion reussie.")
        else:
            print("Connexion echouee : verifier la cle, le modele ou le reseau.")

    def _handle_log_command(self, args: list[str]) -> None:
        """Afficher les derniers évènements du journal d'outils (lecture seule).

        Le journal est celui du `ToolService` partagé (`AuditLogger`) :
        chaque entrée ne contient que des métadonnées et une empreinte
        des paramètres, jamais le contenu brut (ni secret).
        """
        if self.tool_service is None:
            print("Aucun journal d'outils disponible.")
            return
        count = 10
        if args:
            try:
                count = int(args[0])
            except ValueError:
                print("Usage : /log [nombre]")
                return
            if count < 1:
                print("Le nombre doit être positif.")
                return
        entries = self.tool_service.audit.get_entries()
        if not entries:
            print("Aucune activité enregistrée.")
            return
        recent = entries[-count:]
        print(f"Journal des outils ({len(recent)} dernier(s) évènement(s)) :")
        for entry in recent:
            flags = []
            flags.append("confirmé" if entry.user_confirmed else "sans confirmation")
            flags.append("accordé" if entry.permission_granted else "refusé")
            line = f"  {entry.timestamp}  {entry.tool_id}  {entry.result}  ({', '.join(flags)})"
            if entry.error_message:
                line += f"  — {entry.error_message}"
            print(line)

    def _handle_memory_search_command(self, args: list[str]) -> None:
        """Rechercher un terme (insensible à la casse) dans les souvenirs.

        Lecture seule : aucun souvenir n'est modifié, aucun secret n'est
        produit (le contenu affiché est celui déjà stocké par l'utilisateur).
        """
        if self.memory is None or not self.memory.is_available:
            print("Mémoire persistante indisponible ou désactivée.")
            return
        if not args:
            print("Usage : /memory-search <terme>")
            return
        term = " ".join(args).strip().lower()
        matches = [
            m
            for m in self.memory.list_memories()
            if term in str(m.get("content", "")).lower()
        ]
        if not matches:
            print(f"Aucun souvenir ne contient « {' '.join(args).strip()} ».")
            return
        print(f"Souvenirs correspondants ({len(matches)}) :")
        for m in matches:
            print(
                f"  [{m['id']}] {m['content']} "
                f"(catégorie: {m['category']}, importance: {m['importance']})"
            )

    # --- Mémoire automatique (heuristiques locales, hypothèses seulement) ---

    def _messages_session(self) -> list[dict[str, Any]]:
        """Messages de la session courante (transcription complète si active)."""
        conversation = self.conversation
        transcript = getattr(conversation, "transcript", None)
        conversation_id = getattr(conversation, "conversation_id", None)
        if (
            getattr(conversation, "is_persistent", False)
            and transcript is not None
            and conversation_id
        ):
            try:
                rows = transcript.load_messages(conversation_id)
                if rows:
                    return list(rows)
            except Exception:  # noqa: BLE001 — repli sur le contexte mémoire
                pass
        return conversation.get_context()

    def _extraire_souvenirs_auto(self, annoncer: bool = False) -> list[int]:
        """Extraire et enregistrer les candidats de la session (hypothèses).

        Silencieux et non bloquant : toute erreur est absorbée. Les candidats
        sont stockés en catégorie ``auto`` et ``kind='hypothese'`` ; ils ne
        deviennent jamais des faits sans ``/confirmer-auto``.
        """
        if self.memory is None or not getattr(self.memory, "is_available", False):
            return []
        try:
            messages = self._messages_session()
            candidats = extraire_candidats(messages)
            if not candidats:
                return []
            ids = enregistrer_candidats(
                self.memory, candidats, owner_user_id=""
            )
        except Exception as exc:  # noqa: BLE001 — ne jamais bloquer la session
            logger.debug("Mémoire automatique ignorée (%s).", type(exc).__name__)
            return []
        if ids and annoncer:
            print(
                f"{len(ids)} souvenir(s) automatique(s) en attente de confirmation "
                "(hypothèses) — voir /souvenirs-auto."
            )
        return ids

    def _handle_resume_command(self) -> None:
        """Afficher le résumé extractif de la session (sans écriture)."""
        messages = self._messages_session()
        resume = resume_session(messages)
        if not resume:
            print("Aucune conversation à résumer.")
            return
        print("Résumé de la session :")
        print(resume)

    def _handle_souvenirs_auto_command(self) -> None:
        """Lister les candidats automatiques en attente de confirmation."""
        if self.memory is None or not getattr(self.memory, "is_available", False):
            print("Mémoire persistante indisponible ou désactivée.")
            return
        # Génération à la demande : idempotente grâce à la déduplication.
        self._extraire_souvenirs_auto(annoncer=False)
        try:
            candidats = lister_candidats(self.memory, owner_user_id="")
        except Exception as exc:  # noqa: BLE001 — jamais de plantage CLI
            logger.debug("Lecture des candidats impossible (%s).", type(exc).__name__)
            print("Impossible de lire les souvenirs automatiques.")
            return
        if not candidats:
            print("Aucun souvenir automatique en attente de confirmation.")
            return
        print(
            f"Souvenirs automatiques en attente de confirmation ({len(candidats)}) "
            "— hypothèses, jamais des faits :"
        )
        for candidat in candidats:
            expiration = candidat.get("expires_at")
            suffixe = f", expire le {expiration}" if expiration else ""
            print(
                f"  [{candidat['id']}] {candidat['content']} "
                f"(source: {candidat['source']}, statut: {candidat['status']}, "
                f"importance: {candidat['importance']}{suffixe})"
            )
        print("Confirmer en fait : /confirmer-auto <id> — aucune promotion automatique.")

    def _handle_confirmer_auto_command(self, args: list[str]) -> None:
        """Promouvoir un candidat automatique en fait (confirmation humaine)."""
        if self.memory is None or not getattr(self.memory, "is_available", False):
            print(
                "Mémoire persistante indisponible ou désactivée : impossible de "
                "confirmer un souvenir automatique."
            )
            return
        if len(args) != 1:
            print("Usage : /confirmer-auto <id>")
            return
        try:
            memory_id = int(args[0])
        except ValueError:
            print("L'identifiant doit être un nombre.")
            return
        try:
            confirme = confirmer_candidat(
                self.memory, memory_id, owner_user_id=""
            )
        except Exception as exc:  # noqa: BLE001 — jamais de plantage CLI
            logger.debug("Confirmation impossible (%s).", type(exc).__name__)
            confirme = False
        if confirme:
            print(
                f"Souvenir automatique {memory_id} confirmé et marqué comme [fait]."
            )
        else:
            print(
                f"Aucun candidat automatique en attente avec l'id {memory_id} "
                "(ou mémoire incompatible)."
            )

    def _handle_export_command(self, args: list[str]) -> None:
        """Exporter la conversation courante en markdown (S3 : écriture confirmée).

        L'écriture réutilise les garanties de `action_write_note` :
        confinement strict à `data/notes/`, extension `.md`, refus
        d'écrasement, et **confirmation humaine obligatoire** — la
        commande utilisateur ne suffit pas : une confirmation distincte
        est exigée avant toute écriture sur disque.
        """
        if not self.conversation.get_context():
            print("Aucune conversation à exporter.")
            return
        name = args[0] if args else f"export-{self.conversation.conversation_id or 'session'}.md"
        if not name.lower().endswith(".md"):
            name = name + ".md"
        name = name.split("/")[-1].split("\\")[-1]
        target = f"data/notes/{name}"

        try:
            answer = input(f"Exporter vers {target} ? (o/N) ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nExport annulé.")
            return
        if answer not in ("o", "oui", "y", "yes"):
            print("Export annulé.")
            return

        lines = [f"# Conversation {self.conversation.conversation_id or '(éphémère)'}", ""]
        for message in self.conversation.get_context():
            role = message.get("role", "?")
            content = sanitize_text(message.get("content", ""))
            lines.append(f"## {role}")
            lines.append("")
            lines.append(content)
            lines.append("")
        try:
            from app.tools.local_actions import write_note_handler

            result = write_note_handler(target, "\n".join(lines))
        except (PermissionError, ValueError) as exc:
            print(f"Export refusé : {exc}")
            return
        if "error" in result:
            print(f"Export impossible : {result['error']}")
            return
        print(f"Conversation exportée vers {result['written']} ({result['bytes']} octets).")

    def _handle_tools_command(self) -> None:
        """Lister les outils disponibles (catalogue, sans exécution)."""
        if self.tool_service is None:
            print("Aucun service d'outils disponible.")
            return
        catalogue = self.tool_service.list_tools()
        if not catalogue:
            print("Aucun outil enregistré.")
            return
        print("Outils disponibles :")
        for tool in catalogue:
            confirmation = (
                " (confirmation requise)"
                if tool["requires_confirmation"]
                else ""
            )
            print(f"  {tool['id']}  [risque {tool['risk_level']}]{confirmation}")
            print(f"      {tool['description']}")

    def _handle_tool_command(self, args: list[str]) -> None:
        """Exécuter un outil via le service partagé.

        La validation, les permissions, la confirmation et les délais sont
        entièrement gérés par le moteur : cette méthode ne fait qu'acheminer
        la demande et présenter le résultat.
        """
        if self.tool_service is None:
            print("Aucun service d'outils disponible.")
            return
        if not args:
            print("Usage : /tool <id> [cle=valeur ...]")
            return

        tool_id = args[0]
        parameters = self._parse_tool_parameters(args[1:])
        if parameters is None:
            return

        result = self.tool_service.request_tool(
            tool_id=tool_id,
            parameters=parameters,
            actor_id=self.session_id,
        )

        if result.confirmation_required:
            token = result.confirmation_token
            print(f"Confirmation humaine requise pour l'outil '{tool_id}'.")
            try:
                answer = input("Confirmer ? (o/N) ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\nAction annulée.")
                return
            if answer not in ("o", "oui", "y", "yes"):
                print("Action annulée.")
                return
            result = self.tool_service.request_tool(
                tool_id=tool_id,
                parameters=parameters,
                user_confirmed=True,
                confirmation_token=token,
                actor_id=self.session_id,
            )

        if not result.success:
            print(f"[Outil refusé ou en échec] {tool_id} : {result.error_message}")
            return
        print(f"[Outil exécuté] {tool_id}")
        if result.data is not None:
            print(result.data)

    @staticmethod
    def _parse_tool_parameters(args: list[str]) -> Optional[dict[str, str]]:
        """Analyser les arguments `cle=valeur` d'une commande d'outil.

        Retourne None si un argument est mal formé (message affiché).
        """
        parameters: dict[str, str] = {}
        for arg in args:
            if "=" not in arg:
                print(f"Argument invalide : '{arg}'. Format attendu : cle=valeur")
                return None
            key, value = arg.split("=", 1)
            key = key.strip()
            if not key:
                print(f"Argument invalide : '{arg}'. La clé ne peut pas être vide.")
                return None
            parameters[key] = value
        return parameters

    # --- Missions ---

    def _handle_mission_command(self, args: list[str]) -> None:
        """Lancer une mission depuis un objectif en langage naturel."""
        if self.mission_runner is None:
            print("Orchestrateur de missions indisponible.")
            return
        if not args:
            print("Usage : /mission <objectif>")
            return

        objective = " ".join(args)
        # Une mission identique déjà en cours n'est pas relancée : un double
        # appel ne doit pas produire deux exécutions.
        mission = self.mission_runner.find_running(objective)
        if mission is None:
            mission = self.mission_runner.create(
                objective, owner_session_id=self.session_id
            )
        mission = self.mission_runner.run(mission.mission_id)
        # Q2 : parler honnêtement de l'état RÉEL avant de conduire la suite.
        _attente = message_attente(mission, variante=0)
        if _attente:
            print(_attente)
        self._drive_mission(mission)

    def _mission_interaction_limit(self) -> int:
        """Plafond d'échanges utilisateur appliqué à une mission.

        La valeur provient de l'orchestrateur (et donc des réglages
        applicatifs) ; en son absence, la valeur historique (5) est
        employée.
        """
        runner = self.mission_runner
        limits = getattr(runner, "limits", None)
        value = getattr(limits, "max_interactions", None)
        if isinstance(value, int) and value > 0:
            return value
        return 5

    def _drive_mission(self, mission: Any) -> None:
        """Conduire une mission jusqu'à son terme ou jusqu'à un refus.

        Les demandes adressées à l'utilisateur (clarification, autorisation)
        sont posées dans le terminal. Le nombre d'échanges est borné : une
        boucle de questions ne peut pas bloquer le programme. La borne
        provient de l'orchestrateur (source unique de vérité) : c'est le
        MÊME plafond global que celui appliqué au web.
        """
        interactions = 0
        max_interactions = self._mission_interaction_limit()
        variante = 1
        while (
            mission is not None
            and mission.pending is not None
            and interactions < max_interactions
        ):
            interactions += 1
            pending = mission.pending
            print()
            # Q2 : phrase d'attente fondée sur l'état réel (variété tournée,
            # aucun secret, jamais de succès sur un état d'échec).
            _attente = message_attente(mission, variante=variante)
            variante += 1
            if _attente:
                print(_attente)
            print(pending.question)
            try:
                answer = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nMission laissée en attente.")
                return
            if pending.kind == "authorization":
                approved = answer.lower() in ("o", "oui", "y", "yes", "ok")
                mission = self.mission_runner.authorize(
                    mission.mission_id,
                    approved=approved,
                    requester_session_id=self.session_id,
                    # Le jeton d'approbation lie la décision à CETTE
                    # demande précise (mission, périmètre, expiration).
                    approval_token=pending.approval_token,
                )
            else:
                mission = self.mission_runner.answer(
                    mission.mission_id, answer, requester_session_id=self.session_id
                )

        if mission is not None:
            print()
            print(mission.report)

    def _handle_missions_command(self) -> None:
        """Lister les missions connues."""
        if self.mission_runner is None:
            print("Orchestrateur de missions indisponible.")
            return
        missions = self.mission_runner.list_missions(limit=20)
        if not missions:
            print("Aucune mission.")
            return
        print("Missions :")
        for mission in missions:
            print(
                f"  {mission['mission_id']}  {mission['state']:<22}  "
                f"{mission['objective']}"
            )

    def _handle_mission_status_command(self, args: list[str]) -> None:
        """Afficher l'état détaillé d'une mission."""
        if self.mission_runner is None:
            print("Orchestrateur de missions indisponible.")
            return
        if not args:
            print("Usage : /mission-status <id>")
            return
        mission = self.mission_runner.get(args[0])
        if mission is None:
            print(f"Mission inconnue : {args[0]}")
            return
        print(f"Mission {mission.mission_id} — état : {mission.state.value}")
        print(f"Objectif : {mission.objective}")
        if mission.pending is not None:
            print(f"Demande en attente ({mission.pending.kind}) : {mission.pending.question}")
        if mission.plan is not None:
            print("Plan :")
            for step in mission.plan.steps:
                print(f"  {step.step_id} [{step.tool_id}] {step.status.value} : {step.objective}")
        if mission.facts:
            print("Faits observés :")
            for fact in mission.facts:
                print(f"  - {fact}")
        if mission.errors:
            print("Erreurs :")
            for error in mission.errors:
                print(f"  - {error}")
        if mission.unfinished:
            print("Étapes non terminées :")
            for item in mission.unfinished:
                print(f"  - {item}")

    def _handle_mission_answer_command(self, args: list[str]) -> None:
        """Répondre à une demande de clarification en attente.

        Une demande d'**autorisation** n'est pas traitable ici : elle
        exige le jeton d'approbation et passe par la route d'autorisation
        (en console, la question d'autorisation est posée par la mission
        elle-même). Répondre « o » à une autorisation ne l'accorde donc plus.
        """
        if self.mission_runner is None:
            print("Orchestrateur de missions indisponible.")
            return
        if len(args) < 2:
            print("Usage : /mission-answer <id> <texte>")
            return
        mission = self.mission_runner.get(args[0])
        if mission is None:
            print(f"Mission inconnue : {args[0]}")
            return
        if mission.pending is None:
            print("Cette mission n'a aucune demande en attente.")
            return
        try:
            mission = self.mission_runner.answer(args[0], " ".join(args[1:]))
        except MissionAuthorizationError as exc:
            print(str(exc))
            return
        self._drive_mission(mission)

    def _handle_mission_cancel_command(self, args: list[str]) -> None:
        """Demander l'arrêt d'une mission."""
        if self.mission_runner is None:
            print("Orchestrateur de missions indisponible.")
            return
        if not args:
            print("Usage : /mission-cancel <id>")
            return
        if self.mission_runner.cancel(args[0]):
            print(f"Mission {args[0]} arrêtée.")
        else:
            print(f"Mission {args[0]} introuvable ou déjà terminée.")

    def _handle_mission_resume_command(self, args: list[str]) -> None:
        """Reprendre une mission interrompue."""
        if self.mission_runner is None:
            print("Orchestrateur de missions indisponible.")
            return
        if not args:
            print("Usage : /mission-resume <id>")
            return
        mission = self.mission_runner.resume(args[0])
        if mission is None:
            print(f"Mission inconnue : {args[0]}")
            return
        self._drive_mission(mission)

    # --- Voix locale optionnelle (Vosk/Piper) ---

    @staticmethod
    def _coerce_voice_enabled(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def _get_voice(self) -> Any:
        if self._voice is None:
            self._voice = VoskPiperVoice(settings=self.settings)
        return self._voice

    @staticmethod
    def _print_voice_status(status: dict[str, Any]) -> None:
        stt = "disponible" if status.get("stt") else "indisponible"
        tts = "disponible" if status.get("tts") else "indisponible"
        print(f"Reconnaissance vocale (Vosk) : {stt}")
        print(f"Synthèse vocale (Piper) : {tts}")

    def _handle_voice_command(self, args: list[str]) -> None:
        """Activer/désactiver la voix locale ou afficher son état."""
        if len(args) > 1:
            print("Usage : /voice on | /voice off | /voice status")
            return
        sous = args[0].strip().lower() if args else "status"
        if sous == "on":
            self._voice_enabled = True
            print("Voix activée pour cette session.")
            try:
                status = self._get_voice().status()
            except Exception as exc:  # noqa: BLE001 — ne jamais faire planter le CLI
                print(f"État des moteurs vocaux indisponible : {type(exc).__name__}.")
                return
            if isinstance(status, dict):
                self._print_voice_status(status)
                if not status.get("stt") and not status.get("tts"):
                    print(
                        "Moteurs vocaux indisponibles : le mode texte reste utilisable."
                    )
            return
        if sous == "off":
            self._voice_enabled = False
            print("Voix désactivée (mode texte).")
            return
        if sous == "status":
            etat = "activée" if self._voice_enabled else "désactivée"
            print(f"Voix locale : {etat}")
            try:
                status = self._get_voice().status()
            except Exception as exc:  # noqa: BLE001
                print(f"État des moteurs vocaux indisponible : {type(exc).__name__}.")
                return
            if isinstance(status, dict):
                self._print_voice_status(status)
            return
        print("Usage : /voice on | /voice off | /voice status")

    def _voice_output_dir(self) -> Path:
        configured = None
        getter = getattr(self.settings, "get", None)
        if callable(getter):
            try:
                configured = getter("voice_output_dir")
            except Exception:  # noqa: BLE001
                configured = None
        if configured is None or not str(configured).strip():
            configured = os.environ.get("MILES_VOICE_OUTPUT_DIR")
        if configured is not None and str(configured).strip():
            return Path(str(configured).strip()).expanduser()
        return Path("data") / "voice"

    def _next_voice_output_path(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        filename = f"say-{stamp}-{uuid.uuid4().hex[:8]}.wav"
        return self._voice_output_dir() / filename

    def _handle_say_command(self, args: list[str]) -> None:
        """Synthétiser un texte en fichier WAV (voix activée requise)."""
        if not self._voice_enabled:
            print("Voix désactivée. Activez-la avec /voice on.")
            return
        text = " ".join(args).strip()
        if not text:
            print("Usage : /say <texte>")
            return
        try:
            audio = self._get_voice().synthesize(text)
        except VoiceUnavailableError as exc:
            print(f"Synthèse vocale indisponible : {exc}")
            return
        except Exception as exc:  # noqa: BLE001 — ne jamais faire planter le CLI
            print(f"Synthèse vocale impossible : {type(exc).__name__}.")
            return
        if not isinstance(audio, (bytes, bytearray)):
            print("Synthèse vocale impossible : audio invalide.")
            return
        if not audio:
            print("Synthèse vocale impossible : audio vide.")
            return
        try:
            target = self._next_voice_output_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes(audio))
        except OSError as exc:
            print(f"Écriture du fichier audio impossible : {exc}")
            return
        print(f"Audio synthétisé : {target} ({len(audio)} octets).")

    def _handle_listen_command(self, args: list[str]) -> None:
        """Transcrire un fichier WAV fourni (ou le micro si disponible)."""
        if not self._voice_enabled:
            print("Voix désactivée. Activez-la avec /voice on.")
            return
        try:
            voice = self._get_voice()
            if args:
                source = " ".join(args).strip()
                if not source:
                    print("Usage : /listen [fichier.wav]")
                    return
                path = Path(source).expanduser()
                if not path.is_file():
                    print(f"Fichier WAV introuvable : {source}")
                    return
                text = voice.transcribe(path)
            else:
                transcribe_mic = getattr(voice, "transcribe_microphone", None)
                if not callable(transcribe_mic):
                    print(
                        "Microphone indisponible. Utilisez /listen <fichier.wav>."
                    )
                    return
                text = transcribe_mic()
        except VoiceUnavailableError as exc:
            print(f"Reconnaissance vocale indisponible : {exc}")
            return
        except OSError as exc:
            print(f"Lecture du fichier WAV impossible : {exc}")
            return
        except Exception as exc:  # noqa: BLE001 — ne jamais faire planter le CLI
            print(f"Reconnaissance vocale impossible : {type(exc).__name__}.")
            return
        texte = str(text or "").strip()
        if not texte:
            print("Transcription vide.")
            return
        print(f"Transcription : {texte}")

    def propose_action(self, action_name: str, arguments: dict[str, Any]) -> None:
        """Proposer une action, la valider et l'exécuter si autorisée.

        Note : chemin historique conservé pour compatibilité. Les nouveaux
        usages passent par le service d'outils (commande /tool).
        """
        result: ActionResult = self.validator.execute(action_name, arguments)
        if not result.allowed:
            print(f"[Action refusée] {action_name} : {result.reason}")
            return
        if result.error:
            print(f"[Erreur d'exécution] {action_name} : {result.error}")
            return
        print(f"[Action exécutée] {action_name}")
        if result.output is not None:
            print(result.output)
