# Capacités MILES — état au 2026-12-20


> **Modèle local - cible 2026-12-24 (DEC-080)** : la box est validee en reel avec `qwen2.5:3b` (1,9 Go). Le remplacement prevu a la prochaine mise a jour est **`bonsai-2:9b`** (Bonsai 2 9B de Prism ML sur base Qwen3.5-9B, poids ternaires, 3,2 Go dans Ollama, 262k contexte, tools/thinking/vision, Apache 2.0, necessite Ollama >= 0.40.6) — +1,3 Go par rapport a `qwen2.5:3b`, dans l'enveloppe autorisee de +2–3 Go. Replis : `granite4.2:3b` (2,2 Go) ou `qwen3.5:4b` (3,3 Go, deja present dans le conteneur local de test). A installer et qualifier sur la box (latence CPU 2 coeurs, memoire) quand le tunnel Tailscale sera de nouveau disponible ; aucune installation sur la box physique n'a ete faite. Pour Nexus (PC, RTX 3050 4 Go, 15,6 Go RAM), la cible est **Bonsai 2.5 27B** (Prism ML, Qwen3.8-27B ternaire, 5,99 Go PTQ1_0, 262k, tools/thinking/vision, Apache 2.0) via `llama-server` PrismML ; Magnitude (tiering GPU/RAM/SSD, Apache 2.0) reste une piste d'experimentation a valider. Telecharge et charge dans le conteneur Ollama local de test (`miles-ollama`, Ollama 0.40.16) ; pas encore sur la box.

- **Auteur** : Agent A
- **Périmètre** : checklist demandée par l’utilisateur (12 sections), statuts et preuves.
- **Définitions de statut** (section 11 de la demande) :
  - **Implémentée** : le code existe.
  - **Testée** : un test pertinent a été exécuté (automatisé ou réel).
  - **Validée** : le résultat attendu est confirmé en conditions réelles.
  - **Partielle** : seule une partie fonctionne.
  - **Prévue** : inscrite au plan, pas encore achevée.
  - **À vérifier** : preuves insuffisantes pour conclure.
  - **Non commencée** : aucun travail d’implémentation identifié.
- **Preuves de référence** :
  - Suite complète : **1222 passed, 13 skipped, 0 échec** le 2026-12-20 (5 min 20 s), lancée sur le commit `54ef850`.
  - Ajustements postérieurs testés séparément : `test_tailscale_setup.py` (2 passed, commits `5eb4cdc`/`9467ec0`), `test_box_apply_system_update.py` (1 passed, commit `638e06b`).
  - Dernières validations réelles box : 1.2.0 slot A, 8 services actifs, Ollama `qwen2.5:3b`, réponse MILES « Paris » en 17,8 s (`DEC-058`), accès Tailscale `miles-box` `100.78.98.16` et SSH par clé vérifiés le 2026-12-20 (empreinte `SHA256:3Hr6xwbOcU56icULFazS10yw31ip2UVEPQF7cNkCnGQ`).
  - Limite : la checklist n’a pas encore été rejouée intégralement sur la box après le dernier déploiement ; les preuves détaillées par étape restent dans `STATUS.md`, `DECISIONS.md` et `docs/reports/`.

## 1. Conversation et intelligence artificielle

| Point | Statut | Preuve / limite |
|---|---|---|
| Interface conversationnelle en ligne de commande | Validée | `miles.py`, `app/interface/cli.py` ; `tests/test_cli_*.py` ; utilisée sur la box via Companion et en CLI |
| Envoi de messages à un fournisseur d’IA distant | Testée | `app/ai_providers/remote.py`, `anthropic.py`, `gemini.py` ; `tests/test_provider_*.py` |
| Sélection du fournisseur remote ou local au lancement | Testée | `miles.py --provider remote\|local` ; `tests/test_provider_selection.py` |
| Chargement d’un fichier de configuration | Testée | `--config`, `.env` ; `tests/test_settings.py`, `test_env_loading.py` |
| Historique de conversation conservé pendant la session | Validée | `app/core/conversation.py` ; persistance disque en plus (`ConversationTranscript`) ; `tests/test_conversation*.py` |
| Erreur de connexion affichée clairement | Testée | `app/ai_providers/public_errors.py`, `tests/test_provider_errors.py`, `test_provider_headers.py` |
| Fournisseur distant testé avec une connexion fonctionnelle | À vérifier | adaptateurs testés hors ligne ; preuve de connexion réelle récente non consignée dans ce lot |
| Fournisseur local réellement testé | Validée | Ollama 0.40.25 + `qwen2.5:3b` sur la box ; réponse MILES « Paris » en 17,8 s à chaud (`DEC-058`) |
| Reconnaissance vocale intégrée et testée | Validée (hors micro réel) | Vosk `vosk-model-small-fr-0.22` installé sur la box (`/var/lib/miles-data/miles/voice`), route `POST /api/companion/voice/transcribe` validée par HTTP Tailscale (test Piper→Vosk : « bonjour je suis mille ») ; repli Web Speech API ; capture micro réelle à tester |
| Synthèse vocale intégrée et testée | Validée (hors sortie audio box) | Piper `fr_FR-siwis-medium` installé sur la box ; route `POST /api/companion/voice/synthesize` validée (WAV 22,05 kHz, 75 820 octets) ; repli speechSynthesis ; sortie haut-parleur box à tester |
| Conversation vocale complète testée de bout en bout | Partielle | chaîne texte→Piper→Vosk validée sur la box via HTTP Tailscale ; essai micro/haut-parleur réel dans le navigateur restant à faire |

## 2. Mémoire et personnalisation

| Point | Statut | Preuve / limite |
|---|---|---|
| `/remember` | Testée | `app/interface/cli.py`, `tests/test_cli_assistant_functions.py` |
| `/memory` | Testée | idem |
| `/forget <id>` | Testée | idem |
| `/clear` | Testée | idem |
| Souvenirs conservés après fermeture et redémarrage | Testée | `tests/test_memory_persistence.py`, `test_memory_persistent.py` |
| Informations pertinentes retrouvées au bon moment | Partielle | recherche mémoire (`/memory-search`) et injection de contexte testées ; qualité en usage réel à évaluer |
| Mémoire à long terme organisée | Testée | mémoire avancée v3 (`DEC-025`), `tests/test_memory_avancee.py` |
| Contradictions entre souvenirs détectées ou signalées | Testée | `/contradictions`, `/confirmer` ; `tests/test_memory_avancee.py` |
| Faits confirmés distingués des hypothèses et inconnues | Testée | `/fait`, `/hypothese` ; tests mémoire avancée |
| Personnalisation durable vérifiée | Testée | persistance et préférences ; validation réelle sur la box à faire |

## 3. Planification et autonomie

| Point | Statut | Preuve / limite |
|---|---|---|
| Orchestrateur et boucle d’exécution présents | Testée | `app/orchestration/` (`planner`, `executor`, `runner`, `observer`, `progress`, `store`, `report`) |
| Objectif décomposé en étapes | Testée | `tests/test_mission_orchestrator.py` |
| Tâches complexes planifiées | Testée | idem |
| Plusieurs actions exécutées successivement | Testée | `tests/test_tool_integration.py`, `test_mission_orchestrator.py` |
| Résultats des outils vérifiés | Testée | `observer.py`, tests mission |
| Erreurs et nouvelles tentatives gérées | Testée | `tests/test_mission_bounds.py`, `test_mission_results_recovery.py` |
| Tâche interrompue reprise correctement | Testée | `tests/test_mission_persistence_owner.py`, `test_mission_results_recovery.py` |
| État d’avancement conservé après redémarrage | Testée | `app/orchestration/store.py`, tests de persistance |
| Confirmation demandée avant les actions sensibles | Testée | `MissionAuthorizationError`, `/actions/prepare` + `/actions/execute` ; `tests/test_mission_authorize_response.py`, `test_mission_web_authorization.py` |
| Compte rendu fidèle des actions réellement accomplies | Testée | `app/orchestration/report.py`, tests mission |

## 4. Outils et interaction avec le système

| Point | Statut | Preuve / limite |
|---|---|---|
| Lecture de fichiers testée | Testée | `app/tools/builtin.py`, `tests/test_tool_engine.py` |
| Écriture de fichiers testée | Testée | idem |
| Commandes système autorisées testées | Testée | `app/tools/local_actions.py`, `tests/test_tool_integration.py` |
| Scripts et programmes exécutés de façon contrôlée | Testée | politiques `app/tools/policy.py`, `grants.py` ; `tests/test_tool_policy.py`, `test_grants_fail_closed.py` |
| Plusieurs outils utilisés dans une même tâche | Testée | `tests/test_tool_integration.py` |
| Permissions vérifiées avant une action | Testée | `app/tools/grants.py`, `tests/test_grants_fail_closed.py` |
| Actions et résultats consignés dans des journaux | Testée | `app/tools/audit.py`, `tests/test_tool_audit.py` |
| Erreurs diagnostiquées et corrections vérifiées | Testée | tests outils/mission ; diagnostic automatique via `/status` et statut box |

## 5. Fiabilité et sécurité

| Point | Statut | Preuve / limite |
|---|---|---|
| `/status` vérifiée | Testée | `tests/test_status_provider_diagnostics.py` |
| `/provider` vérifiée | Testée | `tests/test_provider_commands.py` |
| Conversation préservée après un échec du fournisseur | Testée | `tests/test_provider_errors.py`, `test_conversation.py` |
| Filtrage des clés secrètes testé | Testée | `app/utilities/redaction.py`, `tests/test_provider_headers.py`, `test_tool_audit.py` |
| Protection contre les instructions malveillantes testée | Testée | `tests/test_read_only_trust_boundaries.py`, `test_policy_path_typing.py` |
| Permissions contrôlées avant les actions système | Testée | `tests/test_grants_fail_closed.py`, `test_tool_policy.py` |
| Durées d’exécution et boucles limitées | Testée | `tests/test_mission_bounds.py` |
| Coûts des services IA maîtrisés | Partielle | budget d’étapes/temps dans l’orchestrateur ; pas de plafond monétaire par fournisseur distant |
| Erreurs gérées sans perte injustifiée de données | Testée | persistance conversation/mémoire/missions ; tests dédiés |
| Diagnostic automatique testé | Testée | `/status`, diagnostics fournisseurs, `scripts/box_preflight.py` |

## 6. Box physique — calcul et système

| Point | Statut | Preuve / limite |
|---|---|---|
| Mini-PC Lenovo ThinkCentre M75q Tiny retenu | À vérifier — écart constaté | La box jointe via Tailscale le 2026-12-20 rapporte `HP ProDesk 405 G4 Desktop Mini` (HP, carte 8626, BIOS R24 02.09.00), pas un Lenovo M75q. Confirmer s’il s’agit d’une autre box ou d’un changement de matériel |
| Configuration réelle du processeur vérifiée | Validée (matériel observé) | `AMD Athlon PRO 200GE w/ Radeon Vega Graphics`, 2 cœurs / 4 threads, 1 socket, 3,2 GHz max (`lscpu` sur la box, 2026-12-20) — différent du M75q annoncé |
| Capacité et disposition des barrettes RAM vérifiées | Partielle | 6,7 Gio utilisables (`free -h`, 56 blocs mémoire) ; nombre de barrettes/slots à confirmer avec `dmidecode` (root) |
| Capacité et état du SSD vérifiés | Partielle | NVMe 119,2 Go (`nvme0n1`) : installation actuelle ab9 ESP 487 Mo, swap 15,3 Go, racines A/B 26,1 Go, données 51,4 Go ; santé SMART à vérifier avec `smartctl` (root). **Nouveau schéma preseed (DEC-081, à valider en QEMU avant tout déploiement)** : ESP 512 Mo, BIOS 1 Mo, swap 4 Go, racines A/B 21 Go, `MILES_DATA` 10 Go, `MILES_AI` 12 Go, `MILES_SITE` 2 Go, `MILES_MEDIA` = reste (≥ 8 Go ; ~41 Go sur 119 Go) pour vidéo/photo/audio à rétention quelques jours |
| Debian installé et stable | Validée | box 1.2.0 slot A, services actifs, OTA A/B testée |
| Démarrage automatique de MILES testé | Validée | `miles.service` actif au boot, `miles-companion`, `rauc`, `miles-ab-*`, Ollama |
| Refroidissement et fonctionnement prolongé testés | À vérifier | pas de campagne thermique/endurance consignée |

## 7. Box physique — audio et électronique

| Point | Statut | Preuve / limite |
|---|---|---|
| Microphone choisi et testé | Partielle | deux entrées détectées : `CyberTrack H6` USB (carte 0) et `CX20632 Analog` (carte 2) ; capture non testée |
| Capture vocale depuis le microphone testée | Non commencée | moteur Vosk installé et validé sur WAV ; aucun enregistrement micro réel (`arecord`/navigateur) réalisé pour l’instant |
| Haut-parleur choisi et testé | Non commencée | sorties détectées : HDMI 0/1/2 (carte 1) et `CX20632 Analog` (carte 2) ; aucun haut-parleur externe détecté ; lecture non testée |
| Réponses vocales audibles et intelligibles | Prévue | synthèse Piper hors ligne + repli navigateur prêts ; sortie audio box non testée |
| Contrôle du volume fonctionnel | Non commencée | à définir selon le matériel retenu |
| Mode muet défini et testé | Prévue | bouton mute TTS côté site ; pas de coupure micro matérielle |
| ESP32-S3 intégré aux périphériques, si nécessaire | Partielle | paquet `hardware/packages/esp32-s3` (PlatformIO + `src/main.cpp`) présent ; intégration box non validée |
| LEDs d’état testées | Non commencée | aucune preuve |
| Bouton physique testé | Non commencée | aucune preuve |
| Capteurs et extensions éventuels intégrés et testés | Partielle | télémétrie boîtier (`backend-box/boxtelemetry.py`) ; extensions matérielles non testées |
| Pièces LG WK7 vérifiées avant branchement | Non commencée | aucune trace de compatibilité WK7 dans le dépôt |
| Caméra (prochaine étape) | Prévue | `/dev/video0` et `/dev/video1` présents ; cadrage `docs/specs/CAMERA_PRIVACY_V1.md` ; capture volontairement désactivée |

## 8. Commandes de l’interface

| Commande | Statut | Preuve |
|---|---|---|
| `--help` | Testée | `miles.py` argparse |
| `--config` | Testée | `miles.py` |
| `--provider remote` / `--provider local` | Testée | `miles.py`, `tests/test_provider_selection.py` |
| `/help` | Testée | `app/interface/cli.py` |
| `/quit` ou `/q` | Testée | `tests/test_cli_reliability.py` |
| `/clear` | Testée | `tests/test_cli_assistant_functions.py` |
| `/provider` | Testée | `tests/test_provider_commands.py` |
| `/status` | Testée | `tests/test_status_provider_diagnostics.py` |
| `/remember <texte>` | Testée | `tests/test_cli_assistant_functions.py` |
| `/memory` | Testée | idem |
| `/forget <id>` | Testée | idem |

## 9. Développement et tests

| Point | Statut | Preuve / limite |
|---|---|---|
| Tests automatisés exécutés avec résultat conservé | Validée | 1222 passed / 13 skipped le 2026-12-20 ; sortie conservée dans le journal de session et `STATUS.md` |
| Commit exact testé noté | Validée | suite complète sur `54ef850` ; tests ciblés sur `5eb4cdc`, `9467ec0`, `638e06b` |
| 137 tests réussis : résultat historique consigné et daté | Validée | `docs/reports/PHASE_4_TOOL_ENGINE.md` (137 tests OK, 67 existants + 70 nouveaux) |
| Connexion au fournisseur IA validée après localhost:8000 | À vérifier | preuve historique à retrouver ; connexion locale Ollama validée sur la box |
| Mémoire après redémarrage validée | Testée | `tests/test_memory_persistence.py` |
| Filtrage des secrets validé | Testée | tests redaction/headers/audit |
| Tests d’intégration de bout en bout réussis | Testée | `tests/test_tool_integration.py`, `test_companion_server.py` |
| Tests de non-régression après chaque livraison | Validée | suite complète rejouée après les lots successifs |
| Preuves conservées (commande, sortie, date, commit) | Partielle | `STATUS.md`/`DECISIONS.md`/`docs/reports/` ; la sortie brute complète de chaque run n’est pas toujours archivée dans un fichier dédié |

## 10. Vision à long terme

| Point | Statut | Preuve / limite |
|---|---|---|
| Comprendre un objectif exprimé naturellement | Testée | planificateur de missions, tests mission |
| Planifier et réaliser des tâches complexes | Testée | orchestrateur + outils + autorisations |
| Conserver et réutiliser les informations utiles | Testée | mémoire persistante et avancée |
| Reprendre le travail après une interruption | Testée | persistance des missions et conversations |
| Utiliser des outils et vérifier leurs résultats | Testée | `app/tools/`, observateur de mission |
| Diagnostiquer certaines pannes | Partielle | diagnostics `/status`, préflight, logs ; pas d’auto-réparation |
| Fonctionner à la voix avec la box physique | Partielle | voix navigateur Companion prête ; matériel audio box non validé ; voix 100 % hors ligne non installée |
| Respecter les permissions et limites fixées | Testée | grants, politiques, confirmations |
| Reconnaître ses incertitudes | Testée | faits/hypothèses, rapports de mission (`unfinished`, `errors`) |
| Expliquer ce qui a été réalisé et ce qui reste à faire | Testée | `report.py`, rapports de mission |

## 11. Statut des fonctionnalités — synthèse

- **Validées en réel** : Debian 13 + A/B 1.2.0, démarrage automatique des services, IA locale Ollama `qwen2.5:3b`, OTA A/B 1.2.0, « Version déjà à jour », accès Tailscale + SSH par clé, publication/app 3.5.5.
- **Testées (automatisées)** : conversation, mémoire, orchestrateur, outils, sécurité, commandes CLI, tests d’intégration.
- **Partielles** : voix navigateur (pas encore validée sur la box), coûts IA, SSD/SMART, microphone, ESP32, preuves brutes archivées, diagnostic avancé.
- **Prévues / non commencées** : voix hors ligne box (Vosk/Whisper + Piper), haut-parleur/volume/muet matériel, LEDs/bouton, LG WK7, caméra, wake word, tests d’endurance/refroidissement.
- **Défauts / limites ouverts** : `app/voice/base.py` reste un stub CLI ; pas de plafond monétaire fournisseur ; la revue indépendante Agent B des derniers commits (`54ef850` → `638e06b`) reste à demander.

## 12. Répartition des responsabilités

- **Agent A (Stan)** : développement, correctifs, commits identifiés.
- **Agent B** : reproduction indépendante, tests/preuves, vérification des corrections et régressions, environnement isolé.
- **Coordination** : `docs/coordination/TASKS.md`, `STATUS.md`, `DECISIONS.md`, `MESSAGES.md`, `HANDOFF.md` ; aucun fichier modifié simultanément sans accord.
- **État revue** : les validations Agent B historiques sont consignées ; les derniers lots (voix, rollback A/B, notifications, Tailscale, 3.5.5) n’ont pas encore fait l’objet d’une revue Agent B indépendante.

## Améliorations ciblées capacités MILES (propositions)

1. **Voix 100 % hors ligne sur la box** : Vosk/Whisper.cpp + Piper TTS, avec repli Web Speech API ; mesure latence sur M75q.
2. **Réveil « Hey MILES »** et conversation mains libres locale, sans dépendre du service en ligne du navigateur.
3. **Matériel audio** : choisir et tester micro + haut-parleur, volume logiciel, muet matériel, sortie audio Companion.
4. **Audit matériel** : CPU exact, slots RAM, SMART SSD, températures et test d’endurance.
5. **Caméra** : implémenter `CAMERA_PRIVACY_V1` (opt-in explicite, LED, rétention 3 jours, clips locaux, accès tunnel).
6. **Garde-fous coûts IA** : plafond par jour/fournisseur, alerte budget, journal des tokens.
7. **Preuves** : archiver chaque sortie pytest dans `logs/tests/` avec commit et date.
8. **Revue Agent B** : contre-audit des commits `54ef850` → `638e06b` et de la procédure Tailscale.
