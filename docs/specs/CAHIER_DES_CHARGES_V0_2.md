# Cahier des charges MILES — version 0.2 (consolidé)

- **Date** : 2026-12-27 — Agent A (OpenCode)
- **Base** : liste utilisateur (12 sections CAPACITES + « Mise à jour en ligne sans clé usb » + Cahier des charges v0.1 + précisions hybrides/abonnements) + propositions Agent A marquées **[PROPOSÉ]**.
- **Priorités utilisateur** : **C** (Interface) > **E** (Boîte/matériel) > **F** (Liaison site↔box↔PC↔mobile) > **A** (Cerveau/IA) > **B** (Agent/outils) > **D** (Voix).
- **Statuts** : `FAIT` (codé+testé+revu, commit) · `PARTIEL` · `À FAIRE` · `PROPOSÉ` (ajout Agent A, à valider) · `HUMAIN` (décision/action humaine requise).

## 1. Vision & principes

1. **Assistant personnel complet** : comprendre un objectif naturel, planifier, agir (fichiers, apps, web, boîte), se souvenir, reprendre après interruption, s'expliquer.
2. **Intelligence hybride** : le modèle **local** (Ollama box : `bonsai-2:9b` cible / `qwen2.5:3b` actuel ; Nexus `bonsai-2.5-27b`) **orchestre** et traite vite les tâches simples ; les tâches complexes partent vers un **fournisseur cloud** connecté via le **site Companion**, avec **abonnements Milescorp** et **quotas par fournisseur** ; choix **LOCAL/API** par l'utilisateur ; **BYOK** possible.
3. **Sécurité d'abord** : la box reste locale par défaut (LAN sur opt-in + jeton), actions sensibles confirmées, secrets jamais dans git/logs/réponses, clés fournisseurs détenues par l'entreprise dans la passerelle MILES Cloud (jamais renvoyées aux box).
4. **Simplicité commerciale** : 3 plans maximum (local gratuit, cloud standard, cloud premium) ; le client paie MILES, MILES règle les fournisseurs ; aucune hausse de palier sans accord humain ; pas de facture au token à l'insu du client.
5. **Cycle de release** : une seule branche `main` ; publication bundle + ISO ; l'ancienne version reste **2 semaines** (rollback), puis est supprimée ; notes de version à chaque lot.
6. **Méthode** : sous-agents builders + reviewers indépendants + corrections, tests réels, claims ledger / évals, commits tracés.

## 2. C — Interface (priorité 1)

| Fonction | Statut | Détail / preuve |
|---|---|---|
| CLI conversationnelle (`miles.py`, `--provider`, `/help`, `/status`, `/provider`, `/clear`, `/quit`) | FAIT | `app/interface/cli.py`, tests CLI |
| Mémoire CLI (`/remember`, `/memory`, `/forget`, `/memory-search`, `/fait`, `/hypothèse`, `/contradictions`, `/confirmer`) | FAIT | `app/memory/persistent.py` |
| Mémoire automatique (`/resume`, `/souvenirs-auto`, `/confirmer-auto`) | FAIT | DEC-100, 45 tests, secrets FR masqués, hypothèses `auto:*` TTL 30 j |
| Routage hybride + commandes `/fast` `/f`, `/deep` `/d`, `/voice`, `/listen`, `/say` | FAIT | DEC-098/099 ; CLI honnête (route affichée = exécutée) |
| Companion web local (comptes, sessions/CSRF, porte, capteurs, mémoire, missions, fournisseurs, forfaits, caméra, voix, routines, wifi, tunnel) | FAIT | `companion/server.py` (~103 Ko), tests companion |
| `/setup` local-only (clés 4 fournisseurs + `openai_compat` URL/modèle/clé) | FAIT | DEC-099 ; clé jamais via tunnel |
| Planificateur de routines Companion (création, fréquences, toggle, run contrôlé, droits créateur/admin) | FAIT | DEC-099 (sans daemon → cron externe à brancher) |
| Jumelage local V1 (code 6 chiffres box, saisie locale) — **UI box/site** | PARTIEL | Backend FAIT (DEC-098) ; UI à brancher (frontend `dist/` à reconstruire, source Companion web à localiser) |
| Tableau de bord coûts / latence / quotas / qualité par fournisseur | PROPOSÉ | écrans Companion + alertes 70/90/100 % |
| Application mobile PWA (chat, voix, notifications, jumelage) | PROPOSÉ | réutilise le Companion, hors tunnel pour secrets |
| Onboarding guidé (local gratuit → choix cloud / BYOK) + guide fournisseur 1 clic | PROPOSÉ | spec §3B/3C existante |
| i18n FR/EN + accessibilité | PROPOSÉ | — |
| Mode « privé 100 % local » (bascule sans cloud, badge visible) | PROPOSÉ | — |
| Canal stable/bêta + notes de version dans l'UI | PROPOSÉ | lié release policy |

## 3. E — Boîte & matériel (priorité 2)

| Fonction | Statut | Détail |
|---|---|---|
| Mini-PC Lenovo ThinkCentre M75q Tiny, Debian 13 A/B, 9 partitions (DATA/AI/SITE/MEDIA), MILES_API v0.2.0 (7 outils lecture seule) | FAIT/PARTIEL | ISO ab13 + bundle 1.3.1 prêts à rejouer QEMU ; qualification réelle 107/108 à faire |
| Démarrage auto MILES, Ollama `qwen2.5:3b` validé ; cible `bonsai-2:9b` | FAIT/PARTIEL | installation/qualification Bonsai sur box à faire (TASK-DEV-112) |
| ESP32-S3 (capteurs, LED, bouton), firmware compilé | PARTIEL | flash matériel + tests réels à faire |
| OTA A/B RAUC + app Miles Updates 3.5.6 + bundle/ISO | FAIT/PARTIEL | publier bundle + ISO, QEMU complet, règle « ancienne version 2 semaines » à outiller |
| Caméra opt-in 3 jours, MJPEG local | PARTIEL | spec privacy brouillon ; `audio_enabled=True` par défaut à corriger (TASK-DEV-078) |
| Voix réelle box : micro/haut-parleur, binaires Vosk/Piper réels | À FAIRE / HUMAIN | chaîne HTTP validée ; test physique à faire |
| Compatibilité pièces LG WK7 (si récupérées) | À FAIRE | vérifier avant branchement |
| Écran/OLED ou LED d'état, bouton poussoir, volume/mute physique | PROPOSÉ | confort boîte |
| Auto-test matériel au démarrage + diagnostic (capteurs, micro, HP, réseau) | PROPOSÉ | assistant « diagnostic » |
| Récupération usine / clé USB de secours + restauration A/B | PROPOSÉ | continuité |

## 4. F — Liaison site ↔ box ↔ PC ↔ mobile (priorité 3)

| Fonction | Statut | Détail |
|---|---|---|
| Jumelage local V1 (code box, jeton appareil haché révocable, 5 routes `pair/local*`) | FAIT | DEC-098, TASK-DEV-063 DONE |
| Site public / Companion : comptes, clés IA (BYOK local-only), forfaits, tunnel ngrok/Tailscale | FAIT/PARTIEL | clé jamais via tunnel ; V2 passerelle à faire |
| MILES Cloud — fondations passerelle (`app/miles_cloud/`) : plans configurables, jetons box hachés, coffre, metering atomique fail-closed, gateway un seul upstream, hausse non approuvée refusée | FAIT | DEC-100, 96 tests ; prix/quotas neutres par défaut |
| Passerelle ↔ Companion/box (serveur HTTP, client box, provisioning jetons) | À FAIRE | prochain lot technique (pas de décision humaine requise pour le code ; hébergement à décider) |
| Décisions commerciales : prix/quotas/plans, paiement, TVA, CGU/confidentialité, comptes fournisseurs réels | HUMAIN | voir §8 |
| Jumelage V2 (passerelle, position), multi-appareils, sync mémoire chiffrée PC↔box↔mobile | PROPOSÉ | après V1/cloud |
| Notifications push (fin de mission, routine, alerte quota) | PROPOSÉ | PWA + relais Companion |

## 5. A — Cerveau / IA (priorité 4)

| Fonction | Statut | Détail |
|---|---|---|
| Fournisseurs : local Ollama + remote/Groq/OpenAI/Anthropic/Gemini + `openai_compat` générique | FAIT | DEC-098 ; SSRF/DNS/redirections bloqués ; erreurs sans fuite |
| Routage par capacités (simple→local, code/outils/raisonnement/multitâche→cloud), modes auto/local/api, repli annoncé | FAIT | DEC-098/100 ; branché dans `miles.py` (`MILES_ROUTER=1`) |
| Quotas par fournisseur (table plans + admin API), `add_usage` atomique, 403/429 distincts | FAIT | DEC-098/099 |
| Mémoire long terme organisée (faits/hypothèses, liens, contradictions lexicales, propriétaire) + mémoire automatique | FAIT | DEC-025 + DEC-100 |
| Contexte des projets, résumés de conversations, état des missions | PARTIEL | résumé `/resume` + transcript ; contexte projets à enrichir |
| Sélection automatique du modèle / qualité-coût (catalogue, tarifs, latence) | PARTIEL | passerelle : coût/latence/ordre ; cache sémantique et compression de contexte à faire [PROPOSÉ] |
| Auto-critique / double vérification avant réponse (score de confiance, sources) | PROPOSÉ | 2ᵉ passage ou modèle critique ; journal des décisions |
| Évaluations continues FR/EN (golden set, non-régression qualité, benchmark fournisseurs) | PROPOSÉ | lié à la passerelle (métriques) |
| Extraction mémoire sémantique (LLM) avec confirmation | PROPOSÉ | au-delà des heuristiques regex |
| Reconnaissance d'incertitude + explication de ce qui reste à faire | PROPOSÉ | prompt système + format de réponse |

## 6. B — Agent / outils / autonomie (priorité 5)

| Fonction | Statut | Détail |
|---|---|---|
| Orchestrateur (planner/executor/runner/observer/store/report), objets décomposés, reprise après interruption, confirmations | FAIT/PARTIEL | borné `READ_ONLY_TOOLS` par défaut ; extension contrôlée à faire |
| Outils : lecture/écriture fichiers, commandes système autorisées, notes, 7 outils matériel | FAIT | politiques/grants/audit |
| Outils web/navigateur (lecture URL, recherche, navigation pilotée Playwright locale) | À FAIRE | `action_http_get` contrôlé (allowlist, anti-SSRF, taille/délai) = prochain lot |
| Connecteurs (e-mail Brevo, calendrier, webhooks, GitHub, Drive/Notion) + SDK plugin | PROPOSÉ | permissions par outil + audit |
| Mode agent longue durée (plan visible, étapes approuvables, pause/reprise, checkpoints) | PROPOSÉ | « persistent mode » local |
| Routines proactives : daemon/cron + déclencheurs boîte (bouton/capteur) + briefing matin | PROPOSÉ | planificateur passif déjà FAIT |
| Bac à sable d'exécution (répertoire dédié, limites temps/CPU/réseau) | PROPOSÉ | durcissement shell/apps |

## 7. D — Voix (priorité 6)

| Fonction | Statut | Détail |
|---|---|---|
| Moteur Vosk/Piper factorisé + `VoskPiperVoice` + `voice_local.py` | FAIT | DEC-099, 81 tests voix/CLI, limites/bornes, sans réseau |
| CLI `/voice on|off|status`, `/listen`, `/say` (WAV) | FAIT | désactivé par défaut |
| Conversation vocale complète de bout en bout (micro → STT → LLM → TTS → HP) | PARTIEL | chaîne HTTP validée en réel, test physique box à faire |
| Wake word / écoute continue / barge-in / VAD | PROPOSÉ | mot d'activation local |
| Profils vocaux, STT/TTS cloud en repli, volume/mute physiques | PROPOSÉ | — |

## 8. Modèle économique MILES Pass & décisions humaines

- **3 plans** : local gratuit (0), cloud standard, cloud premium. **Prix/quotas par défaut laissés neutres (`None`)** dans le code : la passerelle refuse tant qu'une configuration humaine n'est pas fournie.
- **Décisions humaines requises** : prix (plancher évoqué 15,50 €/mois), quotas inclus (tokens/jour, /mois, plafonds par fournisseur), fournisseurs/modèles autorisés par plan, devise/TVA/marge cible (~10 %), prestataire de paiement, essai/remboursement, CGU + politique de confidentialité + consentement, comptes & clés API réels (Groq/OpenAI/Anthropic/Gemini/xAI...), coffre de production, hébergement/sécurité/TLS/audit de la passerelle, provisioning des jetons de box, admin centrale (UI), règle d'approbation du provisioning initial.
- **Ajouts proposés** : alertes quota 70/90/100 %, portefeuille prépayé + recharge, parrainage/essai gratuit, codes promo, plafond « jamais de dépassement facturé », export factures, sous-comptes famille/entreprise [PROPOSÉ].

## 9. Sécurité & vie privée

- Existant : Porte unique, LAN opt-in + jeton, CSRF/session/origine, comparaison à temps constant, secrets hachés, redaction, audit, politiques d'outils/grants, caméra opt-in, pas de clé via tunnel.
- **[PROPOSÉ]** : chiffrement au repos de la mémoire, mode privé 100 % local, politique de rétention par utilisateur, journal d'actions consultable par l'utilisateur, test d'intrusion/revue Agent B avant publication, bannière de consentement voix/caméra/cloud.

## 10. Cycle de release (règle utilisateur)

1. Tout sur `main` ; tests complets verts + revue indépendante.
2. Publication : bundle OTA + ISO + notes de version ; l'ancienne version devient « précédente » et reste **2 semaines** pour rollback.
3. Après 2 semaines : suppression complète de l'ancienne (libère l'espace).
4. **[PROPOSÉ]** script de release qui applique automatiquement la règle des 2 semaines (dates de retrait dans un manifeste) et vérifie SHA-256 + tests.

## 11. État des preuves (27/12/2026)

- Suite complète `python -m pytest -q` : **1636 passed, 13 skipped** (commit `691a48d`).
- Décisions : DEC-098 (routage hybride + jumelage V1), DEC-099 (openai_compat Companion/quotas, routines, voix), DEC-100 (production `miles.py`, mémoire auto, fondations MILES Cloud).
- Film v3 (hors assistant) : animatique plan 3 300 images OK, `post_linear.py` bit-à-bit, `render_film.py` v1 (commit `3cbb309`).

## 12. Prochaines vagues (sans action humaine)

1. **Passerelle ↔ box** : serveur HTTP stdlib de la passerelle + client `MilesCloudProvider` (jeton box, URL configurable, tests loopback) + branchement registre/routage.
2. **Outil `action_http_get` contrôlé** (allowlist, anti-SSRF DNS, taille/délai, redaction) + tests ; base des outils web.
3. **UI** : localiser/reconstruire le frontend Companion (`dist/`), exposer `openai_compat`, quotas, routines, jumelage V1.
4. **Release** : script/manifeste règle des 2 semaines ; checklist publication bundle+ISO.
5. **Boîte** : corriger `audio_enabled=False` caméra (spec), QEMU ab13/bundle 1.3.1, qualification Bonsai 2 9B (dès tunnel/box).
6. **Voix** : wake word local (design + prototype).

## 13. Décisions humaines ouvertes (bloquantes pour la suite)

1. Prix/quotas/fournisseurs des 3 plans + paiement/TVA + CGU/confidentialité.
2. Comptes et clés fournisseurs réels (ou choix BYOK uniquement au lancement).
3. Hébergement passerelle (serveur/domaine/TLS) + approbation du provisioning initial des jetons box.
4. Où se trouve le code source du frontend Companion (le `dist/` seul est présent dans Milescorp) ou autorisation de le reconstruire depuis le dépôt site.
5. 2ᵉ PC Ryzen 7 : connexion Tailscale sur PC1 + rapport `worker-render.ps1` ; 3ᵉ PC.
6. Rebrancher le SSD E: (sorties film) ; installer/valider micro + binaires Vosk/Piper réels sur la box.
7. Validation des ajouts **[PROPOSÉ]** ci-dessus (liste à cocher).
