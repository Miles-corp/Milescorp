## DEC-027 — Le site Companion devient notre code : coque React, comptes locaux, capteurs réels

- **Date** : 2026-10-29
- **Auteur** : Agent A
- **Contexte** : le Companion était encore un export Readdy retouché (page pré-rendue, pont `miles-bridge.js`, relais générique `/api/*`, jeton MILES demandé dans le navigateur, aucune notion de compte). L'utilisateur a demandé de le séparer de Readdy pour en faire notre propriété, d'y ajouter les capteurs (sans connexion réelle) et un mode développeur. Plan validé avant exécution.
- **Décision** :
  1. **Coque propriétaire** : React + TypeScript + Vite dans `app/interface/companion/frontend/`, build servi depuis `dist/` par le serveur Python (bibliothèque standard uniquement, aucune dépendance Python nouvelle).
  2. **Comptes locaux à la box** : aucun compte public, aucune inscription depuis le site, aucun e-mail sortant. L'administrateur crée les comptes en CLI ; **deux administrateurs maximum** garantis par transaction SQLite, tous les autres comptes sont `user`. Mots de passe `scrypt` + sel, sessions opaques dont seul le SHA-256 est stocké, cookie `HttpOnly` `SameSite=Strict`, CSRF synchronisé, verrouillage après 5 échecs.
  3. **Le jeton MILES reste côté serveur** : `miles_client.py` ouvre la session avec `MILES_WEB_AUTH_TOKEN` et ne relaie qu'une liste blanche de routes. Le navigateur ne voit jamais ce jeton.
  4. **Capteurs réels uniquement** : `sensors.py` lit `/proc` et `/sys` ; toute mesure absente est renvoyée **indisponible avec sa raison**, jamais une valeur inventée (DEC-014). Le backend boîtier local (`127.0.0.1:8095`) est lu côté serveur, refusé hors boucle locale.
  5. **Mode développeur par compte** : activé dans les réglages, il ajoute les détails bruts des capteurs et ouvre le journal d'audit et le journal d'accès HTTP. Il ne donne aucun droit supplémentaire sur les actions ; les administrateurs seuls gèrent les comptes.
  6. **Applets typées** : `system` (primitive réelle), `render` (état déjà calculé), `action` (effet réel, confirmation à jeton unique). Le registre serveur est la seule source de vérité : une action inconnue est refusée.
  7. **Aucune ressource distante** : polices, icônes et scripts sont servis localement ; CSP `default-src 'self'` ; aucune requête sortante hors MILES local.
  8. **Écoute locale par défaut** : `127.0.0.1:8787`. L'ouverture LAN reste refusée tant que l'audit indépendant et `COMPANION_LAN_AUDITED=1` ne sont pas réunis (DEC-016/DEC-019) — la règle n'est pas contournée par ce lot.
  9. **Base locale** : `data/companion.db` (ignorée par Git), à côté des autres bases `data/`.
- **Conséquences** : `index.html`, `miles-bridge.js` et `assets/` de l'export Readdy ne sont plus servis (conservés hors service pour historique) ; `/api/box` public et le relais `/api/*` disparaissent ; toute modification d'interface exige `npm ci && npm run build` dans `frontend/`.
- **Preuves d'exécution** : voir `docs/reports/SITE_COMPANION_V1_AGENT_A.md` (suite complète, tests dédiés, vérification navigateur réelle, mesures honnêtes sur Windows).
- **Limites assumées** : MILES et le backend boîtier n'étaient pas démarrés pendant la vérification (états « non configuré » / « indisponible » affichés tels quels) ; aucun fournisseur IA réel n'a été appelé ; l'écoute LAN n'a pas été testée puisqu'elle reste interdite ; l'audit de design du Lab n'a pas été exécuté (Lab en travaux, consigne utilisateur).
- **Statut** : ACCEPTEE


## DEC-026 — La clé API reste sur la box ; le site n'en détient aucune copie

- **Date** : 2026-10-28
- **Auteur** : Agent A bis
- **Contexte** : la vision utilisateur décrit un onglet IA sur le site et un
  jumelage box ↔ site. Le risque évident est de faire transiter les clés
  fournisseurs par un site, même « juste pour configurer ».
- **Décision** :
  1. **Aucune clé API côté site**, sous aucune forme : ni stockée, ni relayée,
     ni journalisée, ni affichée, ni saisie dans un formulaire du site. La
     saisie se fait sur la page locale de la box, qui écrit son `.env` par le
     mécanisme existant (`provider_config`, écriture atomique et masquage).
  2. Le site ne reçoit qu'un **état** : fournisseur actif, modèle actif,
     configuré ou non. Toute absence de réponse s'affiche « inconnu ».
  3. **Jumelage V1 sans serveur** : code court affiché par la box, comparaison
     à temps constant, jeton révocable, aucun paquet hors du réseau local.
  4. **V2 avec passerelle** : la box ouvre une connexion **sortante**
     persistante (une box derrière NAT n'est pas joignable) ; la passerelle ne
     relaie que des signaux, aucun contenu ni secret.
  5. **Position** : consentement distinct, arrondi, rétention bornée, refus
     possible sans perte de fonction.
- **Conséquences** : l'hébergement de la passerelle, la collecte de position et
  l'obligation de comptes sont des **décisions utilisateur** ; rien n'est
  provisionné. La spec `docs/specs/SITE_PAIRING_IA_SPEC.md` en découle.
- **Statut** : ACCEPTEE
tion et les règles de collaboration.
- **Décision** : Aucune fonctionnalité de l'assistant MILES n'est développée durant cette mission.
- **Statut** : ACCEPTEE

## DEC-004 — Aucun push automatique vers GitHub

- **Date** : 2026-10-19
- **Auteur** : Agent A
- **Contexte** : L'utilisateur a demandé de ne rien publier sans son autorisation.
- **Décision** : Les documents sont créés localement. Aucun commit ni push n'est effectué sans accord explicite pour publier.
- **Statut** : ACCEPTEE

## DEC-005 — Architecture hybride distant/local avec sélection explicite

- **Date** : 2026-10-19
- **Auteur** : Agent A
- **Contexte** : MILESTONE-005 demande un fournisseur local sur PC avec GPU NVIDIA (RTX 3050, 4 Go VRAM détectés via nvidia-smi).
- **Décision** : Réutiliser `LocalProvider` existant (serveur local HTTP type Ollama/llama.cpp). Aucune réécriture des fournisseurs distants. Sélection explicite via `MILES_PROVIDER` ou `--provider`. Pas de basculement silencieux. Diagnostic GPU via `nvidia-smi` (lecture seule, optionnel). MILES ne télécharge aucun modèle.
- **Statut** : ACCEPTEE

## DEC-006 — Mémoire persistante locale SQLite

- **Date** : 2026-10-19
- **Auteur** : Agent A
- **Contexte** : MILESTONE-006 demande une mémoire persistante locale, contrôlable par l'utilisateur, indépendante du fournisseur IA.
- **Décision** : SQLite (stdlib Python) en fichier unique `data/memory.db`. Trois notions séparées : historique de session (éphémère), préférences (key-value), souvenirs explicites (uniquement à la demande utilisateur via `/remember`). Détection des motifs secrets au moment de l'enregistrement. Budget de contexte configurable. Dégradation gracieuse si base absente/corrompue/indisponible. Base exclue de Git via `.gitignore` (`data/*.db`).
- **Statut** : ACCEPTEE

## DEC-007 — Interface web http.server sur 127.0.0.1, zéro dépendance

- **Date** : 2026-10-19
- **Auteur** : Agent A
- **Contexte** : MILESTONE-005 demande une interface web pour converser avec MILES.
- **Décision** : Utiliser `http.server` de la bibliothèque standard Python (zéro dépendance supplémentaire). Serveur sur `127.0.0.1` uniquement par défaut. Routes : `/` (page d'accueil + formulaire), `/message` (POST), `/status` (GET), `/memory` (GET), `/remember` (POST), `/forget` (POST). Séparation claire entre serveur web, logique applicative (WebApp) et fournisseurs IA. Évolution vers Flask possible ultérieurement.
- **Statut** : ACCEPTEE

## DEC-008 — Couche métier unique `ToolService` partagée par le CLI et l'interface web

- **Date** : 2026-10-20
- **Auteur** : Agent A
- **Contexte** : le moteur d'outils de la Phase 4 existait mais n'était branché nulle part. Le CLI disposait d'un chemin d'action parallèle (`propose_action()` / `ActionValidator`) jamais appelé, et le web n'exposait aucune route d'outils. Brancher les deux interfaces demandait de ne pas dupliquer la logique métier (validation, permissions, confirmation, délai, audit).
- **Décision** : introduire `app/tools/service.py` (`ToolService`) comme **unique** point d'entrée vers le moteur d'outils. Le CLI (`/tools`, `/tool`) et l'interface web (`GET /tools`, `POST /tool`) reçoivent la **même instance**, construite une seule fois dans `miles.py`. Le registre par défaut (`app/tools/builtin.py`) n'enregistre que des outils réellement implémentés ; les handlers sont des fonctions de niveau module picklables (le moteur exécute dans un sous-processus). L'ancien `propose_action()` est conservé pour compatibilité mais n'est plus le chemin d'exécution. Les actions MEDIUM/HIGH exigent une confirmation humaine explicite (CLI : saisie clavier ; web : boîte de confirmation), via le mécanisme de jeton existant du moteur (lié à l'outil et aux paramètres exacts, usage unique, TTL 300 s).
- **Conséquences** : comportement identique par construction entre les deux interfaces (vérifié par test d'identité du service), aucune nouvelle dépendance, aucun appel API payant. Limite assumée : le jeton n'est pas lié à une identité utilisateur ; à traiter avant toute exposition des outils au modèle.
- **Statut** : ACCEPTEE

## DEC-009 — Autorisations liées à la session et à la mission, mission pilote en lecture seule

- **Date** : 2026-10-20
- **Auteur** : Agent A
- **Contexte** : le rapport de la Phase 5 signalait que le jeton de confirmation du moteur d'outils n'était lié ni à l'utilisateur ni à un contexte, et pouvait donc être rejoué. La Phase 6 introduit une capacité d'autonomie (exécution de plusieurs étapes sans intervention) : un mécanisme d'autorisation non lié serait un risque direct.
- **Décision** :
  1. **Autorisations (« grants »)** — `app/tools/grants.py`. Un grant est émis par l'application (jamais par le modèle), lié à une **session** (jeton aléatoire par exécution) et à une **mission**, portant une liste explicite d'outils et, éventuellement, des racines de chemin. Il expire, son nombre d'utilisations est borné, il est révocable et non rejouable. Le moteur d'outils le consulte avant d'exiger une confirmation interactive ; un grant ne contourne ni la politique de sécurité, ni les permissions, ni les délais.
  2. **Jetons de confirmation contextuels** — le moteur lie désormais chaque jeton au contexte (mission) et à l'identité de session ; un jeton émis dans un autre contexte est refusé (échec fermé) et reste à usage unique.
  3. **Mission pilote strictement en lecture seule** — la première mission autonome se limite à l'observation : `action_list_files` (listing borné en profondeur) et `action_read_file` (lecture bornée, fichiers sensibles refusés, contenu expurgé des secrets), avec la permission existante `lecture_systeme`. Aucune capacité d'écriture, de suppression, d'exécution de commande ou d'action externe n'est introduite.
  4. **Bornes appliquées par le code** — nombre maximal d'étapes, nombre maximal de tentatives par étape, durée maximale et détection de résultats identiques consécutifs sont vérifiés par l'orchestrateur, pas recommandés au modèle.
  5. **Plan IA toujours validé** — la sortie du fournisseur est validée (outil enregistré, outil autorisé, paramètres déclarés et typés, nombre d'étapes borné) avant toute exécution ; en cas de refus ou d'indisponibilité, le plan déterministe est utilisé et le repli est tracé dans la mission. Aucune décision IA n'est simulée.
  6. **Résultat d'outil = donnée** — le contenu retourné par un outil est rapporté, jamais exécuté, et ne peut modifier ni les autorisations, ni le plan, ni les règles.
- **Conséquences** : la mission pilote ne peut pas modifier le dépôt ; le compte rendu distingue faits observés, erreurs et étapes non terminées ; la reprise ne rejoue pas une étape au résultat incertain. Limites assumées : l'identité de session n'est pas une identité humaine authentifiée et le serveur web reste local et sans authentification.
- **Statut** : ACCEPTEE

## DEC-010 — Authentification par jeton porteur, session par client et autorisation de mission liée à une identité

- **Date** : 2026-10-20
- **Auteur** : Agent A
- **Contexte** : le réaudit d'Agent B de la Phase 6 a confirmé deux P1 exploitables : aucune protection d'origine/CSRF sur les routes web modifiantes (P1-6-03) et une autorisation de mission acceptant `{"approved": true}` de n'importe quel client HTTP (P1-6-06). Un résiduel persistait : la session du serveur web, créée au démarrage, était partagée par tous les clients (P1-6-02).
- **Décision** :
  1. **Authentification explicite par jeton porteur.** Les identifiants sont configurés (`MILES_WEB_AUTH_TOKEN`, ou `MILES_WEB_USERS_FILE` pour plusieurs utilisateurs) ou générés et affichés une seule fois par `python miles.py --web`. **Sans identifiant configuré, l'interface web est fermée** (403 sur les routes sensibles). Ce n'est pas une identité humaine authentifiée au sens des comptes et mots de passe : c'est documenté comme tel, et cela ne dispense pas d'une authentification réelle avant toute exposition hors machine locale.
  2. **Session par client.** `POST /session` échange le jeton contre une session opaque (256 bits, expiration 30 min, révocable) et un jeton CSRF distinct. La session est l'**identité** utilisée pour les jetons de confirmation des outils, les grants et la propriété des missions. Le contrôle d'origine est une défense complémentaire, jamais une protection CSRF à lui seul.
  3. **Chaîne de contrôle sur toute route modifiante**, dans cet ordre : origine (403), type de contenu JSON (415), session authentifiée (401), jeton CSRF (403). Les refus interviennent avant la lecture du corps et avant toute action : aucun effet de bord.
  4. **Autorisation de mission liée à une identité.** Une mission porte un propriétaire et une session ; les demandes d'autorisation portent un jeton d'approbation imprévisible, lié à cette demande précise, expirant et à usage unique. Le jeton n'est jamais déduit d'un identifiant de mission et le grant émis est lié à la session du client demandeur.
  5. **Correction du blocage « résultat volumineux »** : le moteur consomme la file de résultats pendant l'exécution de l'enfant (le tampon d'un tube fait 8 Kio sous Windows) ; sans cela, tout résultat supérieur à 8 Kio expiraient à tort.
- **Conséquences** : les routes web sensibles ne sont plus atteignables sans jeton ; les 5 tests d'audit d'Agent B exprimant les P1 passent désormais ; 488 tests OK. Restent à traiter séparément : bornes par mission et non par passage de boucle (P2-6-07/08), rotation des secrets et 2FA.
- **Statut** : ACCEPTEE

## DEC-011 - Durcissement de la session web (duree, glissement, duree de vie maximale, liaison au client)

- **Date** : 2026-10-20
- **Auteur** : Agent A
- **Contexte** : le reaudit Phase 6.1 d'Agent B (`ac627df`) a valide le commit `c0cb01b` **sous reserve** : le `session_id` est un jeton porteur valable 1800 s, et le jeton CSRF ne protege que les requetes *modifiantes* - un jeton de session vole suffisait donc a lire les donnees de l'utilisateur.
- **Decision** : (1) duree d'INACTIVITE de session ramenee de 1800 s a **900 s**, avec renouvellement glissant a chaque requete authentifiee ; (2) duree de vie **maximale de 8 h**, non renouvelable ; (3) **liaison de la session a l'agent utilisateur** du client (empreinte SHA-256) : un `session_id` presente depuis une autre pile cliente est refuse, y compris sur les routes de lecture ; (4) les tests d'audit d'Agent B ne sont ni supprimes ni affaiblis - deux *clients* de test ont ete adaptes pour presenter le meme agent.
- **Consequences** : la fenetre d'exploitation d'un jeton vole est reduite et le rejeu simple est bloque. Ce mecanisme **reste une authentification minimale par secret partage** : ni mot de passe, ni 2FA, ni rotation. L'absence de ces elements est explicitement documentee ; l'interface web reste locale et sans authentification multi-utilisateur reelle.
- **Statut** : ACCEPTEE

## DEC-012 - Budget global d execution porte par la mission

- **Date** : 2026-10-20
- **Auteur** : Agent A
- **Contexte** : l audit de la Phase 6 (P2-6-05, P2-6-07, P2-6-08) relevait que les bornes d execution etaient reinitialisees a chaque boucle : `_execute_loop` recalculait la deadline et remettait a zero le compteur d etapes et celui de detection de boucle, et `answer()`, `authorize()` et `resume()` relancent `run()`. Une mission alternant clarifications et autorisations pouvait donc depasser les plafonds prevus. Le plafond d interactions (5) n existait que dans l interface en ligne de commande : le web n en avait aucun. Aucun plafond global d appels d outils n existait.
- **Decision** : le budget est porte par la MISSION (`MissionBudget`), persiste en base, et n est jamais reinitialise (ni par une boucle, ni par une replanification, ni par une reponse, ni par une reprise). Il couvre : le temps d execution cumule (le temps d attente humaine n est pas consomme), le nombre d etapes, le nombre d appels d outils et le nombre d echanges avec l utilisateur. La detection de boucle devient globale. Chaque mission se termine avec un **motif d arret** explicite (`StopReason`), reporte dans le compte rendu et dans la charge utile web. Nouveaux reglages, coherents avec les valeurs existantes : `MILES_MISSION_MAX_TOOL_CALLS` (24 = 12 etapes x 2 tentatives) et `MILES_MISSION_MAX_INTERACTIONS` (5, valeur deja appliquee par le CLI, desormais appliquee par l orchestrateur donc aussi par le web).
- **Consequences** : une mission ne peut plus depasser son budget, quel que soit le nombre de boucles ; le plafond d interactions s applique enfin au web ; le motif d arret rend l arret explicable sans analyser le rapport. La version 2 du schema de la base ajoute la colonne `budget_json` (migration additive). Les limites locales existantes (tentatives par etape) sont conservees.
- **Statut** : ACCEPTEE

## DEC-013 - Registre d'identifiants, tri du depot et cockpit web de controle du projet

- **Date** : 2026-10-27
- **Auteur** : Agent A
- **Contexte** : trois identifiants de tache portaient deux taches differentes (`TASK-DEV-008`, `TASK-DEV-029`, `TASK-DEV-030`) ; la ligne Phase 3B du tableau `TASKS.md` avait perdu sa colonne Description ; l'identifiant `M-004` etait duplique et `M-010` n'a jamais existe ; `STATUS.md` decrivait encore l'etat du 2026-10-19 alors que le code allait jusqu'a la Phase 6.4. Par ailleurs `main` (b9b7e7d) est a 69 commits de la branche d'integration, seule verite du code.
- **Decision** :
  1. L'identifiant d'une tache est **immuable et unique** : un identifiant deja utilise n'est jamais reattribue. Un doublon est renumérote vers le prochain identifiant libre, avec la mention « renommee depuis TASK-... le 2026-10-27 » dans la ligne.
  2. Renommages appliques : Phase 4 conserve `TASK-DEV-008` ; Phase 3B devient **TASK-DEV-042** (ex-`TASK-DEV-008`) ; memoire 6.4a devient **TASK-DEV-040** (ex-`TASK-DEV-029`) ; son audit devient **TASK-DEV-041** (ex-`TASK-DEV-030`) ; le `M-004` duplique devient **M-017**.
  3. `integration/miles-post-d1` est la **reference du code**. `main` doit etre realisee dessus par une operation locale, sans push sans accord (DEC-004).
  4. Un **cockpit web de controle du projet** est ajoute a l'interface existante (`TASK-DEV-043`) : lecture des documents de coordination, ecriture limitee aux statuts de `TASKS.md` avec garde-fous, HTML/CSS/JS sortis du f-string Python.
  5. Aucune branche et aucun worktree n'est supprime sans liste prealable et accord explicite de l'utilisateur.
- **Consequences** : la tracabilite redevient verifiable, `STATUS.md` reflete l'etat reel, et le pilotage devient visible sans ouvrir les `.md` a la main. La suppression des branches et worktrees reste une action separee, listee et soumise a accord.
- **Statut** : ACCEPTEE


## DEC-014 — Miles Companion = façade unique, dépendances coupées, données du boîtier réelles

- **Date** : 2026-10-27
- **Auteur** : Agent A
- **Statut** : ACCEPTEE (décision de l'utilisateur)
- **Contexte** : deux interfaces coexistaient pour le même usage — le cockpit du dépôt (`assets/web`) et « Miles Companion », application React servie depuis le Lab, **hors dépôt**, chargeant ses polices, ses icônes, ses images et son analytics depuis des hôtes tiers (cdnjs, Google Fonts, `readdy.ai`, PostHog via jsDelivr), avec des liens vers un préfixe de prévisualisation Readdy. Sa page « Boîtier » affichait une charge, une batterie, des ventilateurs, un signal, une latence et une session fabriqués par le navigateur, sans aucun rapport avec la machine.
- **Décision** :
  1. **Miles Companion est la façade unique** : c'est l'interface à faire évoluer, servie par `app/interface/companion/server.py` sur `127.0.0.1:8787`, avec relais des routes de l'agent vers MILES (`127.0.0.1:8080`).
  2. Son code est **versionné dans le dépôt** (`app/interface/companion/`) : plus aucun code d'interface hors Git. La vidéo d'initialisation est conservée et servie localement.
  3. **Aucune ressource distante** : polices, icônes et images sont locales ; le filigrane et l'analytics tiers sont neutralisés ; les routes sont propres (plus de préfixe de prévisualisation).
  4. **Aucune donnée inventée** sur la page Boîtier : les valeurs de démonstration sont remplacées par des mesures réelles (hôte, cœurs logiques, disque, pid, durée du processus, fournisseur, latence loopback **mesurée**) ou par un « non mesuré » explicite pour les capteurs qui n'existent pas (température, batterie, ventilateurs, signal radio). L'indicateur d'état ne s'allume que si MILES a réellement répondu.
  5. Sur liste préalable et accord explicite de l'utilisateur : suppression des branches distantes **fusionnées** (21) et des worktrees **temporaires propres** (11). Les deux worktrees portant des modifications locales sont **conservés**.
- **Conséquences** : plus aucune requête ne sort du poste ; l'interface ne peut plus affirmer une mesure qu'elle n'a pas ; le pilotage projet reste assuré par la page « Projet » adossée aux documents de coordination. `main` n'est pas réalignée (aucun push sans accord, DEC-004).

## DEC-015 — `main` devient la référence, le cockpit n'a plus qu'une implémentation, le tri suit une règle de preuve

- **Date** : 2026-10-27
- **Auteur** : Agent A
- **Statut** : ACCEPTEE (décision de l'utilisateur)
- **Contexte** : `main` était restée 77 commits derrière la branche d'intégration ; deux interfaces remplissaient la même fonction (la page Projet du Companion et le cockpit `assets/web`) ; une bibliothèque d'icônes de 1,05 Mo était liée sans être utilisée ; deux worktrees sous `%TEMP%` portaient du travail absent de Git (un rapport de 71 lignes, 433 lignes de code).
- **Décision** :
  1. **`main` est la référence du code** : avance rapide locale depuis `integration/miles-post-d1`, sans `reset --hard` ni `push` (DEC-004). La branche d'intégration est conservée à l'identique comme repère.
  2. **Une seule implémentation du cockpit** (`assets/web/`) ; le serveur Companion la sert sous `/cockpit/` et `/projet` y redirige. Aucune copie divergente n'est admise.
  3. **Le tri ne supprime que ce qui est prouvé non référencé**, la preuve étant consignée dans `ORGANISATION.md` (§11). Les emplacements réservés sont conservés par leur marqueur `.gitkeep`.
  4. **Aucun travail ne reste dans un dossier temporaire** : avant retrait d'un worktree, son contenu unique est commité sur sa branche ou récupéré dans la référence, puis le dossier est retiré — les branches, elles, sont conservées.
  5. **`ORGANISATION.md`** (racine) fait autorité sur la carte du dépôt ; les rapports datés de `docs/reports/` décrivent leur date et ne sont jamais réécrits.
- **Conséquences** : la référence est unique et lisible ; la surface HTTP servie par le Companion est bornée par une liste blanche ; plus aucun travail ne dépend de `%TEMP%` ; la revue indépendante porte sur `TASK-DEV-044` et `TASK-DEV-046`.

## DEC-016 — Lot « paquets téléchargeables MILES » (Mode C/WiFi) : arbitrages et corrections factuelles

- **Contexte** : un second agent exécute en parallèle un plan de paquets téléchargeables (backend boîtier, paquet PC Debian, firmware ESP32-S3, opt-in d'écoute réseau `MILES_WEB_LAN`, intégration cockpit ↔ boîtier). La revue de ce plan contre le dépôt a relevé cinq écarts factuels et un conflit de fichiers, tranchés par l'utilisateur le 2026-10-28.
- **Décision** :
  1. **Un seul agent exécute le lot** : celui qui en est l'auteur. L'autre instance n'en écrit aucune ligne et n'ouvre aucun chantier concurrent sur les mêmes sujets ; son apport est la revue, les arbitrages et la documentation. `app/interface/web.py`, `miles.py` et `app/interface/companion/miles-bridge.js` appartiennent exclusivement à l'exécutant pendant ce lot.
  2. **Ouverture réseau** : elle passe par un opt-in explicite `MILES_WEB_LAN`, **refusé au démarrage** si `MILES_WEB_AUTH_TOKEN` n'est pas configuré. La garde `assert_local_host` (`app/interface/web.py`) et la classe `TestWebServerLocalOnly` (`tests/test_web_security.py`, neuf tests) doivent être réécrites pour porter ce contrat, dont un test qui prouve le refus sans jeton. Le défaut reste `127.0.0.1`.
  3. **Firmware ESP32** : la chaîne de compilation est installée et le firmware **réellement compilé** avant livraison ; la sortie de compilation est conservée dans le rapport. Une archive non compilée ne part pas.
  4. **Capteurs** : une valeur du boîtier (température, ventilateurs, charge) n'est affichée que si le backend a répondu, **avec l'âge de la mesure** ; tout le reste demeure « non mesuré ». DEC-014 reste en vigueur : aucune valeur inventée.
  5. **Paquet PC autonome** : il porte sa propre documentation d'installation et `docs/installation/INSTALL.md` renvoie vers elle au lieu de la dupliquer.
  6. **Document de conformité** : la règle qui encadre l'exposition réseau ne peut pas rester dans un document absent du dépôt. `BOX_DEBIAN_SETUP.md` est introuvable ici et dans le Lab ; il doit être créé dans le dépôt ou sa référence corrigée avant l'étape d'ouverture.
- **Corrections factuelles à appliquer au plan** :
  - `scripts/box_preflight.py` n'existe pas (`scripts/` ne contient que `.gitkeep`) : le `box_preflight.sh` prévu n'a rien à appeler.
  - `hardware/` ne contient que deux dossiers vides (`diagrams/`, `prototypes/`) : `hardware/packages/` est créé de zéro.
  - `app/config/settings.py` reconnaît **30** variables `MILES_*` distinctes, pas 19 ; le `.env.example` d'un paquet doit être **produit** à partir de celui de la racine, sous peine de dérive silencieuse.
  - `requirements.txt` est entièrement commenté : MILES est réellement zéro-dépendance, l'environnement virtuel ne sert qu'à l'isolation.
- **Conséquences** : le lot avance sans collision de fichiers ; la garde réseau ne peut plus être levée par inadvertance ; aucune archive ne part avec du code non compilé ; DEC-014 n'est pas contredit.

## DEC-017 — Isolation des tests par session et « valeur vide = source absente »

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : la suite complète comportait **2 échecs** (`tests/test_status_provider_diagnostics.py`) attribués tantôt au `.env` du poste, tantôt au code, sans cause établie. Diagnostic : `tests/__init__.py` redirigeait `MILES_ENV_FILE` vers un chemin **fixe** (`%TEMP%\miles_tests_no_such_env_file`) censé ne jamais exister — mais ce fichier **existait** (97 octets, 2026-10-27 15:14) et contenait `MILES_REMOTE_MODEL=` vide. Ses clés (`MILES_REMOTE_PROVIDER`) n'existent **que** sur `feature/miles-multi-provider` : une exécution de cette branche avait écrit son faux `.env` dans ce chemin partagé, et toutes les sessions suivantes le lisaient comme un vrai `.env`. Preuve : avec `MILES_REMOTE_MODEL` forcé, les 14 tests passaient ; sans, `Settings().get("remote_model")` valait `''` au lieu de `miles-default`.
- **Décision** :
  1. **Isolation par session** : le chemin `.env` des tests est créé dans un répertoire `tempfile.mkdtemp()` **unique par session**, avec un fichier inexistant à l'intérieur et nettoyage en fin de session. Un chemin fixe et prévisible est un piège : n'importe quelle exécution peut le rendre existant pour toutes les suivantes. Le chemin imposé par l'utilisateur (`MILES_ENV_FILE` défini avant la suite) reste prioritaire. Le chemin fixe devient une constante documentée `LEGACY_ISOLATION_PATH`, jamais utilisée.
  2. **Valeur vide = source absente** : une variable vide ou composée d'espaces, qu'elle vienne du processus ou du `.env`, ne configure rien. La source suivante prend le relais, jusqu'aux valeurs par défaut ; une variable de processus vide ne bloque plus la lecture du `.env`. La priorité entre sources non vides est inchangée, les conversions de type sont inchangées, une clé API vide reste **absente** (jamais une chaîne vide propagée).
  3. **Documentation** : `docs/installation/INSTALL.md` (§3ter, sources de configuration) énonce la règle ; `tests/test_docs_configuration.py` continue de garder l'alignement doc/code.
  4. **Aucun test existant affaibli** : les deux assertions en échec étaient justes, c'est l'environnement qui était pollué. Aucune assertion n'a été modifiée ni supprimée.
- **Conséquences** : suite complète **891 tests, 0 échec, 5 ignorés**, obtenue **avec le fichier parasite encore en place** (contrôle négatif), puis après suppression. Un `.env` contenant `MILES_REMOTE_MODEL=` ne produit plus un modèle vide en production, et `MILES_HISTORY_LIMIT=` ne bloque plus le démarrage. Limite assumée : la branche `feature/miles-multi-provider` n'est pas corrigée ici (elle écrit dans `MILES_ENV_FILE`, ce qui est le comportement attendu de l'application) ; le fuitage est signalé à Agent B dans `M-021`.
- **Statut** : ACCEPTEE

## DEC-018 — Retour du lot boîtier sur `main` par port de fichiers (ni merge, ni rebase)

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : le lot « paquets téléchargeables » (`TASK-DEV-047`) vit sur `fix/miles-d1-web-authorization`, branche partie de `3a59dae` (ère D1) : **49 commits de retard** sur `main` et **22 d'avance**, dont la majorité est de la documentation de coordination que `main` a réécrite depuis (`DECISIONS`, `MESSAGES`, `STATUS`, `continuations/`, `MISSIONS_REGISTRY`). Le contenu fonctionnel réellement utile tient en **15 fichiers additifs**, 2 scripts, 1 document et 3 fichiers de test.
- **Décision** :
  1. **Port, pas merge ni rebase.** Les fichiers utiles sont repris tels quels sur une branche neuve issue de `main`. Un merge ferait entrer de la documentation obsolète et écraserait des décisions récentes ; un rebase rejouerait 22 commits dont la plupart n'ont plus de sens. La branche d'origine reste intacte et non fusionnée comme archive.
  2. **Le port est additif.** Aucun fichier existant de `main` n'est modifié, à deux exceptions près, justifiées et testées : `.gitignore` (ajout de `releases/`, exigé par `scripts/build_release.py`) et l'exemple `.env` du paquet PC (voir point 3).
  3. **L'exemple `.env` d'un paquet est dérivé de la racine** (déjà exigé par `DEC-016`). Constat vérifié : la version portée contenait `MILES_PROVIDER=off`, valeur que `Settings` **refuse** (`SettingsError: Fournisseur inconnu : 'off'`), et `MILES_API_KEY`, nom qu'aucun code ne lit (`MILES_REMOTE_API_KEY` est le bon). `install.sh` copiant cet exemple en `.env`, **MILES ne démarrait pas après installation**. L'exemple est donc régénéré depuis la racine, complété des deux variables du paquet (`MILES_BOX_KEY`, `MILES_WEB_AUTH_TOKEN`).
  4. **Garde-fou automatique** : `tests/test_env_examples.py` vérifie que (a) chaque exemple livré se charge sans erreur, (b) aucun exemple n'utilise un nom de variable cité par aucun code, (c) un exemple de paquet contient toutes les variables de celui de la racine, (d) aucun exemple ne porte de valeur de clé. Un exemple invalide casse désormais la suite, plus une installation.
  5. **Le contrat réseau reste une étape séparée.** `miles.py` et `app/interface/web.py` ne sont **pas** touchés ici : sur `main`, `assert_local_host` est appelé par le setter `host` de `MilesWebServer` et garanti par **10 tests** de `TestWebServerLocalOnly`. Les réécrire est un travail de sécurité (`DEC-016` §2), pas un portage ; il fait l'objet de `TASK-DEV-050`.
- **Conséquences** : `main` gagne le lot boîtier sans dette documentaire ; la suite passe de 891 à **911 tests** (0 échec, 5 ignorés) ; le diagnostic des paquets connaît désormais ses défauts restants, tracés dans `TASK-DEV-050` ; une classe entière de fautes de configuration silencieuses est fermée.
- **Statut** : ACCEPTEE

## DEC-019 — Contrat d'écoute réseau : local par défaut, LAN sur preuve

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : `DEC-016` §2 exigeait de réécrire la garde réseau, pas de la contourner. Sur `main`, `assert_local_host` était appliquée par le setter `host` de `MilesWebServer` et verrouillée par 10 tests de `TestWebServerLocalOnly`. Le lot boîtier avait ajouté une garde parallèle (`allow_lan`) sans toucher ce verrou : `--web-lan` n'aurait pas pu fonctionner, et rien ne prouvait le refus sans jeton.
- **Décision** :
  1. **Deux gardes, pas une.** `assert_local_host` reste inchangée (refus de tout ce qui n'est pas `127.0.0.1`). Une seconde fonction, `assert_listen_host(host, allow_lan=False)`, porte le contrat complet. Un appelant qui ignore le mode LAN obtient donc exactement le comportement d'avant.
  2. **Asymétrie volontaire.** Sans `allow_lan`, seule `127.0.0.1` passe. Avec `allow_lan`, une adresse **privée** (RFC 1918 ou ULA IPv6) est acceptée — mais `0.0.0.0`, `::`, une adresse publique, un nom d'hôte, une adresse de bouclage IPv6 ou une valeur non textuelle restent refusés. Nommer une adresse précise est obligatoire : l'écoute accidentelle sur toutes les interfaces devient impossible.
  3. **Le mode d'écoute est figé à la construction.** `allow_lan` est une propriété sans setter : une affectation tardive lève `AttributeError`. `start()` revalide de toute façon l'adresse avant la liaison.
  4. **Refus au démarrage, pour deux raisons distinctes.** `miles.py --web-lan` exige (a) un jeton porteur **persistant** (`MILES_WEB_AUTH_TOKEN`) — un jeton éphémère affiché une fois ne convient pas à un service joignable par le réseau — et (b) `MILES_WEB_LAN_HOST` nommant une adresse privée. `--web-lan` sans `--web` est également refusé. Dans tous ces cas : code de sortie 1, aucun serveur construit (prouvé par un test qui remplacerait `MilesWebServer` par un objet qui échoue).
  5. **Aucun test affaibli.** Les 10 tests de `TestWebServerLocalOnly` sont conservés et renforcés (les refus de `0.0.0.0` et `::` sont désormais vérifiés **aussi** en mode LAN) ; **4 tests sont ajoutés** (la classe en compte **14**) ; `tests/test_web_lan.py` en apporte **10**, qui couvrent les refus et le cas complet. Comptes vérifiés par comptage des `def test_`, après qu'un rapport d'audit en ait annoncé 8 et ce document 11 : les deux étaient faux.
- **Conséquences** : le défaut est inchangé à l'identique (`127.0.0.1`) ; l'ouverture réseau est possible mais ne peut résulter ni d'un oubli, ni d'une variable vide, ni d'une affectation tardive. **L'ouverture réelle reste soumise à l'audit B** : aucune installation ne doit l'activer avant cet audit.
- **Statut** : ACCEPTEE

## DEC-020 — Paquet PC, télémétrie du boîtier et archives : défauts corrigés

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : la relecture du lot porté (`TASK-DEV-049`) puis la vérification des livrables ont établi plusieurs défauts **reproductibles**, qu'aucun test ne couvrait.
- **Décision et corrections** :
  1. **`install.sh`** lançait le préflight par `python3 box_preflight.sh` : un script bash soumis à Python, échec garanti. Il est désormais exécuté par `bash`, et le script est idempotent (clone, venv, `.env`, tests, service sur demande), avec création de l'utilisateur système avant l'installation de l'unité.
  2. **`cockpit-launcher.sh`** servait un dossier `./cockpit` inexistant, ce qui aurait publié une copie statique non authentifiée. Il lance maintenant le serveur Companion du dépôt (`assets/web` sous `/cockpit/`), conformément à `DEC-015` — une seule implémentation.
  3. **`miles.service`** déclarait `User=miles` sans que l'utilisateur soit créé, et rendait `.env` inscriptible alors que seul `--setup` l'écrit. L'unité décrit ses conditions réelles : utilisateur existant, `ReadWritePaths` limité à `data/`, `UMask=0077`, et **aucune** option `--web-lan` (commentaire explicite pour empêcher qu'on l'ajoute sans audit).
  4. **Firmware** : `BACKEND_URL` valait `http://127.0.0.1:8095`, c'est-à-dire l'ESP32 lui-même ; et deux relevés factices (`-99`, `-1`) étaient envoyés comme des mesures. Désormais : plus aucune adresse par défaut (le firmware refuse une URL de bouclage), configuration incomplète = arrêt net sans connexion, et **aucune valeur inventée** — un capteur absent n'est pas envoyé du tout.
  5. **Archives** : `exclure()` comparait les motifs sur le chemin complet avec des `/`, alors que Windows produit des `\`. Mesuré : `.pio/` (artefacts de compilation) et `__pycache__/` **entraient dans les archives livrées**. La fonction compare maintenant des **segments** et gère les deux séparateurs ; `tests/test_build_release.py` archive un faux paquet piégé et vérifie qu'aucun secret ne sort, **contenu des fichiers compris**.
- **Conséquences** : le paquet PC est cohérent avec ses scripts ; la télémétrie du boîtier est lue en même origine (`/api/box` sur le serveur Companion, cible figée) et n'affiche une valeur **que si le backend a répondu, avec l'âge de la mesure** ; les archives ne contiennent que des sources. Compilation réelle du firmware : `[SUCCESS]`, image de 1 103 072 octets. **Flash et comportement sur matériel restent non vérifiés.**
- **Statut** : ACCEPTEE

## DEC-021 — La convention `.local` est vérifiée par refus, pas par avertissement

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : l'audit B (`M-024`) a relevé que `scripts/build_release.py` exclut par construction les `*.ini.local`, mais archive sans broncher un `*.ini` ordinaire. `M-025` a répondu par la convention écrite (en-tête du script, doc du firmware, test) ; `M-027` a confirmé la convention mais recommandé en plus un **avertissement** quand un `*.ini` non-`.local` contient des motifs de clé.
- **Décision** :
  1. **Un avertissement ne suffit pas** : il s'affiche et la livraison continue, donc le secret part quand même. `tests/test_build_release.py` dit du script qu'il est « le dernier rempart avant publication » ; un rempart qui prévient sans empêcher n'en est pas un. Le script **refuse** : sortie 1, **aucune archive créée**, même partiellement.
  2. **Portée volontairement étroite** : seuls les `*.ini` **ordinaires** sont relus (les `.ini.local` sont déjà exclus), seules les lignes actives sont examinées (commentaires `;`, `#`, `//` ignorés, sinon la documentation du dépôt elle-mêmes déclencherait l'alerte), et les valeurs de gabarit (`REPLACE_ME`, `CHANGEME`, `CHANGE_ME`, `A_COMPLETER`, `TODO`, vide) sont tolérées — elles sont dans le dépôt et ne sont pas des secrets.
  3. **Le message d'erreur ne peut pas devenir la fuite** : il nomme le fichier, la ligne et la **variable**, jamais la valeur.
  4. **Six tests** couvrent le refus, dont un **non-faux-positif sur le `platformio.ini` réel du dépôt** et une vérification qu'aucune archive n'existe après refus. `test_build_release.py` passe de 6 à **12** tests.
- **Conséquences** : la règle `.local` n'est plus une consigne mais une condition de livraison. Un identifiant laissé dans un `*.ini` ordinaire fait échouer la construction des archives au lieu de partir chez l'utilisateur. Limite assumée : le contrôle porte sur des **noms de variables** et non sur une détection d'entropie — une clé rangée sous un nom anodin reste invisible.
- **Statut** : ACCEPTEE

## DEC-022 — `*.ini.local` ne protégeait pas `platformio.local.ini` : exclusion corrigée

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : première exécution réelle du refus de `DEC-021` (shell de l'agent rétabli). `test_ini_local_ignore` **échoue** : `avertir_identifiants_ini` signale `platformio.local.ini`. Diagnostic : le motif d'exclusion était `*.ini.local`, alors que la convention écrite partout — en-tête du script, `hardware/packages/esp32-s3/platformio.ini`, README du firmware, `VALIDATION_DEBIAN_13.md`, `.gitignore` — est `*.local.ini`. `fnmatch("platformio.local.ini", "*.ini.local")` est **faux** : les identifiants WiFi réels partaient donc dans l'archive, et le test censé le prouver n'avait jamais été lancé.
- **Décision** :
  1. `MOTIFS_EXCLUS` couvre les deux orthographes (`*.local.ini`, `*.ini.local`) : la convention documentée est honorée, l'ancienne reste tolérée.
  2. `avertir_identifiants_ini` ne décide plus par suffixe codé en dur mais par `exclure(relatif)` : **une seule règle**. Un fichier qui ne part pas ne peut plus être signalé, et réciproquement. Deux règles distinctes avaient divergé.
  3. Le message de refus cite désormais `*.local.ini`.
- **Preuve d'exécution** (2026-10-28, Windows 11, Python 3.14.7) :
  - `tests.test_build_release` : **12 tests, OK** ;
  - essai réel avec `platformio.local.ini` contenant `-DWIFI_PASS="vrai_secret"` → construction **exit 0**, fichier **absent** de `miles-esp32-s3-2026-10-28.tar.gz` ;
  - essai réel avec le même secret dans un `platformio.ini` ordinaire → **exit 1**, `REFUS : identifiants dans un *.ini ordinaire`, **aucune archive créée** (3 avant, 3 après) ;
  - contenu des archives : `platformio.ini` (gabarit `REPLACE_ME`) et `.env.example` partent ; aucun `.env`, `.pem` ni `.key` ;
  - suite complète : **942 tests, OK, 5 ignorés**.
- **Leçon de méthode** : `DEC-021` a été écrite, relue et fusionnée **sans exécution**. La relecture n'a pas vu que la règle d'exclusion et le test qu'elle prétendait satisfaire ne parlaient pas du même nom de fichier. Un test écrit et jamais lancé n'est pas une preuve, c'est une intention.
- **Statut** : ACCEPTEE

## DEC-023 — Quatre fournisseurs derrière une fabrique unique, une clé jamais divulguée

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : branche `feature/miles-multi-provider` (`263da9e`, `ed6d6c5`, `b0ba016`) auditée par Agent B (`M-008`) **sans blocage**, mais jamais fusionnée ; `main` avait 23 commits d'avance, dont l'isolation `.env` par session (`DEC-017`) que la branche ne possédait pas.
- **Décision** :
  1. **Quatre fournisseurs** : `remote` (compatible OpenAI), `local` (Ollama), `anthropic` (`/v1/messages`, en-tête `x-api-key`), `gemini` (`generateContent`). **Bibliothèque standard uniquement** (`urllib`) — aucune dépendance tierce ajoutée.
  2. **Une seule fabrique** : `build_provider(nom, …)`, avec `est_soutenu()` et `fournisseurs_soutenus()`. Un nom inconnu échoue explicitement ; aucun repli silencieux vers un fournisseur par défaut.
  3. **Les clés ne vivent que dans `.env`** : `MILES_API_KEY_<FOURNISSEUR>` et `MILES_MODEL_<FOURNISSEUR>`. Écriture atomique qui préserve les autres lignes ; `statut()` ne renvoie qu'une forme masquée (`configuree (n=N)`) ; `cle_pour()` est réservé à l'usage interne. Aucune clé dans un message d'erreur, un journal ou une sortie CLI.
  4. **Priorité environnement réel > `.env`**, signalée par `environnement_prioritaire()`.
  5. **Gemini impose la clé en paramètre d'URL** (`key=`) : l'URL n'est jamais journalisée ni renvoyée dans une erreur.
  6. **Validation de clé durcie** : les caractères de contrôle (`NUL`, tabulation, retour arrière, `DEL`) et les espaces sont refusés. Mesuré qu'ils étaient **acceptés** et écrits tels quels dans le `.env`, le corrompant pour tout autre consommateur.
- **Preuves d'exécution** (2026-10-28, Windows 11, Python 3.14.7) :
  - fusion **sans conflit** (`git merge-tree` sur `main` 47a2442) ;
  - `test_provider_*` + `test_status_provider_diagnostics` : **49 OK** ; les 2 échecs signalés par Agent B sur la branche seule **disparaissent** — `main` les avait corrigés (`DEC-017`), la fusion les apporte donc résolus ;
  - suite complète : **978 tests, OK, 5 ignorés** ;
  - aller-retour réel sur un `.env` : espaces, `#`, `=`, `+`, `/` et unicode **identiques** après relecture, variables voisines conservées, `statut()` sans la clé ; refus de `"`, `'`, antislash, saut de ligne, `NUL`, tabulation, espace.
- **Limites assumées** : aucun **appel réseau réel** n'a été effectué (tests à mocks) ; la clé Gemini transite dans l'URL par construction de l'API ; la modification **concurrente** du `.env` est **mesurée, pas garantie** : `write_env` est atomique (`os.replace`, jamais de fichier corrompu), mais `set_key` fait lire-modifier-écrire — quatre processus écrivant quatre clés différentes ont perdu une clé **1 fois sur 40 tours** (2026-10-28). Aucun verrou ajouté : CLI mono-utilisateur. À fermer par un verrou `O_CREAT|O_EXCL` avec reprise si l'écriture devient concurrente (web, multi-instance).
- **Statut** : ACCEPTEE

## DEC-024 — Moteur local : Ollama, llama.cpp reporté

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : `MI-010` laissait ouvert le choix du moteur local pour la RTX 3050 du boîtier. L'adaptateur `local` parle déjà le protocole compatible OpenAI sur `MILES_LOCAL_BASE_URL` (défaut `http://localhost:11434`), c'est-à-dire l'API d'Ollama.
- **Décision** : **Ollama**. Raisons, dans l'ordre : aucun code à écrire ni à tester (l'adaptateur existe et est couvert) ; gestion des modèles et du GPU CUDA incluse ; service systemd fourni, donc démarrage au boot du mini-PC ; aucune dépendance Python supplémentaire ; aucune clé d'API à gérer puisqu'il écoute en local.
- **llama.cpp reporté**, pas rejeté : il exigerait un adaptateur dédié, une chaîne de compilation et des choix de quantification à figer, pour un gain de performance **non mesuré** ici. À réexaminer seulement si une latence mesurée sur le M75q devient gênante — avec la mesure, pas avant.
- **Conséquences** : sur le boîtier, installer Ollama, tirer un modèle, puis `MILES_PROVIDER=local` et `MILES_LOCAL_BASE_URL=http://127.0.0.1:11434`. Aucun changement de code.
- **Limite** : aucune mesure de performance sur RTX 3050 n'a été faite — le matériel n'est pas accessible depuis cette session.
- **Statut** : ACCEPTEE

## DEC-025 — Mémoire avancée v3 intégrée (MI-022)

- **Date** : 2026-10-28
- **Auteur** : Agent A
- **Contexte** : branche locale `feature/miles-memoire-avancee` (`99c8590`, 17 tests, jamais poussée), en attente de validation humaine depuis la mission `MI-022`. Décision humaine : **valider et intégrer**.
- **Décision** : intégrer telle quelle. Apports :
  1. **`kind`** d'un souvenir — `inconnu`, `fait`, `hypothese` — modifiable par un humain (`set_kind`), jamais par le modèle.
  2. **Liens entre souvenirs** (`memory_links`) : `duplique` et `contradit`, détectés à l'écriture, **confirmables** par un humain (`confirm_link`).
  3. **Visibilité par propriétaire** : chaque souvenir reste rattaché à son `owner_user_id` (prolongement de `D-MEM-01`).
  4. **Résumé pur** (`resume_memoire`) : fonction sans effet de bord, réutilisable par le CLI et le web.
  5. **Commandes** : `/fait`, `/hypothese`, `/contradictions`, `/confirmer`.
- **Preuves d'exécution** (2026-10-28, Windows 11, Python 3.12) : `tests.test_memory_avancee` **17/17 OK** ; suite complète **995 tests, OK, 5 ignorés** ; fusion **sans conflit**.
- **Limite assumée** : la détection de contradiction est **lexicale** (`_normaliser` + `_sans_negation`), donc heuristique — deux formulations éloignées du même fait ne seront pas reliées, et une négation complexe peut échapper. C'est un signalement à confirmer par un humain, jamais une vérité automatique.
- **Statut** : ACCEPTEE

## DEC-028 — Skill `web-site` et système de mouvement du companion

- **Date** : 2026-11-07
- **Auteur** : Buffy (mission skill/site, validation humaine)
- **Contexte** : le skill `web-site` ne contenait qu'une description de deux lignes, sans ressource. Le companion React (`app/interface/companion/frontend`, 15 pages, React 19 + Vite) n'avait aucun système de mouvement tokenisé.
- **Décision** :
  1. **Source unique** du skill : `docs/skills/web-site/` (`SKILL.md` + `references/`), déclinée en copie dans le Lab (`workspaces/competences/web-design/references/web-site/`) ; la copie ne s'édite jamais seule.
  2. **Fondements documentés** : `docs/design/RECHERCHE-UX-PSYCHOLOGIE.md`, `RECHERCHE-MOTION.md`, `RECHERCHE-DASHBOARDS.md` (NN/g, Apple HIG, MDN/Chrome, WCAG 2.2, anthropics/skills).
  3. **Code propriétaire** : aucun CDN, dépendances bundlées, recréer plutôt qu'installer quand c'est petit, licence vérifiée.
  4. **Mouvement tokenisé** dans le companion : `--dur-1/2/3`, `--ease`, `--ease-enter` ; entrée de page 8 px/300 ms sur trois blocs ; pulsation réservée à `.dot-warn` ; `prefers-reduced-motion` prioritaire.
  5. **Couche 1 du cockpit** : phrase d'état en langage clair avant les chiffres sur l'accueil.
- **Preuves d'exécution** (2026-11-07, Windows 11, Node 26.13.0) : `npm run typecheck` **statut 0** ; `npm run build` **statut 0** (66 modules, 361,94 kB JS / 35,85 kB CSS, empreinte `5c30e6c1f1129814`).
- **Limites assumées** : aucune vérification visuelle (pas de capture demandée) ; pas d'audit Lab exécuté sur le SPA (authentification et API requises) ; sauvegarde du skill sur le compte Freebuff refusée, donc non effectuée.
- **Statut** : ACCEPTEE

## DEC-029 — Skill `web-site` v2 : workflow à portes, références routées, evals et validateur

- **Date** : 2026-11-07
- **Auteur** : Buffy (mission skill, validation humaine)
- **Contexte** : audit du skill contre la spécification Agent Skills et les bonnes pratiques Anthropic. Le format était valide, mais il manquait un workflow exécutable, des critères mesurables, des evals et un validateur ; `references/motion.md` contredisait la règle « tokens uniquement » (`.dot-warn` en 2.4 s codé en dur) et le README donnait une commande de synchronisation fragile.
- **Décision** :
  1. **Corps réécrit** en workflow à portes (0 contrat → 9 erreurs fréquentes), avec un tableau de vérification mesurable et un format de compte rendu imposé. `SKILL.md` reste sous 500 lignes et ~5 000 tokens.
  2. **Description élargie** (< 1 024 caractères) pour couvrir site, landing, dashboard, refonte, animation, audit et stack, y compris sans le mot « design ».
  3. **Références** : `motion.md` réécrit (pipeline de rendu, FLIP, View Transitions, `@starting-style`, perf) ; `psychologie-ux.md` élargi (lois cognitives, formulaires, confiance, mesure) ; nouvelles `stack-et-dependances.md` et `sites-professionnels.md` ; `dashboards.md` complété (fraîcheur, accessibilité des graphes).
  4. **Evals** : `evals/evals.json` (4 scénarios, assertions vérifiables) et `evals/trigger-queries.json` (14 requêtes, 7 positives / 7 négatives proches).
  5. **Validateur** : `scripts/validate-skill.mjs`, sans dépendance, exécutable par `node` ; il contrôle frontmatter, taille, sections, références, sommaires, evals et cohérence.
  6. **Source unique conservée** : `docs/skills/web-site/`, copie Lab synchronisée ; evals et scripts restent au dépôt.
- **Preuves d'exécution** : voir `docs/skills/web-site/VALIDATION.md` (sortie du validateur, vérifications statiques, limites).
- **Limites assumées** : les evals ne sont pas exécutées par un modèle dans ce dépôt ; le déclenchement réel de la description n'est pas mesuré ; la copie du Lab est une copie manuelle.
- **Statut** : ACCEPTEE

## DEC-030 — Skill `web-site` : validation officielle et evals réellement exécutées

- **Date** : 2026-11-07
- **Auteur** : Buffy (mission skill, validation humaine)
- **Contexte** : DEC-029 laissait deux limites ouvertes — evals non exécutées et déclenchement non mesuré. La mission exigeait le passage au validateur officiel de création de skill et des preuves d'exécution réelles.
- **Décision** :
  1. **Scripts officiels vendoreés** dans `tools/skill-creator/` (`quick_validate.py`, `package_skill.py`, Apache-2.0, sans modification) : la validation est reproductible et cite la version exacte.
  2. **Validateur officiel** exécuté : `Skill is valid!`, code 0. Il a d'abord révélé un YAML invalide (un ` : ` dans la description), corrigé ; le validateur maison a reçu le contrôle correspondant.
  3. **Paquet** `dist/web-site.skill` produit par le packager officiel (code 0, 9 fichiers) et inspecté ; copie `.zip` pour vérification.
  4. **4 evals exécutées** sur une instance OpenCode neuve, baseline vs skill injecté : **7/20 (35 %) → 20/20 (100 %)**. Sorties brutes, verdicts et itérations conservés dans `evals/results/`.
  5. **Déclenchement mesuré** sur deux modèles (`beam-free`, `flint-40b-free`) : **7/7 positifs, 7/7 négatifs, 0 faux positif** après correction de la description (première passe 6/7).
  6. **Cinq défauts corrigés et rejoués** : YAML, déclenchement stack, token d'attention (`--dur-pulse`), `aria-describedby`, audit commençant par job/état.
- **Preuves d'exécution** : `docs/skills/web-site/VALIDATION.md` et `docs/skills/web-site/evals/REPORT.md` (commandes, chiffres, extraits, limites).
- **Limites assumées** : evals sur un seul modèle gratuit (`deepseek-v4.1-flash-free`), notation manuelle non aveugle, aucun test de rendu réel ; les modèles payants sont indisponibles (`Insufficient account funds`, `Model access is disabled`). Le paquet n'est pas testé par un consommateur externe.
- **Statut** : ACCEPTEE

## DEC-031 — Validation multi-modèles de `web-site` et clôture de la copie Lab

- **Date** : 2026-11-07
- **Auteur** : Buffy (mission skill, validation humaine)
- **Contexte** : DEC-030 laissait deux points ouverts — un seul modèle d'évaluation et une copie Lab non resynchronisée. La mission demandait un second modèle gratuit distinct et la suppression de toute action restante.
- **Décision** :
  1. **Deux modèles complets** : DeepSeek `7/20 → 20/20` (exécution initiale) et GLM `5/20 → 20/20` (état final), avec les quatre scénarios et 20 assertions par modèle ; sorties et verdicts conservés sous `evals/results/`.
  2. **Flint essayé en second** : eval 2 a expiré deux fois (`EXIT=124`, `timeout 180`, JSONL réduit à `step_start`). Les traces `*.timeout*.{txt,jsonl}` sont conservées ; GLM a pris le relais comme second modèle complet, conformément à la consigne de bascule.
  3. **Corrections issues du second modèle** : bloc `Job et statut`, brief de 5 lignes écrit, 3–5 questions avec options, direction structurelle testée par substitution, `## Limites` rédigée, `prefers-reduced-motion` avec `animation: none`, suppression de la checklist et du tableau de portes recopiés, `Exécuté`/`Non exécuté` sans faux `statut 0`.
  4. **Copie Lab** : `SKILL.md`, `README.md`, `VALIDATION.md` et les cinq références sont identiques à la source (`cmp` et MD5).
  5. **Paquet final** : `dist/web-site.skill` et `dist/web-site.zip`, 9 fichiers, `SKILL.md` identique à la source, MD5 des deux archives identique.
- **Preuves d'exécution** : `docs/skills/web-site/VALIDATION.md`, `docs/skills/web-site/evals/REPORT.md`, `evals/results/verdicts-glm-5.3-flash-free.json`.
- **Limites assumées** : notation manuelle non aveugle ; réponses en texte sans code, donc pas de mesure de rendu réelle ; Flint sans score complet (eval 2 expirée) ; modèles payants indisponibles (`Insufficient account funds`, `Model access is disabled`) ; paquet non testé par un consommateur externe.
- **Statut** : ACCEPTEE

## DEC-032 — Démarrage automatique de l'ISO Debian 13 : `ontimeout` graphique sans `speakup`

- **Date** : 2026-11-08
- **Auteur** : Agent A
- **Contexte** : l'ISO ne démarrait pas automatiquement. La cause reproduite en QEMU BIOS était `spkgtk.cfg`, inclus en dernier, dont `timeout 1` et `ontimeout ... speakup.synth=soft` lançaient l'installateur vocal. Supprimer l'`ontimeout` laissait le menu attendre une touche ; `default installgui` dans `isolinux.cfg` échouait au prompt.
- **Décision** :
  1. Conserver `vesamenu.c32` et toutes les entrées manuelles, y compris l'installation vocale.
  2. Remplacer uniquement l'`ontimeout` de `spkgtk.cfg` par le chemin direct du noyau, l'initrd graphique, `preseed/file=/preseed.cfg` et les arguments automatiques, sans `speakup`.
  3. Vérifier dans le build et dans l'ISO finale : absence de `speakup` dans l'`ontimeout`, présence de l'initrd graphique, `default installgui` dans `gtk.cfg`, `vesamenu.c32` dans `isolinux.cfg`.
  4. Conserver le mécanisme éprouvé de Debian (chemin noyau direct) plutôt qu'un label dans `ontimeout`, non résolu dans cette version.
- **Preuves d'exécution** : QEMU BIOS, sans touche → installateur à 60 s ; QEMU UEFI/OVMF → installateur français à 80 s. ISO SHA256 `00f88ac52294c846c450d6fd3a063cc8d959cfc34cb94c36b9ce8b1352787290`. Suite complète 1062 OK, 5 ignorés.
- **Limites assumées** : VirtualBox absent du poste de build ; installation complète non terminée ; délais QEMU TCG non représentatifs de VirtualBox.
- **Statut** : ACCEPTEE

## DEC-033 — ISO Debian 13 : preseed fichier, S30 neutralisé et langue fixée dans localechooser

- **Date** : 2026-11-09
- **Auteur** : Agent A
- **Contexte** : l'ISO 20261108 atteignait l'installateur mais s'arrêtait sur « Select a language ». La question `localechooser/languagelist` est posée avant la lecture fiable du preseed ; le `S30initrd-preseed` de Debian 13 échoue (`Illegal number`) et le preseed présent dans l'initrd n'est pas appliqué de façon fiable.
- **Décision** :
  1. Réactiver `preseed/file=/cdrom/preseed.cfg` sur les lignes noyau BIOS et UEFI : le preseed fichier devient la source de vérité, sans dépendre du `S30`.
  2. Neutraliser `S30initrd-preseed` dans les deux initrds (`/install.amd/initrd.gz` et `/install.amd/gtk/initrd.gz`) par un script no-op, pour supprimer l'erreur et le double traitement.
  3. Patcher `localechooser` dans les deux initrds : remplacer `db_input critical $tpl_languagelist` par `db_set $tpl_languagelist fr` et `db_fset $tpl_languagelist seen true`, afin que la question ne soit plus posée.
  4. Conserver `auto=true`, `language=fr`, `country=FR`, `locale=fr_FR.UTF-8` et `frontend=text` sur la ligne noyau comme secours.
  5. Vérifier dans le build l'application du patch, la validité syntaxique de `localechooser` et la présence de `preseed/file` dans les menus BIOS et UEFI.
- **Preuves d'exécution** : test minimal `LANG_COUNT=0`, installateur atteignant le menu principal ; build 20261109 en cours. Les preuves finales (SHA256, installation complète, premier boot) seront consignées dans `H-019` et le rapport.
- **Limites assumées** : la validation complète QEMU UEFI/TCG est encore en cours ; aucun test VirtualBox ; build sur WSL avec un disque 9p lent.
- **Statut** : ACCEPTEE

### Addendum 2026-11-10 — cause vraie du blocage (Agent A)

- **Constat** : avec l'ISO 20261109, l'installation UEFI/TCG atteignait GRUB puis restait sur `[!!] Terminer l'installation` au corps `<ERR>`. La note `finish-install/reboot_in_progress` était suspectée à tort : la base cdebconf invitée (`/var/lib/cdebconf/questions.dat`) la montre avec `Value: (vide)`, `Owners: d-i, finish-install`, `Flags: seen` — elle était déjà neutralisée.
- **Cause vraie** : `hardware/packages/usb-installer/miles-late.sh` commençait par `#!/bin/bash`, mais l'environnement d'installation Debian ne fournit que `dash` (`/bin/sh`). L'exécution du `late_command` (`log-output sh -c "$command"` dans `/bin/preseed_command`) échouait avec `env: can't execute 'bash'` (visible dans le syslog VT4), et `preseed_command` affichait alors le dialogue `preseed/command_failed` (`Type: error`, `db_input critical` + `db_go`), qui bloque la fin d'installation.
- **Correctif** : `miles-late.sh` passe en `#!/bin/sh` avec un corps strictement POSIX (variable `CDPATH` renommée `CANDIDAT`), vérifié `dash -n` (SYNTAX_OK) ; le `sed` grub `\1\2` est confirmé correct. Rebuild ISO 20261110 non interactif (hashes SHA-512 recalculés des mêmes mots de passe, sels `miles1`/`miles2`), ISO vérifiée : 798294016 o, SHA256 `dfa8257a4e74e1b387ca79f8b92fb25696903117cf1b9a2254bdda6603517c5f`, `/files/miles-late.sh` extrait avec `#!/bin/sh` en première ligne.
- **Preuves** : installation UEFI/TCG n°3 sans touche → `Requesting system reboot`, zéro occurrence de `Terminer` dans le log série (107690 o) ; premier boot → session `miles`, `/var/lib/miles-late-ran` (`... OK`), `/var/lib/miles-provision.done`, service `miles` enabled, `/opt/Milescorp` 115 entrées `miles:miles`. Captures : `logs/firstboot-screen.png`, transcript `logs/guest-exec.log` (vérifiés sans identifiant).
- **Réserve reportée** : `miles.py` n'est présent dans la payload qu'en `worktrees/<id>/miles.py` (artefact), et `data/` manque → `miles.service` enabled mais en boucle de redémarrage. Contenu de payload à traiter dans un lot ultérieur, pas dans DEC-033.

## DEC-034 — ISO Debian 13 : `.env` provisionné pour `ReadWritePaths`, service `miles` actif au premier boot

- **Date** : 2026-11-11
- **Auteur** : Agent A
- **Contexte** : avec l'ISO 20261110 (payload corrigée : `miles.py` au sommet, `data/` présent, service enabled), `miles.service` restait en boucle `auto-restart` (`NRestarts=128`) malgré `miles-provision.done`. L'application elle-même fonctionne (lancement manuel hors sandbox : jeton affiché, `Interface web MILES sur 127.0.0.1:8081`).
- **Cause établie** : `systemctl status miles` → `code=exited, status=226/NAMESPACE` (échec du montage du sandbox systemd, avant tout `ExecStart`). L'unité porte `ReadWritePaths=/opt/Milescorp/data /opt/Milescorp/.env` mais `/opt/Milescorp/.env` n'existait pas (`ENV_MISSING`, seul `.env.example` présent) : systemd refuse un chemin `ReadWritePaths` inexistant. Le commentaire historique « échec normal si .env absent » est faux : l'échec est définitif et précède `--setup`.
- **Décision** :
  1. `miles-provision.sh` crée `/opt/Milescorp/.env` vide (clé API saisie plus tard via `--setup`) avant le `chown` ; le message de premier démarrage est corrigé en conséquence.
  2. `miles-late.sh` applique `chmod 644` à l'unité `miles-provision.service` installée (avertissement systemd « marked executable » supprimé, cause : `cp` depuis l'ISO).
  3. `build-iso.sh` : prune `*/.manus` à tout niveau (le garde-fou rejetait l'ISO à cause de `CLIP/.manus/…`) ; build sur ext4 natif (`WORK` sur `/home/stanc`, pas sur le montage 9P où l'extraction des initrds restait bloquée en `D`).
- **Preuves d'exécution** : ISO 20261111 (812974080 o, SHA256 `a6a4653ae59a0cd2deec6fa25b126851449dc6bc9871f836c8a629416fd2299c`, 1004 fichiers, 0 `manus`, `miles.py` au sommet, `touch "$DEST/.env"` ligne 54 vérifié dans le tarball). Installation n°5 sans touche → `Requesting system reboot`, zéro `Terminer`. Premier boot : `provision.done` 10:47:36, `is-enabled` → enabled, `is-active` → **active**, `NRestarts=0`, `ActiveState=active`, `SubState=running`, `curl 127.0.0.1:8080` → **HTTP:200**, 17 entrées, `ENV_OK`. Captures `logs/firstboot-screen.png` + transcript `logs/guest-exec.log` (10 blocs) vérifiés CLEAN.
- **Limites assumées** : `HEAD /` répond `501` (l'application ne gère pas `HEAD`, hors périmètre) ; `sendkey` sur keymap FR perd `{`/`}` (preuve HTTP chiffrée portée par la série, écran par `curl -sI`) ; VirtualBox absent, KVM indisponible, TCG ; aucun commit/push.
- **Statut** : ACCEPTEE

## DEC-035 — Image Live USB : construction manuelle, persistance par partition, console comme interface principale

- **Date** : 2026-11-24
- **Décidé par** : Agent A
- **Contexte** : livrer une clé USB 64 Go exécutant MILES sans installation disque, en français/AZERTY, avec persistance et démarrage automatique de l'assistant.
- **Décisions** :
  1. **Image live construite à la main** (`debootstrap` → `mksquashfs` → `xorriso`) : `live-build` n'est pas en place sur le poste et la chaîne doit rester lisible et rejouable (`.usb-iso-build/README.md`).
  2. **Persistance = seconde partition étiquetée `persistence`** contenant `persistence.conf` (`/ union`). Sans ce fichier, `live-boot` referme la partition après montage : les deux sont donc exigés par le guide.
  3. **Interface principale = console MILES auto-démarrée sur tty1** : l'image ne contient ni serveur graphique ni navigateur (choix « le plus fiable, le moins lent »). `miles.service` (127.0.0.1:8080) et `miles-companion.service` (127.0.0.1:8787) restent actifs, en boucle locale uniquement.
  4. **Défauts fail-closed** : aucun secret embarqué (`MILES_PROVIDER=local`, jeton web vide), `ssh` installé mais désactivé, exposition du LAN toujours soumise à l'audit B.
  5. **`sudo` sans mot de passe** pour l'utilisateur `miles` : acceptable sur une clé live personnelle, **jamais** sur une machine installée.
- **Alternatives écartées** : live-build (indisponible), session graphique (lente et fragile sur clé), fichier de persistance posé sur la partition ISO (live-boot attend une partition dédiée).
- **Conséquences** : `docs/installation/LIVE_USB.md` fait foi pour l'écriture de la clé, la persistance et le premier `miles --setup` ; la chaîne et ses tests sont documentés dans `.usb-iso-build/README.md`.

## DEC-036 — ISO d'installation : `console=tty0` seul, initrd texte, firmware non-free et SSH par clé

- **Date** : 2026-12-06
- **Décidé par** : Agent A
- **Contexte** : l'ISO 20261111 démarre puis affiche un écran noir sur le Lenovo ThinkCentre M75q Tiny (APU AMD Raven Ridge, 8 Go). La photo montre `dev-ttyS0.device` en timeout et `amdgpu … raven_gpu_info.bin` fatal.
- **Décisions** :
  1. **`console=tty0` seul** dans les menus : avec `console=tty0 console=ttyS0,…`, le dernier gagne et `/dev/console` devient un port série inexistant. Une entrée série dédiée pourra être ajoutée plus tard ; le défaut ne doit jamais dépendre d'un port absent.
  2. **Initrd texte** pour le démarrage automatique BIOS (l'initrd GTK est le premier à mourir sans pilote graphique) et **`nomodeset`** en BIOS.
  3. **Firmware obligatoire sur le système installé** : `apt-setup/non-free-firmware` activé et `firmware-amd-graphics` + firmwares réseau dans `pkgsel/include`. Sans cela, le SSD redémarre en écran noir.
  4. **Partition `biosgrub`** ajoutée à la recette partman : la machine démarre en BIOS legacy (menu bleu) et `grub-install` échoue sur GPT sans elle.
  5. **SSH par clé uniquement** (`PasswordAuthentication no`, `PermitRootLogin no`, `AllowUsers miles`), clé générée localement et embarquée ; la clé privée et les mots de passe restent dans `releases/` (ignoré par Git).
  6. **Venv `--system-site-packages`** : les paquets Debian (`python3-qrcode`, `python3-pil`) doivent rester visibles du service, sinon l'appairage QR échoue.
- **Alternatives écartées** : conserver `ttyS0` pour le debug (coût : écran noir sur machine sans port série), initrd graphique par défaut (fragile sans GPU piloté), installation manuelle du firmware après coup (contredit « sans touche »).
- **Conséquences** : `docs/reports/ISO_FIX_20261206_AGENT_A.md` fait foi ; les garde-fous de `build-iso.sh` refusent désormais toute réapparition de `console=ttyS0` et tout retour à l'initrd GTK.

## DEC-037 — WiFi depuis le site : helper root à quatre verbes, PSK hors argv

- **Date** : 2026-12-06
- **Décidé par** : Agent A
- **Contexte** : la box sera sans écran ; le WiFi doit être saisi depuis le Companion. NetworkManager refuse le scan à un service systemd (pas de session logind) et `nmcli … password` exposerait le PSK dans `argv`.
- **Décision** : service root dédié `miles-wifi-helper` exposant **quatre verbes** (`status`, `scan`, `connect`, `disconnect`) sur un socket Unix `root:miles-wifi 0660`, avec vérification `SO_PEERCRED`. Le PSK est écrit dans un keyfile NetworkManager `0600` ; `nmcli` n'est appelé qu'avec des arguments constants. Le site reste `User=miles` sans privilège, avec `SupplementaryGroups=miles-wifi`.
- **Alternatives écartées** : règle polkit `settings.modify.system` (donne à tout processus `miles` le droit de modifier toutes les connexions système, et `nmcli password` expose le PSK) ; groupe `netdev` (sans effet sur la politique NM Debian 13) ; D-Bus direct (même refus polkit, surface plus large) ; sudoers/setuid (élévation générale, journalisation de la commande).
- **Conséquences** : le helper est un démon root confiné par systemd (`ProtectSystem=strict`, capacités vides, `LimitCORE=0`) ; il doit rester `root:root 0755` et toute modification exige une revue indépendante. Le PSK traverse le LAN en HTTP tant que TLS n'est pas en place : à trancher avant usage hors réseau de confiance.

## DEC-038 - Site public : tunnel ngrok piloté depuis la box, CORS limité à Netlify, zéro donnée fictive

- **Date** : 2026-12-09
- **Décidé par** : Agent A
- **Contexte** : le site publié sur Netlify doit afficher de vraies données. Un site statique ne peut pas joindre le Companion resté en réseau local ; l'utilisateur a autorisé l'exposition via un tunnel ngrok et refusé toute donnée simulée.
- **Décisions** :
  1. **Aucune donnée fictive** : si la box ne répond pas, le site affiche « Box introuvable » et n'invente aucune valeur. Le site Netlify reste actif, mais vide de mesures.
  2. **Tunnel ngrok piloté depuis le site** : helper root `miles-tunnel-helper` à cinq verbes (`status`, `set`, `start`, `stop`, `restart`) sur socket Unix `root:miles-tunnel 0660`, vérification `SO_PEERCRED`, service `miles-tunnel.service` sous utilisateur système `miles-tunnel`. Le binaire ngrok est embarqué dans l'ISO.
  3. **Jeton ngrok** : saisi en HTTPS depuis la page Réseau (admin), écrit dans `/etc/miles-tunnel/ngrok.yml` (`0600 root`), jamais renvoyé au navigateur, jamais journalisé. Un jeton déjà enregistré peut être conservé en laissant le champ vide.
  4. **CORS restreint** : seule l'origine `https://miles-companion.netlify.app` reçoit `Access-Control-Allow-Origin` et `Allow-Credentials` (drop-in `COMPANION_ALLOWED_ORIGINS`). Toute autre origine reste refusée, y compris en préflight `OPTIONS`.
  5. **Cookies cross-site contextuels** : `SameSite=None; Secure` uniquement quand la requête arrive par le tunnel (`X-Forwarded-Proto: https`), `SameSite=Strict`/`Lax` en LAN HTTP. Évite de casser l'accès téléphone en HTTP tout en permettant la session Netlify → ngrok.
  6. **Bascule vers la box** : au chargement, le site Netlify sonde `VITE_BOX_URL/api/companion/gate` (endpoint public, sans session). Si la box répond, la page est rechargée depuis la box (voile court, ou immédiat en mouvement réduit) : plus d'hébergement Netlify. Sinon, repli Netlify avec bandeau.
- **Alternatives écartées** : données de démonstration (explicitement refusées) ; exposition directe du Companion sans tunnel ; `COMPANION_CROSS_SITE=1` global (cookie `Secure` rejeté en LAN HTTP) ; jeton ngrok dans `argv` ou fichier lisible par `miles`.
- **Conséquences** : l'ISO doit être reconstruite pour embarquer le helper, ngrok et le nouveau `dist` ; la box doit rester allumée pour servir des données réelles ; décision à faire relire par Agent B (surface d'exposition Internet). Box éteinte = site Netlify sans données, comportement assumé.

## DEC-039 - Mises a jour OTA : manifeste signe ECDSA, helper root, rollback automatique

- **Date** : 2026-12-10
- **Decide par** : Agent A
- **Contexte** : la box doit recevoir des mises a jour par reseau sans exposer de cle privee ni accepter une archive non verifiee. L'ISO 20261209 n'a aucun mecanisme OTA.
- **Decisions** :
  1. **Source** : GitHub Releases du depot public `Miles-corp/Milescorp`, tag fixe `updates`, assets `latest.json`, `latest.json.sig`, `miles-box-X.Y.Z.tar.gz`. Aucun jeton sur la box.
  2. **Signature** : ECDSA P-256 via OpenSSL ; la cle privee reste dans `releases/` (hors Git, sauvegarde hors ligne), seule la cle publique est dans le depot et l'ISO. Le helper verifie la signature **avant** de lire le JSON.
  3. **Integration** : helper root `miles-update-helper` a quatre verbes (`status`, `check`, `apply`, `rollback`) sur socket `root:miles-update 0660`, `SO_PEERCRED` ; le Companion reste sans privilege.
  4. **Application** : archive verifiee par SHA-256, extraction sans `..`/liens/absolus, `app/version.py` coherent, arbre installe dans `/opt/Milescorp` apres arret des services ; `data/`, `.env`, `.venv`, `config/`, `logs/` preserves ; health check `/healthz` avec la version attendue ; **rollback automatique** si le health check echoue ; une seule version precedente conservee.
  5. **Politique** : verification quotidienne par timer, **installation confirmee par un administrateur**, jamais d'auto-install ; downgrade refuse ; canal `stable`.
  6. **Premiere mise a jour** : l'ISO 20261210 (ou une installation manuelle du helper) est requise ; le helper n'est pas mis a jour par l'OTA.
- **Alternatives ecartees** : archive non signee (un depot GitHub compromis suffirait), cle privee sur la box (vol du secret), auto-installation (pas de controle admin), scripts `curl | bash` (non verifiables).
- **Consequences** : le health check impose que la nouvelle version reponde sur `/healthz` ; une mise a jour du helper exige une nouvelle ISO ; GitHub est un point de disponibilite (echec propre hors ligne).

## DEC-040 — Publication OTA depuis GitHub : ISO téléversée, archive signée, clavier AZERTY garanti

- **Date** : 2026-12-10
- **Décidé par** : Agent A
- **Contexte** : l'utilisateur ne peut pas configurer la box manuellement et veut une page unique dans le projet GitHub : téléverser la nouvelle ISO, et toutes les box reçoivent la mise à jour. L'ancienne ISO 20261208 restait en QWERTY malgré le preseed ; le clavier doit être garanti sans intervention.
- **Décisions** :
  1. **Workflow GitHub Actions** `.github/workflows/publish-update.yml`, déclenché par la publication d'une release contenant l'ISO ou manuellement depuis l'onglet Actions. Il extrait `files/miles-source.tar.gz` de l'ISO, construit l'archive OTA, la signe, vérifie la signature puis publie `latest.json`, `latest.json.sig` et `miles-box-X.Y.Z.tar.gz` sur la release fixe `updates`.
  2. **Clé privée uniquement dans un secret GitHub** `MILES_UPDATE_SIGNING_KEY` (environnement protégé `ota-production` recommandé) ; jamais dans le navigateur, le site, l'ISO ou Git. La clé publique du dépôt sert de vérification avant publication.
  3. **Version strictement croissante** : le workflow compare la version de l'ISO (ou l'entrée manuelle) à `latest.json` et refuse toute version égale ou inférieure. La version est injectée dans `app/version.py` de l'archive.
  4. **Clavier AZERTY garanti** : en plus du preseed `keyboard-configuration`/`console-setup` en `fr`, `miles-late.sh` écrit `/target/etc/default/keyboard` (`XKBLAYOUT=fr`, `pc105`) et `/target/etc/vconsole.conf` (`KEYMAP=fr`) dans le système installé.
  5. **Politique inchangée** : la mise à jour est proposée à toutes les box au contrôle quotidien ; l'installation reste confirmée par l'administrateur (DEC-039).
- **Alternatives écartées** : uploader l'ISO sur le site Netlify (pas de secret dans le navigateur, pas de serveur), publier l'ISO complète comme mise à jour (870 Mo, inutile pour une box déjà installée), laisser le clavier au preseed seul (défaut constaté sur l'ancienne ISO).
- **Conséquences** : la boîte de publication est l'interface GitHub Releases/Actions ; le helper OTA n'est pas mis à jour par ce canal (nouvelle ISO requise). Le workflow exige le secret et une version bump avant toute publication.

## DEC-041 — Administration à deux fondateurs et canal système clavier

- **Date** : 2026-12-12
- **Décidé par** : Agent A
- **Contexte** : l'utilisateur veut une page sécurisée, réservée aux deux fondateurs, pour envoyer une nouvelle ISO ou une mise à jour applicative à toutes les box, avec double validation et notification. Le clavier AZERTY doit aussi pouvoir être corrigé en ligne sur les box déjà installées.
- **Décisions** :
  1. **Application Tkinter locale** identique sur le PC de chaque fondateur, sans domaine ni serveur public. Deux comptes nominatifs : e-mail + mot de passe (scrypt) + TOTP gratuit. Gmail configurable pour les notifications ; mot de passe d'application et PAT GitHub chiffrés localement (DPAPI Windows).
  2. **État partagé** : un draft release GitHub. Un fondateur dépose l'ISO/le tag/la version/les notes, l'autre reçoit un e-mail, télécharge et vérifie le SHA-256, puis approuve. La publication de la release déclenche le workflow existant. Double validation **procédurale** : les deux fondateurs ont les droits Write et sont de confiance ; le journal et la release gardent la trace. Limite assumée : un fondateur peut contourner l'app via GitHub.
  3. **Modes de publication** : `iso` (source extraite de l'ISO), `app` (tag/commit Git déjà poussé), `system` (correctif clavier signé).
  4. **Clé de signature** : uniquement dans le secret GitHub `MILES_UPDATE_SIGNING_KEY` ; jamais dans l'app, le navigateur ou Git.
  5. **Canal système volontairement étroit** : allowlist `/etc/default/keyboard`, `/etc/vconsole.conf`, `miles-keyboard.service` et son activation. Le helper root vérifie signature + SHA-256, applique avec sauvegarde et rollback, et n'accepte aucun script ni service arbitraire. L'installation reste confirmée par l'administrateur.
  6. **Bootstrap** : le helper root n'est pas mis à jour par l'OTA ; le helper étendu doit être embarqué dans l'ISO 20261218. Une box installée avant cette ISO doit être réinstallée une fois pour activer le canal système. La 20261217 corrige déjà le clavier à l'installation.
- **Alternatives écartées** : page web publique avec clé de signature dans le navigateur (faille), mot de passe partagé (pas de comptes nominatifs), double validation cryptographique par serveur (complexité disproportionnée pour deux fondateurs), canal système généraliste (surface root trop large).
- **Conséquences** : la première box doit être réinstallée avec 20261218 pour recevoir les futurs correctifs système en ligne ; les mises à jour applicatives restent disponibles via GitHub Releases. Le helper système est un composant root à revoir indépendamment avant toute extension.
- **Statut** : ANNULEE le 2026-12-12 — abandon de l'app admin et du canal système en ligne ; la distribution des ISO reste manuelle, l'ISO 20261217 (correctif clavier) reste le livrable.

## DEC-043 — Préparer les mises à jour complètes A/B de MILES à distance

- **Date** : 2026-12-13
- **Décidé par** : utilisateur ; retranscrit par Agent A
- **Contexte** : l’utilisateur veut continuer à administrer/configurer MILES depuis un autre accès Internet et recevoir à l’avenir des mises à jour du système complet « comme un nouvel OS de téléphone ». La box physique fonctionne actuellement avec une seule partition racine ext4 ; le canal OTA signé existant ne met à jour que l’application et quelques fichiers système expressément autorisés.
- **Décisions validées** :
  1. Cible : un mécanisme d’images système complètes à slots **A/B**, permettant de télécharger une version dans le slot inactif, de basculer au redémarrage, de vérifier la santé puis de revenir au slot précédent si le démarrage échoue.
  2. Politique : la box vérifie et télécharge/prépare la mise à jour en arrière-plan, mais **un administrateur confirme l’installation et le redémarrage** ; aucun redémarrage système silencieux ou installation automatique.
  3. La préparation/publication doit être accessible depuis un réseau externe sans exposer de port entrant sur la box ; la box récupère des artefacts versionnés via HTTPS, avec manifeste et signature cryptographique vérifiés localement.
  4. Ne pas convertir à distance la partition actuelle. L’activation de l’A/B demandera une migration/réinstallation initiale depuis une ISO compatible, avec sauvegarde vérifiée des données et configuration puis test de restauration.
  5. Conserver l’OTA applicative actuelle séparée et ne pas la confondre avec l’OTA du système complet ; les changements en cours du canal système limité au clavier restent hors périmètre A/B.
  6. La nouvelle ISO doit conserver la compatibilité **BIOS legacy et UEFI**, comme l’ISO actuelle ; les deux modes doivent être testés avant de livrer l’image.
  7. Pour la migration de la box existante, l’utilisateur souhaite **préserver** les comptes Companion, l’appairage/identité, la configuration du tunnel et Ollama/Qwen3 par sauvegarde chiffrée et restauration vérifiée. Aucune sauvegarde/restauration ni migration physique n’est encore réalisée.
- **Alternatives écartées** : mise à niveau in-place de Debian à distance (risque d’interrompre le seul système démarrable) ; prétendre qu’un rollback de l’application équivaut à un rollback de l’OS ; réécrire le partitionnement de la box de production par SSH.
- **Conséquences / limites** : l’installation actuelle n’est pas A/B et ne peut pas offrir cette garantie. Les spécifications et tests en machine virtuelle doivent précéder toute production d’ISO. Le mécanisme de boot, les tailles des slots, la conservation de `/boot` par slot, la migration des données et la restauration doivent être validés en BIOS et UEFI. Jusqu’à la migration, seule l’administration via l’interface/tunnel et l’OTA applicative restent disponibles ; aucun changement de partition de la box physique n’est autorisé par cette décision.

## DEC-044 — RAUC + GRUB pour le prototype OTA A/B PC

- **Date** : 2026-12-13
- **Décidé par** : Agent A (choix d’implémentation pour `TASK-DEV-079`)
- **Contexte** : le choix utilisateur impose deux slots, BIOS legacy + UEFI, bundles signés et rollback sans écriture sur le slot actif.
- **Décisions** :
  1. Utiliser **RAUC** pour vérifier/installer les bundles et gérer l’état A/B ; backend **GRUB** avec `grubenv` sur l’ESP partagée, en dehors des racines remplaçables.
  2. Définir deux slots ext4 racine (kernel/initramfs inclus dans chaque slot), une ESP partagée, la partition BIOS-GRUB et une partition de données indépendante. RAUC cible les slots par `PARTLABEL`, jamais par nom de disque énuméré.
  3. Télécharger et vérifier un bundle signé avant confirmation ; l’installation de bundle et la sélection du slot sont séparées du redémarrage, qui demeure confirmé par l’administrateur.
  4. Le service de santé MILES marque le slot `good` seulement après démarrage des services requis ; un échec détecté dans systemd marque le slot `bad` et déclenche un redémarrage vers l’ancien slot. Les échecs avant systemd nécessitent un watchdog matériel/firmware ou une remise sous tension ; cette limite doit être testée et documentée.
  5. Données et secrets spécifiques à une box demeurent sur la partition persistante ; aucune sauvegarde, identité ou clé privée n’est intégrée aux images/artefacts communs.
- **Sources techniques** : documentation amont RAUC, sections Integration/GRUB, `system.conf` et Using/Marking a Boot as Successful or Failed (`https://rauc.readthedocs.io/en/latest/integration.html`, `https://rauc.readthedocs.io/en/latest/using.html`).
- **Conséquences / limites** : le GRUB amont documente une tentative par slot activé. La configuration de la même ESP pour BIOS et UEFI, le partitionnement Debian Installer et le rollback devront être prouvés en QEMU avant de livrer l’ISO. La box physique reste inchangée.

## DEC-045 — Miles ISO Drop : dépôt privé des ISO entre fondateurs

- **Date** : 2026-12-14
- **Décidé par** : Agent A, à la demande de l'utilisateur
- **Contexte** : l'utilisateur veut un petit logiciel avec icône sur le bureau, partagé avec son collègue, pour glisser une ISO, la vérifier et la rendre disponible facilement. L'ancienne application à deux fondateurs avec TOTP/Gmail (DEC-041) reste annulée ; les ISO contiennent l'identité et le hash administrateur de la box.
- **Décisions** :
  1. Outil Windows Tkinter léger `tools/miles_iso_drop.py` : glisser-déposer (tkinterdnd2) ou sélection de fichier, calcul SHA-256, lecture ISO 9660 interne, contrôle preseed/payload/version/installation A-B/RAUC.
  2. Envoi de l'ISO et de son empreinte `.sha256` dans la release `isos` d'un dépôt GitHub **privé** partagé entre les deux fondateurs.
  3. Tout dépôt non privé est refusé explicitement avant envoi ; le jeton GitHub est saisi masqué et stocké chiffré par DPAPI Windows localement ; aucune clé de signature OTA n'est stockée.
  4. Raccourci bureau « Miles ISO Drop » avec icône dédiée ; le collègue installe Python + `tkinterdnd2` et configure son propre jeton sur le dépôt privé.
- **Limites** : aucun dépôt privé ni jeton n'a été créé/testé en réel ; l'envoi GitHub reste à valider par l'utilisateur. L'outil ne remplace pas un canal OTA ni la distribution officielle.

## DEC-046 - Miles Updates : stockage privé, approbation GitHub à deux et redémarrage planifié

- **Date** : 2026-12-15
- **Décidé par** : Agent A, mise en œuvre des choix utilisateur (stockage privé authentifié, redémarrage automatique planifié, validation à deux fondateurs)
- **Contexte** : la validation en VM de l'OTA A/B a prouvé le bundle signé, l'installation dans le slot inactif et le rollback santé. Il reste à permettre aux deux fondateurs (`DripMind` et `iopjkl`) d'envoyer une mise à jour, de se la notifier et de l'approuver/refuser avant que les box ne l'installent automatiquement. Cette décision remplace le point 2 de `DEC-043` (confirmation administrateur avant installation/redémarrage) : l'acceptation/refus a lieu à la publication, le redémarrage est planifié sur la box.
- **Décisions** :
  1. **Stockage privé authentifié** : le bundle RAUC `miles-ab-X.Y.Z.raucb` est déposé dans la release `bundles` du dépôt privé `Miles-corp/miles-iso-private`. Le dépôt public `Miles-corp/Milescorp` ne contient que le manifeste `ab-latest.json` et sa signature, qui référencent le dépôt privé, le tag `bundles` et le nom de l'asset.
  2. **App Windows « Miles Updates »** (`tools/miles_updates_console.py`, Tkinter) : calcul SHA-256, envoi du bundle dans la release privée, déclenchement du workflow `publish-ab-update.yml`; écran des publications en attente avec approbation/refus. Jeton GitHub fine-grained chiffré localement par DPAPI, jamais affiché. Un paquet autonome est généré par `tools/build_miles_updates_package.ps1`.
  3. **Approbation à deux côté GitHub** : le job de publication cible l'environnement protégé `ota-production` (`prevent_self_review: true`, reviewers requis). Sans approbation d'un reviewer autorisé (l'autre fondateur), le manifeste n'est pas signé ni publié. Après approbation, Actions signe le manifeste avec le secret `MILES_UPDATE_SIGNING_KEY` (clé privée absente des PC et des box) et le vérifie avec la clé publique du dépôt.
  4. **Box** : le contrôleur A/B (`--auto-once`, service/timer `miles-ab-auto.timer`, contrôle toutes les 6 h) vérifie le manifeste signé, télécharge le bundle depuis la release privée avec un jeton fine-grained en lecture seule stocké racine (`/etc/miles-ab-update/github.token`, 0600), l'installe dans le slot inactif (RAUC), puis planifie le redémarrage quotidien à `auto_reboot_hour` (`03:00` par défaut) via `systemd-run --on-calendar`. Si la planification échoue, l'état `pending` est conservé et replanifié au passage suivant ; une fois la version installée constatée, `pending` est effacé. Le rollback santé GRUB/RAUC reste obligatoire.
  5. **Production/essai** : `allow_loopback` reste interdit par défaut ; URLs HTTPS limitées aux hôtes GitHub autorisés ; chemins de dépôt/tag/asset validés (pas de traversée).
- **Alternatives écartées** : stockage des bundles dans le dépôt public (fuite du payload système), clé de signature sur les PC ou les box, approbation par mot de passe partagé/TOTP (abandonnée avec `DEC-041`), redémarrage immédiat non planifié.
- **Conséquences / limites** : `iopjkl` doit accepter ses invitations GitHub dans les deux dépôts avant de pouvoir être ajouté comme reviewer de `ota-production` (l'API l'a ignoré tant que l'invitation reste en attente) et de créer un jeton fine-grained ; le jeton de lecture des box doit encore être créé et installé sur chaque box ; le circuit complet (workflow + mode auto) n'est pas encore testé en réel ni en VM avec cette version du contrôleur ; les mises à jour de modèles IA restent un canal séparé.

## DEC-047 - Identité visuelle MILES : logo détouré et bibliothèque d'interface desktop

- **Date** : 2026-12-15
- **Décidé par** : Agent A, à la demande utilisateur (recadrage précis des bords arrondis du logo, interface plus moderne et animée)
- **Contexte** : l'icône fournie aux deux fondateurs était un carré opaque avec coins sombres, et les deux outils Tkinter (`Miles Updates`, `Miles ISO Drop`) utilisaient les widgets `ttk` par défaut. L'utilisateur a demandé un logo correctement détouré et une interface moderne et animée, en gardant la même logique fonctionnelle.
- **Décisions** :
  1. **Logo** : la source opaque reste conservée dans `tools/assets/miles-logo-source.png`. `tools/build_miles_icons.py` recadre la tuile arrondie (boîte 236×236 centrée sur la tuile), applique un masque alpha arrondi anti-aliasé (rayon 54/236, suréchantillonnage ×4), place la tuile 240×240 centrée avec 8 px de marge transparente sur un canevas 256×256, puis exporte `tools/miles-iso-drop.ico` et `tools/assets/miles-logo.ico` (16→256) ainsi que les PNG 24→256. Pillow sert uniquement à la génération, jamais à l'exécution.
  2. **Interface partagée** : `tools/miles_ui.py` (Tkinter stdlib uniquement) fournit le thème sombre néon, les cartes arrondies, boutons et champs avec transitions, barre de progression lissée, en-tête animé, navigation latérale avec badge, toasts glissants, journal et la coque `MilesShell`. Les couleurs reprennent le bleu/cyan du logo ; les animations utilisent des courbes ease-out cubiques/quintiques courtes.
  3. **Threads** : les traitements réseau et calculs s'exécutent en arrière-plan et ne touchent jamais Tk directement ; ils publient des callbacks dans une file consommée sur le fil principal (`MilesShell.post`).
  4. **Applications** : `Miles Updates` (vues Publier / Approbations / Réglages / Journal) et `Miles ISO Drop` (Envoyer une ISO / Réglages / Journal) partagent cette coque. Les raccourcis Bureau utilisent `tools/assets/miles-logo.ico`. Le paquet `Miles Updates a donner` inclut `miles_ui.py` et `assets\\`.
- **Alternatives écartées** : conserver le logo carré opaque ; dépendre de CustomTkinter/PySide (dépendances externes non nécessaires) ; interface web locale (moins simple à distribuer qu'un script Tkinter).
- **Conséquences / limites** : les animations restent en Canvas Tkinter (pas de flou natif ni d'alpha par widget) ; le rendu est vérifié par captures et tests de fumée sur ce poste Windows, sans test visuel automatisé multi-DPI. Le test de la fenêtre réelle confirme la barre de titre sombre (attribut DWM 20 = 1).

## DEC-048 - Interface desktop pywebview v2 et repli Tkinter

- **Date** : 2026-12-16
- **Décidé par** : Agent A, en appliquant la recommandation validée par l'utilisateur
- **Contexte** : les animations Canvas Tkinter restaient limitées (pas de flou réel, pas d'alpha par widget, ~30 i/s). L'utilisateur a demandé un rendu professionnel, propre et fluide ; `pywebview` 6.2.1 + WebView2 était déjà disponible sur le poste.
- **Décisions** :
  1. **Frontend web local sans CDN** dans `tools/webui/` (`index.html`, `styles.css`, `app.js`), partagé entre Miles Updates et Miles ISO Drop ; logo et polices système uniquement.
  2. **Backend Python inchangé** : `tools/miles_web_apps.py` enveloppe les fonctions métier existantes (`miles_updates_console.py`, `miles_iso_drop.py`), chiffre toujours les jetons par DPAPI et ne renvoie jamais un jeton à JavaScript. Les appels asynchrones publient des événements consommés par `poll()` ; le front interroge toutes les 120 ms.
  3. **Fenêtre** `frameless=True`, `easy_drag=True`, barre de titre personnalisée `.pywebview-drag-region`, boutons réduire/agrandir/fermer via l'API locale ; `min_size=(1020, 700)`.
  4. **Repli** : si `pywebview` ou WebView2 échoue, `main()` revient automatiquement à l'interface Tkinter existante (`MILES_UI=tk` force ce repli). Le paquet autonome embarque `webui\`, `miles_web_apps.py` et `requirements-webui.txt` ; l'installateur tente `pip install pywebview==6.2.1` s'il manque.
  5. **Mouvement** : courbes `cubic-bezier(0.22, 1, 0.36, 1)`, durées 160–420 ms, respect de `prefers-reduced-motion`, toasts auto-masqués à 4,5 s, modale avec piège de focus et fermeture Échap.
- **Alternatives écartées** : rester uniquement sur Tkinter ; PySide6/Qt Quick (dépendance plus lourde) ; Flet (non installé, runtime plus gros) ; Electron/Tauri (surdimensionné pour deux fondateurs).
- **Conséquences / limites** : dépendance `pywebview` (Windows : pythonnet + WebView2) à installer sur le PC du collègue sinon repli Tkinter ; le glisser-déposer natif de fichiers n'est pas exposé par WebView2 (sélection via boîte de dialogue) ; rendu vérifié par Playwright/Chromium et pont pywebview réel sur ce poste.

## DEC-049 - Application unique aux deux fondateurs : glisser-déposer ISO/.raucb et approbation ISO

- **Date** : 2026-12-16
- **Décidé par** : Agent A, à la demande utilisateur (revue des fonctions, glisser la nouvelle ISO pour lancer la demande d’approbation au collègue, version identique pour les deux)
- **Contexte** : les deux outils séparés (Miles Updates pour `.raucb`, Miles ISO Drop pour `.iso`) et l’absence de glisser-déposer dans la v2 compliquaient l’usage. L’utilisateur veut une seule application identique pour les deux fondateurs où déposer une ISO suffit à lancer la demande d’approbation.
- **Décisions** :
  1. **Application unique** : `Miles Updates` (paquet `Miles Updates a donner` identique pour `DripMind` et `IopjklAd`, seul le jeton local DPAPI diffère) accepte désormais **ISO `.iso` ou bundle `.raucb`** dans l’onglet **Publier**.
  2. **Glisser-déposer réel** : pywebview/WebView2 enregistre un gestionnaire DOM `drop`/`dragover` (`_register_drop_handler` dans `miles_web_apps.py`) qui récupère le chemin complet (`pywebviewFullPath`) et le transmet à l’API locale. Le clic sur la zone ouvre aussi la boîte de dialogue (filtres `.iso`/`.raucb`/tous). Retour visuel `.dragging`.
  3. **ISO** : analyse `inspect_iso` (preseed, payload, version, A/B, RAUC, SHA-256), affichage des pastilles dans l’écran Publier, upload ISO + `.sha256` dans la release privée `isos`, puis déclenchement du workflow **`.github/workflows/publish-iso.yml`** (même environnement protégé `ota-production`, approbation de l’autre fondateur obligatoire) qui signe et publie `iso-latest.json` sur la release publique `updates`.
  4. **Bundle `.raucb`** : flux existant inchangé (release privée `bundles`, workflow `publish-ab-update.yml`, mise à jour automatique A/B des box).
  5. **Approbations unifiées** : `pending_approvals()` interroge les deux workflows et renvoie `workflow`/`kind`; l’onglet Approbations affiche un badge `ISO` ou `Bundle OTA` et la modale de confirmation adapte le texte. `miles_iso_drop.py` reste disponible comme outil autonome hérité.
- **Alternatives écartées** : convertir automatiquement une ISO en bundle OTA sur le PC (impossible de façon fiable sans rootfs Debian installé) ; conserver deux paquets distincts pour les fondateurs ; refuser les ISO dans Miles Updates.
- **Conséquences / limites** : le workflow `publish-iso.yml` doit être présent sur `main` avant la première demande (poussé avec ce lot) ; l’ISO validée est publiée en privé pour flash manuel, la mise à jour en ligne automatique des box reste portée par les bundles `.raucb` ; le repli Tkinter (si pywebview absent) ne gère que le bundle/historique.





## DEC-050 - Intro 3D studio, suivi persistant/Ranger et état réel de la box

- **Date** : 2026-12-16
- **Décidé par** : Agent A, à la demande utilisateur (refonte de l'animation d'ouverture en studio et suivi après envoi)
- **Décisions** :
  1. **Intro 3D** : vidéo H.264/AAC 1920x1080 60 i/s de 10 s dans `tools/webui/media/miles-intro.mp4`, jouée à chaque ouverture, passable avec Échap ou un clic, fenêtre non redimensionnable pendant l'intro (`intro_done()` débloque). Le studio est généré par `tools/intro_animation/build_intro.py` (Blender 5.3 EEVEE) : cyclorama, plantes, claustra, socle, faisceau lumineux continu et poussières ; couvercle aplati sans logo ; aura multicolore (anneau shader + lumières cyan/magenta/or) ; boîte et caméra animées ; passage médaillon -> tuile par fondu d'échelle puis courbe de Bézier jusqu'à la position exacte du logo de l'interface (221,78 / 123,04 px). Un seul logo dans l'interface (celui de la barre de titre est retiré).
  2. **Suivi / Ranger** : le suivi local est persisté dans `%LOCALAPPDATA%\MilesUpdates\tracking.json` (sans jeton) ; l'onglet **Suivi** n'apparaît que s'il y a une demande active et se révèle avec une animation au clic sur **Ranger** ; Ranger déplace la demande dans Suivi, réinitialise Publier et permet une nouvelle demande (envois successifs). À la réouverture, l'app ouvre Suivi et affiche l'avancement ; les changements survenus entre-temps déclenchent une notification Windows best effort (PowerShell/WinRT) et un toast, sans processus résident en arrière-plan.
  3. **Option 2 (état réel box)** : le Companion expose `GET /api/companion/ab-status` en lecture seule (contrôleur A/B via socket Unix), protégé par l'en-tête `X-Miles-Box-Token` comparé à `/etc/miles-ab-update/status.token` ou par session Companion. L'app stocke l'URL et le jeton box chiffré DPAPI dans les Réglages ; sans configuration, le suivi affiche les étapes GitHub et l'estimation horaire.
  4. **Paquet** : `build_miles_updates_package.ps1` embarque désormais `miles_fast_upload.py`, `miles_tracking.py` et `webui/media/miles-intro.mp4` en plus des fichiers existants.
- **Alternatives écartées** : superposition d'un logo sur le couvercle STL d'origine ; animation non passable ; onglet Suivi permanent ; processus de fond pour les notifications ; jeton d'écriture sur la box.
- **Conséquences / limites** : notification Windows native best effort (le toast in-app reste garanti) ; le suivi réel de la box nécessite de créer le fichier jeton sur la box (accès SSH ou console) ; l'audio de l'intro dépend de la politique d'autoplay de WebView2 (repli muet puis passage automatique).


## DEC-051 - Animation studio réaliste v3, installateur robuste et clarification ISO vs OTA

- **Date** : 2026-12-16
- **Décidé par** : Agent A, à la demande utilisateur (rendu réaliste de l'intro, erreur installateur chez le collègue, clarification du flux ISO/bundle).
- **Décisions** :
  1. **Intro réaliste v3** : rendu EEVEE 1920x1080 60 i/s avec sol brillant à reflets, podium pierre/liseré laiton, plantes vernissées à feuilles détaillées, claustra bois procédural, boîte plastique biseautée avec micro-stries d'impression 3D et vitre fumée, médaillon métallique avec badge circulaire (`badge.png`), faisceau lumineux doux multi-couches + poussières, caméra Hermite avec micro-mouvements à l'épaule amortis avant la transition, rotation continue de la boîte (médaillon solidaire après emboîtement), bloom via compositor. Dernière image toujours calée sur le logo de l'interface.
  2. **Installateur** : `install-miles-updates.ps1` encapsule tous les appels Python de vérification dans `Invoke-PythonQuiet` (EAP `Continue` local, redirection `*> $null`) pour ne plus transformer un traceback `ModuleNotFoundError` de `import webview` en `NativeCommandError` bloquant sous PowerShell 5.1. pywebview est tenté via pip puis repli Tkinter.
  3. **Flux ISO vs OTA** : l'approbation d'une ISO publie uniquement `iso-latest.json` ; elle ne flashe jamais la box automatiquement. L'ISO se flashe manuellement (Rufus DD). Seul un bundle `.raucb` approuvé est installé en ligne par une box déjà provisionnée disposant de son jeton lecture seule.
- **Conséquences** : toute nouvelle version de l'application/installateur doit être redonnée au collègue sous forme du paquet `Miles Updates a donner.zip` mis à jour.


## DEC-052 - Retrait temporaire de l'intro vidéo (stabilité) et recherche préalable

- **Date** : 2026-12-16
- **Décidé par** : Agent A, à la demande utilisateur.
- **Décisions** : l'application ne charge plus aucune vidéo au lancement (WebView2 instable) ; le paquet fondateurs est reconstruit sans `webui/media` et avec une fenêtre redimensionnable normale. La future intro ne sera recréée qu'après une phase de recherche documentée (références photo de la boîte, rendu photoréaliste type caméra réelle, sound design) consignée dans `docs/design/INTRO_REALISTE_RECHERCHE.md`.
- **Conséquences** : le logiciel est utilisable immédiatement par les deux fondateurs ; les sources Blender restent disponibles mais désactivées.


## DEC-054 - Renommage Miles Update 1.0 (ex-ab9) et guide interactif avec assistant local

- **Date** : 2026-12-16
- **Décidé par** : Agent A, à la demande utilisateur.
- **Décisions** :
  1. **Nommage** : la prochaine grande version systeme s'appellera **Miles Update 1.0** (au lieu du nom de travail `ab9`). Elle doit contenir de grosses corrections et de nombreux ajouts pour donner vie au projet, au-dela de l'envoi de mises a jour. Elle ne sera construite qu'apres cadrage/validation ; **ab8** reste la base de reference si elle ne montre pas de bug (provisionnement, services, Companion, jeton box).
  2. **Guide** : ajout du dossier `guide/` dans le depot : page autonome (`index.html`) avec fiches par categories, recherche et **assistant local a barre de chat**. L'assistant est un petit moteur de recherche lexicale avec synonymes/intentions qui lit uniquement `knowledge.js`, sans appel reseau ni secret.
  3. **Intro video** : pas de nouvelle video tant que la documentation de recherche n'est pas terminee et integree (`docs/design/INTRO_REALISTE_RECHERCHE.md`), puis entrainement/maquette avant creation.
- **Consequences** : documentation utilisateur consultable hors ligne ; les prochaines livraisons systeme utiliseront le nom Miles Update 1.0 (ISO + bundle OTA).

## DEC-055 - Miles Update 1.0 (version systeme 1.2.0) : app 1.2.0, ISO ab9 et bundle OTA 1.2.0

- **Date** : 2026-12-19
- **Decide par** : Agent A, a la demande utilisateur (« fait le 4 »).
- **Decisions** :
  1. **Version** : `app/version.py` passe a `1.2.0` en meme temps que `miles-system-version` 1.2.0 ; l'ancien helper de mise a jour applicative ne peut plus proposer 1.1.3 par-dessus le systeme 1.2.0.
  2. **ISO ab9** : construite sous WSL avec le socle 1.2.0 (GRUB UEFI MILES prioritaire, cles persistantes, backend-box, jeton MILES auto), validee par installation QEMU complete, publiee dans la release privee `isos` puis soumise a l'approbation `ota-production` (`publish-iso.yml`).
  3. **Bundle OTA 1.2.0** : construit depuis le rootfs installe de la VM QEMU 1.2.0 (memes liens persistants), verifie par `rauc info` (signature, version 1.2.0, format verity) et manifeste signe, publie dans la release privee `bundles` puis soumis a l'approbation `ota-production` (`publish-ab-update.yml`). Aucun bundle n'est publie comme manifeste public avant l'approbation du second fondateur.
  4. **Miles Updates 3.5.0** : publie dans la release publique `updates` (zip + manifeste 3.5.0).
  5. **Avant OTA depuis ab8** : convertir `/etc/miles-ab-update` et `/etc/miles-update` en liens vers `/var/lib/miles-data/system/...` pour conserver le jeton GitHub et la configuration ; les installations neuves ab9 le font via `miles-ab-setup` 1.2.0.
- **Consequences / limites** : l'approbation d'une ISO ne flashe pas la box ; seul le bundle `.raucb` approuve est installe en ligne. Le declenchement des actions du Parc de box exige `control.token` sur la box (non cree dans cette tache). Test QEMU realise en BIOS ; `miles-ab-controller` demarre apres le marqueur `miles-ab-configured` (actif au reboot suivant).

## DEC-056 - Plus de zip de livraison systematique : mises a jour a distance, zip sur demande

- **Date** : 2026-12-19 (consigne utilisateur, appliquee le 2026-12-20)
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Arret des reconstructions systematiques** du paquet Bureau `Miles Updates a donner.zip` a chaque version : les applications deja installees (3.4.4+) se mettent a jour a distance via l'onglet Mise a jour et la release `updates`.
  2. **Suppression des zip locaux de livraison** : `Bureau\Miles Updates a donner.zip`, le dossier extrait `Bureau\Miles Updates a donner` et la copie locale de staging `releases/updates/MilesUpdatesApp.zip` ont ete supprimes. Les sources `tools/miles-updates-package/` et `tools/build_miles_updates_package.ps1` restent disponibles pour produire le zip uniquement sur demande (premiere installation ou depannage).
  3. **Asset distant conserve** : `MilesUpdatesApp.zip` et `miles-updates-app.json` restent publies dans la release `updates` : ce sont eux qui permettent l'auto-update a distance et ils ne doivent jamais etre supprimes.
- **Consequences** : plus de zip a renvoyer ni a reconstruire a chaque version ; un poste jamais installe (ou casse) necessite un zip fourni a la demande.

## DEC-057 - Message « Version deja a jour » (box + Companion + Miles Updates 3.5.1)

- **Date** : 2026-12-20
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Controleur A/B** : `validate_manifest` renvoie « version deja a jour » ; `check()` et `auto_once_locked()` traitent ce cas comme un succes (`last_result.outcome = up_to_date`, `available = null`, message « Version deja a jour (X.Y.Z). ») au lieu d'une erreur.
  2. **Companion** : `POST /api/companion/box/action` action `ota_check` renvoie 200 avec `ok: true` et le message « Version deja a jour (X.Y.Z). » ; repli compatible avec un controleur renvoyant l'ancien texte « aucune version plus recente ».
  3. **Miles Updates 3.5.1** : l'application lit le message renvoye par la box et affiche le toast « Box a jour » ; publiee dans la release `updates` (`MilesUpdatesApp.zip` 374 613 o, SHA-256 `902e7edb36fb3dda352348f51a3d6af981244098f0b024376cfd391db6d7c173`), sans zip de livraison sur le Bureau (DEC-056).
  4. **Box physique** : fichiers controleur et `server.py` mis a jour a chaud sur la box 1.2.0 et services redemarres ; `ota_check` verifie : HTTP 200, message « Version deja a jour (1.2.0). ».
- **Consequences** : une verification sur une box deja a jour n'est plus presentee comme une erreur.

## DEC-058 - Fenetre native Miles Updates 3.5.2, actualisation 35 s, slot A prioritaire et IA locale qwen2.5:3b

- **Date** : 2026-12-20
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Miles Updates 3.5.2** : fenetre Windows native (`frameless=False`, `easy_drag=False`, barre de titre native, plein ecran F11) pour etre detectee par Windows et permettre la selection souris ; actualisation silencieuse du parc de box toutes les 35 s sans ecraser les missions en cours ni le focus ; publiee dans `updates` (zip 375 160 o, SHA-256 `bb49998ee9a514f41881f388330ea3615e300156a368aa5e063a886fbf1363e5`).
  2. **Demarrage A/B fiable** : le probleme venait de `set root=(hd0,gptX)` avec noyaux symboliques ; `miles-ab-grub.cfg` est desormais un modele rendu par `miles-ab-setup` avec `search --no-floppy --fs-uuid --set=root <UUID>` et noms de noyaux explicites. Le slot A est prioritaire (`default=0`) ; slot B et Recovery A restent disponibles.
  3. **Slot A = 1.2.0** : le rootfs B (1.2.0 + correctifs + Ollama + modele) a ete clone vers A, puis la box a demarre sur A (verifie : version 1.2.0, slot A, services actifs, Internet, cle SSH stable, `ota_check` 200).
  4. **IA locale** : Ollama limite a 1 modele charge (`OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_KEEP_ALIVE=2m`) pour eviter l'OOM sur 6,7 Go. Modeles testes : qwen3:1.7b, qwen2.5:3b, llama3.2:3b, gemma3:4b, phi4-mini. Choix : **qwen2.5:3b** (bon francais, 8,8 tok/s, 1,9 Go, reponse MILES « Paris » en 17,8 s a chaud) ; autres modeles retires.
- **Consequences / limites** : le premier appel IA apres chargement est plus lent (~50 s avec le prompt systeme MILES) ; les appels suivants sont plus rapides. L'OTA future ecrira dans le slot inactif B ; le `grub.cfg` statique A-first devra etre mis a jour par le controleur/une etape de publication pour basculer sur B lors d'une prochaine version.

## DEC-059 - Assistant vocal Companion et flux de mise a jour minimal (3.5.3)

- **Date** : 2026-12-20
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Assistant vocal (site Companion)** : ajout dans `miles-companion-site` (commit `fd1df83`) d'un module `src/lib/voice.ts` et d'un bouton micro dans `Chat.tsx` : reconnaissance vocale navigateur (`SpeechRecognition`/`webkitSpeechRecognition`, fr-FR), envoi automatique de la transcription finale a MILES, lecture vocale des reponses (`speechSynthesis`, fr-FR, activation memorisee), bouton mute, etats accessibles (ecoute, refus micro, API indisponible). Aucune ressource distante ; le chat texte reste le repli. Build `dist/` copie dans `app/interface/companion/dist` (non suivi par Git dans le depot principal).
  2. **Mise a jour minimale** : poussee automatique (`_auto_push_update_to_boxes`) du bundle aux box configurees avec jeton de controle des que la demande suivie est `published`/`box_waiting` (donc apres approbation du second fondateur), sans action supplementaire ; installation sur slot inactif et redemarrage planifie 03h00.
  3. **Forcer la mise a jour** : nouvelle action `force_update` dans Miles Updates (bouton **Forcer MAJ** avec confirmation) : lance `ota_install`, attend l'apparition de `pending_reboot` via `ab-status`, puis envoie `reboot` pour basculer immediatement ; si deja a jour, affiche « Version deja a jour ».
  4. **Version 3.5.3** publiee dans `updates` (zip 376 457 o, SHA-256 `321c0aedf57d62e1a6d7f6a05edece9d42469fa46986d0e2d810bc0b4554e9cb`), application locale relancee (fenetre native detectee).
- **Consequences / limites** : la box etait injoignable lors de la copie du nouveau `dist/` ; l'interface vocale sera disponible sur la box des qu'elle sera de nouveau accessible (copie de `dist/` ou prochain bundle). Le bouton Forcer MAJ necessite un jeton de controle et une box en 1.2.0+. Premiere piste d'amelioration : detection de mot-cle/hands-free, memoire des conversations vocales, et notification push mobile.

## DEC-060 - Mise a jour rapide conditionnelle, mains libres vocal et parc multi-box (3.5.4)

- **Date** : 2026-12-20
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Mise a jour rapide conditionnelle** : apres l'approbation d'un bundle, `_auto_push_update_to_boxes` lance `ota_install` puis `_maybe_quick_reboot` attend jusqu'a 120 s (`AUTO_REBOOT_FAST_SECONDS`) l'apparition de `pending_reboot` ; si l'installation est prete dans ce delai la box redemarre immediatement (toast « Mise a jour rapide »), sinon le redemarrage reste planifie a 03h00 pour ne pas gener les utilisateurs.
  2. **Assistant vocal mains libres** : site Companion (`miles-companion-site` commit `4abde0b`) : bouton **Mains libres** memorise (`miles_voice_handsfree`), reecoute automatique apres chaque reponse, arret de la synthese quand l'utilisateur reparle, etat/erreurs accessibles. Build `dist/` recopie dans `app/interface/companion/dist` (tests Companion 32 OK).
  3. **Parc multi-box** : onglet Boxes de Miles Updates avec case par box, **Tout selectionner**, compteur de selection et actions groupees **Verifier / Installer / Forcer la selection** (confirmation pour les actions sensibles).
  4. **Miles Updates 3.5.4** publiee dans `updates` (zip 378 168 o, SHA-256 `1ded8b496b23f86c263df84f3d67b851e88d80e8089e2588e26037772bec5f30`), application locale relancee.
- **Consequences / limites** : le redemarrage rapide n'est declenche que si l'installation se termine en moins de 120 s ; au-dela, le creneau 03h00 est conserve. La box etait toujours injoignable : le nouveau `dist/` (vocal + mains libres) reste a copier sur la box au retour en ligne.

## DEC-061 - Tailscale pour l'acces distant securise, notifications de mises a jour et rollback A/B (3.5.5)

- **Date** : 2026-12-20
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Acces distant securise par Tailscale** : reseau prive WireGuard entre PC, telephone et box ; aucun port public, aucun Funnel. Script box `scripts/box_tailscale_setup.sh` (depot officiel Debian, cle d'authentification en saisie masquee ou fichier racine-only jamais en arguments, `tailscale up --hostname miles-box --ssh`, `tailscale serve --bg 8787` pour un HTTPS prive sur le tailnet, regles ufw limitees a `tailscale0`). Documentation `docs/installation/ACCES_DISTANT_TAILSCALE.md`. Installateur Windows officiel telecharge et verifie (signature valide Tailscale Inc.) : `tailscale-setup-1.106.6.exe` (1 105 992 o, SHA-256 `91D41E542CF8869F071E3C7CC6D4B932FC7003D32D23E61A092CFCDDEA047045`) dans `Downloads\Tailscale`. Installation Windows en attente d'elevation utilisateur ; deploiement box en attente de son retour en ligne.
  2. **Correction tunnel** : la route Companion `tunnel/set` transmet desormais le fournisseur (`cloudflare` ou `ngrok`) et accepte un jeton vide si un jeton est deja stocke ; helper tolerant aux imports Windows pour les tests.
  3. **Notifications de mises a jour** : Miles Updates envoie des notifications Windows natives (bulle NotifyIcon via ctypes, repli toast PowerShell) pour les approbations, les changements d'etat du suivi, les mises a jour du logiciel, les changements d'etat des box (version disponible, redemarrage en attente, mise a jour installee), les poussees et forcages de MAJ. Site Companion (`miles-companion-site` commit `ce54bf5`) : cloche d'activation des notifications PWA, notifications de missions terminees/echec et de mises a jour app/systeme, clic sur notification.
  4. **Rollback A/B** : verbe controleur `rollback` (verifie l'autre slot sain, `rauc status mark-active other`, redemarrage 5 s), actions Companion/Miles Updates et bouton « Revenir au slot precedent » ; `miles-ab-grub.cfg` retablit la selection dynamique par `grubenv` (`ORDER`, `*_TRY`) avec UUID + noyaux explicites ; `miles-ab-grub-refresh` regenere `grub.cfg` a chaud.
  5. **Miles Updates 3.5.5** publiee dans `updates` (zip 380 074 o, SHA-256 `6dce60a33e848106b6963d505a7e36f2f2d85913906c980e733bc3631e82496a`), application locale relancee.
- **Consequences / limites** : la box etait toujours injoignable ; Tailscale, le nouveau `dist/` et les correctifs controleur/GRUB seront deployes a son retour. Les notifications PWA fonctionnent lorsque la PWA/onglet est ouvert ou installe (pas de Web Push serveur app ferme). L'installation de Tailscale sur Windows necessite l'acceptation de l'elevation UAC par l'utilisateur.

## DEC-062 - Voix locale hors ligne (Vosk/Piper) et deploiement Tailscale

- **Date** : 2026-12-20
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Voix locale hors ligne** : moteur STT Vosk (`vosk==0.3.45`, modele `vosk-model-small-fr-0.22`) et TTS Piper (`piper-tts==1.9.2`, voix `fr_FR-siwis-medium`) installes dans la partition persistante `/var/lib/miles-data/system/voice` (venv + modeles), survivant aux OTA A/B. Script racine `scripts/box_voice_offline_setup.sh` (option `--smoke-test`).
  2. **Companion** : module `app/interface/companion/voice_local.py` + helper `app/voice/vosk_transcribe.py` ; routes authentifiees `GET /api/companion/voice/status`, `POST /api/companion/voice/transcribe` (WAV 16 kHz mono 16 bits, 15 s max, base64 JSON) et `POST /api/companion/voice/synthesize` (WAV base64). Aucun audio conserve ; audit `voice.transcribe`/`voice.synthesize`.
  3. **Site Companion** (`miles-companion-site` commit `7e051ea`) : `src/lib/voiceLocal.ts` (enregistrement WAV 16 kHz mono avec detection de silence, lecture WAV base64) et integration dans `Chat.tsx` : voix locale prioritaire si installee sur la box, repli automatique Web Speech API / speechSynthesis sinon. 18 tests site OK.
  4. **Tailscale** : box rejointe au tailnet `<compte-tailnet>` (`<tailnet>.ts.net`), nom `miles-box`, IP `<IP-TAILSCALE-BOX>`, SSH par cle verifie (empreinte `SHA256:3Hr6xwbOcU56icULFazS10yw31ip2UVEPQF7cNkCnGQ`) ; Miles Updates local configure avec `http://<IP-TAILSCALE-BOX>:8787` et `https://miles-box.<tailnet>.ts.net`. Scripts `scripts/box_apply_system_update.sh` (root) et `scripts/box_voice_offline_setup.sh` (root) copies dans `/opt/Milescorp/scripts` sur la box.
- **Consequences / limites** : l'installation root (controleur/GRUB/tailscale serve + voix hors ligne) attend la commande sudo sur la box ; les fichiers Companion/dist sont deja copies dans `/opt/Milescorp` (sauvegardes `backups/box-update-*`). Validation reelle micro/haut-parleur et du round-trip vocal sur la box a faire apres installation.

## DEC-063 - Audit materiel reel de la box et outils d'audit/preuves

- **Date** : 2026-12-20
- **Decide par** : Agent A, constat via SSH Tailscale.
- **Constats** :
  1. La box joignable via Tailscale (`miles-box`, `<IP-TAILSCALE-BOX>`) rapporte DMI `HP ProDesk 405 G4 Desktop Mini` (carte 8626, BIOS R24 02.09.00), CPU `AMD Athlon PRO 200GE w/ Radeon Vega Graphics` (2 cœurs / 4 threads), 6,7 Gio RAM, NVMe 119,2 Go (A/B 26,1 Go chacune, donnees 51,4 Go, swap 15,3 Go). Ce n'est pas le Lenovo ThinkCentre M75q Tiny annonce dans la checklist : ecart a confirmer avec l'utilisateur.
  2. Audio : capture `CyberTrack H6` USB (carte 0) + `CX20632 Analog` (carte 2) ; lecture HDMI 0/1/2 (carte 1) + `CX20632 Analog` (carte 2) ; aucun haut-parleur externe detecte. Video `/dev/video0` et `/dev/video1` presents.
  3. Scripts ajoutes : `scripts/box_hardware_audit.sh` (audit lecture seule, root optionnel pour dmidecode/SMART, execute sur la box dans `/tmp/hardware-audit.txt`) et `scripts/run_tests_evidence.py` (archive chaque sortie pytest dans `logs/tests/` avec date et commit).
- **Consequences** : la matrice `docs/CAPACITES_MILES.md` est mise a jour avec le materiel reellement observe ; l'audit root (barrettes RAM, SMART, temperatures) et les tests audio restent a executer.

## DEC-064 - Voix hors ligne installee et validee sur la box, mises a jour sans commandes root

- **Date** : 2026-12-20
- **Decide par** : Agent A.
- **Decisions / constats** :
  1. **Voix hors ligne sans root** : le venv et les modeles Vosk/Piper sont installes dans `/var/lib/miles-data/miles/voice` (partition persistante appartenant a `miles`), via `scripts/box_voice_offline_setup.sh` execute en simple utilisateur `miles` par SSH Tailscale. `voice_local.py` pointe par defaut sur ce dossier.
  2. **Validation reelle** : smoke test Piper -> Vosk OK (« bonjour je suis mille ») ; routes HTTP authentifiees validees depuis le PC via Tailscale (`GET /voice/status` → stt/tts true ; `POST /voice/synthesize` → WAV 22,05 kHz 75 820 octets ; `POST /voice/transcribe` → texte reconnu).
  3. **Script root box execute par le pote** : sauvegarde `box-update-20261220-203002`, `grubenv ORDER=A B`, `grub.cfg` regenere avec selection dynamique (`load_env` present), `grub-script-check` OK, controleur rollback installe, `miles-ab-controller`/`miles-companion`/`miles` actifs, socket present. Seul `tailscale serve` n'est pas actif : la fonctionnalite Serve n'est pas activee sur le tailnet (`https://login.tailscale.com/f/serve?node=nhgbUWVYw121CNTRL` a ouvrir dans la console Tailscale) ; l'acces HTTP via Tailscale reste chiffre par WireGuard.
  4. **Plus de commandes root pour l'application** : `/opt/Milescorp` appartient a `miles` (copie SSH directe), les redemarrages passent par le controleur (`restart_services` via `control.token`), la voix s'installe en utilisateur `miles`. Les correctifs systeme futurs seront publies par bundle OTA via Miles Updates.
- **Consequences / limites** : `https://miles-box.<tailnet>.ts.net` reste a activer (Serve/HTTPS Tailscale) ; test micro/haut-parleur reel et conversation vocale navigateur sur la box a faire ; ecart materiel HP ProDesk 405 G4 / Athlon PRO 200GE vs Lenovo M75q toujours a confirmer.

## DEC-065 - Forfaits IA, cles API chiffrees admin, identite MILES et camera

- **Date** : 2026-12-20
- **Decide par** : Agent A, reponses utilisateur (innovation forfaits + camera).
- **Decisions** :
  1. **Forfaits sur la box** : table `plans` (id, nom, prix, duree en jours, quota tokens/jour, fournisseurs, gratuit/actif), `subscriptions` (actif/en attente/expire) et `usage_daily` (tokens/messages par jour). Forfaits par defaut : `gratuit` (Groq, 10 000 tokens/j), `essentiel_30j` (Groq+Gemini, 100 000 tokens/j, 4,99 EUR/30 j), `pro_30j` (tous, 500 000 tokens/j, 9,99 EUR/30 j). Un utilisateur choisit un forfait : gratuit actif immediatement, payant `pending` jusqu'a activation admin.
  2. **Cles API admin chiffrees au repos** : coffre stdlib `app/config/keyvault.py` (`provider_keys.key` 0600 + `provider_keys.json` chiffre nonce/HMAC-SHA256) ; ajout/suppression via routes admin (`POST /admin/providers/key`, `/admin/providers/key/delete`) avec test de cle avant enregistrement (`test_credentials`), jamais de cle renvoyee ni journalisee. MILES construit le fournisseur a la demande avec la cle du coffre.
  3. **Identite MILES** : `app/core/identity.py` (prompt systeme unique MILES + remplacement des mentions fournisseurs/modeles par MILES). `POST /message` Companion verifie le forfait, le quota de tokens/jour (blocage clair 402/429), choisit un fournisseur autorise configure, appelle MILES avec `provider` + `identity: true` et enregistre l'usage.
  4. **Camera** : module `camera.py` + worker `camera_worker.py` (venv `/var/lib/miles-data/miles/camera` avec OpenCV 5.1 + imageio-ffmpeg, deja installe). Opt-in admin, detection de mouvement, clips MP4 + audio (arecord + mux ffmpeg), retention 3 jours modifiable (1-30), flux MJPEG live relaye apres session, telechargement des clips par tout compte connecte, aucun lien public. Routes `/camera/status`, `/camera/clips`, `/camera/live`, `/camera/clips/<id>/download`, `/camera/settings`, `/camera/clips/delete`.
  5. **Site Companion** (`miles-companion-site` commit `6ec341a`) : page `Forfaits & IA` (choix forfait, jauge quota, admin cles/plans/attribution) et page `Camera` (etat, direct, reglages admin, clips telechargeables), 18 tests site OK.
- **Consequences / limites** : test camera reel sur la box a faire (worker non demarre par defaut) ; les cles API doivent etre ajoutees par l'admin sur la box pour que les forfaits fonctionnent ; l'utilisateur doit choisir un forfait avant de converser.

## DEC-066 - Version 1.3.0, ISO ab10 et preparation automatique de la box

- **Date** : 2026-12-21
- **Decide par** : Agent A, a la demande utilisateur.
- **Decisions** :
  1. **Version systeme 1.3.0** (`miles-system-version`, `app/version.py`) : integre voix hors ligne, camera (OpenCV/ffmpeg), forfaits IA/cles chiffrees/identite MILES, rollback A/B, GRUB dynamique, notifications, Tailscale.
  2. **Preparation automatique** : `miles-prepare.sh` + `miles-prepare.service` + `miles-prepare.timer` (oneshot root idempotent, reessai toutes les 15 min tant que le marqueur de version est absent) : cree les dossiers persistants, installe le moteur camera (opencv-python-headless + imageio-ffmpeg) et la voix hors ligne (Vosk/Piper) si absents, installe Tailscale si possible, configure `tailscale set --operator=miles` + `tailscale serve --bg 8787` si connecte, verifie le Companion. Active par `miles-provision.sh` au premier boot.
  3. **Correctif de preparation** : `scripts/box_prepare_next_version.sh` (miles ou root) : verifie/installe voix + camera, redemarre les services via le controleur en mode miles, applique Tailscale operateur/serve en root ; copie dans `/opt/Milescorp/scripts` sur la box.
  4. **ISO ab10 1.3.0** construite sous WSL (`build-local.sh`, `MILES_ISO_DATE=20261221-ab10`) : `miles-debian13-autoinstall-20261221-ab10.iso`, 872 742 912 o, SHA-256 `9bc1b99ddb07297b2b49eba71c5d8d962c00193b04085c0980b51ed0cd8572b0` (2e build apres correction du marqueur `miles-prepare` : variable `MILES_VERSION` non ecrasee par os-release, demarrage du timer `enable --now`, `miles-system-version` en LF) ; payload verifie (version systeme/app 1.3.0, `miles-prepare.sh` present, `miles-prepare.timer` reference 4 fois dans `miles-provision.sh`). Installation QEMU non encore executee. Anciennes ISO ab6/ab7/ab8 supprimees de `releases/` pour liberer l'espace disque (C: etait plein) ; ab9 conservee.
- **Consequences / limites** : installation QEMU et bundle OTA 1.3.0 a produire ensuite ; la box etait momentanement injoignable via Tailscale au lancement du build (client PC en cours de demarrage).



## DEC-067 - Bundle OTA 1.3.0 construit et verifie

- **Date** : 2026-12-21
- **Decisions** :
  1. **Validation QEMU de l'ISO ab10** : installation complete en 1420 s, premier boot, SSH cle OK, provisionnement OK (2 echecs de tests mineurs dans la VM : modules outils absents du venv et empreinte dist), `miles-prepare` a installe la voix Vosk/Piper, le moteur camera et Tailscale, Companion `/healthz` version 1.3.0, slots A/B conformes. Limite : OpenCV 5.1 signale `Instruction non permise` dans QEMU TCG (CPU qemu64 sans certaines extensions) mais fonctionne sur la box reelle.
  2. **Bundle OTA 1.3.0** : construit depuis le rootfs installe de la VM (`rootfs-1.3.0.tar.gz`, 1 018 341 866 o), `miles-ab-1.3.0.raucb` 1 022 530 838 o, SHA-256 `ac168c2f31dbef5b0ee3ff330b4883a079e687c6f787a714ce3ad136b32df9f8`, signature verifiee `CN = MILES System Update Signing`, version 1.3.0, format verity ; copie dans `releases/updates/` avec `ab-latest.json` et `.sig`.
  3. **ISO ab10 corrigee** : reconstruction apres correction du bug de marqueur `miles-prepare` (version ecrasee par os-release) et du demarrage du timer ; SHA-256 final `9bc1b99ddb07297b2b49eba71c5d8d962c00193b04085c0980b51ed0cd8572b0`.
- **Reste** : publier ISO et bundle via Miles Updates (approbation second fondateur), puis installer sur la box quand elle sera en ligne.

## DEC-068 - Rapport MILES_API v0.2.0 (ami d'Adam) et adaptateur outils materiels

- **Date** : 2026-12-21
- **Decide par** : Agent A, apres transmission du compte rendu technique M01-M048 par le coequipier.
- **Constat sur la box `miles-box` (<IP-TAILSCALE-BOX>)** : le service `miles-api-m048.service` est **inactif**, les dossiers `/opt/miles-api-m048`, `/etc/miles-api-m048`, `/var/lib/miles-api-m048` sont **absents**, et `systemctl --failed` ne liste aucune unite en echec. Le rapport decrit donc une installation situee sur une autre machine/slot ou non encore deployee sur cette box : a clarifier avec le coequipier avant integration.
- **Points techniques retenus du rapport** : MILES_API v0.2.0 (FastAPI, SQLite, port local 18471) expose `/api/v1/sensors`, `/sensors/{id}`, `/sensors/{id}/last`, `/sensors/{id}/history`, `/sensors/availability`, `/sensors/telemetry`, `/sensors/connector/status`, `/sensors/connector/actuators` ; 475 controles logiciels, endurance 30 min (99,93 % acquisitions), capteurs VL53L3CX/PIR/bouton, actionneurs LED/IR ; limites : pas d'evenements courts, pas d'auth cryptographique ESP32, croissance SQLite ~732 Mio/mois, persistance A/B a organiser (`/opt` et `/var/lib/miles-api-m048` ne survivent pas a un changement de slot).
- **Adaptateur MILES** : nouveau module `app/tools/miles_hardware.py` + enregistrement dans `app/tools/builtin.py` de 7 outils lecture seule LOW (`hardware_status`, `list_sensors`, `read_distance`, `read_motion`, `read_button`, `actuator_status`, `sensor_history`) ; URL `MILES_HARDWARE_API_URL` par defaut `http://127.0.0.1:18471`, boucle locale strictement exigee, timeout 5 s, reponses JSON bornees, aucune commande d'actionneur exposee. Tests `test_miles_hardware_tools.py` + suite outils : 161 passed.
- **Consequences / limites** : l'adaptateur est pret cote MILES mais ne peut pas etre valide en reel tant que MILES_API n'est pas installee sur la box ; les actions physiques, la camera/microphone et l'architecture evenementielle restent a integrer.

## DEC-069 - Etat A/B verifie de la box, disparition de MILES_API et mission M048.2

- **Date** : 2026-12-21
- **Decide par** : Agent A, en reponse au compte rendu du coequipier (MILES_API v0.2.0 installee le 19/12/2026 a 16:42:17 UTC sur `miles` / <IP-LAN-BOX>).
- **Constat materiel** : meme PC (hostname `miles`, <IP-LAN-BOX>, Tailscale <IP-TAILSCALE-BOX>, HP ProDesk 405 G4, NVMe 119,2 Go, Debian 13, noyau 6.12.122+deb13-amd64). L'hypothese de changement d'environnement est **confirmee** : la box a ete reinstallee depuis l'ISO **ab9 1.2.0** le 19/12 vers 22:20-22:45 CET (logs installer 22:35, `miles-provision.log` 22:35:53->22:45:16, `wtmpdb` debut 22:35:24, `/etc/miles-system-version` = 1.2.0), soit ~4 h 40 apres l'installation de MILES_API (17:42 CET). Les repertoires rootfs `/opt/miles-api-m048`, `/etc/miles-api-m048`, `/var/lib/miles-api-m048` ont ete effaces ; `/var/lib/miles-data` (partition persistante) a ete conservee mais ne contenait pas MILES_API.
- **ISO installee** : ISO ab9 `miles-debian13-autoinstall-20261219-ab9.iso`, 873 791 488 o, SHA-256 `06e92cd4a9eb8fe3fa9c4117950fc63b93d21080840f920340f2a34d6493c1c5` (fichier ISO supprime de `releases/` pour liberer C:, empreinte conservee). L'ISO ab10 1.3.0 (`9bc1b99d...`) construite le 21/12 n'est PAS installee ; le bundle OTA 1.3.0 n'est pas publie/applique.
- **Slot actif** : slot **A** (`rootfs.0`, `/dev/nvme0n1p4`, PARTLABEL `MILES_ROOT_A`), cmdline `root=PARTLABEL=MILES_ROOT_A rauc.slot=A` ; `rauc status` : booted/activated rootfs.0 (A) good, rootfs.1 (B) inactive good ; grubenv EFI : `ORDER=A B`, `A_OK=1`, `A_TRY=0`, `B_OK=1`, `B_TRY=0`. Dernier demarrage : 21/12 14:13:23 CET (boot 0 journal 14:15:36, grubenv/central.raucs 14:15:29).
- **Historique A/B** : 19/12 22:35 CET installation ISO ab9 1.2.0 sur A ; 20/12 14:00:19 UTC (15:00:19 CET) bundle OTA 1.2.0 installe/active sur B (`central.raucs`, transaction `f7d63082-ee5e-46e9-8c6d-3fd0e682d6a1`, hash bundle `cb7003df...`) ; serie de redemarrages/tests A/B le 20/12 15:01-18:06 CET (dont `demarrage B valide` commit `65d7768`) ; 20/12 20:30 sauvegarde `system/backups/box-update-20261220-203002` et mise a jour controleur/GRUB dynamique (`box_apply_system_update.sh`) ; 21/12 00:30 arret, 21/12 14:13 redemarrage sur A. Aucun redemarrage, reinstalation ou bascule A/B par Agent A depuis (seulement copie d'outils dans `/opt/Milescorp` + `restart_services` via controleur le 21/12).
- **Partitions** : p1 487M vfat `MILES_EFI` -> `/boot/efi` ; p2 1M BIOS boot ; p3 15,3G swap (non active, UUID fstab obsolete `42fac5ad...` != UUID actuel `71dd7ae8...`, anomalie a corriger) ; p4 26,1G ext4 `MILES_ROOT_A` -> `/` ; p5 26,1G ext4 `MILES_ROOT_B` (inactif) ; p6 51,4G ext4 `MILES_DATA` -> `/var/lib/miles-data` (`defaults,noatime`). `/opt/Milescorp` est sur le rootfs (slot), avec symlinks `data` et `.env` vers `/var/lib/miles-data/miles/`.
- **Donnees persistantes** : `/var/lib/miles-data/system/` (root:root 0755) pour config/etat systeme ; `miles/` (miles:miles 0750) pour Companion/voix/camera ; `miles-tunnel/` (root:miles-tunnel 0750) ; `rauc/` (root:root 0755) ; `updates/` (0700 root:miles-update). Symlinks `/etc/miles-update`, `/etc/miles-ab-update`, `/etc/miles-tunnel` vers la partition persistante.
- **Permissions `system/`** : `miles-ab-configured` 0600 root:root ; `miles-provision.done` 0644 root:root ; `miles-update/` 0750 root:miles-update (config.json/update.pub 0644) ; `miles-ab-update/` 0755 root:root (config.json 0644, status.token/control.token 0640 root:miles, github.token 0600 root:root) ; `ssh/` 0755 (cles privees 0600, publiques 0644) ; `backups/` 0755, sauvegarde 0700.
- **Mecanisme A/B** : unites systemd dans le rootfs `/etc/systemd/system` de chaque slot (donc par slot) ; `miles-ab-health.service` (enabled) attend <=180 s `/var/lib/miles-data` + `miles.service` + `miles-companion.service`, fait `rauc status mark-good booted` et reecrit grubenv `ORDER=<slot> <autre>`, `*_OK=1`, `*_TRY=0` ; en echec `mark-bad` + reboot. `miles-provision.service` ne tourne qu'une fois (marqueur persistant). `miles-ab-controller.service` + `miles-ab-auto.timer` (01/07/13/19h) gerent OTA/rollback/restart_services. Aucun mecanisme generique ne restaure des unites systemd tierces apres bascule A/B.
- **Convention proposee pour M048.2 (MILES_API)** : code et unite systemd embarques dans l'ISO/bundle de chaque slot (recommande) ou, a defaut, unites stockees dans `/var/lib/miles-data/system/miles-api-m048/units/` + oneshot root idempotent au boot (`daemon-reload`, `enable --now`) ; config/secret dans `/var/lib/miles-data/system/miles-api-m048/` (dir 0750 root:<groupe>, `private.env` 0600/0640) ; donnees SQLite dans `/var/lib/miles-data/miles-api-m048/` (0700 compte de service, base 0600) ; service non privilegie, `ProtectSystem=strict`, `ReadWritePaths` limite, ecoute 127.0.0.1:18471 uniquement. Ne pas modifier ISO/A/B sans coordination prealable.
- **Caveat slot B** : le slot B contient le bundle OTA 1.2.0 du 20/12 15:00 CET ; il n'a pas les ajouts locaux posterieurs du slot A (voix/camera/forfaits/identite, adaptateur outils). Une bascule A->B maintenant ferait tourner le code 1.2.0 d'origine avec la partition de donnees actuelle. Le commit coéquipier `aa11ccba161188a4aac58632a3341cc2486caf81` (branche `feature/miles-api-v0.2.0-sensors`) n'est pas present dans le depot Milescorp (`git cat-file` echoue) : code a fournir pour l'integration.

## DEC-070 - Acces a la branche Miles-API, analyse de compatibilite ISO 1.3.0 et conventions M048.2

- **Date** : 2026-12-21
- **Decide par** : Agent A, en reponse au message du coéquipier (branche `Miles-API` du depot `Miles-corp/Milescorp`).
- **Acces confirme (lecture seule, aucun merge)** : `git ls-remote origin refs/heads/Miles-API` = `aa11ccba161188a4aac58632a3341cc2486caf81` ; commit `origin/Miles-API` = `aa11ccba161188a4aac58632a3341cc2486caf81` ; arbre = `c9ca73c983ca9e8c40307767d4688c219c032b0a` ; commit `8fe0653b96df385b046f419bd0577076cbd74ea4` present. `merge-base main origin/Miles-API` = `5e889b070af499cba857c9f4428405048198969d`. La branche ajoute 124 fichiers depuis cette base ; main a change 249 fichiers depuis ; seul recouvrement : `docs/coordination/STATUS.md` (aucun conflit de code). Depuis `8fe0653`, seul ajout cote API : `deploy/m048/miles-api-m048.service.in` (le reste = docs/preuves). Aucun checkout/merge dans main.
- **ALERTE SECURITE** : `MILES_WIFI_TEST/wifi_config.h` est present dans l'arbre de la branche (ajoute par `c9f232f`, 2026-12-07) et contient de vrais identifiants Wi-Fi (SSID + mot de passe) en clair ; `.gitignore` ne l'exclut pas. Action requise : rotation immediate du mot de passe Wi-Fi, retrait du fichier de la branche + regle d'exclusion, et decision coordonnee sur la purge d'historique (pas de force-push ni reecriture sans accord). Ne jamais embarquer `MILES_WIFI_TEST/` dans l'ISO ou un paquet. Egalement a retirer/ne pas embarquer : `MILES_API/data/miles.db` (base d'exemple suivie, 57 Kio, user_version 0, 497 system_events) et l'IP privee par defaut `<IP-PRIVEE-EXEMPLE>` dans `MILES_API/app/config.py` et `.env.example`.
- **Compatibilite ISO 1.3.0** : Debian 13 trixie x86_64, Python 3.13.5, SQLite 3.46.1, systemd 257.13, cgroup v2, `python3-venv`/`python3-pip-whl` et `systemd-sysusers` presents. ISO ab10 1.3.0 construite et validee QEMU, non installee/non publiee. Code API qualifie 475/475 sur Debian 13 Python 3.13.5 (M048). Dependances epinglees : fastapi 0.149.0, uvicorn 0.34.3, httpx 0.28.1, pydantic 2.14.4, pydantic-settings 2.15.0 ; commentaire `requirements.txt` obsolete (Python 3.14.7 / Debian pending). Contrainte build : payload `miles-source.tar.gz` limitee a 40 Mo par `build-iso.sh` ; livrer paquet API separe (app + lock + wheels cp313 manylinux x86_64, aucun sdist) ; creer le venv sur Debian 13 (pas WSL) ; installer avant `miles-ab-setup` dans `miles-provision.sh` pour que le clone A->B herite de l'API ; bundle OTA reconstruit depuis rootfs installe.
- **Incompatibilites / corrections M048.2-A** : (1) `app/services/database.py` `_get_connection()` fait `os.makedirs(directory, exist_ok=True)` -> creerait un repertoire de substitution sur le rootfs si MILES_DATA n'est pas monte ; refuser si parent absent/mount absent. (2) `app/main.py` lifespan attrape l'echec d'init DB et continue -> doit echouer/lever pour arreter le service. (3) `migrate_0.2.0.py` meme `makedirs` + chemin relatif par defaut -> exiger chemin explicite et refuser dossier absent. (4) Modele d'unite : `DynamicUser=yes` + `StateDirectory=miles-api-m048` + anciens chemins `/etc/miles-api-m048/private.env` et `/var/lib/miles-api-m048/*` a remplacer par `User=miles-api`, `Group=miles-api`, `EnvironmentFile=/var/lib/miles-data/system/miles-api-m048/private.env`, `MILES_DATABASE_PATH=/var/lib/miles-data/miles-api-m048/qualification.db`, `MILES_LOG_PATH=/var/lib/miles-data/miles-api-m048/api.log`, `ReadWritePaths=/var/lib/miles-data/miles-api-m048`, `ConditionPathIsMountPoint=/var/lib/miles-data`, `RequiresMountsFor=/var/lib/miles-data`, sans `StateDirectory`. (5) Filtre reseau : `IPAddressDeny=any` + `IPAddressAllow=localhost` bloque l'ESP32 ; le systeme generera un drop-in `/run/systemd/system/miles-api-m048.service.d/20-network.conf` au boot a partir de `ESP32_HOST` de `private.env` (validation IPv4, ajout `<ip>/32`), sans IP privee dans l'ISO/le depot ; `RestrictAddressFamilies=AF_INET AF_UNIX`; `ESP32_HOST` + `MILES_ESP32_DEVICE_ID` obligatoires dans `private.env` (0600 root:root) quand le connecteur est actif. (6) `api.log` dans les donnees : retention/rotation a prevoir (M049.1) ou journal systemd. (7) Schema SQLite : `SCHEMA_VERSION=2`, connecteur -> v3, refus >3 (bon) ; rollback entre deux slots 0.2.0 compatible ; futures migrations additives/compatibles arriere ou sauvegarde+restauration documentee ; le demarrage doit echouer proprement si schema superieur. (8) Layout : `/opt/miles-api-m048/app/` doit contenir le contenu de `MILES_API/app/` (paquet `app` : `__init__.py`, `main.py`, ...), pas `app/app` ; venv isole sans site-packages systeme ; code et venv root:root non modifiables par le service.
- **UID/GID** : `miles` = 1000:1000 ; comptes systeme Debian 101-999 ; sur la box les comptes MILES ont ete alloues dynamiquement (miles-tunnel UID 999/GID 988, miles-update GID 986, miles-wifi GID 989 ; ollama 985/997 ; systemd 987-991, 998, 999). Convention proposee : reserver des IDs statiques pour les comptes de service MILES, en zone basse 900-949 (sous la zone d'allocation dynamique descendante de `useradd --system`). Pour `miles-api` : **UID 950 / GID 950** (libres sur la box), declares dans `/usr/lib/sysusers.d/miles-api.conf` (`g miles-api 950` ; `u miles-api 950:950 "MILES API" /var/lib/miles-data/miles-api-m048 /usr/sbin/nologin`), sans sudo ni groupe supplementaire, mot de passe verrouille, memes IDs sur les deux slots ; donnees `0700 miles-api:miles-api` (base 0600), config `0700 root:root` + `private.env` 0600 root:root, unite 0644 root:root. Verifier l'absence de collision 950 sur l'image Debian 13 propre avant build.
- **Procedure M048.2** : A (coéquipier) = paquet `app/` + `requirements.lock` avec hashes + wheels cp313 manylinux x86_64 + modele d'unite adapte + `private.env.example` sans valeur privee + SHA256SUMS + corrections ci-dessus ; B (Agent A) = integration ISO ab11/1.3.x + bundle OTA, `sysusers.d`, prepare oneshot (dirs/permissions/drop-in reseau), installation avant clone A->B, reconstruction ISO + validation QEMU ; C (commun) = qualification avant/apres redemarrage et apres bascule A/B controlee (persistance config/SQLite, integrite, zero doublon, schema, rollback, montage MILES_DATA, deux slots, permissions/protections, non-regression services MILES) puis M048.3 (7 outils via HTTP uniquement). Restrictions respectees : aucune reinstallation, aucun redemarrage, aucune bascule A/B, aucune publication ISO, aucune modification firmware, aucun merge dans main ; anomalie UUID swap traitee separement.

## DEC-071 - Convention definitive UID/GID MILES et prise en compte de M048.2-S

- **Date** : 2026-12-21
- **Decide par** : Agent A, en reponse a la confirmation du coéquipier (M048.2-S, corrections applicatives, dependances, qualification).
- **Convention UID/GID formalisee** (`docs/installation/UID_GID_RESERVATIONS.md`) : `miles` = 1000:1000 ; comptes systeme Debian 101-899 ; **plage statique MILES 900-979** (reservation explicite + `sysusers.d` numerique uniquement) ; 980-999 laisses aux allocations dynamiques (Debian/paquets/`useradd --system`) ; `miles-api` = **UID 950 / GID 950** (provisoire confirme, dans la plage 900-979), shell `/usr/sbin/nologin`, sans sudo ni groupe supplementaire, donnees `0700 miles-api:miles-api`, config root 0700 + private.env 0600, code/venv root:root. Verification d'absence de collision 950 avant build ISO (echec du build si occupe, puis nouveau couple libre documente + DEC). Comptes MILES historiques dynamiques constates (miles-update GID 986, miles-wifi GID 989, miles-tunnel UID 999/GID 988) hors plage reservee ; dette documentee a statifier ulterieurement (hors M048.2).
- **M048.2-S** : mission de securisation des depots ajoutee avant M048.2-A (rotation Wi-Fi, retrait `MILES_WIFI_TEST/wifi_config.h` et `MILES_API/data/miles.db` du suivi Git, `.gitignore`, suppression des valeurs reseau par defaut, audit des fichiers/branches, pas de reecriture unilaterale). Aucune integration de la branche actuelle dans l'ISO tant que M048.2-S et M048.2-A ne sont pas terminees.
- **Qualification** : 475 tests existants = reference de non-regression ; tests supplementaires pour securite/persistance ; verification explicite des cas partition persistante absente, configuration invalide, schema SQLite incompatible (en plus de la matrice A/B de DEC-070).
- **Restrictions** : aucune reinstallation, aucun redemarrage, aucune bascule A/B, aucune publication ISO, aucune modification firmware, aucun merge dans main. Anomalie UUID swap traitee separement.

## DEC-072 - M048.2-S recue (PARTIAL) et assainissement des references reseau dans docs/coordination

- **Date** : 2026-12-21
- **Decide par** : Agent A, apres transmission du bilan M048.2-S du coéquipier.
- **M048.2-S** : verdict PARTIAL confirme par audit documentaire independant via GitHub ; SHA final verifie `f515b2bfcc7f4a34f8d437a389c5025d926a68e2` ; ancien mot de passe Wi-Fi revoque ; `MILES_WIFI_TEST/wifi_config.h` et `MILES_API/data/miles.db` absents de l'arbre actuel de `Miles-API` ; parametres reseau personnalises par defaut retires ; 77 controles cibles documentes reussis ; audit initial 28 branches / 2 266 objets Git. Risques historiques (objets Git anciens) suivis separement, sans reecriture unilaterale. Aucune modification ISO / PC MILES / firmware.
- **Assainissement cote main** : les references reseau personnalisees (IP LAN/Tailscale, email/tailnet, domaine ngrok, IP privee d'exemple) ont ete remplacees par des marqueurs neutres dans `DECISIONS.md`, `MESSAGES.md`, `STATUS.md`, `TASKS.md`. Des references privees subsistent hors coordination (docs, guide, tests, outils) : audit separe a prevoir, sans modification de code maintenant.
- **Suite** : M048.2-A en cours cote coéquipier (paquet `app/`, `wheels/`, `requirements.lock` avec hashes, modele d'unite, `private.env.example`, `SHA256SUMS`, `MANIFEST.json`, `README.md`). Aucune integration ISO, reinstallation, bascule A/B ou publication avant validation des livrables M048.2-S et M048.2-A.

## DEC-073 - Plan securite Porte unique + trois cockpits et socle prototype

- **Date** : 2026-12-21
- **Decide par** : Agent A, a la demande de l'utilisateur (plan structure pour la reprise securite, en attendant M048.2-A).
- **Plan directeur** : `docs/specs/SECURITY_COCKPITS_V1.md` — une seule porte publique (SAS) difficile a franchir, sans secret et sans sortie reseau nouvelle ; trois cockpits en arriere : C1 identification/anti-bot (T1), C2 controle admin + secret aleatoire (T2), C3 politique deny-by-default + circulation des donnees (CAP) ; flux strictement progressif sans retour ni saut d'etape ; services internes en boucle locale/Unix uniquement ; comptes statiques dedies dans la plage 900-979 (candidats 951-954, reservation ulterieure apres verification) ; secrets et audit sur `/var/lib/miles-data/system/miles-security/` ; aucune integration ISO/box/firmware/site sans accord explicite.
- **Socle prototype** : `app/security/cockpits.py` (stdlib uniquement, non deploye, non branche) : secret admin aleatoire >= 256 bits + scrypt, pare-feu anti-bot (rate-limit + preuve de travail a usage unique), tickets signes par etage T1/T2/CAP avec audience/etape/expiration/anti-rejeu, politique C3 deny-by-default, porte sans cle, chaine d'audit infalsifiable. Tests `tests/test_security_cockpits.py` : **14 passed** (aucun secret reel).
- **Phases** : S0 plan + socle (fait) ; S1 POC isole en VM/QEMU ; S2 integration systemd/sysusers/nftables/ISO/bundle apres M048.2-B/C ; S3 qualification securite + A/B ; S4 deploiement box + site. Suite bundle/ISO/site detaillee dans le plan.
- **Restrictions** : aucune modification box/ISO/bundle/firmware/site maintenant ; attente du paquet M048.2-A du coéquipier ; l'execution de S1-S4 attend le feu vert de l'utilisateur.

## DEC-074 - M048.2-A recue (PASS hors ligne), verification GitHub et cadrage M048.2-B

- **Date** : 2026-12-21
- **Decide par** : Agent A, apres livraison M048.2-A du coéquipier.
- **Verification GitHub (lecture seule)** : branche `Miles-API` HEAD `9d7e6b4ff2a9a2db473fbe437772a65975a959e0`, arbre `95b0573cbbacb4ba4ecfffa40a159e06369fb027` ; commit source `83227fc5f95b2649c38f861363c74b68c20c251b` present ; docs `MILES_M048_2_A_QUALIFICATION_REPORT.md`, `MILES_M048_2_A_EVIDENCE.md`, `MILES_M048_2_A_INTEGRATION.md`, `docs/coordination/M048-2-A.md`, `deploy/m048/` lus ; 503/503 verifications hors ligne (Debian 13 amd64, Python 3.13.5, SQLite 3.46.1), 19 wheels verrouillees, installation hors ligne, 53 fichiers, archive 3 915 126 octets SHA-256 `efb9c94e020aecf93e73b4c16cfb3e1533ea8f711ca1c1b1ba786480ac574280` (conforme au rapport). Code corrige : `production.py` obligatoire, `storage.py` (UID/GID 950:950, montage distinct, modes, base 0600), echec explicite si SQLite echoue, plus de repli rootfs en production, `MILES_WIFI_TEST/wifi_config.h` et `MILES_API/data/miles.db` absents de l'arbre courant.
- **Reception du paquet** : archive conservee hors Git. Modalites confirmees : remise directe sur support chiffre (ou depot dans la release privee `Miles-corp/miles-iso-private`), verification du SHA-256 et de la taille avant extraction, extraction dans dossier vide root-only (umask 077), controle `SHA256SUMS`/`MANIFEST.json`/53 fichiers/aucun secret, installation hors ligne reproduite en Debian 13 QEMU/conteneur isole avant integration. Aucune execution sur la box physique.
- **Perimetre M048.2-B** : integration dans une nouvelle ISO/bundle (QEMU uniquement) : verification collision 950:950 sur image propre + `sysusers.d` avant clone A->B ; code `/opt/miles-api-m048/app` + venv `/opt/miles-api-m048/venv` root:root non modifiables ; unite `miles-api-m048.service` (User/Group miles-api, EnvironmentFile `/var/lib/miles-data/system/miles-api-m048/private.env` 0600 root:root, ConditionPathIsMountPoint + RequiresMountsFor, ReadWritePaths, quotas, IPAddressAllow localhost + drop-in `/run` genere depuis `ESP32_HOST` valide en /32) ; oneshot root idempotent de preparation (identite reelle du volume MILES_DATA, dossiers 0700/0600, validation config, drop-in reseau, daemon-reload) ; distinction condition systemd non satisfaite / dependance en echec / echec applicatif ; verification demarrage reel + HTTP 18471 en QEMU ; bundle RAUC signe verifie. Aucune modification du PC MILES, aucun redemarrage, aucune bascule A/B, aucune publication. M048.2-C reste la qualification physique (reboot, persistance reelle, bascule A/B, rollback). Anomalie UUID swap traitee separement.

## DEC-075 - M048.2-B : ISO ab12 et bundle 1.3.1 vérifiés, défauts de bascule A/B à corriger

- **Date** : 2026-12-22
- **Décidé par** : Agent A, qualification QEMU uniquement.
- **Artefacts** : ISO ab12 `3f112d99...` ; rootfs `e93fb777...` ; bundle 1.3.1 `402c5551...` (signature RAUC vérifiée, copié dans `releases/updates/`).
- **Acquis** : installation ab12 OK, MILES_API 0.2.0 active (HTTP 200), persistance SQLite (v3, integrity ok, marqueur conservé), 7 outils testés, régénération `grub.cfg` après `rauc install` confirmée (UUID_B changé).
- **Défauts** : (1) le contrôleur `apply()` n'activait pas le slot cible (`rauc status mark-active other` ajouté au dépôt + test, 43 passed) ; (2) le GRUB BIOS de la VM ne suit pas `ORDER=B A` malgré `load_env`/chemins explicites, donc A→B→A et rollback restent à valider. Bundle à reconstruire après correction GRUB + contrôleur.
- **Conséquences** : M048.2-B reste IN_PROGRESS ; aucune publication, aucune intervention physique ; rapport `docs/reports/M048_2_B_AGENT_A.md`.


## DEC-076 - M048.2-B : artefacts corrigés (bundle 1.3.1 + ISO ab13) et programme de reprise Tailscale

- **Date** : 2026-12-23
- **Décidé par** : Agent A, à la demande de l'utilisateur (reprise du système MILES pour la prochaine mise à jour).
- **Constats** : la cause réelle du retour sur A était le tar rootfs excluant les points de montage (`./dev ./proc ./sys ./run ./tmp ./mnt ./media`) ; le contrôleur n'appelait pas `rauc status mark-active other` ; le modèle GRUB utilisait un `load_env`/`save_env` implicite. Le tunnel Tailscale est actuellement `NoState` (box injoignable).
- **Artefacts corrigés** : bundle `releases/updates/miles-ab-1.3.1.raucb` 1 036 477 702 o SHA-256 `9941b727aa74580728ec27a4ad8aeb8b2d7e6f6c245e2e747afa1e314a6619f0` (signature RAUC et manifeste vérifiés, rootfs `b97ba637...`, `validate_rootfs_tar` OK) ; ISO ab13 `releases/miles-debian13-autoinstall-20261223-ab13.iso` 876 937 216 o SHA-256 `c2f4a750ef95aa8cd4a2a423686e720c9b12fb5ddac447fb55817a79c4f5365b` (payload vérifiée : contrôleur + GRUB durci + version 1.3.1 + MILES_API). Anciens ab12 et `402c5551...` retirés de `releases/`.
- **Programme** : `docs/reports/PROGRAMME_MAJ_SYSTEME_MILES_TAILSCALE.md` — phase 0 lecture seule quand Tailscale revient, phase 1 validation QEMU complète obligatoire, phase 2 publication via Miles Updates avec approbation du second fondateur, phase 3 mise à jour de la box avec sauvegarde/rollback/qualification, phase 4 envoi des artefacts si le tunnel reste indisponible.
- **Restrictions maintenues** : aucune modification du PC MILES physique, aucun redémarrage/bascule réelle, aucune publication, aucun changement firmware sans validation QEMU et approbation ; la box ne doit pas installer un bundle 1.3.1 si elle est déjà en 1.3.1 (version strictement supérieure requise).
- **Adresses d'envoi** : dépôt privé `Miles-corp/miles-iso-private` releases `bundles` (bundle) et `isos` (ISO) via Miles Updates ; publication publique seulement après approbation (`ota-production`).

## DEC-077 - Miles Updates 3.5.6 : lanceur robuste, installation stable et diagnostic de lancement

- **Date** : 2026-12-23
- **Décidé par** : Agent A, à la demande de l'utilisateur (le raccourci Bureau ne lançait plus Miles Updates chez le second fondateur, PC AMD, plusieurs bugs applicatifs).
- **Décisions** :
  1. **Lanceur** : `tools/miles_launcher.py` est appelé par `pythonw.exe` depuis le raccourci Bureau ; toute erreur de démarrage est écrite dans `%LOCALAPPDATA%\MilesUpdates\launch.log` et affichée dans une boîte de dialogue au lieu de disparaître sans console. Option `--tk` / mode secours Tkinter.
  2. **Installation stable** : `tools/install-miles-updates.ps1` détecte un Python 3.10+ avec Tkinter (PATH, lanceur `py`, AppData, Program Files, `C:\Python3*`), installe pywebview si besoin, copie l'application dans `%LOCALAPPDATA%\MilesUpdates\app` et y écrit `python-path.txt` ; le raccourci reste valide même si le zip ou le dossier de téléchargement est déplacé.
  3. **WebView2** : rendu logiciel par défaut (`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--disable-gpu`, sans écraser un réglage utilisateur) pour éviter les fenêtres noires sur certains pilotes AMD/Intel ; repli Tkinter conservé. L'auto-mise à jour relance via `miles_launcher.py` si présent dans le paquet.
  4. **Diagnostic** : `Diagnostic Miles Updates.cmd` vérifie Python/Tkinter/webview, affiche `launch.log`, puis propose lancement normal ou mode secours Tkinter.
  5. **Paquet** : `C:\Users\StanC\Desktop\Miles Updates a donner.zip` (383 467 o, SHA-256 `6560d84f916dd0189ee4b11cd5fe0779f22fba8cca7783ecb233c947afdebff5`) prêt pour WeTransfer ; ne contient aucun jeton.
  6. **Publication auto-update** : `MilesUpdatesApp.zip` (383 467 o, SHA-256 `6560d84f916dd0189ee4b11cd5fe0779f22fba8cca7783ecb233c947afdebff5`) et `miles-updates-app.json` version 3.5.6 (518 o, SHA-256 `fff7debcff84b25942c71af223341f302ccd07cdd0395f15b9c385f64f473614`) publiés dans la release publique `updates` ; téléchargements publics vérifiés.
- **Vérifications** : 59 tests ciblés OK, `py_compile` OK, syntaxe PowerShell OK, installation réelle testée puis raccourci d'origine restauré, lanceur `--version` OK, diagnostic OK, téléchargements publics zip + manifeste vérifiés (tailles et SHA-256 conformes). Limite : le comportement WebView2 matériel sur le PC AMD du second fondateur reste à confirmer par retour de son `launch.log`.

## DEC-078 - Modèles locaux : granite4.2:8b pour Nexus et cible granite4.2:3b pour la box

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande de l'utilisateur (remplacer les modèles locaux par les meilleurs modèles de même taille).
- **Constat / recherche** : vérification de la bibliothèque Ollama le 2026-12-24. L'ancien modèle Nexus `qwen2.5:7b` (~4,7–5,1 Go) est remplacé par **`granite4.2:8b`** (8,79B, Q4_K_M 5,3 Go, 128k contexte, français, tools/thinking, Apache 2.0), de taille comparable et compatible avec la mémoire limitée du lab. Pour la box (validée avec `qwen2.5:3b`, 1,9 Go), la cible est **`granite4.2:3b`** (3B, Q4_K_M 2,2 Go, 128k contexte, français, tools/thinking, Apache 2.0), de même classe de taille.
- **Décisions** :
  1. Nexus : `workspaces/opencode.json` passe à `ollama/granite4.2:8b` (contexte 32768, sortie 8192) ; `qwen2.5:7b` reste déclaré comme secours. `AI-HELPER.py`, `BENCH-MODELES.py` et la documentation Nexus sont alignés.
  2. Box MILES : cible `granite4.2:3b` pour la prochaine mise à jour/qualification ; **aucune installation sur la box physique pour l'instant** (box hors ligne / tunnel Tailscale indisponible). Les validations historiques avec `qwen2.5:3b` restent vraies et ne sont pas réécrites.
  3. La vidéo courte transmise par l'utilisateur (YouTube `gn1br7rLEXc`, « Cette IA fait tourner des modèles géants sur ton PC… GRATUITEMENT ! ») porte sur l'exécution locale de gros modèles ; aucun modèle précis n'en est tiré comme prérequis Nexus/box.
- **Conséquences / limites** : le modèle `granite4.2:8b` doit être téléchargé dans Ollama (`ollama pull granite4.2:8b`) avant usage ; la box devra télécharger `granite4.2:3b` et être re-qualifiée (latence, mémoire, réponses MILES) lors de la reprise Tailscale. Si la mémoire du lab s'avère insuffisante, repli documenté sur `qwen3.5:4b` (3,3 Go) / `granite4.2:3b`.

## DEC-079 - Site MILES : suppression totale du LaserFlow et bande-son séquentielle

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur (« enlever totalement le laser », musique sans coupures ni accords mélangés).
- **Décisions** :
  1. **LaserFlow supprimé intégralement** du site : composant `src/components/fx/LaserFlow/` supprimé, retiré de `Presentation.tsx`, `Apercu.tsx`, `cinematic.css`, `apercu.css`, commentaire `BoxStage.tsx` et `THIRD_PARTY_NOTICES.md`. Aucun asset, canvas, CSS ou texte « laser » ne subsiste dans les builds.
  2. **Bande-son** : abandon du crossfade equal-power à deux pistes superposées. `Soundtrack.tsx` utilise un seul élément audio et une transition séquentielle **fondu de sortie (0,9 s) → court silence (0,24 s) → chargement/seek sur le repère → fondu d'entrée (1,5 s)** : une seule piste joue à la fois, donc aucun accord de deux morceaux ne se superpose. Anti-rebond des changements de section (0,45 s), file d'attente unique si une transition est en cours, seek fiable après `loadedmetadata`/`canplay`, boucle playlist via `nextTrackIndex()` testé, pause à la visibilité, reprise au bouton Son.
  3. **Builds** : `npm test` 60/60 OK (dont `soundtrack.test.ts` 5 tests) ; build public `VITE_PUBLIC_COPY=1` empreinte `2e471b050ba729dc` (154 fichiers, `dist_hash` `645b6e7a9303b77b…`) ; build Companion normal copié dans `Milescorp/app/interface/companion/dist` (152 fichiers, `dist_hash` `ccb93bf132ace4a9…`).
  4. **Preuves** : QA `scripts/qa-apercus.mjs` (2 correctifs de robustesse du script : clic DOM direct sur « Rejouer », regex du bouton Box-film) → 0 erreur console, 1 seul élément audio actif, bascule de section OK, son off/on OK ; captures dans `C:\Users\StanC\Desktop\MILES-Apercu-2026-12-24\apercus-20261224\` ; `preuve-qualite` local (Playwright hôte) sur le build public `dist` : **VERDICT VERT** sur `/` et `/apercu` (desktop, tablette, mobile, mouvement réduit), rapport `Nexus/workspaces/competences/web-design/preuves/miles-site-20261224-local/RAPPORT-PREUVE.md` ; l'exécution Docker complète (4 pages) a été interrompue au délai de 900 s sans produire de rapport.
- **Conséquences / limites** : la version Netlify est le build public `miles-companion-site/dist` ; le site hébergé par la box utilisera le build Companion copié dans `Milescorp/app/interface/companion/dist`. Les trois morceaux fournis restent la seule bande-son ; la qualité audio n'a pas été réécoute physiquement, seules les transitions et la lecture ont été vérifiées par navigateur automatisé.

## DEC-080 - IA locales : Bonsai 2.5 27B pour Nexus, Bonsai 2 9B pour la box (révision de DEC-078)

- **Date** : 2026-12-24
- **Décidé par** : Agent A, après recherche complémentaire (piste vidéo Magnitude + modèles locaux).
- **Recherche retenue** :
  - **Magnitude** (`magnitudedev/magnitude`, Apache-2.0, 24 844 étoiles, v0.3.40 du 18/12/2026, image Docker `magnitudedev/magnitude`, API OpenAI `:10100/inference/v1`) répartit les experts d'un modèle MoE entre GPU, RAM et SSD (tiering). Très récent : retenu comme **piste d'expérimentation**, pas comme runtime de production.
  - **Bonsai 2.5 27B** (Prism ML, base Qwen3.8-27B, poids ternaires 1,76 bit, Apache 2.0) : 5,99 Go en PTQ1_0 (6,23 Go avec MTP), 262k contexte, thinking, tool calling et vision (mmproj Q8_0 0,63 Go). Tool-calling agentique 77,2 vs 77,7 pour FP16, général 82,1 vs 84,3, 90 % du score codage agentique FP16 (SWE-bench Verified 75,6, Terminal-Bench 2.1 60,1). « Meilleur modèle agentique sous 10 Go » selon Prism ML. Runtime : `llama-server` du fork PrismML (`Bonsai-demo`), API OpenAI-compatible.
  - **Bonsai 2 9B** (Prism ML, base Qwen3.5-9B, ternaire, Apache 2.0) : tag Ollama `bonsai-2:9b` 3,2 Go (dont projecteur vision), 262k contexte, tools/thinking/vision. Poids modèle 2,0–2,7 Go selon packing (PTQ1_0 2,00 Go, PQ2_0 2,42 Go, Q2_0 2,56 Go, mmproj Q8_0 0,62 Go).
  - Référence de comparaison : `granite4.2:8b` 5,3 Go (128k, texte seul) ; `qwen3.5:4b` 3,3 Go (dense, déjà présent dans Ollama local) ; `bonsai-2:27b` Ollama 8,3 Go (Bonsai 2, moins fort en agentique que 2.5 et plus gros).
- **Décisions** :
  1. **Nexus** : modèle par défaut **`prism/bonsai-2.5-27b`** (provider `prism`, `http://host.docker.internal:8080/v1`, contexte 32768, sortie 8192) via `llama-server` PrismML ; stockage 5,99 Go, du même ordre que l'ancien `qwen2.5:7b` (4,7 Go) et que `granite4.2:8b` (5,3 Go), pour un modèle 27B nettement plus capable. Replis déclarés dans `workspaces/opencode.json` : `ollama/bonsai-2:9b` (3,2 Go), `ollama/qwen3.5:4b` (3,3 Go, installé), `ollama/qwen2.5:7b` (4,7 Go, installé, `small_model`), `granite4.2:8b`. Outils Nexus (`AI-HELPER.py`, `BENCH-MODELES.py`, `APPRENDRE.py`, `EVAL-SORTIE.py`, `TEST-ORCHESTRATION.py`) alignés sur `bonsai-2:9b` pour Ollama et ajout de `bonsai-2.5-27b` au benchmark.
  2. **Box MILES** : cible **`bonsai-2:9b`** (3,2 Go) en remplacement de `qwen2.5:3b` (1,9 Go) — +1,3 Go, dans l'autorisation de +2–3 Go, avec 262k contexte, vision et outils ; replis `granite4.2:3b` (2,2 Go) et `qwen3.5:4b` (3,3 Go, déjà présent dans le conteneur Ollama local de test). Aucune installation sur la box physique (hors ligne) ; qualification latence/mémoire à faire sur la box ou en QEMU à la reprise.
  3. **Vérification locale** : `bonsai-2:9b` est désormais **téléchargé et chargé** dans le conteneur Ollama local de test `miles-ollama` (Ollama 0.40.16 ; `ollama show` : architecture `qwen35`, 9,0 B, contexte 262144, quantisation Q2_0, vision/tools/thinking, projecteur 456 M, `requires 0.40.6`, licence Apache 2.0 ; 3,2 Go). La box (Ollama 0.40.25) satisfait donc le prérequis de version ; la qualification réelle sur la box reste à faire. `bonsai-2.5-27b` (PrismML) et Magnitude ne sont pas installés ; leur benchmark et leur installation restent à faire avant de les déclarer validés.
- **Conséquences / limites** : `opencode.json` pointe par défaut vers `prism/bonsai-2.5-27b`, qui nécessite l'installation de PrismML `llama-server` et du modèle (~6 Go) sur le poste ; d'ici là, utiliser le repli `ollama/qwen2.5:7b` ou `qwen3.5:4b`. DEC-078 est conservée pour historique ; ses cibles granite sont remplacées par le présent choix.

## DEC-081 - Partitionnement box : DATA / AI / SITE / MEDIA persistants (disque ≥ 86 Go)

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur (réserver médias utilisateur, site hébergé par la box, IA et système).
- **Schéma preseed (à valider en QEMU avant toute installation physique)** : p1 `MILES_EFI` 512 Mio FAT32 ; p2 BIOS-GRUB 1 Mio ; p3 swap 4 Gio ; p4/p5 `MILES_ROOT_A/B` 21 Gio ext4 chacune ; p6 `MILES_DATA` 10 Gio (`/var/lib/miles-data`) ; p7 `MILES_AI` 12 Gio (`/var/lib/miles-data/ai`) ; p8 `MILES_SITE` 2 Gio (`/var/lib/miles-data/site`) ; p9 `MILES_MEDIA` = reste du disque, minimum 8 Gio (~41 Gio sur le NVMe 119,2 Go constaté ; ~10 Gio sur un disque 86 Go) pour vidéo/photo/audio utilisateur à rétention quelques jours.
- **Mise en œuvre** :
  - `preseed.cfg` : recette `miles-ab` remplacée (ancienne : swap 16 Go, racines 28 Go, données 8 Go–reste).
  - `miles-ab-setup` : vérifie les 5 partitions persistantes (p6–p9 + p1), attribue les labels GPT `MILES_AI`, `MILES_SITE`, `MILES_MEDIA`, écrit les entrées fstab par `PARTLABEL` avec `x-systemd.requires-mounts-for=/var/lib/miles-data` ; crée les sous-dossiers (`ai/ollama/models`, `site/www`, `media/{video,photo,audio,tmp}`) ; exclut ces volumes du clone A→B.
  - `miles-provision.sh` : `MILES_SITE_DIR=/var/lib/miles-data/site/www` dans `miles-companion.service` ; `server.py` sert le site depuis `MILES_SITE_DIR` si `index.html` présent, sinon repli sur le build embarqué du slot.
  - `miles-prepare.sh` : resynchronise le build site vers `MILES_SITE`, garantit les dossiers médias, pointe `ollama.service` vers `MILES_AI` (`OLLAMA_MODELS`) avec migration unique des modèles existants si présents.
- **Rétention médias** : politique par défaut **7 jours** (vidéo/photo/audio dans `MILES_MEDIA`, quota implicite = taille de partition) ; aucun service de suppression automatique n'est activé tant que la fonctionnalité média n'est pas validée (pour éviter toute suppression destructive).
- **Conséquences / limites** : ce schéma n'est pas encore installé ni validé QEMU ; toute ISO future doit être reconstruite depuis ce preseed et testée avant déploiement. L'installation physique actuelle (ab9) garde ses partitions ; aucune modification physique n'a été faite. Les scripts `miles-ab-setup` attendent désormais 9 partitions : une ISO antérieure ne doit pas être mélangée avec ce preseed.

## DEC-082 - Site MILES : retour à l'identité visuelle d'origine et petites retouches ciblées

- **Date** : 2026-12-24
- **Décidé par** : Agent A, après refus utilisateur de la refonte « papier & encre ».
- **Décisions** :
  1. **Refonte rejetée et annulée** : `editorial.css` supprimé, pages `Presentation`, `Support`, `Partners` et `PublicChrome` restaurées dans leur identité d'origine (fond Liquid Chrome, lumière, StarBorder, ElectricBorder, FoldText, LightRays, ScrollMarquee, SpotlightCard, cartes créateurs, ouverture 3D d'origine avec LightRays).
  2. **Retouches conservées, ciblées** : curseur `GlowCursor` adouci (anneau + point à ressort amorti, sans étincelles, couleurs du thème sombre) ; texte de chargement « Préparation de votre site et de ses animations… » ; accès public à `/partenaires` même quand la porte de la box est active (routes publiques hors garde) et état actif du lien Partenaires ; image du couvercle seul `box-lid-light-*` (site + kit presse) ; explication d'une ligne sur l'ESP32 dans le schéma d'architecture ; bouton « Découvrir le récit » transformé en visite guidée à vitesse lisible (accélérations/ralentissements par étape, traversée lente du film 3D, pauses courtes, interruption au moindre geste).
  3. **Transition d'ouverture** : ajout d'un diaphragme d'appareil photo (`.mc-aperture`) autour du site en miniature : le cadre se referme brièvement sur la miniature puis s'ouvre pendant que le site grandit, avant de s'effacer ; le L de l'ouverture garde une échelle uniforme (suppression de l'écrasement non uniforme) mais les matériaux/lumières bleus d'origine sont conservés.
  4. **Vérifications** : `tsc --noEmit` OK ; build public empreinte `1a41d4f5702c7321` ; aucune erreur console sur `/`, `/soutenir`, `/partenaires` ; clic sur « Découvrir le récit » testé (défilement progressif, libellé « Arrêter la lecture », arrêt à la molette) ; ligne ESP32 présente ; image presse = couvercle seul.
- **Conséquences / limites** : la grande refonte éditoriale n'est pas conservée ; les modifications de contenu massives sont abandonnées. Les tests/QA/preuves et la copie du build Companion restent à rejouer après ce retour.

## DEC-083 - Sécurité complémentaire, sobriété MCP et compétence conversion/copywriting

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Décisions** :
  1. **Sécurité** : la Porte unique + trois cockpits (DEC-073) reste le socle ; document `docs/specs/SECURITE_COMPLEMENTAIRE_V1.md` propose des couches complémentaires sans remplacement : Cloudflare devant le site public, CrowdSec en phase 2 sur la box (après OTA/QEMU), BunkerWeb/open-appsec éventuellement sur un edge séparé, Arcjet seulement pour les fonctions publiques, rejet de Fingerprint/DataDome/Clerk/Auth0 pour la box (SaaS, traceurs, comptes locaux à préserver). Aucune installation effectuée.
  2. **MCP** : document `Nexus/docs/MCP-SOBRIETE.md` reprend les règles de filtrage, lecture chirurgicale, délégation, non-redondance et priorité locale, et liste les proxys open-source (lazy-mcp, mcp-gateway, mcp-lazy-load, mcp-rtk, code-execution-mode) sans les installer.
  3. **Compétence** : création de `Nexus/workspaces/competences/conversion-copywriting/` (mise en scène de conversion, copywriting humain anti-IA, sources skills-marketing-fr/marketingskills/humanizer/anti-ai-writing-humanizer) ; aucune réécriture massive du site MILES sans validation.
- **Conséquences / limites** : propositions documentaires ; toute installation (Cloudflare, CrowdSec, proxy MCP, skills externes) reste soumise à validation.

## DEC-084 - Ouverture ralentie, carré à 4 barres rebondissantes, hébergement hybride et candidats musique

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Ouverture** : timeline ralentie (`OPENING_TIMES`: convergence 2,35 s, tour 4,45 s, sortie 5,2 s, barre L 6,15 s, `finishAt` 9,65 s ; croissance du site 3,1 s) et lettres d'entrée légèrement plus lentes. Le flash blanc du L se condense en **4 barres lumineuses formant un carré** (`.mc-aperture-bar`), qui se referment sur le site miniature avec rebond (`back.out`), puis s'ouvrent par deux rebondissements (`back.out` / retour / poussée) avant de sortir de l'écran pendant que le site grandit ; fond de l'ouverture assombri pour détacher les barres. Aperçu : `1a41d4f...` → `b1017bb9c9be288b`.
- **Hébergement hybride Netlify + box** : le mécanisme `boxRedirect.ts` existant est conservé ; `VITE_BOX_URL` documenté dans `.env.example` ; procédure ajoutée dans `docs/specs/SECURITE_COMPLEMENTAIRE_V1.md` §5 (variable Netlify, CSP `connect-src`, `COMPANION_ALLOWED_ORIGINS` sur la box, tunnel Cloudflare/ngrok sortant, Porte unique conservée, Tailscale admin seulement, aucun port direct).
- **Musique** : analyse des 5 fichiers fournis (`docs/AUDIO_CANDIDATS.md`) ; les 3 titres actuels portent des métadonnées commerciales (no/vox, Ashafar) ; les 2 titres Sub_Clair (`Trap Instrumental` 2:15, `Disco Instrumental` 2:21) sont sur Pixabay (Content License). Page d'écoute privée `_candidats-audio/index.html` (non publiée). Orientation : Trap Sub_Clair pour un edit d'ouverture (build 0–11 s, drop ~0:12), Disco pour la section box/écosystème ; autres pistes libres listées (Pixabay, Chosic, FMA, Incompetech, Uppbeat, Bensound, Mixkit, YouTube Audio Library). **Aucun titre remplacé tant que l'utilisateur n'a pas choisi.**
- **Conséquences / limites** : ralentissement de l'ouverture à ~9,7 s de timeline (≈11,8 s avec préchargement) ; prévoir `wait` plus long dans les preuves/QA ; remplacement musical et synchronisation beat-to-animation à faire après choix.

## DEC-085 - Ouverture en 4 grandes bandes blanches synchronisées, musique en ligne et page d'écoute

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Ouverture** : le « carré » devient **4 grandes bandes blanches unies** (haut, bas, gauche, droite) qui couvrent tout l'écran au moment du flash du L, puis s'écartent progressivement en formant une ouverture carrée centrale qui **rebondit** (0 → 0,42 → 0,33 → 0,79 → 0,69 → 1 sur 3,1 s). Le site au centre est piloté par **la même progression** que les bandes (`progress.p`) : son échelle suit exactement chaque rebond. Fond uni `#fbfdff` sans dégradé ni ombre pour éviter toute couture au centre ; `rotationX` supprimé. Aperçu public reconstruit (empreinte source `d792e3672f5c7ab8`).
- **Musique / site en ligne** : l'URL publique est `https://miles-companion.netlify.app`. Constat : le build actuellement déployé sur Netlify est ancien et `/assets/audio/*.mp3` y répond `text/html` (fallback SPA) → le lecteur affiche 0 s. En local, le nouveau build renvoie `206 audio/mpeg` et charge les 3 pistes. Cause racine : `public/assets/audio/` n'est pas encore dans Git et les changements ne sont pas commités/poussés. Ajout dans `netlify.toml` de règles `404` pour `/assets/*` et `/app/*` (fichier `public/404.html`) afin qu'un asset manquant ne soit jamais servi en HTML. **Aucun commit/push effectué.**
- **Page d'écoute privée** (`_candidats-audio/index.html`) : `preload="auto"`, chargement explicite JS, badge de durée (« Prêt — 2:15 »…), message d'erreur avec lien direct vers le MP3. Les 5 fichiers y sont lisibles (test Playwright/file:// : durées 135 s, 141 s, 246 s, 167 s, 165 s).
- **Conséquences / limites** : la mise en ligne du nouveau build (avec les MP3 suivis par Git) reste à faire après accord ; le choix des titres libres et le remplacement des 3 morceaux commerciaux restent en attente de la décision utilisateur.

## DEC-086 - Bande-son 100 % libre : Trap Sub_Clair (intro) + Disco Sub_Clair (suite), sans push Netlify

- **Date** : 2026-12-24
- **Décidé par** : Agent A, sur décision utilisateur.
- **Musique** : seuls les morceaux libres sont utilisés. Trap Instrumental (Sub_Clair, Pixabay
  629686) pour l'ouverture / Deux idées / Deux créateurs (repères 0:00, 0:40, 1:24) et Disco
  Instrumental (Sub_Clair, Pixabay 626296) pour La Miles Box / film / écosystème / ensemble /
  outro (repères 0:00, 0:28, 0:56, 1:24, 1:52) ainsi que `/partenaires` et `/soutenir`.
  `src/lib/soundtrack.ts` passe à 2 pistes / 8 sections, `TRACK_VERSION = "20261224a"`.
- **Fichiers** : sources Pixabay normalisées localement (deux passes `ffmpeg loudnorm`, cible
  -15 LUFS / -1,5 dBTP ; mesures finales -15,2 LUFS pour les deux, crêtes -7,1 et -4,6 dBFS),
  encodage MP3 192 kbit/s 48 kHz stéréo, dans `public/assets/audio/sub_clair-trap-instrumental.mp3`
  et `sub_clair-disco-instrumental.mp3`. Les 3 MP3 commerciaux sont retirés de `public/assets/audio/` et de
  `_candidats-audio/` (ils restent uniquement dans les Downloads d'origine, hors projet).
- **Licence** : Pixabay Content License (usage commercial et modification autorisés, attribution
  non obligatoire, revente du fichier seul interdite). `THIRD_PARTY_NOTICES.md` et
  `docs/AUDIO_CREDITS.md` mis à jour.
- **Netlify / box** : aucun commit ni push (demande explicite) ; `VITE_BOX_URL` reste vide car
  l'URL publique de la box n'est pas connue. Autres pistes libres proposées dans
  `docs/AUDIO_CANDIDATS.md` §6 (Lifestyle Instrumental, Cinematic Intro, Disco House, Tech House,
  Rap Trap Instrumental, Build Up / Power Build, etc.).

## DEC-087 - Ouverture : bordure noire, rebonds fluides, lettres MILES désalignées, musique de fin Bombin

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Bandeaux blancs** : ajout d'un cadre noir sur les bords les plus éloignés de l'écran
  (`.mc-shutter-frame`, `box-shadow` intérieur `clamp(12px, 2.2vmin, 24px) #020308`) pour
  que les 4 bandes blanches restent distinctes du fond clair et des bords. Le fond derrière
  la miniature passe en noir uni `#020308` (plus de dégradé bleu qui se confondait avec le
  site) et ne change plus de couleur pendant l'agrandissement.
- **Fluidité des rebonds** : les segments utilisent tous `sine.inOut` (vitesse nulle aux
  extrema, aucune rupture de vitesse) avec une séquence amortie 0 → 0,40 → 0,31 → 0,74 →
  0,64 → 0,93 → 0,89 → 1 sur 3,1 s. Le rendu WebGL des lettres 3D (`CurtainWord3D`) s'arrête
  après la disparition du portail (`gateFadeAt + 0,35 s`) pour libérer le GPU pendant
  l'agrandissement.
- **Texte MILES 3D** : les lettres ne sont plus alignées droit sur une ligne fixe ; chacune
  a sa propre hauteur, son inclinaison (`LETTER_STYLE` : décalages x/y/z et rotations
  x/y/z) et un léger flottement sinusoïdal continu désynchronisé. Les transitions
  d'arrivée, de sortie et de bascule du L vers la barre partent de cette pose inclinée
  (continuité, pas de saut).
- **Musique de fin** : ajout de `bombinsound-retro-funky-groove-2.mp3` (Bombinsound,
  Pixabay 622860, « Retro Funky Groove Version 2 — Lightweight Funk », 63,97 s, normalisé
  à -15,2 LUFS / crête -4,1 dBFS, MP3 192 kbit/s 48 kHz). `src/lib/soundtrack.ts` passe à
  3 pistes : Trap Sub_Clair (intro/récit), Disco Sub_Clair (box/écosystème), Bombinsound
  (Construire ensemble / outro / `/soutenir`) ; `/partenaires` garde Disco ;
  `TRACK_VERSION = "20261224b"`.
- **Vérifications** : `tsc` OK, `npm test` 60/60, `pytest` ciblé 50 passed, QA aperçus
  0 erreur ; `/apercu?vue=musique` charge Trap (intro), Disco (La Miles Box) puis Bombin
  (Construire ensemble) en `206 audio/mpeg` ; builds public/Companion empreinte source
  `3e890690b176dab1`. Toujours aucun commit ni push Netlify ; `VITE_BOX_URL` vide.

## DEC-088 - Ouverture : cadre blanc rectangulaire fin taillé comme le site ; balayage final animations/couleurs

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Ouverture** : le rideau n'est plus 4 panneaux pleine hauteur ni une ouverture carrée. Les 4 bandes
  blanches forment un **cadre rectangulaire fin** (`bandThickness = clamp(12..30 px)`, ~27 px à
  1200×760) qui entoure exactement la miniature du site (même format 16:10 que la page) : le cadre
  est « taillé comme le site ». Échelle de la miniature = échelle du cadre, rebonds `sine.inOut`
  fluides : 0,30 → 0,46 → 0,39 → 0,72 → 0,63 → 0,90 → 0,86 → 1,00 sur 3,1 s. Fond noir uni
  `#020308` ; le cadre est poussé hors écran quand le site atteint 100 %. Le rendu WebGL des lettres
  reste arrêté après `gateFadeAt + 0,35 s`.
- **Balayage final (site public)** : ajout dans `src/pages/presentation.css` d'une couche
  d'animations/décors doux : halos bleu/violet/cyan dérivants derrière les sections (`.mp-seq::after`,
  `.mp-support-section::after`), respiration du halo du héros et du héros de soutien, dégradés animés
  sur les titres (`mp-hero-line--2`, `mp-support-hero h1`), sur-titres et barre de progression avec
  liseré lumineux animé, lueur des logos, bordures dégradées des cartes animées au survol, liens avec
  soulignement dégradé, pastilles de statut colorées, pied de page avec liseré animé. Toutes les
  nouvelles animations sont désactivées en `data-motion="reduce"` et `prefers-reduced-motion`.
  Les boutons StarBorder ne sont pas restructurés (seule une lueur/translation au survol est ajoutée).
- **Vérifications** : `tsc` OK, `npm test` 60/60, `pytest` ciblé 50 passed, QA aperçus 0 erreur,
  `/soutenir` et `/partenaires` sans erreur ni débordement ; captures ouverture 6,35 / 6,7 / 8,0 /
  8,7 s et héros/section. Build public et Companion empreinte source `0b8922c9e877d21e`.
  Toujours aucun commit ni push Netlify ; `VITE_BOX_URL` vide.

## DEC-089 - 3D MILES refaite (dégradé bleu-cyan-violet) et battements remplacés par une révélation 3D + glissement lumineux

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **3D MILES (`CurtainWord3D.tsx`)** : matériau refait pour supprimer les taches de texture/couleur/lumière : environnement studio équirectangulaire doux généré en canvas (dégradé + grandes zones lumineuses, plus de panneaux durs), éclairage homogène (hémisphère + key blanc + fill bleu + rims cyan/violet), normales d'origine conservées (plus de `computeVertexNormals` sur géométrie existante), doublon « rim » supprimé (il causait du z-fighting pointillé), matériau `MeshPhysicalMaterial` avec `vertexColors` : dégradé maîtrisé bleu électrique → cyan → indigo → violet sur tout le mot, clearcoat, reflets doux. Pose volontairement désalignée conservée.
- **Battements supprimés** : plus de « respiration » du mot (pulse scale/rotation), plus de variation d'échelle pendant le tour, plus de rebonds du site pendant l'agrandissement, plus de `zoomPulse` caméra dans `BoxStage`, animation `mp-halo-breathe` retirée.
- **Remplacement créatif** : le cadre rectangulaire blanc fin et la miniature avancent en **croissance monotone fluide** (`power3.inOut`, 2,85 s) ; la miniature arrive en **carte 3D légèrement inclinée** (rotationX 9°, rotationY -7°, y 24 px) et se redresse progressivement à plat pendant l'agrandissement ; un **unique glissement lumineux** (`.mc-shutter-sweep`, screen) traverse l'écran pendant la révélation.
- **Vérifications** : `tsc` OK, `npm test` 10 fichiers / 69 tests OK, build public empreinte `0b62828579b14070`, captures 3D à 1,8 / 2,3 / 3,3 / 4,0 s et révélation 6,45 / 6,9 / 7,35 / 7,85 / 8,65 s ; poussé sur GitHub `main` (`4529a6c`). Netlify toujours bloqué par les crédits du compte.

## DEC-090 - Système de like réintégré au site public + prompt de lancement ami

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Like** : `LikeCard` (vote J'aime / J'aime pas, un vote par navigateur, modifiable/retirable, totaux réels via `/api/vote`) est réintégré dans le pied de page public (`PublicFooter`, visible sur `/`, `/soutenir`, `/partenaires`) dans une section « Ça vous a plu ? ». Styles sombres `.mp-like*` ajoutés dans `presentation.css`.
- **API locale** : `e2e/static-server.mjs` implémente le même contrat `/api/vote` (GET/POST, cookie HttpOnly `miles_local_voter`, stockage JSON temporaire `miles-local-votes.json`) pour que le like fonctionne en aperçu local sans Netlify. En production, la fonction Netlify `netlify/functions/api.mjs` (`@netlify/blobs`, store `miles-public-v2`) reste l'API de référence.
- **GitHub** : site public et dernier correctif poussés sur `main` (`145b365`) ; dépôt public, branche par défaut `main` ; les routes et fichiers du cockpit de contrôle sont conservés. L'ancienne version de présentation n'est pas sur `main`.
- **Prompt ami** : `docs/PROMPT_AMI_LANCEMENT_SITE.md` contient le prompt complet (clone `main`, `npm ci`, build `VITE_PUBLIC_COPY=1`, lancement `node e2e/static-server.mjs dist 4181`, contrôles like/ouverture/pages, ne pas publier sur Netlify).
- **Vérifications** : `tsc` OK, `npm test` 69/69, build public `cfc86521c989061f` ; test Playwright local : GET/POST `/api/vote` 200, vote J'aime 0→1, retrait 1→0, aucune erreur ; footer desktop/mobile sans débordement. Netlify reste bloqué par les crédits du compte.

## DEC-091 - Vote officiel vérifié par e-mail ou compte du site

- **Date** : 2026-12-24
- **Décidé par** : Agent A, à la demande utilisateur.
- **Principe** : un vote (J'aime / J'aime pas) n'est compté dans les totaux officiels que si l'identité est vérifiée :
  - **e-mail** : demande de confirmation (`POST /api/vote/request`) → jeton aléatoire 24 octets, durée 30 min, usage unique → e-mail Brevo avec bouton « Confirmer mon vote » (`GET /api/vote/confirm?token=...`) → vote officiel enregistré + cookie `miles_verified` signé ;
  - **compte du site** : `POST /api/account/register` (e-mail + mot de passe ≥ 8 caractères, `scrypt` + sel) ou `POST /api/account/login` → cookie de session `miles_account` signé HMAC (30 jours) → vote direct.
  - Unicité : identité = SHA-256 de l'e-mail normalisé ; un même e-mail (compte ou confirmation) n'a qu'un vote officiel, modifiable/retirable. Stockage Netlify Blobs `miles-public-v2` : `official/<hash>/<horodatage>-<aléa>-<u|d>`, `pending-vote/<token>`, `account/<hash>`.
- **API** : `netlify/functions/api.mjs` réécrit (vote officiel, confirmation e-mail, comptes, endpoints `/api/account/me|logout`) ; Brevo via `BREVO_API_KEY` / `BREVO_FROM_EMAIL` / `BREVO_FROM_NAME` / `PUBLIC_SITE_URL` (sans clé Brevo, la voie e-mail répond 503 avec message clair, la voie compte fonctionne). Documentation `docs/VOTE_OFFICIEL.md` et `.env.example`.
- **UI** : `LikeCard.tsx` réécrit — panneau de vérification avec onglets « Par e-mail » / « Mon compte », formulaire e-mail, attente avec polling automatique, formulaires compte (créer / se connecter), badge « Vote officiel vérifié », déconnexion. Styles sombres ajoutés dans `presentation.css`.
- **Aperçu local** : `e2e/static-server.mjs` implémente le même contrat ; en mode local l'e-mail n'est pas réellement envoyé, la réponse fournit `localConfirmUrl` et l'UI affiche « Confirmer mon vote (aperçu local) ». Stockage JSON temporaire, supprimé après tests.
- **Vérifications** : `tsc` OK, `node --check` OK, parcours e-mail testé (0 → 1 → 0 → J'aime pas), parcours compte testé (création + vote, déconnexion, connexion + changement de vote), aucun débordement mobile ; build public `68d696d47761607e` ; à pousser sur GitHub `main` + Netlify toujours bloqué crédits.

## DEC-092 - Vote officiel en pop-up + redirection boîte mail, anti-spam ; 5 musiques avec fondu croisé ; MILES métallisé miroir

- **Date** : 2026-12-25
- **Décidé par** : Agent A, à la demande utilisateur.
- **Vote / like** : section « Ça vous a plu ? » mise en valeur (carte en verre, titre agrandi, boutons 58 px) ; vérification déplacée dans une **pop-up modale** (portal `body`, Escape/clic extérieur pour fermer, étapes 1-2-3, message clair « un seul clic sur le bouton dans l'e-mail suffit »). En production, ouverture automatique d'un onglet sur la boîte mail détectée (Gmail, Outlook/Hotmail, Yahoo, iCloud, Orange, Free, La Poste, Proton) dès l'envoi réussi ; en local, bouton « Confirmer mon vote (aperçu local) ». Anti-spam : limite `email` 5/min + 25/h par IP, cooldown 30 s par e-mail (`vote-throttle/<hash>`), délai Brevo 9 s max, jeton 24 octets à usage unique 30 min ; boutons Renvoyer / Modifier l'adresse.
- **Musique** : ajout de deux compositions originales Milescorp générées par `scripts/generate-original-tracks.py` et normalisées : `miles-lueur-original.mp3` (« Lueur », 96 s, 90 BPM, écosystème) et `miles-nuit-douce-original.mp3` (« Nuit douce », 88 s, 72 BPM, outro + `/soutenir`). 5 pistes / 8 sections, `TRACK_VERSION = 20261225a`. `Soundtrack.tsx` passe en **crossfade à deux decks** (fondu croisé cosinus/sinus 1,8 s, aucun silence) ; en fin de piste, enchaînement sur la piste suivante (pas de boucle immédiate).
- **3D MILES** : environnement studio 2048×1024 avec grandes boîtes à lumière et reflets bleus/cyan/violet, matériau `MeshPhysicalMaterial` plus métallique (metalness 0,86, roughness 0,14, clearcoat, envMapIntensity 1,55) tout en gardant le dégradé de couleurs de sommets — rendu chromé brillant avec reflets miroir.
- **Vérifications** : `tsc` OK, `npm test` 69/69, `node --check` OK, build public `4b3f9ca1d3fb95f2`, captures 3D 2,3/3,3/4,0 s, pop-up desktop + mobile (390 px sans débordement), 5 requêtes audio 206 en aperçu sans erreur.
- **À faire / externe** : pousser GitHub `main` ; configurer `BREVO_API_KEY` + `BREVO_FROM_EMAIL` dans Netlify pour l'envoi réel; crédits Netlify pour publier.

## DEC-093 - 3D MILES acier brossé/miroir + reflet au sol, guillemets pop-up, MCP Brevo

- **Date** : 2026-12-25
- **Décidé par** : Agent A, à la demande utilisateur.
- **3D MILES** : deuxième passe photoréaliste : matériau `MeshPhysicalMaterial` métal poli (`metalness 1`, `roughness` pilotée par une carte de micro-rayures procédurale + bump, clearcoat), environnement studio neutralisé (reflets argentés + accents cyan/bleu/violet) avec boîtes à lumière nettes, palette de sommets argent/glacier très légèrement teintée ; ajout d'un **reflet miroir au sol** (groupe miroir miroir y, opacité 0,15) visible pendant la pose des lettres et masqué pendant le tour. Captures 2,3 s / 3,3 s OK.
- **Pop-up** : groupe `« J'aime »` / `« J'aime pas »` rendu insécable (`&nbsp;` + `.mp-like-modal-choice` nowrap) et fortes consignes « Confirmer mon vote » insécables ; titre borné (`overflow-wrap`, `text-wrap: balance`, `overflow-x: clip`) pour que les guillemets ne sortent plus du cadre, y compris à 390 px.
- **MCP Brevo** : serveur MCP stdio sans dépendance `Milescorp/tools/brevo-mcp/server.mjs` (outils `brevo_status`, `brevo_list_senders`, `brevo_add_sender`, `brevo_send_email`, `brevo_send_test_vote_email`, `brevo_list_events`), ajouté à `C:\Users\StanC\.config\opencode\opencode.json` (namespace `brevo` chargé). Clé lue dans `BREVO_API_KEY` ou `C:\Users\StanC\.config\opencode\brevo-api-key.txt` (jamais dans le dépôt/chat). README `Milescorp/tools/brevo-mcp/README.md`.
- **Vérifications** : `tsc` OK, `npm test` 69/69, build public `22e2ceb530259539` ; MCP testé en JSON-RPC (initialize, tools/list, brevo_status sans clé → message d'aide) ; poussé GitHub `main` (commit site à suivre). Netlify toujours bloqué crédits ; clé Brevo à créer par l'utilisateur.

## DEC-094 - Ouverture photoréaliste MILES : film Blender Cycles hybride + automatiseur

- **Date** : 2026-12-25 / 2026-12-26
- **Décidé par** : Agent A, à la demande utilisateur (cadrage : hybride, acier brossé bleu foncé MILES, histoire actuelle plus cinématographique, 1440p 60 fps, GPU autorisé, temps illimité).
- **Film** : `miles-companion-site/tools/intro-film/miles_intro_film.py` (Blender 5.3 headless + Cycles OptiX, RTX 3050 Ti 4 Go) — 372 images 2560×1440 à 60 fps (6,2 s), 48 spp adaptatif 0,012, import `miles-text.glb`, acier brossé PBR anisotrope (UV planaires XZ, bruit étiré, bump), sol miroir bleu nuit, studio de lames (key blanc froid derrière caméra + cyan + bleu + violet + rim), anneau, néons bokeh, caméra 44→50 mm / f/2,0→f/4,0, DOF, motion blur, animation image par image. Rendu : 22:07→22:42 (~35 min, ≈5,5 s/image).
- **Récit conservé** : convergence M/I (gauche), L (haut), E/S (droite) 0–2,35 s ; tour complet 2,75–4,45 s ; sortie M/I/E/S 4,45–4,95 s ; L couché puis bascule à 4,95 s vers une barre acier biseautée propre (mêmes dimensions, flare radial + streak en post pour masquer), le sol est masqué à 4,95 s ; barre pleine largeur à 5,2 s puis remplit l'écran en bleu → blanc jusqu'à 6,15 s.
- **Post-traitement** : `post.py` (OpenCV/NumPy, 4 workers, 299 s pour 372 images) — bloom multi-échelle, streak anamorphique, halo bleu nuit, poussière additive, flare de bascule à 4,95 s, aberration chromatique, vignette, étalonnage noirs `#020308` + contraste + saturation froide, grain animé, fondu au blanc 6,00→6,17 s.
- **Automatiseur** : `auto.py` (`preview`, `final`, `encode`, `status`) : rendu par lots de 62 images avec reprise, post parallèle, encodage ffmpeg (MP4 H.264 High@L5.1 yuv420p faststart CRF 20, WebM VP9 CRF 34, 720p CRF 20, poster WebP), QA ffprobe + luminosité, journal `build/pipeline.log`. `tools/intro-film/README.md` documente la chaîne.
- **Livrables** (dans `public/assets/`) : `video/miles-intro-1440p.mp4` 22,02 Mo (2560×1440, 60/1, 372 images, 6,2 s), `video/miles-intro-1440p.webm` 13,30 Mo, `video/miles-intro-720p.mp4` 2,54 Mo, `img/miles-intro-poster.webp` 35 Ko. QA `build/final/qa.json` : 372/372 images brutes et étalonnées, 0 échantillon sombre.
- **Intégration site** : `CurtainReveal.tsx` joue le film muet en overlay synchronisé à la timeline GSAP (recalage dérive > 120 ms en lecture, suivi à l'arrêt), sources 1440p WebM+MP4 sur desktop, 720p MP4 seul en mobile/portrait (contenu, `object-fit: contain`), `FILM_WAIT = 4000 ms` puis repli automatique sur `CurtainWord3D` (WebGL), filtre des erreurs `<source>` (une source indisponible ne condamne pas le film), bouton Passer, mouvement réduit, calques DOM de l'ancienne scène masqués en mode film (`.mc-gate--film`). `src/lib/openingFilm.ts` + 3 tests. `Apercu.tsx` : note mise à jour.
- **Vérifications** : `tsc` OK ; `npm test` **72/72** ; build public `94dbe8fa34532a0d` (139 fichiers, vidéos incluses) ; `node tools/intro-film/qa-site.mjs` **QA SITE OK** (0 erreur console) : desktop 1440×900 WebM 1440p 2560×1440, lecture réelle (vidéo en lecture, currentTime 3,892 s), ouverture terminée en **12,47 s** (préchargement 3 s + chargement vidéo + film + miniature + révélation), portail retiré, héros affiché, styles nettoyés ; skip OK ; mobile 390×844 source 720p MP4 + `contain` ; repli WebGL OK en bloquant les vidéos ; captures dans `tools/intro-film/build/site-qa/`.
- **Nexus** : compétence `rendu-3d-photorealiste` créée avec retour d'expérience MILES ; `blender-animation` pointe vers elle.
- **Reste / externe** : publication Netlify toujours bloquée par les crédits ; MCP Brevo à recharger (redémarrage OpenCode) et e-mail de vote réel à vérifier ; intermédiaires `tools/intro-film/build/` non versionnés.

## DEC-095 - Ouverture MILES v2 : EXR linéaire + HDRI art-dirigé + LUT AgX + correction du grain

- **Date** : 2026-12-26
- **Décidé par** : Agent A, à la demande utilisateur (v1 jugée « pas du tout » réaliste : I coupé, faux brossage, transition artificielle, grain dans le texte).
- **Diagnostic** : (1) le I et le S passaient sous le plan du sol (offsets -0,08/-0,09 vs sol à -0,545) → offsets adoucis et sol à -0,70 ; (2) les bandes du faux brossage venaient du bruit procédural 3D, pas du GLB (maillages fermés, biseaux lissés) ; (3) un bump de 0,22 sur la carte de brossage diffusait les reflets en aspect satin mat ; (4) le grain venait du grain filmique du post à 1,0× (bruit HF lettres 0,0042→0,0072, fond 0,0020→0,0064) + du débruitage OptiX à 32 spp sur l'acier anisotrope (bruit HF 0,0049 ; OIDN 128 spp : 0,0020) ; (5) la bascule L→barre par cube propre + flare était peu lisible.
- **Méthode** : reverse engineering complet de `squirrel-view-opus-5-6` (MIT) — EXR linéaire beauty+mist, Cycles 26–56 spp + OIDN, LUT AgX MHC 65³ OpenColorIO, glare PSF 1/r² + bloom multi-échelle, franges ±0,055 %, grain en tuiles prégaussées, étalonnage — documenté dans `Nexus/workspaces/competences/rendu-3d-photorealiste/REVERSE-SQUIRREL-VIEW.md` et `CONNAISSANCES.md` §10–11.
- **Film v2** (`tools/intro-film/miles_intro_film.py`) : rendu EXR linéaire 16 bits 2560×1440 60 fps, Cycles OptiX + **OpenImageDenoise** (RGB+albedo+normal, prefilter Accurate), 32 spp (≈7 s/image), rebonds max 6 / diffuse 2 / glossy 3 / transmission 0 ; studio HDRI `assets/miles_studio_2k.hdr` (dérivé CC0 Poly Haven `studio_small_09` de Sergej Majboroda : murs écrasés, sources recolorées, panneaux MILES blanc froid/cyan/bleu/violet + dégradés verticaux par lettre, rims, couverture zénith/nadir) ; acier brossé PBR : cartes 4096² normalisées 8 bits (`brush_rough.png` 0..1 → MapRange 0,016–0,135 ; `brush_height.png`), anisotropie 0,65, bump 0,02 ; sol diélectrique sombre (roughness 0,135) + cyclorama mat ; boîte frontale animée seulement pendant le spin ; **barre émettrice pure** (Emission, ColorRamp bleu→blanc→bleu en X × cœur chaud en Y × `GlowGain` 3,2→~13), le L se couche 4,45–4,98 s avec pré-incandescence puis disparaît dans l'embrasement, largeur pleine 5,42 s, hauteur pleine 5,90 s, sol/cyc masqués 5,46 s.
- **Post v2** (`post.py`) : EXR → halo bleu nuit + poussière additive → glare PSF 1/r² + bloom (pulse ×1,75 à 4,985 s) + streak → vignette 28 % → franges 0,00055 → LUT AgX MHC 65³ (`assets/agx.npz`, générée par `export_lut.py`/PyOpenColorIO de Blender) → étalonnage hauts froids/ombres bleu nuit, saturation 1,12 → grain filmique **0,32×** → blanc final 5,98→6,15 s. 372 images en 710 s (4 workers).
- **Automatiseur v2** : `auto.py` (`preview`, `final`, `encode`, `status`) — rendu EXR par lots de 62 avec reprise, post 4 workers, encodage MP4 CRF 17 / WebM VP9 CRF 30 / 720p CRF 20 / poster WebP, QA ffprobe + luminosité. Assets : `miles_studio_2k.hdr` (2,19 Mo), cartes (1,53/1,38 Mo), `agx.npz` (3,51 Mo), source CC0 (6,02 Mo).
- **Livrables v2** (dans `public/assets/`) : `video/miles-intro-v2-1440p.mp4` **8,56 Mo** (H.264 High@L5.1, 2560×1440, 60/1, 372 images, 6,2 s), `video/miles-intro-v2-1440p.webm` **3,47 Mo** (VP9), `video/miles-intro-v2-720p.mp4` **1,40 Mo**, `img/miles-intro-v2-poster.webp` 6 Ko. Anciens fichiers v1 retirés de `public/assets/`. QA `build/v2/final/qa.json` : 372/372 EXR et PNG, 0 échantillon sombre.
- **Site** : `openingFilm.ts` + test et `CurtainReveal.tsx` pointent sur les noms v2 (cache-busting) ; `qa-site.mjs` mis à jour ; `THIRD_PARTY_NOTICES.md` crédite Poly Haven `studio_small_09` (Sergej Majboroda, CC0) et le HDRI dérivé.
- **Vérifications** : `tsc` OK ; `npm test` 72/72 ; build public `ff2721fb347751c1` (139 fichiers) ; `qa-site.mjs` **QA SITE OK** (0 erreur console) : desktop WebM v2 2560×1440, lecture réelle (currentTime 4,037 s), ouverture terminée en **12,44 s**, portail retiré, héros affiché ; skip OK ; mobile 390×844 source 720p v2 `contain` ; repli WebGL OK ; aperçu inline `/apercu` vérifié (film v2 en lecture, 0 erreur) ; captures `tools/intro-film/build/site-qa/`.
- **Aperçus** : `tools/intro-film/build/v2/preview/final_contact_sheet.png`, `animatic_640.mp4`, `hero_pose_1440.png`, `hero_barre_1440.png` ; crop de contrôle sans grain `build/v2/preview/crop_150_oidn32.png`.
- **Reste / externe** : crédits Netlify pour publier ; redémarrage OpenCode pour le MCP Brevo + vérification e-mail de vote réel ; intermédiaires `build/` non versionnés.

## DEC-096 - Ouverture MILES v2.1 : fluidité de l'animation et netteté navigateur (MP4 prioritaire)

- **Date** : 2026-12-26
- **Décidé par** : Agent A, à la demande utilisateur (vidéo molle dans le navigateur, animation peu fluide avec ralentissements trop prononcés).
- **Flou navigateur** : mesuré à l'image 150 — Laplacien moyen 1,38 pour le WebM VP9 CRF 30 contre 1,93 pour le MP4 H.264 CRF 17 et 1,89 pour l'image étalonnée ; Chrome/Firefox prenaient le WebM en premier. Correctifs : **MP4 H.264 en première `<source>`** (décodage matériel, net et fluide), WebM VP9 **CRF 24** en repli (5,31 Mo, Laplacien 1,21, encore plus mou que le MP4 mais secours), recalage `currentTime` sur la timeline GSAP seuillé à **300 ms** au lieu de 120 ms (plus de micro-seeks en lecture).
- **Fluidité animation** : caméra en **spline de Hermite/Catmull-Rom non uniforme** (vitesse continue aux clés, 0,45–1,38 u/s mesuré) au lieu de smootherstep par segment (vitesse nulle à chaque repère, chute à 0,23 puis pic à 1,6) ; entrées raccourcies (durées 1,12–1,72 s, easing sinus) ; **tour complet 2,35–4,30 s** (0,15·p + 0,85·sinus, vitesse max ~4,6°/image, sans long palier) ; sortie M/I/E/S 4,30–5,05 s en p^1,65 (au lieu de p^2,4) ; L qui se couche 4,30–4,98 s et hauteur de barre 5,42–5,90 s en sinus fluide ; boîte frontale animée 2,12–4,48 s ; les repères de post (allumage 4,98 s, blanc 5,98–6,15 s) sont conservés.
- **Nouveaux rendus** : 372 images 2560×1440 32 spp OIDN en 35 min 32 s (14:15→14:51) ; post 4 workers 788 s ; encodage MP4 CRF 17 **8,95 Mo** (16,4 s), WebM VP9 CRF 24 **5,31 Mo** (36,7 s), 720p CRF 20 **1,50 Mo**, poster 6 Ko. QA `build/v2/final/qa.json` : 372/372 EXR et PNG, 0 sombre.
- **Vérifications** : `tsc` OK ; `npm test` 72/72 ; build public `fc75220c696979cc` (139 fichiers) ; `qa-site.mjs` **QA SITE OK** : navigateur charge le **MP4 1440p** (`currentSrc` .mp4, 2560×1440), lecture réelle (currentTime 3,95 s), ouverture en **12,94 s**, portail retiré + héros affiché, skip OK, mobile 720p `contain`, repli WebGL OK ; `/apercu` charge et lit le MP4, 0 erreur ; captures `tools/intro-film/build/site-qa/`.
- **Documentation** : README v2.1 (repères, caméra, QA), Nexus `CONNAISSANCES.md` §11 (MP4 prioritaire, spline caméra, seuil 300 ms), aperçus `build/v2/preview/{final_contact_sheet.png,animatic_640.mp4,hero_pose_1440.png,hero_barre_1440.png,crop_150_oidn32.png}`.
- **Reste / externe** : crédits Netlify pour publier ; redémarrage OpenCode pour le MCP Brevo + e-mail de vote réel.

## DEC-097 - Film de presentation MILES v3 « L'idee prend corps » : cadrage 32 s 4K 120 fps, look-dev v3.0 non photorealiste -> refonte v3.1, automatiseur v3

- **Date** : 2026-12-26
- **Decide par** : Agent A (OpenCode), a la demande utilisateur. Film separe du site (le site garde son ouverture 1440p60 et son boitier interactif ; « le site on garde comme nous sommes »).
- **Cadrage valide** : 32 s, 3840x2160, 120 i/s natif, 16:9 = 3 840 images ; 10 plans (studio lettres 0-3 s ; M -> monogramme 3-5,5 s ; hero boite 5,5-8 s ; eclate + composants PC/ESP32 8-13 s ; allumage 13-15,5 s ; nature 15,5-18,5 s ; bureau 18,5-21,5 s ; salon 21,5-24,5 s ; retour lettres 24,5-27,5 s ; end-card 27,5-32 s). Lettrrage option A (meme serif retravaille, delies epaissis, M monogramme derive), zero humain, musique inedite sans voix off, prenoms **Stan & Adam** sur l'end-card, assets Poly Haven CC0 + procedural, 32 spp final / 64 spp preuves, OIDN RGB_ALBEDO_NORMAL + ACCURATE + HIGH + seed anime, passes Denoising Data en EXR MultiLayer, pas de sampling adaptatif, tests 12-24 images consecutives en lecture reelle.
- **Look-dev v3.0 (brouillon, non photorealiste)** : 10 stills 1280x720 40 spp (`tools/intro-film/build/v3/lookdev/png/shot01..10.png`), end-card (contraste WCAG median 12,64:1 ; 91,8 % des pixels du mot > 4,5:1 ; `endcard_metrics.json`), legendes 01-06 sur le plan 4, projection MILES sur le plan 8, planche `build/v3/lookdev/board/planche_look_v3.png`. Verdict utilisateur : pas photorealiste (aspect modelise). Diagnostic dans `Nexus/workspaces/recherches/miles-film-v3/DIAGNOSTIC-PHOTOREALISME.md` : geometrie trop simple, materiaux proceduraux pauvres, bleu trop sature, lumiere plate, decors peu denses ; source Squirrel View relue (textures 4K multi-echelles en metres, bump 4 echelles, ciel physique + soleil dur, EXR MultiLayer, post lineaire).
- **Refonte v3.1** : plan pilote hero boite (textures PLA 4K procedurales, biseaux reels, studio a drapeaux noirs + softboxes a degrade + light linking, HDRI enrichi), puis decors PBR 4K (Poly Haven textures), cameras/DOF, post lineaire complet, modules separes valides par planches et crops 100 % 64 spp.
- **Automatiseur v3** : `tools/intro-film/v3/auto.py` + `film_spec.json` + `README.md` ; commandes `status`, `assets`, `lookdev`, `compose`, `render` (lots avec reprise ; necessite `render_film.py` a ecrire), `encode`. Sorties lourdes sur `D:/MILES-film-v3` (C: ~14,6 Go libres, D: ~375 Go, E: ~437 Go). `auto.py status` OK : 10/10 stills look-dev, 0/3 840 images finales ; `auto.py assets` : 2 options manquantes seulement (numba, tesseract OCR).
- **Materiel** : RTX 3050 Ti Laptop 4 Go VRAM, 16 Go RAM, i7-12650H -> 4K 120 fps native = 3 840 images, rendu long en lots (estimation 20-35 h+ selon densite) ; 4 Go VRAM = risque sur decors denses 4K 32-64 spp (tester, sinon tuiles/ferme ou GPU plus gros).
- **Recherche web** : connecteur Perplexity indisponible (connexion de compte non aboutie cote interface, API payante) -> recherches gratuites par lecture directe (code Squirrel View MIT, docs Blender, API Poly Haven, articles publics).
- **Reste** : plan pilote photorealiste v3.1, `render_film.py`, audio ; credits Netlify ; Brevo (redemarrage OpenCode).

## DEC-098 - Assistant MILES : intelligence hybride (local -> cloud via Companion, abonnements/quotas) et jumelage local V1

- **Date** : 2026-12-27
- **Decide par** : Agent A (OpenCode), cadrage utilisateur : priorite C (interface) > E (boite/materiel) > F (liaison site/box/PC/mobile) > A (cerveau) > B (agent/outils) > D (voix) ; modele economique : local gratuit pour orchestrer et traiter les taches simples, taches complexes envoyees a un fournisseur cloud connecte via le site Companion ; abonnements Milescorp avec quotas par fournisseur (Groq, OpenAI, Anthropic, Gemini, etc.) ; choix LOCAL/API par l'utilisateur ; BYOK possible ; conserver et ameliorer les regles de securite ; `main` uniquement.
- **Lot A (revu 2 fois, APPROUVE AVEC RESERVES puis reserves corrigees)** : fournisseur generique `openai_compat` (HTTPS obligatoire, resolution DNS obligatoire + refus IP privees/loopback/link-local/reservees/multicast/non globales, redirections 3xx refusees, timeout borne, liste blanche d'hotes optionnelle, erreurs publiques fixes sans corps/cle/exception) ; routage par capacites (`code`, `outils`, `raisonnement`, `multitache`, `/fast` `/deep`) : simple -> local, complexe -> cloud, modes auto/local/api, fournisseur force, repli local annonce si cloud en echec ; quotas par fournisseur persistes (`provider_daily_limits` JSON, migration idempotente, `_row_to_plan`/`save_plan`, API admin), `verifier_quota` fail-closed, 403 `provider_not_allowed` distinct du 429, `add_usage` atomique (transaction/rollback) ; CLI : compte rendu unique = route reellement executee, aucun appel si route non executable ; `openai_compat` ajoute au catalogue Companion et au coffre (`DEFAULT_MODELS` vide, aucun modele invente).
- **Lot C (TASK-DEV-063, 2 revues : APPROUVE)** : jumelage local V1 - code 6 chiffres (secrets.randbelow, TTL 120 s, usage unique, comparaison temps constant, 5 essais/120 s), jeton d'appareil hache SHA-256 revocable, routes `POST pair/local/code` (boucle locale directe uniquement), `POST pair/local` (LAN direct, cookie HttpOnly, sans session), `GET pair/local/status`, `GET pair/local/devices`, `POST pair/local/revoke` ; Host/Origin locaux, refus en-tetes proxy, aucun CORS sur pair/local*, classification IP explicite, audit sans code ni jeton.
- **Preuves** : suite complete `python -m pytest -q` -> **1375 passed, 13 skipped** (192,6 s) le 2026-12-27 apres tous les correctifs ; tests cibles Lot A 256+222 passed ; Lot C 36 + 168 passed. Revues independantes (sous-agents lecture seule) : Lot C APPROUVE, Lot A APPROUVE AVEC RESERVES -> dernier correctif CLI/cible=None/catalogue/alias + priorite 403 applique et teste (209+13 passed).
- **Limites restantes** : `openai_compat` non activable depuis le formulaire `/setup` ni le Companion UI (config env/coffre : MILES_OPENAI_COMPAT_BASE_URL/MODEL/API_KEY) ; DNS resolu a la construction (rebinding partiel) ; `RemoteProvider` historique garde ses messages d'erreur par defaut ; pas d'UI box/site pour le jumelage, pas de test LAN reel avec capture ; branchement `miles.py` d'un RoutingProvider de production et gateway MILES Cloud/abonnements a faire (TASK-DEV-077 IN_PROGRESS).
- **Git** : commit a suivre sur `main` (Milescorp) - fichiers app/ai_providers, app/routing, app/config, app/interface/{cli,companion}, tests.

## DEC-099 - Assistant MILES : openai_compat activable Companion + quotas par fournisseur, planificateur de routines, voix Vosk/Piper CLI

- **Date** : 2026-12-27
- **Decide par** : Agent A, priorite utilisateur C (interface) > E > F > A > B > D ; travail en sous-agents + revues independantes.
- **openai_compat / Companion** : `provider_config.PROVIDERS_SUPPORTES` passe a 5 (`openai_compat`, variables `MILES_OPENAI_COMPAT_API_KEY/_MODEL/_BASE_URL` + alias) ; validation stricte cle/modele/URL (HTTPS, port 1..65535, identifiants/query/fragment/local/prive/hotes numeriques ambigus refuses, messages sans URL ni cle) ; `/setup` accepte `base_url` + `openai_compat` (champ ajoute) ; `POST /api/companion/admin/providers/key` autorise la cle uniquement en boucle locale directe (controle avant lecture du secret, refus proxy etendu + Host loopback + ::ffff) ; ecriture URL avant coffre avec rollback ; `activate()` sans effet partiel ; catalogue/status exposent `base_url` validee ; `provider_daily_limits` edite via `POST /api/companion/admin/plans/save` (entier strict 0..10_000_000, fournisseurs connus) et relu dans `plan_summary`.
- **Planificateur de routines** : nouveau `app/interface/companion/routines.py` (frequences hourly/daily/weekly/interval 1..10080 min, enabled, next_run_at, last_run_at, due_routines, mark_run, run_routine, run_due, CRUD valide, SQL parametre) + migration SQLite idempotente (anciennes routines forcees `enabled=0` avant backfill ; `store.py` DEFAULT 0) ; routes GET (filtre proprietaire, admin voit tout), POST, PATCH/POST update, toggle, run, DELETE ; droits createur ou admin ; `/run` n'appelle `/mission` que si proprietaire/admin ET forfait/fournisseur/quota valides (403 sinon, execution non marquee) ; `_gate_ok` sur PATCH/DELETE ; audit expurge ; DST documente non gere.
- **Voix locale Vosk/Piper + CLI** : moteur factorise `app/voice/engine.py` (subprocess liste d'arguments sans shell, env minimal, timeouts 1..300 s, WAV 16 kHz mono 16 bits <= 15 s / 700 Ko, limites texte 1200 car., sortie 4 Mio, aucun reseau) ; `VoskPiperVoice` dans `app/voice/base.py` (available/status/transcribe/synthesize, micro optionnel sounddevice) ; `companion/voice_local.py` delegue sans changer son API ; CLI `/voice on|off|status`, `/listen [fichier.wav]`, `/say <texte>` (WAV dans data/voice/, surcharge env), voix desactivee par defaut, erreurs claires si binaires/modeles absents ; `_get_voice` dans try, arguments surnumeraires refuses, Vosk verifie avant capture micro.
- **Revues independantes** : voix APPROUVE AVEC RESERVES -> 4 mineurs corriges (81 tests voix/CLI) ; routines APPROUVE AVEC RESERVES -> 2 majeurs corriges (migration enabled=0 sur vrai ancien schema, droits createur/admin + /run controle, 29 tests routines, 202 tests companion) ; openai_compat/quotas APPROUVE AVEC RESERVES -> 4 mineurs corriges (port 0/hotes ambigus, quotas stricts, atomicite, en-tetes proxy, 140 tests).
- **Preuves** : suite complete `python -m pytest -q` -> **1477 passed, 13 skipped** (203,5 s) le 2026-12-27 apres tous les correctifs.
- **Limites restantes** : pas de daemon de planification (cron/tache externe doit appeler due_routines/run_due ; run_due non atomique) ; frontend Companion `dist/` non reconstruit (nouvelles options via /setup ou API admin locale) ; `miles.py` pas encore branche sur OpenAICompatibleProvider ni RoutingProvider de production ; resolution DNS a la construction/sonde (rebinding partiel) ; RemoteProvider historique inchange ; wake word et micro/haut-parleur reels non testes ; binaires Vosk/Piper reels non executes ; gateway MILES Cloud/abonnements a construire (TASK-DEV-077).
- **Git** : commit a suivre sur `main` (Milescorp).

## DEC-100 - Assistant MILES : branchement production miles.py, memoire automatique, fondations passerelle MILES Cloud

- **Date** : 2026-12-27
- **Decide par** : Agent A, travail autonome en sous-agents + revues independantes + boucle de correction.
- **Branchement production miles.py** : `_build_provider` gere `openai_compat` (priorite coffre pour cle/modele, URL unique MILES_OPENAI_COMPAT_BASE_URL / MILES_REMOTE_BASE_URL si actif ; valeurs blanches = absentes, regle DEC-017 ; avertissements sans secret) ; `MILES_ROUTER=1` construit un `RoutingProvider` de production (LocalProvider + cloud configures parmi groq/openai/anthropic/gemini/openai_compat, ordre stable, mode MILES_ROUTING_MODE auto/local/api) ; sans MILES_ROUTER comportement historique inchange ; aucune sonde HTTP a la construction (une resolution DNS de validation pour un hote nomme, documentee). Revue : APPROUVE AVEC RESERVES (3 mineurs) -> corriges (base_url source unique, valeurs blanches, test DNS mocke) ; 18 tests dedies.
- **Memoire automatique** : `app/memory/auto_memory.py` (resume de session extractif borne 600 car. et expurge phrase par phrase ; extraction FR prudente en `hypothese` `auto:*` : explicite 0,95 / identite 0,90 / projet 0,85 / preference 0,80 ; dedup normalisee + Jaccard 0,8 ; max 5/session ; contenu <= 200 car. ; TTL 30 j ne purgeant pas les faits ; promotion en `fait` uniquement par `/confirmer-auto <id>` avec proprietaire explicite) ; CLI `/resume`, `/souvenirs-auto`, `/confirmer-auto` (arguments surnumeraires refuses), generation non bloquante en fin de session (EOF/Ctrl+C//quit). Revue : APPROUVE AVEC RESERVES -> majeur corrige (fuite secrets FR dans /resume : marqueurs + redaction, phrase masquee) + mineurs (marqueurs colles, docstring horloge, isolation API, tests) ; 45 tests memoire auto, 190 avec selection.
- **Fondations passerelle MILES Cloud** : nouveau paquet `app/miles_cloud/` (stdlib) : `models.py` (plans local/cloud_standard/cloud_premium configurables, prix/quotas par defaut NEUTRES None/0, validation stricte, 3 plans max, tarifs en micro-centimes), `storage.py` (SQLite WAL, BEGIN IMMEDIATE, busy_timeout), `tenants.py` (jetons box `mc_...` remis une fois, haches SHA-256, comparaison temps constant, rotation/revocation), `vault.py` (coffre injectable, valeurs masquees), `metering.py` (quotas jour/mois/fournisseur fail-closed, reservations atomiques authorize_and_reserve/finalize/release, hausse de palier en attente sans approved=True, approve_upgrade exige approved_by humain), `gateway.py` (MilesCloudGateway : jeton -> plan -> choix fournisseur deterministe cout/latence/ordre -> UN seul appel upstream.chat avec cle du coffre -> usage/coût ; erreurs publiques fixes sans secret ; aucune hausse automatique). Revue : APPROUVE AVEC RESERVES (4 mineurs documentes : tracabilite approved_by sur assign_plan approved, reservation non liberee si finalize echoue, format hex du hash dans TenantStore.verify, authorize lecture hors transaction).
- **Preuves** : suite complete `python -m pytest -q` -> **1636 passed, 13 skipped** (212,3 s) le 2026-12-27 ; tests cibles : production 97, memoire 190, cloud 96. Aucun secret, aucun paiement, aucun reseau reel.
- **Decisions humaines restantes (arret)** : prix/quotas/devise/marge des plans (plancher 15,50 EUR non publie), fournisseurs/modeles/tarifs officiels par plan, comptes + cles API reels et coffre de production, prestataire de paiement/facturation/TVA, hebergement/exploitation TLS/audit passerelle, consentement/confidentialite/CGU, provisioning initial des jetons box, UI d'administration centrale / rebuild frontend Companion dist, branchement de la passerelle au Companion, PC Ryzen/Tailscale, micro/binaires voix reels.
- **Git** : commit a suivre sur `main` (Milescorp).

## DEC-101 - MILES Cloud : serveur HTTP + client box ; outil action_http_get controle ; cahier des charges v0.2

- **Date** : 2026-12-27
- **Decide par** : Agent A, travail autonome (sous-agents + revues independantes + corrections), sur la base du cahier des charges v0.2 (commit 511a372).
- **Passerelle MILES Cloud <-> box** : `app/miles_cloud/http_api.py` (stdlib ThreadingHTTPServer) : `POST /v1/chat` (JSON borne 256 Kio, JSON strict sans doublons/NaN/Inf, champs inconnus refuses, jeton Bearer ou champ sans divergence, 413/415/400/401/402/403/429/502/503/500/408, en-tetes no-store/nosniff/Referrer-Policy, timeout socket borne, send_error surcharge -> tout en JSON public fixe sans echo dangereux, logs methode/chemin/statut seulement) + `GET /health` ; config dict/fichier strict/env, cles fournisseur uniquement via EnvVault, upstream absent -> 502 fail-closed ; pas de TLS integre (reverse proxy HTTPS en prod). `app/ai_providers/miles_cloud.py` : client `MilesCloudProvider` (POST /v1/chat Bearer, HTTPS hors loopback, zero DNS a la construction, jeton jamais dans name/repr/erreurs, erreurs fixes from None, availability_probe /health sans jeton, compatible RoutingProvider clouds=...). Registre : build_provider("miles_cloud") ajoute hors FABRIQUES/fournisseurs_soutenus(). Revues : APPROUVE AVEC RESERVES (4 mineurs) -> corriges (methodes inconnues JSON 405/404, charger_config strict, docstring registry, tests 503/500/408 + concurrence HTTP reelle). Tests : 287 passed selection, 100 apres correctifs.
- **Outil web controle `action_http_get`** : `app/tools/http_get.py` (http/https seulement, HTTPS hors loopback, HTTP loopback seulement allowlist + option explicite, refus identifiants/fragments/controles/ports exotiques, resolution DNS obligatoire + refus prive/loopback/link-local/reserve/multicast/non global, allowlist `*.` bornee, redirections 3xx refusees, proxys desactives, TLS verifie, GET seul sans cookie/auth, timeout global mural 1..30 s + DNS borne, taille 1..256 Kio lue en flux, troncature + sanitize_text puis borne finale <= max_bytes, erreurs fixes from None, audit par empreinte) ; **epinglage DNS** : resolution unique, choix d'une IP publique validee, connexion socket vers cette IP litterale en conservant Host d'origine + SNI/validation TLS sur l'hote d'origine (anti-rebinding). Enregistre dans builtin.py : MEDIUM + confirmation, read_only, hors READ_ONLY_TOOLS, permission dediee `reseau_lecture` (deny-by-default, KNOWN_PERMISSIONS). Revues : APPROUVE AVEC RESERVES (1 majeur DNS rebinding + 4 mineurs) -> corriges (pinning DNS, timeout global, from None, taille, test limite politique sous-chaine hors perimetre documentee). Tests : 44 dedies, 217 selection.
- **Cahier des charges** : `docs/specs/CAHIER_DES_CHARGES_V0_2.md` (liste utilisateur complete + ajouts proposes [PROPOSE] + statuts + preuves + decisions humaines).
- **Preuves** : suite complete `python -m pytest -q` -> **1718 passed, 13 skipped** (221,3 s) le 2026-12-27.
- **Limites** : pas de TLS integre/hebergement ; pas de daemon de routines ; frontend dist non reconstruit ; politique d'outils par sous-chaine peut bloquer des URLs legitimes (runbook/script/token dans le chemin, hors perimetre http_get) ; `reseau_lecture` non accordee par defaut ; limites humaines inchangees (prix/quotas/paiement/comptes/cles/hebergement).
- **Git** : commit a suivre sur `main` (Milescorp).
## DEC-102 - Déclencheur de routines (cron), rétention des releases (2 semaines), auto-critique et évaluations FR/EN

- **Date** : 2026-12-28
- **Décidé par** : Agent A (sous-agents builders + revues indépendantes + corrections, aucun commit par les sous-agents).
- **Déclencheur de routines** : `scripts/run_due_routines.py` (stdlib) ouvre la base Companion via `companion.store.Store` (COMPANION_DB/`--db`), verrou exclusif portable `msvcrt`/`fcntl` (`<base>.routines.lock`, libéré en `finally` ; fichier inaccessible → code 1, verrou détenu → code 3), lanceur HTTP local `POST /mission` via `MilesClient` (jeton env/`.env` jamais journalisé, `--timeout` borné 0 < t ≤ 3600, login compris), `--now` borné 1970-2100, codes 0/1/2/3/4, journaux sans objectif/réponse/secret. `--dry-run` = base en lecture seule (`mode=ro`, aucun verrou/création/migration, base absente refusée code 1 ; SQLite peut créer ses annexes WAL/SHM). Unités `hardware/packages/pc-miles/miles-routines.{service,timer}` et `scripts/cron/miles-routines.example` fournies non activées. Contrôles forfait/quota du Companion court-circuités (appel direct) ; échec non marqué → retenté au tick suivant.
- **Rétention des releases** : `scripts/release_retention.py` (stdlib, manifeste JSON `releases/retention-manifest.json` ignoré par Git) : `register` (SHA-256 + taille, `retire_at = published_at + 14 jours`), nouvelle version = principale, ancienne = précédent avec `retire_at = publication nouvelle + 14 jours`, `list` (actif/précédent/expiré), `prune` dry-run par défaut puis `--apply` limité aux expirés non principaux du manifeste avec vérification SHA-256, refus chemins absolus/`..`/`\`/liens symboliques (y compris intermédiaires)/hors racine, journal JSONL, `check`. Aucun verrou concurrent documenté dans le script.
- **Auto-critique** : `app/core/self_check.py` (`verifier_reponse(provider, question, reponse, critique_provider=None, max_chars=4000)` positionnels ou nommés) : prompt de critique borné/expurgé (`sanitize_text`), second passage via `critique_provider` ou même provider, parse tolérant (`VERDICT: OK|CORRIGER`, variantes dont CORRIGÉE, `CONFIANCE`, `NOTES`, `REPONSE`), repli sûr sans lever (verdict `inconnu`, réponse d'origine, type d'exception seul), aucun réseau direct. Non branché dans la CLI (lot ultérieur).
- **Évaluations FR/EN** : `evals/golden_fr_en.jsonl` (17 cas : 9 FR, 8 EN, 7 catégories), `scripts/run_evals.py` (scoring lexical, options `--provider fake|local|remote|openai_compat`, `--config`, `--json-out`, `--limit`, `--dry-run`, `--golden`, rapport JSON + résumé, codes 0/1/2). Les providers réels (`local`, `remote`, `openai_compat`) refusent une configuration absente/incomplète (code 2, aucun appel réseau) — valeurs par défaut non comptées.
- **Revues** : routines/rétention APPROUVÉ AVEC RÉSERVES → réserves corrigées (dry-run lecture seule, erreur de verrou, timeout login, doc concurrence, lien intermédiaire, bornes `--now`) ; auto-critique/évals APPROUVÉ AVEC RÉSERVES → réserves corrigées (local non configuré refusé sans réseau, signature positionnelle, robustesse `getattr`/`str`, verdict CORRIGÉE).
- **Preuves** : suite complète `python -m pytest -q` → **1806 passed, 14 skipped** (262,13 s) le 2026-12-28 ; `python scripts/run_evals.py --dry-run` OK (17 cas).
- **Limites** : routines externes nécessitent `miles.service` actif et jeton `.env` ; évaluation purement lexicale (pas de juge sémantique) ; frontend Companion `dist/` non reconstruit ; verrou concurrent absent sur `release_retention`.
- **Git** : commit sur `main` (Milescorp).

## DEC-103 - IA locale prioritaire (1.4.1) : Ollama installe par miles-prepare, forfait gratuit local, bascule A/B multi-noyaux

- **Date** : 2026-12-31
- **Decide par** : Agent A, a la demande utilisateur (hello -> erreur « aucun fournisseur » sur la box apres OTA 1.4.0).
- **Constat** : le rootfs 1.3.1/1.4.0 ne contient plus Ollama ni le modele qwen2.5:3b (port 11434 ferme) ; Companion excluait `local` des fournisseurs des forfaits (gratuit = groq uniquement) ; le slot B 1.4.0 ne demarrait pas depuis le slot A 1.3.1 car `miles-ab-grub-refresh` ecrivait le noyau du slot courant (6.12.122) dans l'entree B qui contient 6.12.123.
- **Decisions** :
  1. **Forfaits** : `local` entre dans `PLAN_PROVIDERS` ; gratuit = `local` prioritaire puis `groq` ; payants = cloud puis `local` en repli ; migration unique `plans_local_v1` (table `schema_migrations`) ajoute `local` aux forfaits par defaut existants sans ecraser les choix ulterieurs de l'admin.
  2. **Compte** : un compte sans aucun forfait recoit automatiquement le forfait gratuit a la connexion / au chargement de `/me` (jamais sur un forfait pending/expire/payant) ; `POST /api/companion/message` et les routines incluent `local` dans les fournisseurs disponibles.
  3. **Runtime local** : `miles-prepare.sh` installe Ollama si absent (script officiel), pointe `OLLAMA_MODELS` vers `/var/lib/miles-data/ai/ollama/models` (limites 1 modele / 1 parallele / keep-alive 2m) et telecharge `MILES_LOCAL_MODEL` (defaut `qwen2.5:3b`) ; `TimeoutStartSec=3600`. Le marqueur passe a `miles-prepare-1.4.1.done`.
  4. **A/B multi-noyaux** : `miles-ab-grub.cfg` separe `@@KERNEL_A@@`/`@@KERNEL_B@@` et `@@INITRD_A@@`/`@@INITRD_B@@` ; `miles-ab-grub-refresh` detecte le noyau de chaque slot (montage ro temporaire du slot inactif). Pour la premiere bascule depuis l'ancien A 1.3.1, le rootfs 1.4.1 embarque des alias `vmlinuz-6.12.122`/`initrd.img-6.12.122` copies du 6.12.123 reel.
  5. **fstab** : les entrees MILES_AI/MILES_SITE/MILES_MEDIA et swap recoivent `nofail,x-systemd.device-timeout=5s` (absentes sur les box installees avant le schema 9 partitions ; sans cela systemd entre en mode urgence et la box devient injoignable au premier boot du slot B). `miles-ab-setup` ecrit aussi ces options pour les installations futures.
  6. **Version** : 1.4.1 ; build rootfs ab18 + bundle RAUC signe verifie (SHA-256 `f18a8454...7d50`), manifeste prive `Miles-corp/miles-iso-private` / tag `bundles` signe ECDSA.
- **Preuves** : 127 tests cibles OK (`test_companion_local_provider`, plans, routines, providers, ab_controller, box_prepare, miles_api_integration) ; `tsc` OK, tests front 95/95, build Companion controle OK ; `bash -n`/`sh -n` OK ; `rauc info --keyring` : signature inline verifiee, version 1.4.1 ; manifeste `Verified OK`.
- **Limites** : Ollama et le modele (~3,4 Go) sont telecharges au premier boot 1.4.1 (reseau requis, service oneshot jusqu'a 1 h) ; pas de test QEMU complet du nouveau bundle avant publication ; le modele cible `bonsai-2:9b` (DEC-080) n'est pas encore utilise.
- **Git** : commit sur `main` (Milescorp).

## DEC-104 - ISO 1.4.1 ab18 : correctifs IA locale, A/B multi-noyaux et fstab nofail integres

- **Date** : 2027-01-01
- **Decide par** : Agent A, a la demande utilisateur (continuer ISO + site apres correctif 1.4.1).
- **ISO** : 
eleases/miles-debian13-autoinstall-20270101-ab18.iso (901 054 464 o, SHA-256 2121530344a62031bcd4e9999662272786217ff6aaa2f7904106169cef5369ae) construite sous WSL avec uild-iso.sh (BUILD_RC=0), payload 825 fichiers / 29 281 Ko. Contient version 1.4.1, miles-prepare Ollama + modele local, plans_local_v1 / forfait gratuit local, miles-ab-grub.cfg noyaux A/B separes, alias 6.12.122 et stab nofail. md5sum -c md5sum.txt OK apres extraction complete ; empreintes SHA256-ISO-SUMS et SHA256-miles-debian13-autoinstall-20270101-ab18.txt ecrites.
- **Nettoyage** : ISO ab17 supprimee (858,3 Mo liberes) ; bundle 1.4.1 et ISO ab18 conserves.
- **Site** : verification 	sc OK, tests front 95/95, API 40/40, build copie publique VITE_PUBLIC_COPY=1 OK (186 fichiers, source_hash 7314cfad05765b8).
- **Limites** : installation QEMU complete de l'ISO ab18 non relancee (validation ab17 de reference) ; Ollama + modele (~3,4 Go) telecharges au premier boot.
- **Git** : documentation/rapport a suivre sur main (Milescorp).

## DEC-105 - Correctif 1.4.1 ab18 (.env local, nettoyage modeles, configuration materielle), Roomba automatisee et outils lecture seule

- **Date** : 2027-01-01
- **Decide par** : Agent A / sous-agents (ISO, Roomba) + verification agent principal.
- **Correctif 1.4.1** : miles-provision.sh ecrit un .env local complet (MILES_PROVIDER, MILES_LOCAL_MODEL=qwen2.5:3b, MILES_LOCAL_BASE_URL, MILES_LOCAL_TIMEOUT) ; miles-prepare.sh migre un .env existant sans ecraser un choix personnalise, redemarre miles.service si modifie, supprime les modeles Ollama autres que le modele configure, attend Companion jusqu'a 30 s ; miles-ab-setup ajoute nofail au swap ; miles-backend-box.service lit backend.env (cle generee non journalisee). ISO ab18 finale SHA-256 8d3d1b35...2117a (901 054 464 o, Companion ddf392b5, Roomba UI/API, roomba_tools, helper Wi-Fi) ; bundle final a35a0f94...c300553 (1 104 471 412 o) signe RAUC verifie ; bundle prive et manifeste public ab-latest.json/.sig remplaces et verifies (telechargement public a35a0f94..., 1 104 471 412 o). Limites : une box deja en 1.4.1 avec l'ancien bundle ne verra pas automatiquement un bundle 1.4.1 corrige (RAUC exige une version >) ; ISO non uploadee dans isos ; hello reel a valider sur CPU natif/box.
- **Roomba** : decouverte UDP irobotmcs, modele via SKU, controle MQTT/TLS local (app/devices/roomba.py) ; mise en service automatisee (roomba_setup.py) : scan LAN renforce, bascule AP de setup Roomba-<BLID>/iRobot-<BLID> via helper Wi-Fi privilegie (setup_ap_enter/setup_ap_leave, profil ouvert temporaire 0600, nettoyage, retour miles-wifi sans toucher autoconnect), echange mot de passe local TLS 8883, provisioning Wi-Fi MQTT/TLS, retour maison et verification ; action physique unique HOME+SPOT/DOCK+SPOT ; modeles Matter v4 non pris en charge. API Companion admin (roomba_api.py + routes, job unique en memoire, PSK ephemere, audit expurge) et panneau admin dans /reseau (RoombaCard.tsx). Outils MILES lecture seule roomba_list/roomba_state (LOW, lecture_systeme, aucun secret) ; commandes physiques non exposees tant que permission dediee/confirmation non arbitrees.
- **Identite/confiance** : prompt systeme MILES v2 (acces indirect uniquement via outils autorises, pas de demande/divulgation de secrets) ; specification docs/specs/MILES_IDENTITY_AND_TRUST_V1.md (contrat d'identite, frontiere cloud, registre appareils) ; suite d'outils Roomba/ESP32 derriere le meme registre.
- **Telegram** : veilles automatiques des commentaires Reddit supprimees ; l'utilisateur envoie un commentaire au bot, tools/telegram_inbox.py le met en file, l'agent repond avec une proposition (jamais de publication Reddit automatique) ; guide qualite GUIDE-REPONSES-QUALITE.md. Posts J2/J3 conserves.
- **Tests/preuves** : 91 tests Companion/Roomba/helper initiaux puis 68 tests outils Roomba/hardware + 73 orchestrateur + 3 dist Companion OK ; QEMU ab18 FAILED_COUNT=0, miles-prepare-1.4.1.done, Ollama qwen2.5:3b seul, hello non termine en TCG 2 Go (a valider sur CPU natif/box) ; UI Roomba testee en Playwright (API simulee).

## DEC-106 - Frontiere de confiance cloud (premiere barriere) : message courant seulement en mode identite MILES

- **Date** : 2027-01-01
- **Decide par** : Agent A, autonomie 2h30 (demande utilisateur : les IA cloud ne doivent pas collecter ni recevoir les donnees de l'agent/box).
- **Decision** : dans `WebApp.send_message(identity=True)` (chemin Companion), si le fournisseur n'est pas `LocalProvider`, le contexte transmis est construit uniquement avec `MILES_SYSTEM_PROMPT` + le message utilisateur courant ; l'historique de conversation et les reponses precedentes restent stockes localement et ne sont jamais envoyes au fournisseur distant. Le fournisseur local Ollama conserve l'historique local complet. Les mentions de fournisseurs/modeles restent masquees par `enforce_identity`.
- **Tests** : `tests/test_cloud_context_boundary.py` (2 tests : cloud ne recoit pas le message precedent ; local conserve l'historique) + non-regression 61 tests (`plans_keyvault`, `local_provider_http`, `companion_local_provider`, `companion_server`, `miles_routing_production`).
- **Limites / suite** : pas encore d'extraits explicites consentis, ni d'intentions d'outils structurees, ni d'audit par appel, ni de suite de conformite multi-fournisseurs ; les ISO/bundle 1.4.1 publies sont anterieurs a ce durcissement (a embarquer dans le prochain build/1.4.2).
- **Git** : commit `a986313` sur `main` (Milescorp).

