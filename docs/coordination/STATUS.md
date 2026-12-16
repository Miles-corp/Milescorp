- **Mission site web** (`MI-023` → `MI-025`, `TASK-DEV-060` → `062`) : vérification du Companion livrée avec preuves ; **2 écarts corrigés** — `unpkg.com` retiré du bundle servi, mesures de démonstration (`40 °C`, `14 ms`, `build démo`) remplacées par des marqueurs honnêtes que le pont traite. **7 tests de non-régression** ajoutés (`tests/test_companion_static_assets.py`). Spécification comptes / onglet IA / jumelage livrée (`docs/specs/SITE_PAIRING_IA_SPEC.md`, `DEC-026`) : la clé API **ne quitte jamais la box**, V1 locale sans serveur, V2 passerelle en connexion sortante. **Aucun code réseau écrit** ; `TASK-DEV-063` bloquée par la validation utilisateur.
 **Audit B** (`M-024`) : **VALIDÉ** sur les trois surfaces — contrat d'écoute (aucun chemin n'active `allow_lan` sans décision humaine ; `0.0.0.0`, `::`, link-local, multicast, noms d'hôte et adresses publiques refusés ; `--web-lan` sans jeton persistant sort en 1 **sans construire de serveur**), relai `/api/box` (cible figée, chemin constant, pas de SSRF, 503 sans valeur), archives (exclusions par segments, `.env.example` conservé).
- **Réserves P3 fermées** (`M-025`) : comparaison de clé à **temps constant** (`hmac.compare_digest` sur octets), convention `.local` documentée et testée ; et un défaut adjacent corrigé — un corps JSON non-objet (`[]`, `null`, `"chaine"`) levait `AttributeError` donc une **500 au lieu d'un 401**.
- **Comptes de tests corrigés** : `TestWebServerLocalOnly` = **14** tests (recompté par lecture du fichier), `tests/test_web_lan.py` = **10**, `test_build_release.py` = **6**, `test_boxtelemetry.py` = **9** — soit les **25** du contrôle ciblé. Le rapport d'audit annonçait 8, `H-015` annonçait 11 pour boxtelemetry : les deux étaient faux.
- **Traçabilité** : la `M-024` d'Agent B n'était pas dans le dépôt (elle porte sur `6f18cd8`, antérieur aux correctifs P3). Elle est **transcrite** dans `MESSAGES.md` avec mention de provenance, et `M-026` demande le contre-audit du seul delta `6f18cd8..209e39f` (+98/−7, 8 fichiers) — c'est la dernière revue ouverte du lot.
- **Revue close** (`M-027`) : Agent B valide `compare_digest` sur octets (clé vide rejetée avant comparaison, longueur bornée par `MAX_BODY`, corps non-objet et clé non-textuelle rejetés par `isinstance`) et juge la convention `.local` suffisante ; ses comptes corrigés (**9 / 10 / 6 / 20**) rejoignent les miens. Sa recommandation résiduelle est appliquée **en plus strict** : `build_release.py` **refuse** (sortie 1, aucune archive créée) un `*.ini` ordinaire contenant un identifiant — `DEC-021`, `TASK-DEV-052`, `test_build_release` passe de 6 à **12** tests.
- **Exécuté, et un défaut trouvé du premier coup** (`DEC-022`) : shell de l'agent rétabli (jonction `usr\usr\bin` vers le bash système). `test_ini_local_ignore` **échouait** — le motif `*.ini.local` ne correspondait pas à `platformio.local.ini`, la convention documentée : **les identifiants WiFi réels partaient dans l'archive**. Corrigé (les deux orthographes exclues, décision dérivée d'`exclure()` au lieu d'un suffixe codé en dur). Preuves : `test_build_release` **12/12** ; archive réelle sans `platformio.local.ini` ; refus **exit 1** sans archive ; suite **942 tests OK, 5 ignorés**.
- **Multi-fournisseurs intégré** (`DEC-023`, `TASK-DEV-054`) : `feature/miles-multi-provider` fusionnée sur `main` à jour, **sans conflit** — quatre fournisseurs (`remote`, `local`, `anthropic`, `gemini`), fabrique `build_provider`, commandes `/providers /provider /model /api`, **stdlib uniquement**. Les 2 échecs vus par Agent B sur la branche seule disparaissent (corrigés sur `main` par `DEC-017`). Défaut trouvé en vérifiant son hypothèse (a) : `NUL`, tabulation et retour arrière étaient **acceptés** dans une clé et écrits tels quels dans `.env` — refus ajouté. Suite **978 tests OK, 5 ignorés** ; contrôle providers + diagnostics **49 OK**. Hypothèse (b) (écriture concurrente du `.env`) **non testée**, assumée comme limite.
- **Doublon `M-024` résolu** (`M-031`) : Agent B avait poussé sa version sur `feat/miles-box-packages` (`c6c0e3e`), alors que `main` portait ma transcription. Sa version — plus complète, avec ses sorties de commandes — **fait foi** et remplace la mienne ; le texte retiré reste dans l'historique Git. Une seule `M-024`, `M-025` → `M-030` intactes, aucun marqueur de conflit. Documentation seule : suite toujours **978 OK**.
- **Mémoire avancée intégrée** (`DEC-025`, `TASK-DEV-056`) : branche locale `99c8590` fusionnée sans conflit — `kind` (inconnu/fait/hypothèse) modifiable seulement par un humain, liens `duplique`/`contradit` **confirmables**, visibilité par propriétaire, résumé pur, commandes `/fait /hypothese /contradictions /confirmer`. `test_memory_avancee` **17/17** ; suite **995 tests OK, 5 ignorés**. Limite assumée : détection de contradiction **lexicale**, donc heuristique.
- **Moteur local tranché** (`DEC-024`, `TASK-DEV-057`) : **Ollama** — l'adaptateur `local` parle déjà son protocole sur `127.0.0.1:11434`, service systemd, zéro code. llama.cpp reporté faute de mesure de performance sur la RTX 3050.
- **Branches nettoyées** (`TASK-DEV-058`) : **20 supprimées** (17 `gone` vérifiées ancêtres de `main` + 3 branches d'échafaudage). **3 conservées** car non fusionnées : `fix/miles-d1-web-authorization` (29 commits), `investigation/d1ter-and-answer-path` et `work/agent-a-phase4-audit` (1 chacun).
- **Debian 13** : validation prévue en **VM** (ISO en cours de création), pas encore sur le M75q.
- **Audit `TASK-DEV-055` rendu** (`M-033`, Agent B) sur `bf3e707` : verdict **aucun blocage** — `provider_config`, adaptateurs, archives et `DEC-017` validés ; `M-006`/`M-007` déclarés **obsolètes** (`TASK-DEV-019` → `CANCELLED`). **Deux comptes corrigés** (`M-034`) : `test_build_release` = **12** (pas 6) et la règle corrigée est `*.local.ini`, pas `*.ini.local` ; sa §3 n'a pas execité la reproduction demandée. **Concurrence `.env` mesurée** : 1 perte sur 40 tours avec 4 écritures simultanées vers des clés différentes — pas de verrou (CLI mono-utilisateur), limite inscrite dans `DEC-023`. Sa revue ne couvre pas la mémoire (base antérieure) : delta repris en `TASK-DEV-059`.
- **Tâches** : `TASK-DEV-047` **DONE** (fermeture), `TASK-DEV-049`, `TASK-DEV-050`, `TASK-DEV-051` DONE.
- **Reste hors du code** : installation Debian 13 jamais exécutée (procédure prête), firmware jamais flashé.

## Prochain objectif (après la fusion du lot boîtier)

1. **Multi-fournisseurs** : `feature/miles-multi-provider` (`b0ba016`) auditée **sans blocage** (`M-008`), mais non rebasée sur `main` ; les 2 échecs de tests qu'elle présentait sont corrigés sur `main` depuis `DEC-017`.
2. **Validation Debian 13** : [`docs/installation/VALIDATION_DEBIAN_13.md`](../installation/VALIDATION_DEBIAN_13.md) — écrite, **non exécutée**.
3. **Flash du firmware** sur le boîtier réel.
4. Les 10 audits de la Phase 6.3 restent en attente côté Agent B.

## État instantané (2026-10-28, Agent A — écarts DEC-016 fermés, TASK-DEV-050)

- **Branche** : `feat/miles-box-packages`, issue de `main` (`492ecb3`), **non fusionnée**.
- **Tests** : **934 exécutés — 934 OK, 0 échec, 5 ignorés** (Windows 11, Python 3.12).
- **Contrat d'écoute réseau** (`DEC-019`) : `assert_local_host` inchangée ; `assert_listen_host(host, allow_lan=False)` porte le contrat complet. Sans opt-in, seule `127.0.0.1` passe. Avec, une adresse **privée** passe et `0.0.0.0`, `::`, une adresse publique ou un nom d'hôte restent refusés. `allow_lan` n'a pas de setter. `--web-lan` exige un jeton **persistant** + `MILES_WEB_LAN_HOST`, sinon **code de sortie 1 sans serveur** (vérifié en réel, pas seulement en test).
- **Tests du contrat** : les 10 tests de `TestWebServerLocalOnly` sont conservés et **renforcés** (refus de `0.0.0.0` et `::` aussi en mode LAN), **4 ajoutés** (14 au total) ; `tests/test_web_lan.py` en apporte **10**. Comptes revérifiés : le rapport d'audit annonçait 8, ce document 11. Aucune assertion supprimée ni affaiblie.
- **Paquet PC** : `install.sh` exécute le préflight avec `bash` (il le soumettait à `python3`), est idempotent et crée l'utilisateur du service ; `cockpit-launcher.sh` lance le serveur Companion du dépôt au lieu d'un dossier `./cockpit` inexistant ; `miles.service` ne rend plus `.env` inscriptible et interdit explicitement l'ajout de `--web-lan`.
- **Firmware ESP32-S3** : `BACKEND_URL` n'a plus de valeur par défaut (une URL de bouclage est refusée), un marqueur `REPLACE_ME` arrête le démarrage sans tenter de connexion, et **aucune valeur n'est inventée** (un capteur absent n'est pas envoyé). **Compilation réelle : `[SUCCESS]` en 1227,56 s**, image `firmware.bin` de 1 103 072 octets, RAM 14,2 %, Flash 32,5 % (`espressif32@8.0.0`, `toolchain-xtensa-esp-elf@14.2.0`, `framework-arduinoespressif32@4.30312.261024`).
- **Télémétrie du boîtier** : route `/api/box` sur le serveur Companion (même origine, cible figée), consommée par `miles-bridge.js`. Une valeur ne s'affiche que si le backend a répondu, **toujours avec l'âge de la mesure** ; backend muet = 503 et « aucune valeur affichée ».
- **Archives** : `scripts/build_release.py` laissait entrer `.pio/` et `__pycache__/` (comparaison de motifs avec des `/` sur des chemins Windows). Corrigé, mesuré : 3 archives + `SHA256SUMS`, aucune entrée technique. `tests/test_build_release.py` archive un faux paquet piégé et vérifie qu'aucun secret ne sort.
- **Procédure de validation** : [`docs/installation/VALIDATION_DEBIAN_13.md`](../installation/VALIDATION_DEBIAN_13.md) — 12 phases, 15 contrôles, **écrite et non exécutée** (`TASK-DEV-051`).
- **Réserve de vérification à assumer** : `hardware/packages/pc-miles/install.sh` a été corrigé **après** la dernière exécution de la suite (cible `/opt/Milescorp` avec `INSTALL_SERVICE=1`, tests lancés sous l'utilisateur du service, installation de l'unité par `tee`). Ces corrections sont **relues, pas exécutées** : le shell de l'agent était indisponible. À confirmer par `bash -n install.sh`, puis par les phases 2 à 8 de la procédure.
- **Tâches** : `TASK-DEV-049`, `TASK-DEV-050` et `TASK-DEV-051` **DONE**.

## Prochain objectif

1. **Audit B** (`M-023`) sur trois surfaces : contrat réseau, relai `/api/box`, exclusions d'archives. **Rien ne fusionne avant.**
2. **Validation Debian 13** : la chaîne post-D1 n'a jamais tourné dessus. C'est la seule preuve manquante pour « installable sur le mini-PC ». La procédure est prête — [`docs/installation/VALIDATION_DEBIAN_13.md`](../installation/VALIDATION_DEBIAN_13.md) : commandes exactes, sorties attendues, grille de 15 contrôles, limites assumées. **Écrite, non exécutée.**
3. **Flash du firmware** sur le boîtier réel : compilation prouvée, matériel non testé.
4. Reste ensuite : multi-fournisseurs (branche à rebaser) et les 10 audits Phase 6.3.

## État instantané (2026-10-28, Agent A — port du lot boîtier, TASK-DEV-049)

- **Référence du code** : `main` (`492ecb3`) + branche `feat/miles-box-packages`, issue de `main`, **non fusionnée** (`DEC-018`).
- **Tests** : **911 exécutés — 911 OK, 0 échec, 5 ignorés** (Windows 11, Python 3.14.7). 891 (base `main`) + 15 (lot boîtier) + 5 (`tests/test_env_examples.py`).
- **Ce que la branche apporte** : le lot « paquets téléchargeables » (`TASK-DEV-047`) est revenu sur une base saine par **port de fichiers**, pas par merge ni rebase — la branche d'origine avait **49 commits de retard** et 22 d'avance, dont l'essentiel de la documentation réécrite depuis. 15 fichiers portés, aucune modification de `miles.py` ni de `app/interface/web.py`.
- **Défaut réel corrigé pendant le port** : l'exemple `.env` du paquet PC contenait `MILES_PROVIDER=off`, **valeur que `Settings` refuse** (reproduit : `SettingsError: Fournisseur inconnu : 'off'`), et `MILES_API_KEY`, nom qu'aucun code ne lit. `install.sh` le copiant en `.env`, **MILES n'aurait pas démarré après installation**. Exemple régénéré depuis la racine ; garde-fou `tests/test_env_examples.py` (4 vérifications, contrôle négatif prouvé).
- **Tâches** : `TASK-DEV-049` **DONE**, `TASK-DEV-050` **IN_PROGRESS** (écarts restants : contrat LAN, firmware non compilé, `install.sh`, `cockpit-launcher.sh`, `miles.service`, `miles-bridge.js`, renvoi `INSTALL.md`).

## Prochain objectif

- **`TASK-DEV-050` — fermer les écarts du lot boîtier** : réécrire `assert_local_host` et les **10 tests** de `TestWebServerLocalOnly` pour porter le contrat `DEC-016` §2 (local par défaut, LAN refusé sans jeton), corriger les trois scripts du paquet PC, recompiler le firmware, produire les archives.
- **Bloqué par** : l'audit B de l'ouverture réseau (`M-022`, Agent B).
- **En parallèle** : Agent B sur les 10 audits Phase 6.3 (code déjà dans `main`, constats seulement).

## État instantané (2026-10-28, Agent A — lot isolation des tests, TASK-DEV-048)

- **Référence du code** : **`main`**, publiée sur `origin/main` (`dffac9a`), puis ce lot.
- **Tests** : **891 exécutés — 891 OK, 0 échec, 5 ignorés**. C'est la **première suite entièrement verte** depuis la Phase 6.4B : les 2 échecs de `tests/test_status_provider_diagnostics.py` sont expliqués et corrigés.
- **Cause des 2 échecs** : `tests/__init__.py` redirigeait `MILES_ENV_FILE` vers un chemin **fixe** (`%TEMP%\miles_tests_no_such_env_file`) ; ce fichier existait pourtant (97 octets, 2026-10-27 15:14) et contenait `MILES_REMOTE_MODEL=` vide. Ses clés n'existent que sur `feature/miles-multi-provider` : une exécution de cette branche avait écrit son faux `.env` dans le chemin partagé, et toutes les sessions suivantes le lisaient. **Ce n'était pas un défaut du code de `main`**, et aucune assertion n'a été modifiée.
- **Correctifs (DEC-017)** : isolation dans un répertoire `mkdtemp` **unique par session** ; règle **valeur vide = source absente** (processus et `.env`), documentée dans `INSTALL.md` §3ter. Un `MILES_REMOTE_MODEL=` ne produit plus un modèle vide, un `MILES_HISTORY_LIMIT=` ne bloque plus le démarrage.
- **Tâches** : **31 DONE · 17 TODO** — détail dans `TASKS.md`. Publié sur GitHub : `main` et `feature/miles-multi-provider` (les deux seules références qui portaient du travail invisible).

## État instantané (2026-10-27, Agent A — après le lot « tri, `main`, cockpit unique ») — historique

- **Référence du code** : **`main`** — alignée sur `integration/miles-post-d1` par **avance rapide locale**, sans `push` (DEC-004) : **77 commits d'avance sur `origin/main`**. 250 fichiers suivis, 58 fichiers de tests.
- **Tests** : **876 exécutés — 874 OK, 2 échecs, 5 ignorés**. Les 2 échecs (`tests/test_status_provider_diagnostics.py`) sont **reproduits à l'identique dans une copie de `HEAD` sans `.env`** : ils ne viennent pas de ce lot. Le rapport précédent les attribuait au `.env` du poste ; cette vérification ne le confirme pas, la cause exacte reste à déterminer (hors de ce lot).
- **Interfaces** : **une seule implémentation du cockpit** (`assets/web/`), servie depuis deux origines — racine sur `127.0.0.1:8080`, `/cockpit/` sur `127.0.0.1:8787`. `/projet` redirige vers `/cockpit/`. Le bandeau de santé est **visible avant connexion** et n'affirme que ce qui est observable ; les icônes sont locales ; la surface servie par le Companion est **bornée par une liste blanche** (`GET /server.py` → 404, vérifié en direct).
- **Tri** : FontAwesome (1,05 Mo, zéro référence) supprimé ; 12 `.gitkeep` redondants retirés (les 18 marqueurs des emplacements réservés restent) ; page Projet dupliquée retirée. Carte du dépôt : `ORGANISATION.md`.
- **Worktrees** : **2 restants** — ce poste de travail (`main`) et le clone principal `C:\Users\StanC\Desktop\Milescorp`. Les deux dossiers `%TEMP%` sont retirés **après sauvegarde** : rapport récupéré dans la référence, 433 lignes de travail multi-fournisseurs commitées sur `feature/miles-multi-provider` (**non intégré, non vérifié**). Plus aucun travail hors de Git.
- **Tâches** : **29 DONE · 2 DONE (analyse rendue, puis implementation TASK-DEV-026) · 1 DONE (tests) · 17 TODO** — détail dans `TASKS.md`.

## Prochain objectif

- **Phase 7 — cockpit web de contrôle du projet** (`TASK-DEV-043`, Agent A) : **terminée** le 2026-10-27 (31 tests dédiés, audit design du Lab 100/100, vérification navigateur réelle). Rapport `docs/reports/PHASE_7_COCKPIT_AGENT_A.md`. Branche `feat/miles-cockpit-ui`, aucune fusion.
- **Audits Agent B en attente de décision** : `TASK-DEV-019`, `021`, `024`, `027`, `030`, `032`, `034`, `037`, `039`, `041`.
- **Tri Git** : liste de suppression (branches fusionnées + worktrees temporaires) à valider avant exécution.
- **Réalignement de `main`** sur l'intégration : opération locale d'abord, aucun push sans accord (DEC-004).

## Tâches actives (extrait)

| ID | Titre | Statut | Assigné à |
|----|-------|--------|-----------|
| TASK-DEV-043 | Phase 7 : cockpit web de controle du projet | DONE | Agent A |
| TASK-DEV-019 | Audit independant de la correction D1 (Phase 6.3b) | TODO | Agent B |
| TASK-DEV-041 | Audit independant du correctif memoire (D-MEM-01) | TODO | Agent B |
| TASK-DEV-039 | Audit independant de la Mission P1 | TODO | Agent B |
| TASK-DEV-007 | MILESTONE-007 : Fournisseur local hors ligne (RTX 3050) | TODO | Agent A |
| TASK-002 a TASK-004 | Revue independante de l'organisation | TODO | Agent B |

## Blocages

- Aucun blocage technique.
- Limite assumée : la validation sur Debian 13 reste non faite sur ce poste (VM d'audit injoignable les 2026-10-21 et 2026-10-24).
- Limite assumée : les 2 échecs de tests sont dus au fichier `.env` du poste, pas au code ; ils sont documentés et reproductibles.

## Phase 6.3b — Correction D1 : autorisation des missions web (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_3B_D1_FIX_AGENT_A.md`
- **Branche** : `fix/miles-d1-web-authorization` (base `fc179ca`, commit de correction `6b736d7`, pousse sur `origin`). **Aucune fusion.** `main` (`b9b7e7d`) et `origin/integration/miles-phases-5-6-6-1` (`69bf670`) sont inchanges.
- **Defaut corrige (D1)** : `app/orchestration/runner.py::_ensure_authorization` interrogeait le registre d'autorisations avec la **session du runner** (session de l'application) alors que le grant est emis pour la **session du client proprietaire** de la mission (`mission.session_id`). Les deux coincident en CLI, mais pas en web : le grant web legitime etait refuse, la mission soulevait une nouvelle demande d'autorisation en boucle jusqu'a l'epuisement du budget d'echanges.
- **Correctif** : une seule ligne — `mission.session_id or self.session_id`. Coherent avec l'emission du grant et avec l'executeur (`app/orchestration/executor.py:221`, `actor_id=mission.session_id or self._session_id`). Aucun autre defaut touche (D2, D3, D4 et le code de securite sont hors perimetre).
- **Tests ajoutes** : `tests/test_mission_web_authorization.py` (6 tests) — regression D1, mission web autorisee qui se termine, mission web sans autorisation valide qui ne continue pas (0 etape, 0 grant), autorisation non reutilisable depuis une autre session, mission d'un autre utilisateur refusee, invariant du runner. Le test de regression **echoue sans le correctif** (verifie explicitement).
- **Controles executes** : 6/6 tests de regression ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_web_security_phase6_1` 35/35 ; suite complete **534 tests OK (4 ignores, plateforme Windows)** ; **70 tests d'audit Agent B rejoues tels quels : OK (2 ignores)** ; **scenario web reel** (vrai serveur `miles.py --web`) : mission `completed`, 5 etapes, 5 appels d'outils, **1 echange** (avant : boucle jusqu'a `interaction_budget_exceeded`). Bases de test isolees et supprimees.
- **Defaut connexe signale, non corrige (D1-bis)** : `POST /mission/<id>/authorize` renvoie `{"approved": true}` meme avec un jeton d'approbation invalide (validation faite dans le fil d'execution, exception journalisee et non retournee). **Aucune elevation de privilege** : l'autorisation n'est pas accordee, aucun grant n'est emis, la mission ne continue pas. Correctif separe propose (validation synchrone du jeton dans `WebApp.authorize_mission`).
- **Limites** : aucune validation Debian 13 (environnement indisponible) ; les tests ignores sont des limites de plateforme Windows.
- **En attente** : audit independant par Agent B (TASK-DEV-019) avant toute fusion.

## Phase 6.3c — Correction D2 (chemins Windows) et analyse D3 (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_3C_D2_WINDOWS_PATHS_AGENT_A.md`
- **Branche** : `fix/miles-windows-paths` (base `3a59dae` = tete de `fix/miles-d1-web-authorization`, qui porte le correctif D1). **Aucune fusion.** `main` (`b9b7e7d`), `origin/integration/miles-phases-5-6-6-1` (`69bf670`) et `fix/miles-d1-web-authorization` (`3a59dae`) sont inchanges. Travail effectue dans un **worktree isole** (`C:\Users\StanC\AppData\Local\Temp\miles-d2`) : le checkout principal et son artefact non suivi (`tatus --short--branch`) n'ont pas ete touches.
- **Defaut corrige (D2)** : `app/orchestration/planner.py::extract_target_path` perdait la lettre de lecteur d'un chemin Windows absolu (`C:/Windows` -> `/Windows`). Un chemin sans lettre de lecteur n'est plus absolu : il est resolu comme racine du lecteur **courant**. Mesure : `D:\donnees\rapports` etait servi par `C:\donnees\rapports` (autre repertoire, parfois dans le perimetre) ; le refus de perimetre citait `/Windows/System32` au lieu de `C:/Windows/System32`.
- **Correctif** : `app/orchestration/planner.py` uniquement — conservation de la lettre de lecteur, restauration du tiret dans les segments, espaces internes (mot contenant un separateur, ou mot capitalise sur un chemin Windows absolu), chemins entre guillemets, prefixe de marqueur ignore, `C:` seul non retenu. **Aucune modification de la politique de securite ni du perimetre** : le confinement (`app/security/paths.py`) reste le seul juge.
- **Tests** : `tests/test_windows_paths.py` (21 tests) — chemins absolus Windows, chemins avec espaces, chemins relatifs, chemins POSIX, non-regression, et confinement (hors perimetre, traversee, entrees malformedes, racines inchangees) ; **9 tests echouent sans le correctif** (verifie par `git stash`). Suite complete **555 tests OK (4 ignores)** ; **70 tests d'audit Agent B rejoues tels quels : OK (2 ignores)** ; verification manuelle CLI (chemin absolu -> `completed`, chemin avec espaces -> `completed`, hors perimetre -> `failed` avec le vrai chemin dans le message).
- **D3 — analyse seule, aucune modification** : `app/tools/policy.py` applique un controle par sous-chaine aux VALEURS ; les faux positifs sont confirmes (`source`, `code`, `script`, `python`, `javascript`) **et la meme famille existe dans les controles shell (`system`, `run`, `command`, `exec`) et secrets (`secret`)**. Strategie proposee : conserver le controle exact sur les CLES, appliquer au parametre de type chemin un controle structurel (metacaracteres) au lieu du controle par sous-chaine, inchange pour toute valeur non chemin, et sur les trois validateurs. Deux voies : **2-a typage explicite du parametre chemin (recommandee)** ou 2-b heuristique (deconseillee). Cas qui doivent rester bloques et cas qui doivent etre acceptes lists dans le rapport.
- **Limites** : un chemin dont le dernier segment porte des espaces en minuscules n'est reconnu qu'entre guillemets ; aucun test Debian 13 (environnement indisponible) ; D1-bis et D4 toujours non corriges.
- **En attente** : audit independant par Agent B (TASK-DEV-021) et decision sur la voie de correction de D3 (TASK-DEV-022).

## Phase 6.3d / 6.3e — Correction D1-bis et analyse D3 (Agent A, 2026-10-21)

- **Rapports** : `docs/reports/PHASE_6_3D_D1BIS_AGENT_A.md` (D1-bis) et `docs/reports/PHASE_6_3E_D3_ANALYSIS_AGENT_A.md` (D3, analyse seule).
- **Branche** : `fix/miles-d1bis-authorization-response` (base `d3240d2` = tete de `fix/miles-windows-paths`, qui porte D1 et D2). **Aucune fusion.** `main` (`b9b7e7d`), `origin/integration/miles-phases-5-6-6-1` (`69bf670`), `fix/miles-d1-web-authorization` (`3a59dae`) et `fix/miles-windows-paths` (`d3240d2`) sont inchanges. Travail en **worktree isole** (`Temp\miles-d1bis`).
- **D1-bis corrige** : `POST /mission/<id>/authorize` repondait **200 `{"approved": true}`** meme avec un jeton invalide : la validation du jeton avait lieu dans le FIL d'execution, dont l'exception (`MissionAuthorizationError`) etait journalisee et absorbee, et le `try/except` place autour du *demarrage* du fil ne pouvait rien intercepter. Le defaut est **pre-existant** (branches D1 et D2), la propriete de securite n'etait pas violee (0 grant, 0 etape sensible executee).
- **Correctif** : validation **synchrone** du jeton, de l'expiration et de la session via la nouvelle methode `MissionRunner.check_authorization` (source de truth unique, `authorize()` l'appelle) ; `MissionAuthorizationError` porte un code de raison stable et non sensible ; reponses explicites : **403** (jeton invalide / expire / absent, autre session, autre utilisateur, mission terminee ou inconnue) avec `reason`, **409** (`mission_busy`) si l'action n'a pas ete appliquee. Fichiers modifies : `app/interface/web.py`, `app/orchestration/runner.py`.
- **Variante trouvee (D1-ter, signalee, cause racine NON corrigee)** : une autorisation recue pendant que la mission termine son rapport (appel au fournisseur IA) etait **silencieusement ignoree** (`_start_mission_thread` ignore l'action si un fil est actif), et la reponse annoncait un succes. La reponse est desormais honnete (409) ; la correction racine (ne pas interroger le fournisseur pour une mission en attente) est **proposee** dans le rapport D1-bis §6.1.
- **Tests** : `tests/test_mission_authorize_response.py` (20 tests) — autorisation valide, jeton invalide, jeton expire, autre session, autre utilisateur, mission terminee, mission inconnue, jeton d'une autre mission, jeton absent, non-divulgation du jeton/de la session, mission en cours (409) ; aux niveaux appel direct et **HTTP reel**. **15 tests echouent sans le correctif** (verifie par `git stash`). Suite complete **575 tests OK (4 ignores)** ; **70 tests d'audit Agent B rejoues tels quels : OK (2 ignores)** (dont le test qui inspecte le code source de `authorize_mission`) ; scenario web reel : 403 (jeton invalide) -> 409 x2 -> 200 -> mission `completed`.
- **D3 — analyse seule, AUCUNE modification de securite** : le controle par sous-chaine applique aux VALEURS dans `app/tools/policy.py` refuse les chemins legitimes (`source`, `code`, `script`, `python`, `javascript`) **et la meme famille existe dans les controles shell (`system`, `run`, `command`, `exec`) et secrets (`secret`)**. Faits etablis : l'application ne declare que **2 parametres de type chemin** (`action_list_files.path`, `action_read_file.path`) et le moteur dispose deja de la definition d'outil au point ou la politique est appliquee → le **typage explicite est trivialement applicable** ; les tests existants n'echouent pas le comportement fautif (seulement des cas de cles) → le correctif est possible sans changer les attentes. Deux voies proposees (2-a : la politique ignore les valeurs de chemin ; 2-b : filtrage avant la politique, `policy.py` non modifie — **recommandee**) ; matrice de 29 tests (18 doivent rester refuses, 11 doivent etre acceptes) ; 7 risques de contournement analyses. Aucune ecriture dans `app/tools/policy.py`.
- **Limites** : aucune validation Debian 13 ; D3 non corrige (decision d'Agent B requise) ; D1-ter cause racine non corrigee ; le jeton d'approbation reste contournable par le proprietaire via `/mission/<id>/answer` (comportement preexistant, signale).
- **En attente** : audit independant par Agent B (TASK-DEV-024) et decision D3 (TASK-DEV-025).

## Phase 6.3f — Correction D3 : typage explicite des paramètres de chemin (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_3F_D3_IMPLEMENTATION_AGENT_A.md`
- **Base retenue** : `1ef4878` (`fix/miles-d1bis-authorization-response`) — la tete la plus recente (D1 + D2 + D1-bis). `main` (`b9b7e7d`) ecartee : elle ne contient pas `app/tools/builtin.py`. Branche d'integration `69bf670` ecartee (anterieure aux correctifs en vol). **Aucune fusion.**
- **Branche** : `fix/miles-policy-path-typing`, poussee sur `origin`. Travail en **worktree isole** (`Temp\miles-d3`) ; le checkout principal, son artefact non suivi et les bases du developeur n'ont pas ete touches.
- **Defaut corrige (D3)** : la politique appliquait un controle par sous-chaine aux VALEURS, y compris aux chemins : `C:\dev\source`, `Documents\code`, `C:\Python39\Lib` etaient refuses, et toute mission sur un tel repertoire etait impossible. Meme famille dans les controles shell (`system`, `run`, `command`, `exec`) et secrets (`secret`).
- **Correctif** : 4 fichiers — `app/tools/registry.py` (`ToolParameter.is_path`), `app/tools/builtin.py` (2 marqueurs), `app/tools/policy.py` (controle **structurel** des valeurs de chemin + factorisation des trois validateurs), `app/tools/engine.py` (transmission du typage declare). **`app/security/paths.py` n'est PAS modifie** ; le planificateur n'est pas modifie (son controle porte sur des motifs de commandes, sans faux positif). L'exemption exige **simultanement** un parametre **declare** chemin **et** une chaine directe ; elle ne s'applique ni aux valeurs libres, ni aux structures imbriquees, ni aux parametres non declares.
- **Garanties verifiees (9)** : G1 cles interdites toujours interdites ; G2 valeurs libres toujours controlees ; G3 chemins valides structurellement ; G4 exemption bornee ; G5 confinement inchange (un chemin accepte par la politique est refuse par `resolve_authorized_path` hors racines) ; G6 traversees refusees ; G7 lectures inchangees (fichiers sensibles refusés) ; G8 aucun outil, permission ni racine nouveau ; G9 les trois niveaux (politique / validation du chemin / autorisation effective) sont distincts et testes separement.
- **Tests** : `tests/test_policy_path_typing.py` (40 tests, 3 niveaux) — **3 echouent sans le correctif** (revert de `app/tools/engine.py` : le defect D3 reapparait au niveau outil) ; suite complete **615 tests OK (4 ignores)** ; **70 tests d'audit Agent B rejoues tels quels : OK (2 ignores)** ; `test_tool_policy` 11/11, `test_tool_engine` 26/26, `test_tool_integration` 40/40, `test_path_security` 21/21 (3 ignores), `test_web_security_phase6_1` 35/35, `test_web_security` 33/33, non-regression D1 (6), D1-bis (20), D2 (21).
- **Matrice de 29 cas de l'analyse D3 verifiee contre le code reel** : deux attentes etaient erronees (la politique detecte des MOTS, pas des motifs de code ; les cles imbriquees ne sont pas vues par la politique) — corrigees dans la suite et signalees.
- **Points signales, non corriges (hors perimetre)** : (1) `_iter_keys` ne descend pas dans les valeurs : une cle interdite imbriquee n'est pas vue par la politique (fermee par le schema) ; (2) la politique ne detecte pas les fragments de code sans mot interdit (« import os ») ; (3) D1-ter et le contournement du jeton via `/mission/<id>/answer` (rapport D1-bis).
- **Limites** : aucune validation Debian 13 ; aucun appel API payant ; aucun acces a un fournisseur distant ; seule une directory temporaire de test est creee puis supprimee.
- **En attente** : audit independant par Agent B (TASK-DEV-027). L'audit D3 n'est **pas** considere comme approuve.

## Phase 6.3h — Correctifs A-alpha et B-alpha (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_3H_ANSWER_D1TER_FIX_AGENT_A.md`
- **Base** : `0be08cd` (`fix/miles-policy-path-typing`, qui porte D1 + D2 + D1-bis + D3). Branche : `fix/miles-answer-d1ter`, poussee sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), l'integration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`) et D3 (`0be08cd`) sont inchanges. Travail en **worktree isole** (`Temp\miles-answer`).
- **A-alpha** : `POST /mission/<id>/answer` repondait 200 `{"answered": true}` meme lorsque la reponse etait **refusee dans le fil** (session differente, budget epuise, demande expiree) : l exception etait absorbee par le fil. Nouvelle methode `MissionRunner.check_answer` (modele D1-bis, source de verite unique, appellee par `answer`) ; l interface web valide **de facon synchrone** avant de lancer le fil et renvoie 403 + `reason` (mission inconnue, mission terminee, aucune demande en attente, autre session, autre utilisateur, demande expiree, budget epuise) ; 409 conserve pour le cas « mission occupee ». **Le contrat de la route est inchange : aucun jeton n est exige (A-beta NON applique).**
- **B-alpha** : l analyse qualitative IA n est plus demandee pour une mission **en attente** (une seule ligne dans `_execute_loop`) : le fil se termine des la demande d autorisation, la fenetre pendant laquelle une autorisation etait ignoree **disparait**. Effet de bord assume : le compte rendu **provisoire** d une mission en attente ne comporte plus la section « Analyse qualitative » ; le compte rendu **definitif** la conserve (verifie par test). Le 409 reste comme filet.
- **Tests** : `tests/test_answer_d1ter_fixes.py` (18 tests de regression, non destructifs : outils simules, fournisseur simule, aucun appel reseau, aucune donnee reelle). **7 tests echouent sans A-alpha** (revert de `app/interface/web.py`) et **1 sans B-alpha** (neutralisation ciblee) : la reintroduction des defauts est donc detectee. Suite complete **633 tests OK (4 ignores)** ; **70 tests d audit Agent B rejoues tels quels : OK (2 ignores)** ; non-regression D1 (6), D1-bis (20), D2 (21), securite web (35 + 33), orchestrateur (73), bornes (20), politique (11), confinement (21, 3 ignores), moteur (26), integration outils (40).
- **Perimetre respecte** : ni la politique de securite, ni les permissions, ni le confinement des chemins (`app/security/paths.py` intact), ni le planificateur, ni les outils. Aucun appel API payant, aucune donnee reelle lue ni ecrite.
- **Interactions avec les audits en cours** : D1 doit etre fusionne **avant** ce correctif (le refus cross-session repose sur son controle de session) ; D1-bis touche les **memes fichiers** (`runner.py`, `web.py`) mais dans des hunks distincts, avec un **conflit de contexte possible sur le bloc d imports** des constantes `REASON_*` (a resoudre manuellement, sans risque semantique) ; D2 et D3 n ont aucun fichier commun.
- **En attente** : audit independant d Agent B (TASK-DEV-030) et decision sur l option **A-beta** (exiger le jeton sur `/answer` : changement de contrat d API, non applique).

## Phase 6.3i — D-B05 (persistance des missions) et validation D-B01 (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_3I_MISSION_PERSISTENCE_AGENT_A.md`
- **Base** : `25baa60` (`fix/miles-answer-d1ter` : D1 + D2 + D1-bis + D3 + A-alpha/B-alpha). Branche : `fix/miles-mission-persistence-owner`. **Aucune fusion** ; `main` (`b9b7e7d`), l integration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`), A-alpha/B-alpha (`25baa60`) sont inchanges. Travail en **worktree isole** (`Temp\miles-persist`) ; artefact non suivi et bases du developeur preserves.
- **Point de vigilance (etat reel releve)** : la branche d audit d Agent B a **BOUGE** depuis les travaux precedents : `origin/audit/agent-b-phase6-1-web-security-review` est desormais a **`fd25a26`** (« audit contradictoire »), et non plus `ac627df`. Ce rapport porte sur l arbre Phase 5/6/6.1, en amont de nos correctifs : il **ne contredit aucun constat** et ne signale **aucune regression** sur D1, D2, D1-bis, D3 ou A-alpha/B-alpha. Aucune suspension n est donc appliquee.
- **Examen des six defauts D-B01 a D-B06 sur le code reel de la base** : D-B01 **corrige** par le typage explicite (branche D3) ; D-B03, D-B04 et D-B06 **corriges** par les phases 6.1/6.2 (bornes portees par la mission, borne d interactions dans l orchestrateur, lanceur `miles.py --web`) ; D-B02 **reserve de conception assumee** (le `session_id` reste un jeton porteur : composant d authentification en audit, non modifie) ; D-B05 **partiellement ouvert**.
- **D-B05 corrige** : (1) `MissionRunner.list_missions` ne listait que les missions **en memoire** (les missions d une session precedente disparaissaient de la liste au redemarrage) ; (2) constat complementaire : le **proprietaire** (`owner_user_id`) etait serialise par le modele mais **jamais ecrit** par le magasin — au rechargement, le proprietaire valait `""` et la condition de garde de la separation entre utilisateurs ne tenait plus. Correctif : colonne `owner_user_id` + migration `ALTER TABLE` idempotente (SCHEMA_VERSION 3), ecriture et lecture du proprietaire, filtrage par proprietaire dans `MissionStore.list_missions`, combinaison memoire + base dans `MissionRunner.list_missions` (deduplication, tri, limite). **Ni la politique de securite, ni les permissions, ni le confinement des chemins, ni les routes d autorisation ne sont modifies.**
- **D-B01 valide** : reproduction **exacte** du constat de l audit dans un depot place dans un chemin contenant `code` : base `1ef4878` (avant D3) → **2 echecs**, exactement `test_lecture_d_un_fichier_volumineux` et `test_resultat_volumineux_au_dela_du_tampon` (les deux tests cites par l audit) ; base `0be08cd` (avec D3) → **615/615 OK**. Le test de non-regression demande par l audit (`test_chemin_legitime_contenant_code_accepte`) est ajoute et **ne depend pas de l emplacement du depot**.
- **Tests** : `tests/test_mission_persistence_owner.py` (9 tests) — **3 echouent sans le correctif** (revert du magasin et du runner) ; suite complete **642 tests OK (4 ignores)** ; **70 tests d audit Agent B rejoues tels quels : OK (2 ignores)** ; non-regression orchestrateur (73), bornes (20), D1-bis (20), D1 (6), D2 (21), D3 (40), securite web (35).
- **Limites** : les missions enregistrees avant la migration n ont pas de proprietaire connu : elles n apparaissent pas dans la liste filtree par utilisateur (choix sur : ne pas attribuer un proprietaire inconnu) mais restent visibles dans la liste non filtree (console locale) ; les points D-B05 restants (`results` non persistes, etape `RUNNING` non reprise) ne sont pas traites ; aucune validation Debian 13.
- **En attente** : audit independant d Agent B (TASK-DEV-032). Les audits en cours ne sont pas considers comme approuves ; aucune fusion.

## Phase 6.3j — Persistance des resultats et reprise des missions interrompues (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_3J_RESULTS_RECOVERY_AGENT_A.md`
- **Base (reference de lecture, non modifiee)** : `79692fe` (`fix/miles-mission-persistence-owner`). Branche : `fix/miles-results-persistence`. **Aucune fusion** ; `main` (`b9b7e7d`), l integration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`), A-alpha/B-alpha (`25baa60`) sont inchanges. Travail en **worktree isole** (`Temp\miles-results`) ; artefact non suivi et bases du developeur preserves.
- **Diagnostic** : le dictionnaire `results` etait une variable locale de `_execute_loop` ; apres une reprise, les etapes dependantes ne resolvaient plus leur source et etaient **sautees** (la mission finissait en `partial` sans ses dernieres etapes). Point cle : le resultat d une etape est **deja persiste** dans le plan (`PlanStep.result` -> `plan_json`) : **aucun changement de schema n est necessaire**, le dictionnaire se reconstruit depuis le plan. Une etape laissee en `RUNNING` (arret du programme pendant son execution) n etait ni rejouee ni signalee.
- **Correctifs** : (1) `results` reconstruit depuis le plan persiste au debut de la boucle ; (2) `resume()` distingue l etape interrompue : rejouee si l outil est declare **SANS EFFET** par l application (`ToolDefinition.read_only`, faux par defaut), sinon marquee **UNCERTAIN** et **jamais rejouee** (note « interrompue : resultat incertain, action non rejouee, verification requise ») ; (3) les cinq outils de lecture seule sont declares sans effet (la liste `READ_ONLY_TOOLS` reste la reference).
- **Garantees** : budget global preserve (la reprise consomme une etape et un appel de plus) ; isolation par proprietaire et controles d autorisation inchanges (la reprise passe par `runner.resume()`) ; politique de securite, confinement des chemins et routes d autorisation **non modifies** ; la declaration `read_only` est une affirmation de l application, fausse par defaut.
- **Tests** : `tests/test_mission_results_recovery.py` (12 tests, deterministes : outils simules, magasin temporaire, compteur d appels par fichier car le moteur execute les outils dans un processus separe) — **4 echouent sans le correctif** (revert de `app/orchestration/runner.py`) ; suite complete **654 tests OK (4 ignores)** ; **70 tests d audit Agent B rejoues tels quels : OK (2 ignores)** ; non-regression orchestrateur (73), bornes (20), D1-bis (20), D1 (6), D2 (21), D3 (40), securite web (35), moteur (26), integration outils (40), politique (11), confinement (21, 3 ignores).
- **Limites** : la declaration `read_only` est une affirmation de l application (faux par defaut) ; la reprise d une etape de lecture relit la donnee (resultat plus frais, pas faux) ; le budget global peut etre atteint par la reprise (comportement voulu) ; un outil a effet interrompu laisse la mission en `partial` avec une etape incertaine ; aucune validation Debian 13 ; aucun appel API payant, aucune donnee reelle lue ni ecrite.
- **Interactions** : aucun conflit de code avec D1, D2, D1-bis et A-alpha/B-alpha ; **D3 touche les memes fichiers de schema d outils** (`app/tools/registry.py`, `app/tools/builtin.py`) mais des hunks differents (champ `ToolParameter.is_path` vs champ `ToolDefinition.read_only`) → fusionner D3 **avant** ou simultanement, en verifiant le hunk. L audit contradictoire (`fd25a26`) ne contredit aucun constat et ne signale aucune regression.
- **En attente** : audit independant d Agent B (TASK-DEV-034). Les audits en cours ne sont pas consideres comme approuves ; aucune fusion.

## Phase 6.4a — Mémoire persistante : isolation par utilisateur (Agent A, 2026-10-21)

- **Rapport** : `docs/reports/PHASE_6_4A_MEMORY_PERSISTENCE_AGENT_A.md`
- **Base** : `54bd138` (`fix/miles-results-persistence`). Branche : `fix/miles-memory-persistent`. **Aucune fusion** ; `main` (`b9b7e7d`), l'integration (`69bf670`) et les branches D1 / D2 / D1-bis / D3 / A-alpha-B-alpha / D-B05 / D-B05-restants sont inchangees. Travail en **worktree isole** (`Temp\miles-memory`) ; artefact non suivi et bases du developeur preserves.
- **Etat initial reel** : `/remember`, `/memory`, `/forget` sont **operationnels** (console et web) ; le stockage est une base SQLite locale (`data/memory.db`, tables `memories` et `preferences`) ; les souvenirs **persistent** apres fermeture (fichier) ; le lien avec l'historique de conversation est **inexistant** (choix d'origine : le stockage est exclusivement a la demande) ; le lien avec l'**identite de l'utilisateur** est **inexistant** (aucune occurrence de `user_id` / `session` / `identity` dans `app/memory/persistent.py`).
- **Defaut D-MEM-01 CONFIRME (P2)** : les souvenirs n etant rattaches a personne, **tout utilisateur authentifie voit et peut supprimer les souvenirs des autres** (interface web multi-utilisateurs). L exploitation suppose un acces local au poste ; l impact porte sur la confidentialite entre utilisateurs, pas sur l acces a distance. 4 tests en erreur avant correction.
- **Correctif** : `app/memory/persistent.py` — colonne `owner_user_id` + **migration sans perte de donnees** (les souvenirs existants restent partages, non attribues arbitrairement), `add_memory` / `list_memories` / `get_memory` / `delete_memory` acceptent un propriétaire et filtrent ; `app/interface/web.py` — la session est propagee jusqu aux handlers de memoire ; `app/interface/cli.py` — **inchange** (console locale mono-utilisateur, souvenirs partages). Ni les routes d autorisation, ni les controles de chemins D2, ni la politique de securite ne sont modifies.
- **Tests** : `tests/test_memory_persistence.py` (17 tests) couvrant les 7 exigences de la mission (enregistrer, retrouver, supprimer, redemarrage, supprime-ne-reapparait-pas, base absente/vide/endommagee, isolation des utilisateurs) et les trois commandes de la console ; **4 echouent sans le correctif** ; suite complete **671 tests OK (4 ignores)** ; **70 tests d audit Agent B OK (2 ignores)** ; non-regression des suites memoire, web, CLI, entree, configuration et defauts Agent B.
- **Limites** : base non chiffree ; souvenirs « partages » (proprietaire vide) visibles de tous ; **lien souvenirs / historique toujours inexistant** ; filtre anti-secret base sur une liste de mots ; **Debian 13 non teste** (VM d audit injoignable : connexion refusee) — la validation Debian 13 n est donc pas declaree.
- **Catalogue** : ligne « Memoire persistante » ajoutee au catalogue du guide (etat : operationnelle, isolation par utilisateur) + section §4.11 (procedure et limites).
- **En attente** : audit independant d Agent B (TASK-DEV-030) et decision sur les deux sujets d architecture ouverts (lien a l historique, chiffrement). Aucune fusion.

## Blocages

Aucun blocage à ce jour.

## Phase 5 — Intégration du moteur d'outils (Agent A, 2026-10-20)

- **Rapport** : `docs/reports/PHASE_5_TOOL_ENGINE_INTEGRATION_AGENT_A.md`
- **Branche** : `feature/miles-tool-engine-integration` (base `bccdc1c` = branche V1). Aucun merge sur `main`.
- **Constat initial** : le moteur d'outils de la Phase 4 existait mais n'était branché nulle part (registre vide en production, `propose_action()` jamais appelé, aucune route web).
- **Livré** : `ToolService` commun (CLI + web, zéro doublon), 4 outils enregistrés réellement implémentés (`status_read`, `action_datetime`, `action_workdir`, `action_list_files`), CLI `/tools` et `/tool`, web `GET /tools` et `POST /tool` + panneau HTML, confirmation humaine explicite pour les actions MEDIUM.
- **Tests** : 40 nouveaux tests (`tests/test_tool_integration.py`), **378 tests OK** sur Windows (0 échec, 4 ignorés — limites plateforme connues).
- **À faire par Agent B** : validation sur Debian 13 (4 tests ignorés + symlink), revue indépendante du câblage de la confirmation.
- **Point de vigilance** : le jeton de confirmation est lié à l'outil et aux paramètres mais **pas à une identité utilisateur** ; à traiter avant toute exposition des outils au modèle. **Corrigé en Phase 6** (voir ci-dessous).

## Phase 6 — Orchestrateur de missions (Agent A, 2026-10-20)

- **Rapport** : `docs/reports/PHASE_6_MISSION_ORCHESTRATOR_AGENT_A.md`
- **Branche** : `feature/miles-mission-orchestrator` (base `a11ab4a` = Phase 5, elle-même based on `bccdc1c`). Aucun merge sur `main`.
- **Constat initial** : le moteur d'outils était utilisable mais il n'existait aucune capacité d'orchestration ; le jeton de confirmation n'était lié ni à l'utilisateur ni à un contexte (défaut signalé par le rapport de la Phase 5).
- **Livré** :
  - `app/orchestration/` — mission, plan, planificateur (déterministe + IA validé), exécuteur, observateur, `MissionRunner`, persistance SQLite (`data/missions.db`), compte rendu structuré ;
  - **correctif de sécurité** : `app/tools/grants.py` — autorisations liées à la session **et** à la mission, expirantes, bornées en usages, révocables ; les jetons de confirmation du moteur sont désormais liés au contexte et à la session ;
  - extension lecture encadrée : `action_read_file` (MEDIUM, permission existante `lecture_systeme`, fichiers sensibles refusés, lecture bornée, contenu expurgé) et listing borné en profondeur ;
  - CLI : `/mission`, `/missions`, `/mission-status`, `/mission-answer`, `/mission-cancel`, `/mission-resume` ;
  - web : `POST /mission`, `GET /missions`, `GET /mission/<id>`, `POST /mission/<id>/authorize`, `POST /mission/<id>/answer`, `POST /mission/<id>/cancel` (exécution en fil séparé, anti-double-exécution).
- **Tests** : 73 nouveaux tests (`tests/test_mission_orchestrator.py`), **451 tests OK** sur Windows (0 échec, 4 ignorés — limites plateforme connues).
- **À faire par Agent B** : validation sur Debian 13, revue indépendante de la chaîne d'autorisation (grant → moteur → outil) et de la reprise de mission.
- **Point de vigilance** : l'identité de session est un jeton aléatoire par exécution de l'application, **pas** une identité humaine authentifiée ; le serveur web est local et sans authentification. À traiter avant toute exposition à un utilisateur distant.

## Phase 6.1 — Correction des P1 de sécurité web (Agent A, 2026-10-20)

- **Rapport** : `docs/reports/PHASE_6_1_WEB_SECURITY_FIX_AGENT_A.md`
- **Branche** : `fix/miles-web-authorization-security` (base `0754032` = Phase 6 auditee par Agent B). Aucun merge sur `main`.
- **Défauts corrigés** :
  - **P1-6-03** — protection des routes modifiantes : contrôle d'origine (403), type de contenu JSON (415), session authentifiée (401), jeton CSRF lié à la session (403) ; refus **avant** toute lecture de corps et tout effet de bord.
  - **P1-6-06** — autorisation de mission : propriétaire authentifié + jeton d'approbation lié à la demande (imprévisible, expirant, à usage unique) ; un jeton n'est jamais déduit d'un identifiant de mission.
  - **P1-6-02 résiduel** — session **par client** (le jeton de confirmation d'un client n'est pas rejouable par un autre).
  - **P2-6-04** — contexte multiprocessing explicite (`forkserver`/`spawn`).
  - **P3-6-11** — table `mission_events` alimentée. **P3-6-12** — `python miles.py --web` lance l'interface web et affiche le jeton d'accès.
- **Modèle d'authentification** : jeton porteur explicite (`MILES_WEB_AUTH_TOKEN` ou `MILES_WEB_USERS_FILE`), session par client (256 bits, 30 min), jeton CSRF distinct par session, comparaison en temps constant, blocage après 5 échecs. **Sans identifiant configuré, l'interface web est fermée.**
- **Tests** : 35 nouveaux tests de sécurité + 2 de non-régression ; **488 tests OK** sur Windows (0 échec, 4 ignorés). Les 47 tests d'audit d'Agent B ont été exécutés tels quels : **5 « unexpected success »** (les P1 sont corrigés), 4 échecs d'adaptation documentés (routes désormais authentifiées), 1 expectedFailure inchangé.
- **Défaut préexistant découvert et corrigé** : tout résultat d'outil > 8 Kio expiraient à tort (tampon de tube) — le moteur consomme désormais la file pendant l'exécution de l'enfant. Mission d'analyse : 21 s → 1,3 s.
- **À faire par Agent B** : adapter les 4 tests d'audit concernés, valider sur Debian 13 (contexte `forkserver`), re-auditer la chaîne d'autorisation.
- **Point de vigilance** : le jeton porteur n'est pas un mot de passe ; pas de rotation ni de 2FA ; le serveur reste local. P2-6-07/P2-6-08 (bornes par mission et non par boucle) restent à traiter dans une branche dédiée.

## Décisions récentes

- DEC-001 à DEC-004 acceptées (voir `docs/coordination/DECISIONS.md`).
- DEC-005 : Architecture hybride distant/local avec sélection explicite (ACCEPTEE, Agent A).
- DEC-006 : Mémoire persistante locale SQLite (ACCEPTEE, Agent A).
- DEC-007 : Interface web http.server sur 127.0.0.1, zéro dépendance supplémentaire (ACCEPTEE, Agent A).
- DEC-008 : Couche métier unique `ToolService` partagée par le CLI et l'interface web pour le moteur d'outils (ACCEPTEE, Agent A).
- DEC-009 : Autorisations liées à la session et à la mission, confirmations contextuelles, mission pilote strictement en lecture seule (ACCEPTEE, Agent A).

## Audit final Agent A (MISSION 004A)

- Rapport : `docs/reports/AUDIT-TASK-DEV-003.md`
- Résultat : TASK-DEV-003 marqué DONE par Agent B avec réserves (tests exécutés sur Windows Python 3.14.7, pas sur Debian 13).
- Critères PASS : tests unitaires (18/18 sur Windows), démarrage `miles.py --help` (code 0), absence de secrets, cohérence des documents, pas de basculement silencieux, pas d'accès shell arbitraire, configuration invalide gérée, dégradation gracieuse voix.
- Critères FAIL : documentation d'installation manquante (résolu par Agent B : `docs/installation/INSTALL.md` créé dans TASK-DEV-004).
- Critères BLOCKED : validation spécifique sur Debian 13 (environnement non disponible sur le poste Windows d'Agent B et de Agent A).
- Recommandation : valider sur Debian 13 avant de considérer le jalon pleinement atteint.

## Notes

- Les deux PC possèdent leur propre clone local du dépôt.
- La communication est asynchrone via GitHub ; aucun mécanisme direct entre les instances OpenCode n'est installé.
- Avant de commencer une tâche, consulter les messages non résolus dans `MESSAGES.md` (statut `[EN ATTENTE]`).
- GPU détecté sur ce poste : NVIDIA GeForce RTX 3050, 4096 MiB VRAM, pilote 617.42, CUDA 13.4 (Windows).

## Phase 6.3k — Frontieres de confiance de la propriete `read_only` (Agent A, 2026-10-21)
- **Rapport** : `docs/reports/PHASE_6_3K_READ_ONLY_TRUST_BOUNDARIES_AGENT_A.md`
- **Reference de lecture** : `54bd138` (`fix/miles-results-persistence`). **Deux branches livrees** : `test/miles-read-only-trust-boundaries` (`155dab3`, tests seuls) et `fix/miles-read-only-prudent-type` (correctif minimal, empilee sur la precedente). **Aucune fusion** ; `main` (`b9b7e7d`), l integration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`), A-alpha/B-alpha (`25baa60`), D-B05 (`79692fe`) et D-B05-restants (`54bd138`) sont inchanges. Travail en **deux worktrees isoles** (`Temp\miles-trust`, `Temp\miles-trustfix`) ; artefact non suivi et bases du developeur preserves.
- **Examen prealable** : aucun test equivalent n existait. Les tests de plan existants ne couvrent que le `tool_id` et les parametres ; l immuabilite du schema d outils, l impossibilite pour le modele de declarer une propriete de securite, et le traitement des proprietes absentes ou invalides n etaient testes par personne.
- **Frontieres verifiees (et deja garanties par l architecture)** : (F1) `PlanStep` n a aucune propriete `read_only` : le modele ne peut pas declarer lui-meme un outil sans effet, et le plan ne peut rien changer au schema ; (F2) `ToolDefinition` est fige (`frozen=True`) : toute mutation est refusee, et un `read_only` passe en *parametre* est refuse comme parametre non declare ; (F3) la propriete est lue dans le **registre** de l application, jamais dans la mission ni dans le plan ; (F4) un outil inconnu ou non declare n est jamais rejoue ; (F5) une propriete absente ou `None` est prudente.
- **Defaut CONFIRME (F6)** : `bool(getattr(tool, "read_only", False))` faisait passer une valeur **non booleenne vraie** pour une declaration « sans effet » : la chaine `"false"` (dont le sens est l inverse), la chaine `"oui"`, l entier `1`… autorisaient la **reprise automatique d une operation susceptible d avoir un effet**. Exploitabilite : **nulle par le modele** (la declaration est applicative) ; c est une defaillance du principe de prudence, mesuree et couverte par un test.
- **Correctif minimal** : seule la valeur booleenne `True` vaut declaration (`getattr(tool, "read_only", False) is True`) ; absente, `None`, chaine, entier, liste redeviennent prudents. **6 echouent sans le correctif**, 12/12 avec.
- **Tests** : `tests/test_read_only_trust_boundaries.py` (12 tests deterministes : outils simules, magasin temporaire, compteur d appels par fichier car le moteur execute les outils dans un processus separe) ; suite complete **665 tests OK (4 ignores)** sur la branche de tests et **666 tests OK (4 ignores)** sur la branche de correctif ; **70 tests d audit Agent B rejoues tels quels : OK (2 ignores)** ; non-regression orchestrateur (73), bornes (20), D1-bis (20), securite web (35), moteur (26), integration outils (40), registre (6), politique (11), D3 (40), reprise (12), persistance (9). Aucun appel API payant, aucune donnee reelle lue ni ecrite.
- **Limites** : la declaration `read_only` reste une assertion de l application (le defaut est « a effet ») ; un outil declare sans effet mais qui en a un serait rejoue (responsabilite de l application) ; aucune validation Debian 13 ; l option de remplacer le booleen par une **enumeration stricte** (supprimant par construction toute valeur malformee) est proposee a Agent B, non appliquee (plus large que le correctif minimal).
- **En attente** : audit independant d Agent B (TASK-DEV-037). Les audits en cours ne sont pas consideres comme approuves ; aucune fusion.

## Phase 6.3l — Mission P1 : `/answer` n'approuve plus (Agent A, 2026-10-21)
- **Rapport** : `docs/reports/PHASE_6_3L_P1_ANSWER_AUTHORIZATION_AGENT_A.md`
- **Base** : `25baa60` (`fix/miles-answer-d1ter` : D1 + D2 + D1-bis + D3 + A-alpha/B-alpha). Branche : `fix/miles-answer-authorization-only`. **Aucune fusion.** `main` (`b9b7e7d`), l'integration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`), A-alpha/B-alpha (`25baa60`) sont inchanges. Travail en **worktree isole** (`Temp\miles-answeronly`) ; artefact non suivi et bases du developeur preserves.
- **Correction (P1)** : `MissionRunner.answer` ne transforme **plus** une reponse textuelle (`o`, `oui`, etc.) en approbation d'autorisation : une demande d'autorisation leve `MissionAuthorizationError` (`authorization_requires_token`), et l'approbation exige `/authorize` et un jeton valide (usage unique, expiration, session, proprietaire). `MissionRunner.check_answer` est mise a jour (elle ne valide plus `check_authorization`) ; l'interface CLI intercepte l'exception. La mission n'est **ni approuvee ni tuee** : elle reste en attente.
- **Tests** : `tests/test_answer_authorization_invariant.py` (8 tests d'invariant) : aucun mot d'approbation par `/answer` n'approuve, l'API interne n'approuve pas, `/authorize` sans jeton valide n'approuve pas, le jeton d'une autre mission / d'une autre session / d'un autre utilisateur est refuse, avec un jeton valide l'action est approuvee puis executee (grant unique lie a la session et a la mission), le jeton ne sert qu'une fois. **9 tests echouent sans le correctif** ; 655 tests OK (4 ignores) ; 70 tests d'audit Agent B OK (2 ignores). Verification HTTP reelle : 403 sur tous les mots d'approbation, mission terminee par `/authorize` avec le jeton.
- **Limite** : les tests d'observation (`test_investigation_d1ter_answer_path.py`) sont mis a jour pour refléter le nouveau comportement ; ils ne contournent pas la protection.
- **En attente** : audit independant d'Agent B (TASK-DEV-039). Les audits en cours ne sont pas consideres comme approuves. Aucune fusion.
## Phase 7 — Cockpit web de contrôle du projet (Agent A, 2026-10-27)

- **Rapport** : `docs/reports/PHASE_7_COCKPIT_AGENT_A.md` — **Tâche** : `TASK-DEV-043` (DONE).
- **Branche** : `feat/miles-cockpit-ui`, créée depuis `origin/integration/miles-post-d1` (`05b7b82`). **Aucune fusion, aucun push.**
- **Livré** : cockpit de pilotage dans l'interface web existante — lecture de `TASKS.md`, `STATUS.md`, `DECISIONS.md` et `MESSAGES.md` (module `app/interface/project_board.py`, stdlib), routes `GET /api/project`, `GET /api/tasks`, `POST /api/tasks/<id>/status`, HTML/CSS/JS sortis du `f-string` vers `assets/web/`.
- **Écriture contrôlée** : un seul fichier modifiable (`TASKS.md`), transitions bornées (`TODO`/`IN_PROGRESS`/`BLOCKED` → `DONE`/`CANCELLED`), propriétaire vérifié (règle anti-conflit), écriture atomique, refus explicite si la ligne est ambiguë, journal d'audit JSONL hors Git (`data/project_board_audit.jsonl`).
- **Tests** : 31 tests dédiés (`tests/test_web_project_board.py`), suite complète **845/847** (les 2 échecs sont les tests `test_status_provider_diagnostics` faussés par le `.env` du poste, sans rapport avec le changement), 5 ignorés de plateforme.
- **Design** : audit `competences/web-design/AUDIT.py` du Lab sur copie de travail (`Lab/workspaces/miles-cockpit/`) — **100/100** ; vérification navigateur réelle sur `127.0.0.1:8099` (session, CSRF, 46 tâches, un seul `h1`, colonne terminée repliée).
- **Limites** : l'identité « Agent A / Agent B » est déclarée par l'utilisateur dans l'interface, pas authentifiée par le serveur (aucune correspondance compte ↔ agent n'existe) ; la réouverture d'une tâche `DONE` reste manuelle ; aucun test sous Debian 13.

## Phase 8 — Façade unique « Miles Companion » et données réelles du boîtier (Agent A, 2026-10-27)

- **Décision** : `DEC-014` (Miles Companion = façade unique, dépendances coupées, aucune donnée inventée).
- **Branche** : `integration/miles-post-d1`, commit `b8cb2c8` (fusion `f53b03d`). **Aucun push.**
- **Livré** : application Companion versionnée dans `app/interface/companion/`, servie sur `127.0.0.1:8787` (relais vers MILES sur `127.0.0.1:8080`) — polices, icônes, images et vidéo locales, filigrane et analytics tiers neutralisés, routes propres. Page « Projet » adossée aux documents de coordination (46 tâches, blocages, décisions, messages dépliables). Page « Boîtier » : mesures réelles (`GET /api/device`) — hôte, cœurs, disque, pid, durée du processus, fournisseur, latence loopback mesurée — et « non mesuré » explicite pour les capteurs absents ; l'indicateur ne s'allume que si MILES a répondu.
- **Tests** : 56 OK (`test_web`, `test_web_project_board`, `test_web_device`). Écriture réelle vérifiée par l'interface (`TASK-DEV-007` `TODO → IN_PROGRESS`, une ligne, audit JSONL, puis restauration). Navigateur réel : aucun 404, aucune requête sortante, valeurs stables.
- **Nettoyage Git** (sur accord explicite) : 11 worktrees temporaires propres supprimés, 21 branches distantes **fusionnées** supprimées ; 2 worktrees conservés (modifications locales : `miles-merge`, `miles-diag`).
- **Audit du Lab** : `lab.ps1 exec "python3 /workspace/tools/AUDIT-TOUS.py"` -> **vert** (49 fichiers, seuil 85). Portée : espace du Lab, **pas le dépôt MILES**.
- **En attente** : revue indépendante d'Agent B (`TASK-DEV-044`). Les autres audits en attente ne sont **pas** approuvés.

## Lot du 2026-10-27 (suite 2) — `main`, tri prouvé et cockpit unique (Agent A)

- **Décision** : `DEC-015`. **Tâches** : `TASK-DEV-045` (DONE), `TASK-DEV-046` (revue à faire).
- **`main`** : avance rapide locale depuis l'intégration ; aucun `push`.
- **Cockpit** : `app/interface/companion/server.py` sert `assets/web/` sous `/cockpit/` (liste blanche : `index.html`, `app.css`, `app.js`, `miles.svg`) ; `/cockpit` et `/projet` répondent **302** vers `/cockpit/`. Le bandeau de santé sort de la zone connectée : sans session il affiche l'état réellement observable (`Service : joignable` = MILES a répondu, **401 compris**) au lieu d'un tiret muet. Sonde côté client : `probeService` (`assets/web/app.js`) ; style : `.is-off` (`assets/web/app.css`).
- **Icônes** : `assets/web/miles.svg` (également servie par MILES via `PUBLIC_ASSETS`) et `app/interface/companion/assets/miles.svg` — plus de 404 (`/vite.svg` retiré, favicon du cockpit fourni) ; la page du Companion passe en `lang="fr"`.
- **Écoute bornée** : seuls `index.html`, `miles-bridge.js` et `assets/**` sont servis par le Companion.
- **Tests** : `tests/test_companion_server.py` — **18 tests** (redirections, liste blanche, relais des routes et du **corps des POST**, MILES injoignable → 502 explicite, refus d'écoute hors boucle locale) ; `tests/test_web_project_board.py` couvre l'icône publique. Suite web complète : **74 OK**.
- **Vérification navigateur (8787)** : lien `Projet → /cockpit/` ajouté dans les deux navigations du Companion ; `/cockpit/` rend les onglets Projet / Conversation / Mémoire / Outils, `lang="fr"`, lien d'évitement, bandeau « joignable / session requise / fermée » ; **13 requêtes, aucune en échec**, aucune erreur console ; à 390 px de large, **aucun débordement horizontal**.
- **Audit design du Lab** (`competences/web-design/AUDIT.py`, copie de travail rafraîchie `/workspace/miles-cockpit/`) : **100/100 — excellente** (contraste, échelle typographique, rythme des espacements, cibles cliquables, SEO, images, accessibilité, responsive, sémantique ; 11 titres, un seul `h1`).
- **Audit de fin de tâche du Lab** (`AUDIT-TOUS.py`) : **vert** — 49 fichiers au-dessus du seuil de 85. Portée réelle : **l'espace du Lab**, pas ce dépôt (limite déjà signalée en `M-018`).
- **Réserve** : `GET /miles.svg` sur le serveur MILES **en cours** répond encore 401 (processus démarré avant ce lot) ; un redémarrage de `miles.py --web` le corrige et affiche un **nouveau jeton d'accès**.
- **En attente** : revues indépendantes `TASK-DEV-044` et `TASK-DEV-046`, ainsi que les dix audits de la Phase 6.3 (liste dans `HANDOFF.md`, `H-014`).

## Phase 9 — Lot paquets téléchargeables : arbitrages et périmètre exclusif (Agent A, 2026-10-28)

- **Décidé** (DEC-016, questions tranchées par l'utilisateur) : un seul agent exécute le lot ;
  ouverture réseau par `MILES_WEB_LAN` refusée sans jeton ; firmware compilé avant livraison ;
  valeur de capteur seulement si le backend a répondu, avec l'âge de la mesure ; paquet PC
  autonome et `INSTALL.md` qui renvoie vers lui ; règle d'exposition réseau versionnée.
- **Écarts factuels corrigés dans le plan** : `scripts/box_preflight.py` absent ; `hardware/`
  vide ; 30 variables `MILES_*` (pas 19) ; `requirements.txt` sans dépendance ;
  `BOX_DEBIAN_SETUP.md` introuvable (dépôt et Lab).
- **Périmètre de cette instance** : aucune ligne de code du lot — revue, arbitrages,
  documentation. `web.py`, `miles.py` et `miles-bridge.js` sont réservés à l'exécutant.
- **Contrôles exécutés** : `git status --porcelain` (arbre propre) ; `git rev-list --left-right
  --count origin/main...main` → **0 / 80** ; `git push origin main` → **ÉCHEC** (gestionnaire
  d'identifiants inopérant, aucun terminal interactif) : rien n'est publié.
- **Reste à faire** : push de `main` depuis un terminal authentifié ; exécution du lot par le
  second agent ; revue indépendante d'Agent B une fois les commits accessibles.

## Site Companion propriétaire — livraison (Agent A, 2026-10-29)

- **Décision** : `DEC-027`. **Tâches** : `TASK-DEV-064` (DONE), `TASK-DEV-065` (revue Agent B, TODO). **Message** : `M-037`.
- **Livré** : l'export Readdy n'est plus servi. Coque React/TypeScript (`frontend/src/**`, build `dist/`), serveur Python (comptes, sessions, CSRF, applets typées, capteurs `/proc` et `/sys`, mode développeur, journal, relais MILES borné côté serveur).
- **Sécurité** : `scrypt` + sel, sessions dont seul le SHA-256 est stocké, cookie `HttpOnly` `SameSite=Strict`, deux administrateurs maximum, verrouillage après 5 échecs, jeton MILES jamais renvoyé au navigateur, `/setup` et backend boîtier limités à la boucle locale.
- **Mesures** : uniquement réelles. Sur Windows, CPU/RAM/température sont déclarés « non mesuré » avec leur raison ; le disque est réellement lu. Aucune valeur inventée.
- **Vérification navigateur (8787)** : connexion administrateur, accueil, `/boitier`, bascule du mode développeur, journal (2 événements d'audit, 25 accès HTTP), aucune erreur console hors 401 avant connexion et 503 missions (MILES absent).
- **Tests** : suite complète **1038 tests, 0 échec, 5 ignorés** (183,9 s) ; modules Companion rejoués seuls : **64 OK** ; build Vite **59 modules**, JS 100,3 Ko gzip.
- **Non vérifié** : MILES réel, backend boîtier réel, fournisseur IA réel, écoute LAN (toujours interdite), Debian 13, audit de design du Lab (Lab en travaux).
- **Reste à faire** : revue indépendante `TASK-DEV-065` ; décision utilisateur sur la suppression définitive de l'export Readdy ; push éventuel sur accord explicite.
- **Connexion box par adresse** (`TASK-DEV-066`, `MI-027`) : la page Découvrir n'est plus une attente — champ d'adresse privée, sonde réelle vers `/api/companion/session` (signature `Server: MilesCompanion`), box listée uniquement si un Companion répond, test et retrait réservés aux administrateurs. **13 tests** (`tests/test_companion_boxes.py`) et suite Companion **66 tests OK** ; aucune écoute LAN ouverte, aucun nom de domaine résolu.
- **Appairage par QR** (`TASK-DEV-067`, `MI-028`) : le champ d'adresse de `TASK-DEV-066` est retiré ; l'identité de la box et son jeton vivent dans `data/box_identity.json`, le QR imprimable est généré par la CLI (`pairing qr`), la page `/appairer` associe l'appareil sans compte, et les appareils associés sont listés puis révoqués par un administrateur. Le contrôle d'origine accepte désormais la même origine que l'hôte, ce qui rend l'appairage utilisable depuis un téléphone sur le LAN. **13 tests** ; QR de la première box : `data/box-001-qr.png` et `.svg`. L'écoute LAN reste verrouillée (`--lan`).

## Reprise ISO Debian 13 — démarrage automatique (Agent A, 2026-11-08)

- **Décision** : `DEC-032`. **Tâche** : `TASK-DEV-068` (DONE). **Handoff** : `H-018`.
- **Cause racine** : `isolinux/spkgtk.cfg`, inclus en dernier, portait `timeout 1` + `ontimeout ... speakup.synth=soft` : l'installateur vocal remplaçait le menu graphique. Le `default installgui` direct et la suppression sèche de l'`ontimeout` ont été testés puis rejetés.
- **Correctif** : `spkgtk.cfg` garde l'entrée vocale manuelle, mais son `ontimeout` démarre directement `/install.amd/vmlinuz` avec l'initrd graphique, `preseed/file=/preseed.cfg` et sans `speakup`; `isolinux.cfg` reste sur `vesamenu.c32`. Garde-fous dans le build et sur l'ISO finale.
- **ISO** : `releases/miles-debian13-autoinstall-20261108.iso`, 762 Mo, SHA256 `00f88ac52294c846c450d6fd3a063cc8d959cfc34cb94c36b9ce8b1352787290` ; `sha256sum -c` OK.
- **Preuves QEMU** : BIOS → installateur à 60 s (`Detect and mount installation media`) ; UEFI OVMF → installateur en français à 80 s (`Charger des composants depuis le support d'installation`). Captures : `logs/qemu-bios-fixed-{15,35,60}.png`, `logs/qemu-uefi-fixed-{25,50,80}.png`.
- **Code** : User-Agent `MILES/1.0` sur chat et sonde Groq ; Gemini en en-tête `x-goog-api-key` sans clé dans l'URL ; lecture CLI binaire `surrogateescape` avec repli sur `input()`.
- **Tests** : suite complète **1062 OK, 5 ignorés** (181,481 s) ; contrôles ciblés **29 OK** ; `bash -n` OK.
- **Déjà présents** : `hmac.compare_digest` dans `boxtelemetry.py`, exclusions `.local` de `build_release.py`, provisioning dans `/opt/Milescorp` avec `chown miles`. Aucun rebasage multi-provider : aucune branche locale, `main` contient déjà le Companion.
- **Non exécuté / limites** : VirtualBox absent ; installation complète non menée jusqu'au premier boot ; aucun appel Gemini réel ; aucun commit/push.
- **Reste à faire** : test VirtualBox avec la checklist, validation du premier boot `miles`, puis revue indépendante Agent B.

## Reprise ISO du 2026-11-09 — question de langue (Agent A, en cours)

- **Tâche** : `TASK-DEV-069`. **Décision** : `DEC-033`.
- **Constat** : l'ISO 20261108 s'arrêtait sur « Select a language » ; `preseed/file` n'était pas appliqué avant `localechooser` et `S30initrd-preseed` échouait (`Illegal number`).
- **Correctif en cours de validation** : `preseed/file=/cdrom/preseed.cfg` réactivé, `S30` neutralisé dans les deux initrds, `localechooser` fixé en français et marqué vu. Le test minimal a rendu `LANG_COUNT=0` et atteint le menu principal ; un build propre est en cours.
- **Reste à faire** : terminer le build, vérifier le SHA256 et les initrds, installer en QEMU UEFI/TCG sans touche, premier boot `miles`, puis `TASK-DEV-069`, `DEC-033`, `H-019` et le rapport.

## Preuve d'installation complète du 2026-11-10 (Agent A, DONE)

- **Tâche** : `TASK-DEV-069` (DONE). **Décision** : `DEC-033` + addendum 2026-11-10. **Handoff** : `H-019`. **Rapport** : `docs/reports/ISO_BOOT_FIX_20261109_AGENT_A.md`.
- **Cause vraie du blocage** : `miles-late.sh` en `#!/bin/bash` (absent de l'installateur) faisait échouer le `late_command` → dialogue bloquant `preseed/command_failed`. La note `finish-install/reboot_in_progress` était déjà neutralisée (cdebconf `Flags: seen`). Correctif POSIX (`#!/bin/sh`, `dash -n` OK).
- **ISO** : `releases/miles-debian13-autoinstall-20261110.iso`, 798294016 o, SHA256 `dfa8257a4e74e1b387ca79f8b92fb25696903117cf1b9a2254bdda6603517c5f` ; somme inscrite dans `releases/SHA256-ISO-SUMS`, `sha256sum -c` OK.
- **Installation UEFI/TCG sans touche** : l'installateur demande lui-même le reboot (`Requesting system reboot`), zéro `Terminer` dans le log série (107690 o) ; disque 2457796608 o. QEMU sorti seul (`-no-reboot`), NOQEMU confirmé.
- **Premier boot** : session `miles` tty1 (uid 1000, sudo) ; `miles-late-ran` (`2026-11-10 08:31:57`, OK), `miles-provision.done` (`2026-11-10 15:08:49`), `systemctl is-enabled miles` → enabled, `/opt/Milescorp` 115 entrées `miles:miles`. Captures : `logs/firstboot-screen.png` (propre, sans identifiant), transcript `logs/guest-exec.log`.
- **Réserve (lot ultérieur)** : `miles.py` seulement en `worktrees/<id>/miles.py` dans la payload, `data/` manquant → service `miles` enabled mais en boucle de redémarrage. Aucun commit/push. `logs/dbg-*.png` supprimés.

## Service miles actif au premier boot — ISO 20261111 (Agent A, DONE 2026-11-11)

- **Tâche** : `TASK-DEV-070` (DONE). **Décision** : `DEC-034`. **Handoff** : `H-020`. **Rapport** : `docs/reports/ISO_PAYLOAD_FIX_20261111_AGENT_A.md`.
- **Cause du service en boucle** : `status=226/NAMESPACE` — `ReadWritePaths` cite `/opt/Milescorp/.env`, inexistant. App OK hors sandbox (manuel port 8081).
- **Correctifs** : `touch "$DEST/.env"` en provision ; `chmod 644` de l'unité installée ; prune `*/.manus` ; build sur ext4 natif (`WORK=/home/stanc/usb-build-11`). `bash -n`/`dash -n` OK.
- **ISO** : `releases/miles-debian13-autoinstall-20261111.iso`, 812974080 o, SHA256 `a6a4653ae59a0cd2deec6fa25b126851449dc6bc9871f836c8a629416fd2299c` ; tarball 1004 fichiers, 0 `manus`, `miles.py` au sommet.
- **Installation n°5 sans touche** : `Requesting system reboot`, zéro `Terminer` (108004 o), disque 2529361920 o, QEMU sorti seul.
- **Premier boot** : `provision.done` 10:47:36 ; `is-enabled` → enabled ; `is-active` → **active** ; `NRestarts=0`, `ActiveState=active`, `SubState=running` ; `curl 127.0.0.1:8080` → **HTTP:200** ; 17 entrées ; `MILESPY_OK`/`DATA_OK`/`ENV_OK`.
- **Pièces CLEAN** : `logs/firstboot-screen.png` (relue : enabled, active, 501 HEAD, 17 — aucun secret), `logs/guest-exec.log` (10 blocs, mots de passe NOT-FOUND, jeton NOT-FOUND).
- **Limites** : `HEAD /` → 501 (hors périmètre), `sendkey` AZERTY sans `{`/`}`, VirtualBox absent, KVM indisponible (TCG), aucun commit/push.

## Image Live USB Debian 13 — livraison de la clé 64 Go (Agent A, DONE 2026-11-24)

- **Tâche** : `TASK-DEV-071` (DONE). **Décision** : `DEC-035`. **Handoff** : `H-021`.
- **Livrable** : `releases/miles-debian13-live-20261124.iso`, 299 892 736 o, SHA256 `e7b5ac8e85311d7886f0084a7704bec44402be2f8cd4d9fbccbc0cbed5201fc1` (inscrit dans `releases/SHA256-ISO-SUMS`). Ancienne `releases/miles-debian13-live.iso` (577 765 376 o, défaillante) supprimée.
- **Guide** : `docs/installation/LIVE_USB.md` — vérification `Get-FileHash`, écriture **DD** (Rufus/balenaEtcher), clés de boot F12/F9/F8, persistance créée depuis la clé, premier `miles --setup`, dépannage, sécurité, intérêt du Companion.
- **Tests QEMU 10.2 / OVMF (WSL)** : UEFI (CD) session ~63 s ; BIOS legacy ~45 s ; **clé USB** — ISO copiée sur disque et présentée en `usb-storage` via `qemu-xhci` → GRUB → session ; **persistance sur 2 démarrages** : `/dev/vda on /run/live/persistence/vda`, `upperdir=/run/live/persistence/vda/rw`, fichier `persistance-ok-…` créé avant reboot **retrouvé** après reboot ; `miles` et `miles-companion` `active`, HTTP **200/200** ; `ssh` inactif ; aucune unité en échec ; `fr_FR.UTF-8` + `XKBLAYOUT="fr"` ; MILES exécuté sur tty1 après autologin `miles`.
- **Correctifs structurants** : `/etc/live/config.conf` porte `LIVE_USERNAME="miles"` (sinon `live-config-getty-generator` écrit `--autologin user`, compte inexistant) ; `MILES_PROVIDER=local` (la valeur `off` mettait le service en boucle) ; le bus USB manquant du `q35` impose `-device qemu-xhci`.
- **Nettoyage** : 87 scripts one-off supprimés, 33 conservés + `.usb-iso-build/README.md` (chaîne de fabrication et tests) ; `hardware/packages/usb-installer/.usb-iso-build/` ajouté à `.gitignore` (contient une ISO de 792 Mo).
- **Reste à faire** : écriture physique de la clé et boot sur matériel réel (utilisateur) ; revue indépendante Agent B ; exposition LAN toujours bloquée sur l'audit B.

## Correctif ISO 20261206 — écran noir M75q, firmware et SSH clé (Agent A, DONE 2026-12-06)

- **Tâche** : `TASK-DEV-072` (DONE). **Décision** : `DEC-036`. **Handoff** : `H-022`. **Rapport** : `docs/reports/ISO_FIX_20261206_AGENT_A.md`.
- **Cause racine** : `console=tty0 console=ttyS0,115200n8` → `/dev/console` sur un port série inexistant (écran noir, `dev-ttyS0.device` en timeout) ; initrd GTK par défaut ; aucun firmware AMD sur le système installé (`amdgpu: Fatal error during GPU init`) ; recette partman sans partition `biosgrub` (échec `grub-install` en BIOS+GPT).
- **ISO** : `releases/miles-debian13-autoinstall-20261206.iso`, 795 148 288 o, SHA256 `bf342f2964cca182c20f244ab8ba45f723c92841b49d704a1012167e4acb295d`.
- **Preuves QEMU 10.2** : installateur visible en **BIOS** et en **UEFI** (captures) ; installation sans touche **1470 s** ; `firmware-amd-graphics` installé ; `miles` + `miles-companion` **active** ; HTTP **200/200** ; `systemctl --failed` = **0** ; SSH clé seule (mot de passe refusé, root interdit) ; **`Ran 1062 tests` → `OK`** sur la box.
- **Défauts révélés par le test réel** : `qrcode` absent du venv (corrigé par `--system-site-packages` + paquets Debian) ; télémétrie disque incohérente sur ext4 (blocs réservés : champ `reserved_bytes` ajouté) ; course `mission_busy` dans un test (réessai borné ; défaut d'UX noté).
- **Reste à faire** : écriture de la clé en mode **DD** et installation sur le M75q réel ; enchaîner **M2** (Companion v2 : LAN, appairage, WiFi depuis le site, clé IA, mode développeur).

## ISO 20261206 — intégrité vérifiable et WiFi depuis le site (Agent A, DONE 2026-12-06)

- **Tâche** : `TASK-DEV-073`. **Décision** : `DEC-037`. **Handoff** : `H-023`. **Rapport** : `docs/reports/ISO_INTEGRITY_20261206_AGENT_A.md`.
- **Constat** : l'échec réel `libc6_…deb was corrupt` ne venait pas de l'ISO (SHA et MD5 du paquet conformes) mais du **contrôle d'intégrité faussé** (3 fichiers réécrits par le build non reportés dans `md5sum.txt`) — donc clé ou RAM côté machine.
- **ISO** : `releases/miles-debian13-autoinstall-20261206.iso`, 795 M, SHA256 `4a2870c40fec32351e11e7146f2744d8750927da590097e9ab7e8b310e2ecf94` ; `md5sum -c` **0 échec** ; démarrage BIOS vérifié.
- **Build** : dossier de travail natif ext4 (`/root/miles-iso-work`) — quelques minutes au lieu de ~40.
- **WiFi** : helper root 4 verbes (socket `root:miles-wifi 0660`, `SO_PEERCRED`), PSK en keyfile `0600`, jamais en argv ; routes `/wifi/*` admin+CSRF ; page `/reseau` ; `psk`/`passphrase` expurgés de l'audit ; 10 tests OK.
- **Incident** : disque C: plein (0 o) → VHD WSL en lecture seule → build interrompu. Nettoyé (ISO live abandonnée, caches, artefacts) ; 4,9 Go libres.
- **Reste à faire** : test réel de la clé (contrôle d'intégrité du disque), test du helper WiFi sur la box, TLS avant exposition du formulaire hors réseau de confiance.

## Spécification agents d’appareils — 2026-12-13 (Agent A)

- **Tâche** : `TASK-DEV-074` — spécification V1 Android + Windows, sans code de production.
- **Choix utilisateur** : Android 16 minimum + Windows 11 minimum ; commandes accessibles à distance via HTTPS ; catégories initiales URL, lancement d’applications autorisées et notifications ; voix push-to-talk, cloud possible avec consentement.
- **Document** : `docs/specs/DEVICE_AGENTS_V1.md` (DRAFT à relire avant implémentation).
- **Parcours initial** : « ouvre Bing sur mon téléphone » → agent Android appairé ouvre l’app Bing si installée, sinon le navigateur par défaut, sur appareil déjà déverrouillé.
- **Garde-fous** : aucune levée du verrouillage, shell/PowerShell arbitraire, frappe injectée, privilège administrateur persistant ou micro toujours ouvert ; capacités séparées par appareil et révocables.
- **Architecture proposée** : agents natifs Android/Windows en session utilisateur, connexion sortante TLS à la box, jeton par appareil (Android Keystore/Windows DPAPI), action typée contrôlée par le Companion ; validation de l’API dédiée et du Basic Auth tunnel à réaliser avant développement.
- **État** : spécification rédigée ; implémentation non commencée, en attente de validation utilisateur et de la sélection des apps autorisées.
- **Choix utilisateur confirmés** : agent Android + agent Windows ; minimum Android 16 / Windows 11 ; commandes à distance via HTTPS ; catégories URL, lancement d’apps autorisées et notifications ; voix push-to-talk, cloud possible.
- **Sécurité** : l’écran verrouillé n’est jamais contourné ; aucun shell arbitraire, injection clavier ou micro toujours actif. Actions initiales proposées : Bing (app si installée, sinon navigateur), notifications. À valider avec le document avant création de la tâche d’implémentation.

## Accès distant HTTPS à la box — 2026-12-13 (Agent A)

- Box `192.168.1.142` ; tunnel ngrok `stool-prowess-poet.ngrok-free.dev`, service `miles-tunnel` actif et configuré avec Basic Auth au niveau du tunnel.
- Vérification externe : sans Basic Auth + `ngrok-skip-browser-warning` → **401** ; Basic Auth valide → gate Companion **200** (`required=true`), page du Companion **200**.
- Le forfait ngrok gratuit affiche un interstitiel « Visit Site » sur chaque nouveau navigateur ; c’est l’avertissement anti-abus ngrok, pas une erreur TLS. Après acceptation, le parcours est : Basic Auth → code de porte → login box.
- Parcours tunnel Playwright : film non muet (`audioBytes > 0`), routes principales chargées ; 401 `/me` pré-login et 503 missions/mémoire sans fournisseur MILES attendus ; aucune erreur JavaScript.
- PWA sur tunnel après acceptation de l’interstitiel : manifeste `standalone`, service worker **activated**. Le prompt d’installation réel n’a pas été accepté en headless.
- Le PC Windows ne résout pas `miles.local` et le fichier hosts n’a pas été modifié faute de droits élevés ; le tunnel HTTPS fonctionne. Aucun mot de passe ni jeton n’est inscrit dans ce document.

## IA locale réelle et décisions produit — 2026-12-13 (Agent A)

- **Matériel mesuré sur la box** : AMD Athlon PRO 200GE, 2 cœurs / 4 threads, 6,7 GiB RAM, aucun GPU NVIDIA, ~94 GiB libres. Ollama absent avant l’essai.
- **Essai autorisé effectué** : installateur officiel Ollama 2.6.4, CPU-only ; modèle `qwen3:1.7b` téléchargé (1,4 Go). `ollama ps` indique ~1,9 Go chargés, reste mémoire disponible ~4,1 GiB.
- **Mesures** : après chauffe, réponse française simple ~2,8 s ; proposition JSON `open_url` ~4,0 s ; premier appel complet via le client Companion ~10,55 s. `/message` réel via `MilesClient` → HTTP 200, réponse correcte « 2 + 2 équivaut à 4 ». Ollama/Qwen3 conservés car le scénario local fonctionne.
- **Configuration box** : `MILES_PROVIDER=local`, `MILES_LOCAL_MODEL=qwen3:1.7b`, URL Ollama loopback et timeout 120 s ; `MILES_WEB_AUTH_TOKEN` aléatoire interne créé dans `.env` mode 0600, valeur jamais divulguée. Services `ollama`, `miles`, `miles-companion` actifs.
- **Décision IA demandée** : local en premier pour réponses/actions simples ; cloud pour demandes complexes selon capacité, latence et coût. Catalogue actuel : Groq/OpenAI/Anthropic/Gemini ; xAI/Grok et API OpenAI-compatible arbitraire non disponibles dans la whitelist UI actuelle. Aucun compte externe ni clé cloud ajouté.
- **Modèle commercial** : hybride choisi par l’utilisateur (local gratuit + MILES Cloud géré) ; au plus 3 plans, palier supérieur seulement avec accord, plan de base envisagé 15,50 €/mois, objectif 10 % du prix restant à l’usage maximal. Spec `docs/specs/AI_PROVIDER_ROUTING_V1.md`. **Pas de paiement ni appel cloud activé** tant que prix fournisseur réels, coûts de paiement/infra/taxes, comptes entreprise et conditions ne sont pas validés. API facturées par modèle/input/output, usuellement par million de tokens ; l’unité « 15 $ / mille tokens » doit être corrigée/confirmée avant tarif public.
- **Catalogue IA** : actuel Groq/OpenAI/Anthropic/Gemini/local ; xAI/Grok et fournisseurs compatibles génériques à ajouter au registry/UI. Ollama/Qwen3 local-first fonctionne. La passerelle MILES Cloud implique transfert de prompts hors box, annoncé et opt-in.
- **Sécurité API** : reproduction réelle : GET `/setup` via tunnel répondait 200, le reverse-proxy était vu comme loopback. Basic Auth rotaté après exposition accidentelle d’un ancien mot de passe dans une sortie outil ; Traffic Policy ngrok bloque `/setup`/`setup.css` à distance, `inspect: false`. Correctif serveur applique loopback direct sans `Forwarded`/`X-Forwarded-*`. Re-tests : tunnel `/setup` **403** avec Basic Auth, box loopback `/setup` **200**, proxy headers vers loopback GET/POST **403** ; tests setup/auth/bootstrap **36/36 OK** ; commit `e618e0c` (server + tests seulement). **Ne pas saisir de clé fournisseur via le tunnel** ; BYOK distant E2E reste futur.
- **Caméra** : `/dev/video0`, `/dev/video1` et micro USB CyberTrack H6 détectés ; aucune capture effectuée. L’utilisateur choisit surveillance locale, détection mouvement, clips 3 jours modifiables, visionnage dans l’app via tunnel, LED caméra + indicateur Companion. Restent à préciser zone, personnes/identification, audio, partage et acceptation explicite du relais ngrok (qui termine TLS). Caméra et micro restent désactivés.
- **Spec agents** : `docs/specs/DEVICE_AGENTS_V1.md` ; Android + Windows, URL/apps allowlist/notifications, tunnel HTTPS, pas de déverrouillage, voix push-to-talk/cloud explicite. `TASK-DEV-074` livrée.
- **Tâches** : `TASK-DEV-075` DONE ; `TASK-DEV-076` DONE ; `TASK-DEV-077` IN_PROGRESS (spécification hybride/tarification) ; `TASK-DEV-078` BLOCKED (zone/personnes, relais vidéo et partage à confirmer).

## Suite IA / surveillance — décisions utilisateur reçues (2026-12-13, Agent A)

- **IA** : Ollama/Qwen3 local-first pour réponse rapide et actions simples ; routage vers le fournisseur compatible le plus adapté et économique pour le complexe. L’utilisateur veut un catalogue extensible (Grok/xAI, Gemini, GPT/OpenAI, Claude/Anthropic ou compatible) et un assistant d’onboarding.
- **Modèle commercial souhaité** : hybride — mode local gratuit + abonnement Cloud MILES géré, l’utilisateur paie MILES au mois et MILES règle le fournisseur. Ce mode exige un backend gateway, comptes client, mesure par modèle/input/output, facturation, plafonds et règles d’augmentation. Pas d’account/API key créé automatiquement ; les comptes fournisseurs sont gérés par l’entreprise et leurs secrets restent côté gateway.
- **Clarification nécessaire avant tarification/code** : le prix cité « 15 $ / mille tokens » ne correspond probablement pas aux unités habituelles (prix par million, tarifs input/output séparés). Demander si `15,50 € / mois` est le prix de base et si les hausses d’abonnement exigent un accord explicite ; établir des paliers sans facturation surprise.
- **API keys BYOK** : onboarding distant E2E souhaité. `/setup` via le tunnel a été trouvé accessible avant la règle edge ; le tunnel bloque désormais `/setup`, mais le contrôle loopback du serveur Companion reste à corriger et tester. Ne pas saisir de clé fournisseur dans le tunnel avant le durcissement et une solution E2E validée.
- **Caméra** : objectif déclaré « surveillance », détection de mouvement, clips locaux 3 jours modifiables, vision possible depuis l’app/tunnel, indicateur LED caméra + indicateur site. La caméra/micro restent désactivés ; clarifier zone surveillée, autres personnes, identification consentie ou détection seule, partage/accès, audio, rétention, et acceptabilité que le relais ngrok transporte le flux.
- **Tâches** : `TASK-DEV-075` DONE ; `TASK-DEV-076` DONE (setup direct-loopback, tunnel 403) ; `TASK-DEV-077` IN_PROGRESS (catalogue/abonnement MILES Cloud) ; `TASK-DEV-078` BLOCKED (privacy vidéo à préciser).

## Référencement du site public — 2026-12-14 (Agent A)

- Demande utilisateur : qu'une recherche web « miles », « milescorp » ou « miles box » présente le site Miles.
- Site `miles-companion-site`, commits `0d615b7` et `f638a24` poussés et déployés sur Netlify : canonical/og:url, données structurées JSON-LD (Organization Milescorp, WebSite, SoftwareApplication) autorisées par hash CSP, `sitemap.xml`, `robots.txt` avec Sitemap, mention « Milescorp » en pied de page, clé IndexNow.
- Vérifié en ligne : page 200 avec JSON-LD et canonical, `sitemap.xml` 200, clé IndexNow 200, en-tête CSP contenant le hash. IndexNow a accepté les URL `/` (202) et `/connexion` (200).
- **Vérification Google** : fichier `googleaed4ccae14f26073.html` publié à la racine du site (commit `8b83d7f`), vérifié en ligne (200, contenu attendu). L’utilisateur doit cliquer « Valider » dans Search Console puis envoyer `sitemap.xml`.
- **Vérification Bing / SEO** : `BingSiteAuth.xml` publié (commit `90318f2`, 200). Sitemap enrichi `lastmod` (`269cd2c`). H1 statique visible dans le shell de chargement (`aa7d9f0`) et méta-description portée à 150 caractères (`808e9ea`). `robots.txt` explicite pour bingbot/msnbot (`f460f8c`), vérifié en ligne avec l'agent bingbot : 200, `Allow: /`, aucun `noindex` ni `X-Robots-Tag`, page 200 avec et sans slash. Bing signalait encore « Bloqué » malgré ces contrôles : probable cache robots/analyse, à recontrôler via le testeur robots.txt de Bing.
- Limite : l'indexation et le classement Google ne sont pas garantis ; une validation dans Google Search Console (compte utilisateur) et, à terme, un nom de domaine seraient nécessaires pour un résultat fiable sur ces mots.

## Préparation OTA système A/B — 2026-12-13 (Agent A)

- **Choix reçu** : OTA du système complet avec slots A/B ; l’artefact est téléchargé et vérifié en arrière-plan, puis l’administrateur confirme l’écriture du slot inactif et le redémarrage. Pas d’installation ni redémarrage automatique.
- **État technique** : Debian 13 sur une racine ext4 unique ; pas de slots A/B ni de partition de données séparée. Le canal OTA applicatif signé est distinct et reste disponible ; la box rapporte `1.1.0`, tandis que le manifeste stable public indique `1.1.3` (non appliquée pendant cette tâche).
- **Accès depuis un autre réseau** : le tunnel HTTPS existant sert le Companion à distance avec authentification ; les mises à jour utilisent des connexions sortantes HTTPS de la box vers GitHub. Le workflow actuel publie l’OTA applicative à partir d’une ISO/tag existant ; il ne construit pas encore une ISO système A/B à distance.
- **Décision** : `DEC-043`. Spécification et limites de migration : `docs/specs/SYSTEM_OTA_AB_V1.md`. Aucun repartitionnement, flash, installation OS ni redémarrage effectué.
- **Validation disponible** : WSL2 et `qemu-system-x86_64`, `xorriso`, `cpio` sont présents sur le poste ; les tests QEMU A/B ne sont pas encore exécutés.
- **Choix utilisateur** : conserver BIOS legacy + UEFI ; migration de la box en préservant les comptes Companion, identité/appairage, configuration du tunnel et Ollama/Qwen3 par sauvegarde chiffrée et restauration vérifiée.
- **Conception technique en évaluation** : RAUC fournit un mécanisme de bundles signés et un backend GRUB A/B ; la configuration GRUB, l’emplacement partagé de son état et la restauration doivent encore être validés sur le schéma MILES en QEMU.
- **ISO A/B finale candidate** : `releases/miles-debian13-autoinstall-20261215-ab5.iso` (869 597 184 octets ; SHA-256 `242cd5a18fbe4adad0c393e25e5aab44e2601861652e4ffaf790f258fecd1146`) avec racine montée `rw`. Test QEMU complet relancé le 2026-12-15 à 07:33 ; test OTA A/B de bout en bout préparé (bundle RAUC signé 1.0.1, manifeste signé, serveur local, check/download/apply/reboot/contrôle du slot B).
- **Test OTA A/B (2026-12-15)** : bundle RAUC signé 1.0.1 construit dans la VM (982 Mo), manifeste signé vérifié, `check` OK, `download` OK (982 Mo), `apply` OK (slot B préparé), `reboot` OK. Le retour arrière a fonctionné : B n'a pas confirmé, GRUB est revenu sur A. Trois défauts réels corrigés au passage : (1) logique `[ ... -a ... ]` non évaluée par GRUB → réécrite en tests imbriqués, sélection B confirmée par capture du menu ; (2) l'archive tar du bundle excluait les répertoires `/dev /proc /sys /run` → B paniquait faute de `/dev/console` ; exclure le contenu (`./dev/*`) et garder les points de montage ; (3) montage montré `rauc install` OK. Test complet relancé vers 09:50 avec bundle corrigé.
- **OTA A/B validée (2026-12-15 09:43)** : bundle RAUC signé 1.0.1 construit depuis la racine, manifeste signé, `check`/`download`/`apply` OK, redémarrage confirmé, **démarrage sur slot B en version 1.0.1**, RAUC « Booted from rootfs.1 (B) », B good, `B_TRY=0`, 5 services actifs, 0 unité en échec, HTTP 200/200. Le rollback avait été prouvé juste avant (panic B → GRUB revient sur A). Défauts corrigés au passage : logique GRUB sans `-a`, archive tar conservant `/dev /proc /sys /run`, harnais tolérant aux timeouts.
- **ISO A/B finale validée (2026-12-15)** : `releases/miles-debian13-autoinstall-20261215-ab6.iso` (869 597 184 octets ; SHA-256 `fb308541c0b24e2fc607b281ee0da6c08ca3dd3da0dbf7b999dc4960943ba9ae`). Installation QEMU 1600 s OK, redémarrage via notre GRUB (`root=PARTLABEL=MILES_ROOT_A rauc.slot=A rw`), racine en écriture, RAUC A booté + B good, 5 services actifs (MILES, Companion, santé A/B, RAUC, contrôleur), 0 unité en échec, HTTP 200/200. Le test OTA A/B complet (1.0.1 sur slot B + rollback) a été validé juste avant sur le même payload. `ab5` supprimée.
- **Validation ab5 (2026-12-15)** : installation 1701 s OK, labels GPT/fstab PARTLABEL/symlinks OK, RAUC A booté + B good, services MILES/Companion/RAUC actifs, 0 unité en échec, HTTP 200/200. Redémarrage via notre GRUB `root=PARTLABEL=MILES_ROOT_A rauc.slot=A rw` confirmé, racine en écriture, 5 services actifs (MILES, Companion, santé A/B, RAUC, contrôleur A/B). Test OTA A/B relancé à 08:19 : le premier essai avait échoué car `/tmp` est un tmpfs de 1,5 Go ; fichiers de travail déplacés sur `/var/tmp` (23 Go libres).
- **Validation ab4 (2026-12-14 soir)** : installation 1620 s OK, labels GPT corrects, fstab PARTLABEL, données/symlinks persistants, RAUC voit A (booté) et B (good), clonage B vérifié (noyau, version, rauc.service, contrôleur), 5 services actifs, HTTP 200/200, redémarrage via notre GRUB BIOS avec `root=PARTLABEL=MILES_ROOT_A rauc.slot=A` OK. **Défaut résiduel trouvé** : `ro` dans la ligne noyau GRUB + absence de ligne `/` fstab laissait la racine en lecture seule (3 unités Debian en échec). Correctif `rw` testé à chaud sur la VM : racine rw, **0 unité en échec**, 5 services actifs, HTTP 200. → reconstruire **ab5** demain avec ce correctif puis valider OTA.
- **Contrôleur A/B** : `hardware/packages/usb-installer/miles-ab-controller` (manifeste signé, HTTPS GitHub seulement, bundle RAUC vérifié, slot inactif, redémarrage explicite) + service systemd + configuration ; 10 tests unitaires OK (`tests/test_ab_controller.py`).
- **Harnais** : corrigé pour tolérer les timeouts SSH pendant le provisionnement (cause de l'arrêt précédent, pas un défaut de l'ISO).
- **Défauts réels corrigés sur ab3** : liens stables `/boot/vmlinuz` et `/boot/initrd.img` créés au premier démarrage (Debian 13 ne les fournit pas) ; GRUB EFI conditionnel (modules absents sur installation BIOS) ; service systemd + politique D-Bus RAUC ajoutés car le paquet Debian `rauc` ne les installe pas ; menu GRUB A/B sans `search_part_label` (module inexistant) avec partitions GPT directes ; configuration RAUC et service de santé installés **avant** le clonage du slot B.
- **Test ab3** : installation QEMU relancée le 2026-12-14 à 19:42 ; résultat non disponible.
- **Outil ISO** : `tools/miles_iso_drop.py` créé (TASK-DEV-080, DEC-045) avec raccourci bureau « Miles ISO Drop » ; vérifié sur l'ISO `ab` (SHA-256, version 1.1.0, A/B, RAUC), 7 tests OK.
- **Test QEMU** : installation de l’ISO `20261214-ab` interrompue par l’arrêt de la VM WSL vers 09:21 (2,8 Go déjà écrits) ; contrôle de démarrage relancé en arrière-plan sur le disque virtuel existant. Aucun résultat final.
- **Sauvegarde/restauration** : `scripts/box_backup.sh` et `scripts/box_restore.sh` ajoutés ; tests locaux OK (archive 0600, empreinte, restauration, modes 0600/0700, refus d’écrasement, refus de chemin non autorisé, refus d’empreinte altérée).
- **Contrôles ISO** : payload vérifiée (aucune clé privée, aucun `.env` ; seul `rauc-cert.pem` public) et fichiers A/B (`miles-ab-setup`, GRUB, RAUC, version) bien présents ; preseed A/B présent dans l’ISO.
- **Procédure de migration** : `docs/installation/MIGRATION_AB.md` (sauvegarde, restauration, contrôles, limites). Aucune action physique.
- **Box** : SSH injoignable depuis le poste au 2026-12-14 (réseau différent ou box hors ligne) ; aucun changement distant effectué.
- **Aucune migration physique** : ne pas installer/effacer le SSD tant qu’une sauvegarde restaurable, un média de secours et une confirmation explicite ne sont pas obtenus.

## Miles Updates et auto-update A/B - 2026-12-15 (Agent A)

- **App « Miles Updates »** : `tools/miles_updates_console.py` (Tkinter) envoyant le bundle RAUC signé dans la release privée `bundles` de `Miles-corp/miles-iso-private`, déclenchant `.github/workflows/publish-ab-update.yml`, puis listant les publications en attente pour approbation/refus par l'autre fondateur. Jeton GitHub fine-grained chiffré DPAPI, jamais affiché. Tests `tests/test_miles_updates.py` (5) + contrôleur (24, dont 7 nouveaux mode auto/validation URL) = **29 OK**.
- **Paquet installateur à donner au collègue** : dossier `C:\Users\StanC\Desktop\Miles Updates a donner` et archive `C:\Users\StanC\Desktop\Miles Updates a donner.zip` (≈ 131 Ko), générés par `tools/build_miles_updates_package.ps1` ; double-clic sur `Installer Miles Updates.cmd` (Python 3.12 + Tkinter requis) crée le raccourci bureau « Miles Updates ». Testé sur ce PC (raccourci OK, Tkinter OK). Notice incluse : `LISEZ-MOI.txt`.
- **GitHub** : dépôt privé `Miles-corp/miles-iso-private`, release `bundles` créée (vide pour l'instant) ; invitations envoyées à `iopjkl` (Write) sur `Milescorp` et `miles-iso-private` (en attente d'acceptation) ; environnement `ota-production` créé avec `prevent_self_review: true` ; **seul `DripMind` est reviewer actif** car l'API GitHub ignore `iopjkl` tant que l'invitation n'est pas acceptée. Secret `MILES_UPDATE_SIGNING_KEY` déjà présent.
- **Workflow** : `.github/workflows/publish-ab-update.yml` (workflow_dispatch, inputs validés, manifeste `ab-latest.json` signé/vérifié, publié sur la release publique `updates` via `scripts/publish_update.py`). **Poussé sur `origin/main` (commit `f17e411`) et actif sur GitHub** ; signature locale du manifeste de test vérifiée avec `update.pub` et validation contrôleur OK. Reste à déclencher un vrai run après acceptation de l'invitation `iopjkl` (sinon auto-approbation interdite et aucun second reviewer).
- **Contrôleur A/B** : mode `--auto-once` + `miles-ab-auto.service`/`miles-ab-auto.timer` (01/07/13/19 h, contrôle réseau), téléchargement privé authentifié (jeton lecture seule `/etc/miles-ab-update/github.token` 0600), `apply()` slot inactif, redémarrage planifié `auto_reboot_hour` (`03:00`) via `systemd-run --on-calendar`, état `pending` effacé après démarrage de la version installée et replanifié si le timer est absent. `miles-ab-setup` active le timer. Validation de traversée de dépôt corrigée (`valid_repo`). **Mode auto non encore testé en VM** (disque VM supprimé, C: ≈ 7 Go libres ; une nouvelle ISO ou un test VM sera nécessaire).
- **Reste à faire** : accepter les invitations GitHub de `iopjkl`, l'ajouter reviewer de `ota-production`, créer les jetons fine-grained des deux PC + jeton lecture seule des box, pousser main, tester le workflow réel (dépôt privé → approbation → manifeste signé), tester le mode auto/redémarrage planifié en VM, puis migration physique (sauvegarde/restauration vérifiée).

## Logo détouré et interface desktop moderne animée - 2026-12-15 (Agent A)

- **Question utilisateur** : deux raccourcis sur le Bureau — le bon pour les mises à jour est **Miles Updates** ; **Miles ISO Drop** sert uniquement aux ISO d'installation.
- **Logo** : `tools/build_miles_icons.py` recadre précisément la tuile arrondie (coins transparents alpha=0, anti-aliasés), exporte l'ICO multi-tailles (`tools/miles-iso-drop.ico`, `tools/assets/miles-logo.ico`) et les PNG 24→256 dans `tools/assets/`. Source opaque conservée : `tools/assets/miles-logo-source.png`. Vérifié sur fond clair/sombre et dans la barre de titre de la fenêtre réelle.
- **Bibliothèque UI** : `tools/miles_ui.py` (Tkinter stdlib) — thème sombre néon, cartes arrondies, boutons/champs animés au survol/focus, barre de progression lissée avec reflet, en-tête « aurore » animé, navigation latérale avec badge animé, toasts glissants, journal ; file d'appels `MilesShell.post` pour les threads (plus aucun appel Tk depuis un thread de travail).
- **Applications refondues** : `Miles Updates` (Publier / Approbations / Réglages / Journal) et `Miles ISO Drop` (Envoyer une ISO / Réglages / Journal), avec `autowrap()` sur les textes pour éviter toute troncature. Captures vérifiées : vue Publier, Approbations (2 demandes factices + toast), Réglages des deux apps, résultat ISO sur ab6 ; fenêtre réelle en barre de titre sombre.
- **Vérifications exécutées** : `tests/test_miles_ui.py` (8) + tests ISO Drop (7) + Updates (5) + contrôleur (24) = **44 OK** ; tests de fumée interface : transition de vue, badge/toast nouvelle approbation, publication simulée (statut + frise), envoi ISO simulé, clic bouton/nav, **analyse réelle de l'ISO ab6 OK** (version 1.1.0, 869 597 184 o). Mode auto box inchangé (toujours à valider en VM).
- **Installateur** : `Bureau\Miles Updates a donner\` et `.zip` régénérés (276 Ko) avec `miles_ui.py`, `assets\` et `LISEZ-MOI.txt` mis à jour (distinction Updates/ISO Drop, nouveaux libellés) ; installateur testé depuis le paquet puis raccourci du poste remis sur le dépôt ; icône du raccourci `Miles ISO Drop` mise à jour vers `tools/assets/miles-logo.ico`.
- **Reste** : invitations GitHub `iopjkl` en attente (pour reviewer `ota-production`), jetons fine-grained, test workflow réel, mode auto en VM, migration physique. Voir `DEC-047`, `TASK-DEV-082`.

## Correction invitation GitHub et premier lancement Miles Updates - 2026-12-16 (Agent A)

- **Invitation GitHub corrigée** : l'ancien identifiant `iopjkl` était un mauvais compte (invitation datée du 2026-12-15 en attente). Les deux invitations `iopjkl` ont été **annulées** sur `Miles-corp/Milescorp` et `Miles-corp/miles-iso-private`, puis les invitations **Write** envoyées au bon compte **`IopjklAd`** (id 259785994) sur les deux dépôts. En attente d'acceptation par le collègue : ouvrir les invitations GitHub (boîte mail ou `https://github.com/Miles-corp/Milescorp/invitations` et `https://github.com/Miles-corp/miles-iso-private/invitations`).
- **Reviewer `ota-production`** : `IopjklAd` a accepté ses invitations le 2026-12-16 (permission `write` confirmée sur `Milescorp` et `miles-iso-private`, plus aucune invitation en attente). L'environnement protégé `ota-production` a été mis à jour : **reviewers = `DripMind` + `IopjklAd`**, `prevent_self_review: true`. L'approbation à deux est donc active sur GitHub.
- **Retours du collègue / correctifs UI** : capture montrant « Bundle invalide » → clic sur « Envoyer le bundle » sans fichier `.raucb` valide (normal ; aucune mise à jour n'est en attente, onglet Approbations à 0). Deux défauts d'affichage relevés et corrigés : les toasts ne disparaissaient pas automatiquement (désormais fermeture glissée après 4,5 s + clic) et le sous-titre « Fichier .raucb — uniquement pour proposer une mise à jour. » était tronqué par la colonne du badge (corrigé en pleine largeur + `autowrap`). Paquet `Bureau\Miles Updates a donner\` / `.zip` régénéré ; **44 tests OK**, tests de fumée UI + auto-dismiss toast OK, captures Publier/ISO vérifiées.

- **Clarification « bundle RAUC »** : l'app Miles Updates demande un **fichier** `miles-ab-X.Y.Z.raucb` uniquement pour **proposer** une mise à jour ; aucun bundle n'est nécessaire pour **approuver** une demande (onglet Approbations) et rien de tel n'est demandé par l'installation de l'ISO. Au premier lancement sans jeton, l'app s'ouvre désormais sur **Réglages** avec un toast explicatif ; textes de l'écran Publier clarifiés (`fichier .raucb`, pas un dossier) et `LISEZ-MOI.txt` mis à jour. Paquet `Bureau\Miles Updates a donner\` et `.zip` régénérés ; **44 tests OK** ; première ouverture vérifiée par capture.

## Interface pywebview v2 et préparation ISO ab7 - 2026-12-16 (Agent A)

- **Choix utilisateur** : appliquer la recommandation UI (`pywebview`) et construire **ab7** comme gros correctif importable en ligne.
- **Interface pywebview v2** : `tools/miles_web_apps.py` expose l'API locale (file d'événements thread-safe, `poll()`, jeton DPAPI jamais renvoyé au front, sélecteurs de fichiers natifs, publication/approbation/ISO asynchrones) ; `tools/webui/` contient l'interface HTML/CSS/JS sans CDN (fenêtre sombre sans cadre avec barre de titre déplaçable `.pywebview-drag-region`, aurore animée, cartes en verre dépoli, timeline pulsée, modale de confirmation accessible, toasts auto-masqués, badge animé, journal copiable, `prefers-reduced-motion`). `miles_updates_console.py` et `miles_iso_drop.py` lancent pywebview par défaut et retombent sur Tkinter si absent (`MILES_UI=tk` pour forcer Tkinter).
- **Vérifications UI** : 9 tests `tests/test_miles_web_apps.py` ; smoke API publication/approbation/ISO simulées ; **pont pywebview réel testé** (WebView2) sur les deux apps (titres, navigation, mode, API `bootstrap` fonctionnels, aucune erreur de récursion pythonnet) ; **captures Playwright** des vues Publier, Approbations, modale, Réglages, Journal, Envoyer ISO, résultat ISO, envoi et Réglages ISO vérifiées visuellement. Total tests ciblés UI + métier : **53 OK** ; tests providers/CLI liés aux correctifs en attente : OK.
- **Paquet installateur** : `Bureau\Miles Updates a donner\` et `.zip` régénérés avec `miles_web_apps.py`, `webui\`, `requirements-webui.txt` (`pywebview==6.2.1`) ; l'installateur installe pywebview s'il manque puis crée le raccourci ; `LISEZ-MOI.txt` et docs mis à jour.
- **ISO ab7** : version système portée à **1.1.0** (`miles-system-version`) ; construction WSL réussie avec `MILES_ISO_WORK=$HOME/miles-iso-work` (`MILES_ISO_DATE=20261216-ab7`, hash `SHA256-miles-debian13-autoinstall-20261216-ab7.txt`). Fichier `releases/miles-debian13-autoinstall-20261216-ab7.iso` : **872 742 912 octets**, SHA-256 `58a3d715517f3332f5a95823975949f22bb2f089e77b10db82d92191fbc398b5` (vérifié par `Get-FileHash`). Payload contrôlée (620 fichiers, 5 506 283 o) : version système 1.1.0, `miles-ab-auto.service/.timer`, contrôleur A/B `--auto-once` + source privée + jeton, `miles-ab-health`, `rauc-cert.pem` public uniquement (aucune clé privée), `webui`/`miles_web_apps`. **Boot QEMU BIOS et UEFI vérifiés** (installateur Debian 13 affiché, captures `/root/qtest-install/boot-{bios,uefi}.png`).
- **Mise en ligne ab7** : ISO + `.sha256` déposées dans la release privée **`Miles-corp/miles-iso-private`**, tag **`isos`** (assets `miles-debian13-autoinstall-20261216-ab7.iso` 872 742 912 o et `…iso.sha256` 111 o, état `uploaded`, envoi 310 s). Lien de téléchargement (authentification GitHub requise) : `https://github.com/Miles-corp/miles-iso-private/releases/download/isos/miles-debian13-autoinstall-20261216-ab7.iso`. Test d'installation complète QEMU (`test-install.py`) lancé en arrière-plan, résultat non encore disponible. `docs/installation/MIGRATION_AB.md` mis à jour (procédure jeton box + activation auto-update ab7).
- **Rappel jeton box** : après flashage, l'auto-update ne télécharge le bundle privé qu'après dépôt du jeton GitHub **lecture seule** (`Contents: Read-only` sur `Miles-corp/miles-iso-private`) dans `/etc/miles-ab-update/github.token` (0600 root). Aucun secret n'est embarqué dans l'ISO.
- **Test VM complet ab7 (mise à jour 2)** : premier essai 128 Go : installation réussie en 1340 s, premier boot SSH OK ; le script de test a crashé sur un `TimeoutExpired` SSH de 20 s pendant le clonage rsync du slot B (VM très chargée en TCG), laissant le provisionnement interrompu (racine `ro`, `miles-provision.service` en échec — artefact du crash, pas de l'ISO). Harnais fiabilisé : `ssh()` intercepte `TimeoutExpired`, timeout de contrôle porté à 90 s, attente provision jusqu'à 25 min, contrôles ajoutés `cmdline`, `root-rw`.
- **Validation VM ab7 complète OK (2026-12-16)** : installation propre 128 Go en **1195 s (code 0)**, provisionnement terminé, version système **1.1.0**, 6 partitions/labels conformes (`MILES_EFI`, `MILES_ROOT_A/B`, `MILES_DATA`), marqueur `miles-ab-configured` présent, RAUC booté `rootfs.0 (A)` + `rootfs.1 (B) good`, 0 unité en échec, HTTP 200/200, firmware AMD présent, SSH clé seule. **Redémarrage de contrôle** : GRUB MILES `root=PARTLABEL=MILES_ROOT_A rauc.slot=A console=tty0 panic=60 rootwait rw`, racine `rw`, les **6 services actifs** (`miles`, `miles-companion`, `rauc`, `miles-ab-health`, `miles-ab-controller`, `miles-ab-auto.timer`), timer suivant planifié. VM arrêtée proprement.
- **Bundle OTA 1.1.1 construit et vérifié** : depuis le rootfs ab7 installé (tar rootfs 2,0 Go, 50 244 fichiers, `/etc/miles-system-version` = `1.1.1`, points de montage exclus), `rauc info --keyring rauc-cert.pem` confirme signature valide « MILES System Update Signing », Compatible `miles-x86_64-ab-v1`, Version `1.1.1`, Format `verity`. Fichier **`C:\Users\StanC\Desktop\Miles Updates - bundle 1.1.1\miles-ab-1.1.1.raucb`** : **937 366 757 octets**, SHA-256 `2495b9c1c3407db94f9b1e7ea57f0dcaad1306a59dba7b8d27f0175172434891` ; manifeste local signé vérifié avec `update.pub` (`Verified OK`). Le bundle n'est **pas encore publié** : il reste à le proposer via Miles Updates → Publier, le faire approuver par `IopjklAd`, puis vérifier la mise à jour automatique sur la box (après jeton lecture seule).




## Application unique Miles Updates v3 (ISO + bundle, glisser-déposer) - 2026-12-16 (Agent A)

- **Demande utilisateur** : revoir les fonctions du logiciel — pouvoir glisser la nouvelle ISO pour lancer la demande d’approbation à son collègue ; version identique pour les deux fondateurs.
- **Application unifiée** : `Miles Updates` (paquet unique `Bureau\Miles Updates a donner\` / `.zip`, 325 115 octets) accepte dans **Publier** une **ISO `.iso` ou un bundle `.raucb`** ; un seul paquet identique pour `DripMind` et `IopjklAd` (jeton local DPAPI uniquement). `miles_iso_drop.py` reste en outil autonome hérité.
- **Glisser-déposer** : `_register_drop_handler` (pywebview DOM `drop`/`dragover`) récupère le chemin complet `pywebviewFullPath` et appelle l’API locale ; vérifié en réel (WebView2, `_dnd_state['num_listeners'] = 1`, chargement sans erreur) ; clic sur la zone conservé ; retour visuel `.dragging`. Captures Playwright : écran initial, ISO sélectionnée avec pastilles + SHA, envoi, approbations avec badges `ISO`/`Bundle OTA`.
- **Workflow ISO** : `.github/workflows/publish-iso.yml` (environnement `ota-production`, `prevent_self_review`, inputs version/asset_name/sha256/size/notes) signe `iso-latest.json` et le publie sur la release `updates` après approbation ; `request_iso_publication` validé ; `pending_approvals()` liste les deux workflows et déduplique.
- **Tests** : 57 OK (`test_miles_web_apps` 10, `test_miles_updates` 8, `test_miles_ui` 8, `test_miles_iso_drop` 7, `test_ab_controller` 24) ; paquet reconstruit avec les nouveaux fichiers ; pont pywebview réel paquet OK. **Reste** : glisser une vraie ISO dans l’app et faire approuver `IopjklAd` pour tester le workflow réel.

## Envoi annulable et accéléré (Miles Updates v3.1) - 2026-12-16 (Agent A)

- **Annulation** : bouton **Annuler l’envoi** pendant la publication ; API `UpdatesWebApi.cancel()` + `CancelToken` ferment immédiatement les sockets, interrompent hachage/envoi, suppriment les parties déjà déposées et remettent l’interface à zéro (« Envoi annulé »). Désactivée pendant l’assemblage (courte phase serveur).
- **Accélération** : `tools/miles_fast_upload.py` ; fichiers ≥ 32 Mo découpés en 2 à 8 parties envoyées **en parallèle** (débit mesuré ×3–4 selon connexions : 2,67 Mo/s en direct vs 8,6–12,8 Mo/s en 4–8 flux) puis assemblés/vérifiés (taille + SHA-256) par le workflow privé `.github/workflows/assemble-release-asset.yml` (poussé dans `Miles-corp/miles-iso-private`, actif, permissions `contents: write`, nettoyage des parties). Test réel 48 Mo : 24,2 s au total dont 10,1 s d’envoi parallèle et 14,1 s d’assemblage, SHA/asset final vérifiés. Les petits fichiers (<32 Mo) restent en envoi direct.
- **Tests** : `tests/test_miles_fast_upload.py` (4) + annulation API ; **62 tests OK** ; paquet `Bureau\Miles Updates a donner.zip` régénéré (325 885 o). `Miles ISO Drop.lnk` supprimé du Bureau (un seul logiciel : Miles Updates).


## Animation studio v2, Suivi/Ranger et etat reel box - 2026-12-16 (Agent A)

- **Intro 3D refondue** (`tools/intro_animation/build_intro.py`, `make_sound.py`, `tools/webui/media/miles-intro.mp4`) : studio intérieur (cyclorama, plantes en pot, claustra de lattes, socle lumineux discret, faisceau lumineux continu + poussières), couvercle aplati à z=64 mm sans logo gravé, boîte en rotation lente, caméra qui approche puis se fixe, aura multicolore (shader annulaire cyan/violet/magenta/or + 3 lumières colorées) qui révèle le bleu de la boîte, médaillon qui se détache et se transforme en tuile par fondu d'échelle doux puis vol en courbe de Bézier sans sortir du cadre. Format 1920x1080 60 i/s, H.264 + AAC, 10 s, ~3,4 Mo. Dernière image : logo exact à (221,78 ; 123,04) px, taille 76,56 px.
- **Intégration UI** : overlay vidéo plein cadre, `Échap` ou clic pour passer, fenêtre non redimensionnable pendant l'intro (`intro_done()`), audio avec repli muet, logo de la barre de titre supprimé (un seul logo à l'emplacement d'arrivée). Footer `MILES v3.2`.
- **Suivi / Ranger** : écran « C'est bien envoyé » (type, version, fichier, taille, SHA-256, heure, statut) avec **Ranger dans Suivi** (révèle l'onglet Suivi avec animation, réinitialise Publier pour une nouvelle demande) ou **Fermer le logiciel**. Persistance `%LOCALAPPDATA%\MilesUpdates\tracking.json` (sans jeton), onglet Suivi conditionnel (demandes actives), suivi GitHub + état réel box, notification Windows best effort à la réouverture (toast in-app garanti), sans processus de fond. Réglages : carte **Suivi de la box** (URL Companion + jeton de lecture chiffré DPAPI).
- **Côté box** : `app/interface/companion/ab_status.py` (lecture seule socket `/run/miles-ab/control.sock`) et route `GET /api/companion/ab-status` protégée par `X-Miles-Box-Token` (`/etc/miles-ab-update/status.token`, 0640 root:miles) ou session Companion.
- **Vérifications** : 74 tests OK (`test_miles_tracking`, `test_miles_web_apps`, `test_miles_updates`, `test_miles_iso_drop`, `test_miles_ui`, `test_ab_controller`, `test_miles_fast_upload`) ; captures Playwright vérifiées (Suivi 2 cartes, écran de confirmation, Ranger -> Suivi avec onglet révélé, Réglages box, overlay intro + Échap). **Reste** : reconstruire le paquet Desktop avec la nouvelle vidéo, committer/pousser, tester l'app réelle pywebview et flasher ab7.


## Correctif provisioning UEFI (GRUB) - 2026-12-16 (Agent A)

- **Symptôme box physique (ab6 puis ab7)** : `miles-provision` affiche `Initialisation des slots A/B`, puis `ERREUR : l'initialisation A/B a échoué ; mise en service refusée`. L'étape échoue ~20 s après le début de `miles-ab-setup` (clonage puis GRUB).
- **Cause probable** : sur une installation Debian faite en mode **UEFI**, le paquet `grub-pc-bin` (modules `/usr/lib/grub/i386-pc`) n'est pas installé ; `miles-ab-setup` lancait inconditionnellement `grub-install --target=i386-pc` avant la cible UEFI → échec `set -e` (la VM de validation était en BIOS).
- **Correctif** : `miles-ab-setup` installe chaque cible GRUB uniquement si ses modules existent (`i386-pc` et/ou `x86_64-efi`) et échoue si aucune cible n'est disponible ; syntaxe vérifiée (`bash -n`). Non revalidé en QEMU pour l'instant.
- **Box déjà flashée ab7** : commandes SSH fournies à l'utilisateur pour confirmer via `journalctl -t miles-ab-setup` ; réparation immédiate possible en installant `grub-pc-bin` puis en relançant `miles-provision.service`, ou via le script corrigé. L'ISO devra être reconstruite pour intégrer le correctif.
- **Animation v2 finale** : `tools/webui/media/miles-intro.mp4` réencodée (1920x1080 60 i/s, H.264+AAC, 10,0 s, 3 201 395 o), dernière image vérifiée (logo centré 221,5/121,5, cible 221,78/123,04).


## ISO ab8 (correctif UEFI + nouvelle application) - 2026-12-16 (Agent A)

- **Construction WSL** : `releases/miles-debian13-autoinstall-20261216-ab8.iso`, **872 742 912 octets**, SHA-256 `dae33cd2a3aad1129a11b5e5b818b4a720272cdc1249e252b1600d247d0fdfca` ; hash dans `releases/SHA256-miles-debian13-autoinstall-20261216-ab8.txt`.
- **Contrôles** : payload extraite de l'ISO vérifiée : `miles-ab-setup` avec correctif GRUB conditionnel (`GRUB_TARGETS`, `bash -n` OK), `rauc-cert.pem` présent, webui mise à jour ; ISO hybride régénérée, md5sum.txt et menus vérifiés par le script de build.
- **Mise en ligne** : ISO + `.iso.sha256` déposées dans la release privée `Miles-corp/miles-iso-private`, tag `isos` (envoi parallèle en 113,4 s, état `uploaded`). L'ancienne ab7 reste disponible.
- **Reste** : validation d'installation QEMU UEFI complète (ou confirmation directe sur la box physique après flash ab8) ; le correctif live SSH sur ab7 reste possible (voir commandes de la section précédente).


## Animation réaliste v3 et installateur PowerShell robuste - 2026-12-16 (Agent A)

- **Intro v3 (rendu réaliste)** : `tools/intro_animation/build_intro.py` + `make_assets.py` + `badge.png`. Studio intérieur crédible : sol micro-béton brillant avec reflets/raytracing, podium pierre sombre à liseré laiton, plantes vernissées détaillées (feuilles nervurées, pots céramique), claustra bois procédural, boîte plastique biseautée avec micro-stries d'impression 3D et vitre fumée devant l'ouverture, médaillon métallique avec badge circulaire lumineux, faisceau doux bicouche + poussières, caméra Hermite avec micro-mouvements à l'épaule amortis, rotation continue de la boîte (médaillon solidaire après impact), bloom léger. Rendu 1920x1080 60 i/s terminé : MP4 H.264+AAC 10,0 s, 4 775 512 o ; image finale vérifiée (logo centré 221,5/122,0, cible 221,78/123,04, fond [4,9,17]).
- **Installateur corrigé** : `tools/install-miles-updates.ps1` n'échoue plus sur le traceback `import webview` sous PowerShell 5.1 (`Invoke-PythonQuiet`, EAP local `Continue`, redirections `*> $null`, repli Tkinter). Testé avec module absent (code 1 sans erreur bloquante) et présent (code 0). Le paquet `Miles Updates a donner.zip` doit être redonné au collègue après reconstruction avec la nouvelle vidéo.
- **Clarification flux** : l'approbation ISO ne flashe pas la box automatiquement ; seul un bundle OTA `.raucb` approuvé est installé en ligne par une box provisionnée avec jeton lecture seule. ISO = flash manuel USB.


## Stabilisation lancement (vidéo d'intro retirée) - 2026-12-16 (Agent A)

- **Symptôme** : plantages aléatoires au lancement de Miles Updates, Windows demande de fermer le programme (WebView2 + lecture vidéo d'intro).
- **Correctif immédiat** : suppression de l'overlay vidéo et de la lecture dans `index.html`/`app.js`, suppression de l'argument WebView2 d'autoplay et retour à `resizable=True` dans `miles_web_apps.py`, exclusion de `webui/media/miles-intro.mp4` du paquet. L'application démarre directement sur l'interface.
- **Reste** : recherche documentée (photos boîte + rendu photoréaliste + sound design) avant toute nouvelle intro ; le fichier `tools/webui/media/miles-intro.mp4` reste dans le dépôt mais n'est plus chargé.


## Envoi ISO ab8 debloque, approbation enrichie, mises a jour du logiciel - 2026-12-16 (Agent A)

- **Blocage a 89 %** : le run ab7 `waiting` (49799439561) bloquait le groupe de concurrence `iso-publication` ; le run ab8 (49882451822) restait `pending` sans etre listable. Run ab7 annule -> ab8 passe `waiting` (environnement `ota-production`, reviewers DripMind/IopjklAd, DripMind ne peut pas s'auto-approuver). Workflows `publish-iso.yml` et `publish-ab-update.yml` : groupe de concurrence desormais unique par asset. UI : statut « Assemblage et verification SHA-256 sur GitHub… » (barre 84-90 %) pour eviter l'impression de blocage.
- **Approbations** : details du fichier (nom, taille, version, SHA-256) charges depuis la release privee ; boutons **Telecharger et verifier**, **Telecharger en sandbox** (dossier isole `%LOCALAPPDATA%/MilesUpdates/sandbox`, jamais execute, analyse Windows Defender, Windows Sandbox en lecture seule si disponible), **Ouvrir le dossier**, **Annuler le telechargement**.
- **Mises a jour automatiques du logiciel** : version 3.4.0 ; verification au demarrage du manifeste public `updates/miles-updates-app.json`, carte Reglages avec **Installer la version X**, telechargement verifie SHA-256, script PowerShell de remplacement au redemarrage et relance. Paquet 3.4.0 et manifeste publies dans la release publique `updates`.
- **Tests** : nouveaux tests details/telechargement/sandbox + mise a jour logiciel ; captures Playwright verifiees (details approbation, sandbox, carte mise a jour).


## Guide interactif MILES et renommage Miles Update 1.0 - 2026-12-16 (Agent A)

- **Guide** : dossier `guide/` cree (`index.html`, `styles.css`, `app.js`, `knowledge.js`, `README.md`) : 14 fiches (vue d'ensemble, installation/jeton, MAJ logiciel des collegues, publier ISO, publier bundle OTA, approuver/telecharger/sandbox, suivi/Ranger, SSH box et `/etc/miles-ab-update/github.token`, MAJ box en ligne, ab8, Miles Update 1.0, depannage 89 %, depannage installateur/video, jetons, intro video). Assistant local a barre de chat (recherche lexicale + synonymes + intentions, 100 % hors ligne), verifie par Playwright sur 8 questions cles + `tests/test_guide.py`.
- **Renommage** : prochaine version systeme = **Miles Update 1.0** (ex-ab9) ; ab8 conservee si stable. A cadrer avant construction.
- **Recherche intro** : `docs/design/INTRO_REALISTE_RECHERCHE.md` contient l'analyse des photos/boite, la synthese sound design et la synthese stabilite WebView2 ; la recherche rendu photorealiste Blender est encore en attente avant entrainement/creation de la video.


## ISO ab8 chez le collegue : demandes visibles en lecture seule, compte GitHub affiche et v3.4.1 - 2026-12-16 (Agent A)

- **Diagnostic verifie** : l'ISO `miles-debian13-autoinstall-20261216-ab8.iso` (872 742 912 o, SHA-256 `dae33cd2a3aad1129a11b5e5b818b4a720272cdc1249e252b1600d247d0fdfca`) est bien dans la release privee `isos` et telechargeable (test HTTP Range 206 OK) ; `IopjklAd` a acces admin aux deux depots et est reviewer `ota-production`. Le run #49882451822 est toujours `waiting` (acteur `DripMind`, auto-approbation interdite) donc `iso-latest.json` n'est pas encore publie.
- **Cause cote application** : `pending_approvals` ne gardait que les runs ou `current_user_can_approve` etait vrai et le compte GitHub du jeton n'etait jamais affiche ; si le compte connecte n'est pas le reviewer attendu (ou jeton different), la demande restait invisible et aucun fichier n'etait telechargeable. Les erreurs de `pending_deployments` etaient ignorees silencieusement.
- **Correctif v3.4.1** :
  - `pending_approvals` liste toutes les demandes `waiting` avec `can_approve`, `reviewers` et `actor` ; une demande non approuvable s'affiche avec le badge **Telechargement seul**, les boutons **Telecharger et verifier** / **Telecharger en sandbox** restent actifs, les boutons Approuver/Refuser sont desactives et `decide` refuse cote serveur.
  - `token_diagnostics` verifie `/user`, l'acces a `Milescorp` et `miles-iso-private` et la lecture des releases `isos`/`bundles` ; le compte GitHub et l'etat des acces s'affichent dans Reglages et Approbations.
  - Bouton **Ouvrir sur GitHub** dans les details de la demande (`open_external_url`, restreint a `https://github.com/Miles-corp/`).
  - Erreurs `pending_deployments` (403, etc.) desormais signalees au lieu d'une liste vide.
- **Publication** : `MilesUpdatesApp.zip` 364 902 o (SHA-256 `890579723d8669a1b65a006e13452913d1b354e331ba9eff61f20c1908b56d18`) et `miles-updates-app.json` version **3.4.1** publies dans la release publique `updates` ; paquet Bureau `Miles Updates a donner.zip` reconstruit ; guide mis a jour.
- **Controles** : 83 tests OK (`test_guide`, `test_miles_tracking`, `test_miles_web_apps`, `test_miles_updates`, `test_miles_iso_drop`, `test_miles_ui`, `test_ab_controller`, `test_miles_fast_upload`) ; verification API reelle avec le jeton DripMind (demande #49882451822 visible en `can_approve=false`, details ab8 OK, `token_info` DripMind OK) ; apercu Playwright en mode lecture seule verifie (0 erreur JS, telechargement demarre).
- **Reste** : le collegue doit passer en v3.4.1 (mise a jour automatique depuis Reglages s'il a deja 3.4.0, sinon nouveau zip), telecharger l'ISO depuis la demande visible (ou le lien direct GitHub) puis approuver le run #49882451822 pour publier `iso-latest.json`.


## Onglet « Mise a jour » dans Miles Updates et publication v3.4.2 - 2026-12-16 (Agent A)

- **Objectif** : ne plus renvoyer le zip a chaque version ; le collegue met a jour le logiciel directement depuis l'application.
- **Implementation** :
  - nouvel onglet **Mise a jour** dans la navigation (icone refresh, badge **MAJ** quand une version plus recente est publiee) avec carte version installee / statut / notes de version / barre de progression / bouton **Installer la version X** et bouton **Verifier les mises a jour** ;
  - verification automatique au demarrage (manifeste public `updates/miles-updates-app.json`, sans jeton) et a chaque ouverture de l'onglet ; toast « Mise a jour disponible » orientant vers l'onglet ;
  - ancienne carte Reglages deplacee dans l'onglet dedie ; script PowerShell de remplacement fiabilise (15 tentatives de copie puis relance automatique de `miles_updates_console.py`) ; jetons et suivi local conserves ;
  - version `APP_VERSION = 3.4.2` ; guide mis a jour.
- **Controles** : 83 tests OK ; `node --check` OK ; apercu Playwright `?preview=updates&update=1` verifie (badge MAJ, onglet, statut, notes, clic Installer -> progression, 0 erreur JS) ; verification du zip (version 3.4.2 et onglet `maj` presents).
- **Publication** : `MilesUpdatesApp.zip` 365 763 o (SHA-256 `4e7cae04120ffdb8fc18524fbfd78e0276c9e5b997ee61505b707309893a3e00`) et `miles-updates-app.json` version **3.4.2** publies dans la release publique `updates` ; paquet Bureau `Miles Updates a donner.zip` reconstruit.
- **Reste** : le collegue doit installer une derniere fois le paquet 3.4.2 (ou utiliser l'auto-update depuis 3.4.0/3.4.1) ; ensuite les versions suivantes s'installent directement depuis l'onglet Mise a jour. Il doit aussi telecharger l'ISO ab8 depuis la demande visible et approuver le run #49882451822.


## Erreur 403 d'approbation (permission Deployments) et fiabilite longue session - v3.4.3 - 2026-12-16 (Agent A)

- **Cause du 403 confirmee** : un POST sur `/actions/runs/{id}/pending_deployments` avec un jeton fine-grained sans permission Deployments renvoie `403 Resource not accessible by personal access token`. L'en-tete de reponse GitHub `x-accepted-github-permissions: deployments=write` prouve que la permission fine-grained **Deployments: Read and write** (sur `Miles-corp/Milescorp`) est requise en plus d'Actions et Contents. Le guide ne la mentionnait pas ; les jetons des deux fondateurs (dont celui de DripMind) ne l'ont pas.
- **Correctifs v3.4.3** :
  - `decide` detecte ce 403 et renvoie un message explicite : ajouter `Deployments: Read and write` au jeton ou approuver via **Ouvrir sur GitHub** (bouton deja present dans les details de la demande) ;
  - carte Reglages « Depots & permissions » et guide (fiches installation, jetons, depannage 403) mis a jour avec cette permission ;
  - fiabilite longue session : `pollOnce` passe a 250 ms avec delai de securite 4 s (evite qu'un appel pywebview bloque ne gele les evenements), `refresh_tracking` reinitialise son verrou dans un `finally` meme en cas d'erreur reseau.
- **Publication** : `MilesUpdatesApp.zip` 366 203 o (SHA-256 `769931d8a09cc60819d9104687321c0f1740cab405d60eae7fb9264d0632ebec`) et manifeste **3.4.3** dans la release `updates` ; paquet Bureau reconstruit ; 84 tests OK.
- **Reste** : le collegue modifie son jeton (Repository permissions > Deployments > Read and write ; le jeton existant reste valable) ou approuve directement sur GitHub via « Ouvrir sur GitHub », puis approuve le run #49882451822 (toujours `waiting`). Pour l'app qui « bug au bout d'un moment » : redemarrer l'application apres mise a jour 3.4.3 ; si le probleme persiste, noter le message du Journal et le symptome exact (fenetre figee, page blanche, erreur).


## ISO ab8 approuvee et publiee, et correctif maj automatique v3.4.4 - 2026-12-16 (Agent A)

- **ISO ab8 publiee** : le collegue a pu approuver (permission Deployments ajoutee) ; le run #49882451822 est `completed / success` ; `iso-latest.json` (et `.sig`) est publie sur la release publique `updates` — version `1.1.0`, asset `miles-debian13-autoinstall-20261216-ab8.iso`, taille 872 742 912 o, SHA-256 `dae33cd2a3aad1129a11b5e5b818b4a720272cdc1249e252b1600d247d0fdfca`.
- **Bug maj automatique confirme et corrige** : `install_app_update` lancait `powershell.exe` avec `creationflags = CREATE_NO_WINDOW | DETACHED_PROCESS` (0x08000000 | 0x8). Test reproduit : avec DETACHED_PROCESS, PowerShell quitte immediatement (code 0) sans executer `apply-update.ps1` -> l'app se ferme, les fichiers ne sont pas copies et l'app ne redemarre pas ; au relancement manuel la version reste inchangee. Avec `CREATE_NO_WINDOW` seul, le script s'execute correctement.
- **Correctif v3.4.4** : `HIDDEN_PROCESS_FLAGS = 0x08000000` ; `build_update_script(...)` genere le script avec journal `%LOCALAPPDATA%\MilesUpdates\updates\apply-update.log`, 20 tentatives de copie, log de copie/relance ; test simule complet OK (copie de staging vers dest, relance d'un script Python, log `Copie OK` / `Relance OK`). 84 tests OK ; paquet `Miles Updates a donner.zip` 366 829 o (SHA-256 `84d57400a4952b82a654a28ed98fea8cfd37e520ee7058ae19662d8f645441ee`) + `MilesUpdatesApp.zip` / manifeste **3.4.4** publies dans `updates`.
- **Important** : le code de mise a jour execute est celui de la version deja installee. La version actuelle (3.4.0 a 3.4.3) garde l'ancien bug : il faut donc **une derniere installation manuelle du paquet 3.4.4** chez le collegue (et relancer l'app depuis le depot pour DripMind). Ensuite les mises a jour suivantes s'appliquent et relancent l'application automatiquement.
