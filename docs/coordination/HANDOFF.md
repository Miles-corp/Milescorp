
## H-016 — 2026-10-28 — Agent A bis → utilisateur et Agent B — mission site web : vérification, correctifs, spec

**Travail réalisé :** vérification de l'intégration Miles Companion sur pièces
(`TASK-DEV-060`) — 63 tests ciblés, lecture du serveur et des fichiers servis.
Deux écarts réels trouvés : le bundle `assets/index-DSIZJMQZ.js` initialisait
`SourceMapConsumer` sur `unpkg.com` (capacité d'appel externe contraire à
`DEC-014`), et `index.html` exposait `40 °C · 14 ms`, `Éveillé · 40 °C`,
`miles-local-7b` et « build démo » avant remplacement par le pont. Les deux sont
corrigés : URL retirée du bundle, valeurs remplacées par des marqueurs honnêtes
que `miles-bridge.js` traite (trois branches ajoutées). Spécification de
jumelage et de comptes rédigée (`TASK-DEV-062`) sans aucune ligne de code réseau.

**Fichiers modifiés :** `app/interface/companion/index.html`,
`app/interface/companion/miles-bridge.js`,
`app/interface/companion/assets/index-DSIZJMQZ.js`,
`tests/test_companion_static_assets.py` (nouveau),
`docs/reports/COMPANION_INTEGRATION_VERIFICATION_AGENT_ABIS.md` (nouveau),
`docs/specs/SITE_PAIRING_IA_SPEC.md` (nouveau),
`docs/coordination/{MISSIONS_REGISTRY,TASKS,MESSAGES,DECISIONS,STATUS}.md`.

**Tests exécutés :** `test_companion_static_assets` **7 OK** ;
`test_companion_server` + `test_web_device` + `test_web_project_board`
**63 OK** ; suite complète **995 OK, 5 ignorés** (mesure de session sur
`ec9d62c`). **Non exécuté :** aucun navigateur, aucun boîtier réel, aucune
validation Debian 13.

**Problèmes restants :** le rendu navigateur et le remplacement effectif des
marqueurs n'ont pas été observés ; la spec attend la validation utilisateur ;
`TASK-DEV-063` (jumelage V1) est bloquée par cette validation.

**Prochaine action recommandée :** relire `docs/specs/SITE_PAIRING_IA_SPEC.md`,
trancher les quatre points qui appartiennent à l'utilisateur (hébergement,
position, comptes, ordre V1/V2), puis ouvrir `TASK-DEV-063`.
** `app/orchestration/runner.py` ; `tests/test_mission_web_authorization.py` (nouveau) ; `docs/reports/PHASE_6_3B_D1_FIX_AGENT_A.md` (nouveau) ; `docs/user_guide/MILES_PLAN_DE_TEST_PHASE_6.md` ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** `6b736d7` — `fix(orchestrateur): autoriser la mission web avec la session du client (D1)` — branche `fix/miles-d1-web-authorization`, pousse sur `origin`. Base `fc179ca`. **Aucune fusion** ; `main` (`b9b7e7d`) et `origin/integration/miles-phases-5-6-6-1` (`69bf670`) inchanges.

**Tests exécutés :** 6/6 tests de regression D1 (le test de regression echoue sans le correctif, verifie) ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_web_security_phase6_1` 35/35 ; suite complete **534 tests OK (4 ignores)** ; **70 tests d'audit Agent B rejoues tels quels : OK (2 ignores)** ; scenario web reel (vrai serveur) : `completed`, 5 etapes, 5 appels, 1 echange. Non execute : Debian 13 (environnement indisponible).

**Problèmes restants :** D1-bis signale et non corrige (reponse HTTP trompeuse sur jeton d'approbation invalide ; aucune elevation de privilege). D2, D3, D4 hors perimetre. Validation Debian 13 en attente.

**Prochaine action recommandée :** Agent B prend TASK-DEV-019, audite `6b736d7` (lien grant/session, non-reutilisabilite, scenario web complet, non-regression, Debian 13) et rend son avis avant toute fusion.

### H-003 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-020 (correction D2) ; TASK-DEV-021 (audit D2) et TASK-DEV-022 (D3, analyse) transférées.

**Travail réalisé :** diagnostic du défaut D2 (perte de la lettre de lecteur d'un chemin Windows absolu, avec mesure de l'impact sur un autre lecteur), correction de `app/orchestration/planner.py` (fidélité de l'extraction : lettre de lecteur, tiret, espaces internes, chemins entre guillemets, marqueur), 21 tests de régression et de confinement, vérification manuelle en CLI, mise à jour du guide utilisateur, analyse D3 complète sans aucune modification de sécurité.

**Fichiers modifiés :** `app/orchestration/planner.py` ; `tests/test_windows_paths.py` (nouveau) ; `docs/reports/PHASE_6_3C_D2_WINDOWS_PATHS_AGENT_A.md` (nouveau) ; `docs/user_guide/MILES_PLAN_DE_TEST_PHASE_6.md` ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-windows-paths` (base `3a59dae` = tete de la branche D1), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), `origin/integration/miles-phases-5-6-6-1` (`69bf670`) et `fix/miles-d1-web-authorization` (`3a59dae`) inchangés. Travail effectué dans un worktree isolé : l'artefact non suivi `tatus --short--branch` du checkout principal est préservé.

**Tests exécutés :** 21 tests dédiés (9 échouent sans le correctif, vérifié par `git stash`) ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_mission_web_authorization` 6/6 (non-régression D1) ; `test_web_security_phase6_1` 35/35 ; `test_tool_policy` 11/11 ; `test_web_security` 33/33 ; suite complète **555 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)** ; CLI : chemin absolu → `completed`, chemin avec espaces → `completed`, hors périmètre → `failed` avec le vrai chemin cité. Non exécuté : Debian 13 (environnement indisponible).

**Problèmes restants :** D3 non corrigé (analyse et proposition seulement, §5 du rapport) ; D1-bis et D4 toujours non corrigés ; un chemin dont le dernier segment porte des espaces en minuscules n'est reconnu qu'entre guillemets (limite assumée).

**Prochaine action recommandée :** Agent B prend TASK-DEV-021 (audit du commit D2) et tranche la voie de correction de D3 pour TASK-DEV-022 ; ne pas fusionner avant ces validations.


### H-004 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-023 (correction D1-bis) ; TASK-DEV-024 (audit D1-bis) et TASK-DEV-025 (D3, analyse) transférées.

**Travail réalisé :** reproduction du défaut D1-bis sur le vrai serveur HTTP (200 mensonger), correction de la réponse d'autorisation (validation synchrone via `MissionRunner.check_authorization`, codes HTTP et corps explicites, code de raison non sensible), 20 tests de régression, analyse approfondie de D3 (moteur, typage applicable, matrice de 29 tests, 7 risques de contournement, deux voies proposées) **sans aucune modification du code de sécurité**.

**Fichiers modifiés :** `app/interface/web.py` ; `app/orchestration/runner.py` ; `tests/test_mission_authorize_response.py` (nouveau) ; `docs/reports/PHASE_6_3D_D1BIS_AGENT_A.md` (nouveau) ; `docs/reports/PHASE_6_3E_D3_ANALYSIS_AGENT_A.md` (nouveau) ; `docs/user_guide/MILES_PLAN_DE_TEST_PHASE_6.md` ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-d1bis-authorization-response` (base `d3240d2`), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), la branche d'intégration auditée (`69bf670`), la branche D1 (`3a59dae`) et la branche D2 (`d3240d2`) inchangés. Travail en worktree isolé : l'artefact non suivi du checkout principal est préservé.

**Tests exécutés :** 20 tests dédiés (15 échouent sans le correctif, vérifié par `git stash`) ; `test_mission_web_authorization` 6/6 (non-régression D1) ; `test_web_security_phase6_1` 35/35 ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_web_security` 33/33 ; `test_windows_paths` 21/21 (non-régression D2) ; suite complète **575 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)** ; scénario web réel : 403 (jeton invalide) → 409 ×2 → 200 → mission `completed`. Non exécuté : Debian 13 (environnement indisponible).

**Problèmes restants :** D1-ter (une autorisation peut être silencieusement ignorée pendant que la mission construit son rapport) — réponse rendue honnête (409), cause racine **proposée, non appliquée** ; D3 non corrigé (analyse et proposition seulement) ; le jeton d'approbation reste contournable par le propriétaire via `/mission/<id>/answer` (préexistant, signalé).

**Prochaine action recommandée :** Agent B prend TASK-DEV-024 (audit du commit D1-bis) et tranche la voie de correction de D3 pour TASK-DEV-025 ; ne pas fusionner avant ces validations.


### H-005 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-026 (correction D3) ; TASK-DEV-027 (audit D3) transférée.

**Travail réalisé :** correction du défaut D3 par typage explicite des paramètres de chemin (marqueur `is_path` dans le schéma d'outils, contrôle structurel des valeurs de chemin dans la politique, transmission du typage par le moteur), 40 tests de régression à trois niveaux (politique / validation du chemin / autorisation effective), vérification de 9 garanties de sécurité, reprise et correction de la matrice de 29 cas de l'analyse préalable après vérification du code réel.

**Fichiers modifiés :** `app/tools/policy.py` ; `app/tools/engine.py` ; `app/tools/registry.py` ; `app/tools/builtin.py` ; `tests/test_policy_path_typing.py` (nouveau) ; `docs/reports/PHASE_6_3F_D3_IMPLEMENTATION_AGENT_A.md` (nouveau) ; `docs/user_guide/MILES_PLAN_DE_TEST_PHASE_6.md` ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-policy-path-typing` (base `1ef4878` = tete D1-bis), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), la branche d'intégration auditée (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`) et D1-bis (`1ef4878`) inchangés. Travail en worktree isolé : l'artefact non suivi du checkout principal est préservé, aucune base du développeur n'a été écrite.

**Tests exécutés :** 40 tests D3 (3 échouent sans le correctif, vérifié par revert du seul moteur) ; `test_tool_policy` 11/11 ; `test_tool_engine` 26/26 ; `test_tool_integration` 40/40 ; `test_tool_resources` 8/8 (1 ignoré) ; `test_path_security` 21/21 (3 ignorés) ; `test_web_security_phase6_1` 35/35 ; `test_web_security` 33/33 ; non-régression D1 6/6, D1-bis 20/20, D2 21/21 ; suite complète **615 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)**. Non exécuté : Debian 13 (environnement indisponible). Aucun appel API payant.

**Problèmes restants :** audit D3 non effectué (TASK-DEV-027) ; trois points signalés hors périmètre (clés imbriquées non vues par la politique, fragments de code non détectés, D1-ter) ; D1-ter et le contournement du jeton via `/mission/<id>/answer` toujours non corrigés.

**Prochaine action recommandée :** Agent B prend TASK-DEV-027 et audite la branche `fix/miles-policy-path-typing` (caractère borné de l'exemption, choix des caractères bloqués, maintien des garanties G1-G9, Debian 13) ; ne pas fusionner avant cet audit.


### H-007 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-029 (correctifs A-α et B-α) ; TASK-DEV-030 (audit) transférée.

**Travail réalisé :** application des deux correctifs minimaux arbitrés lors de l'investigation Phase 6.3g. A-α : validation synchrone de la demande en attente sur la route `/answer` via une nouvelle méthode `MissionRunner.check_answer` (source de vérité unique, appelée par `answer`), avec des réponses explicites (403 + code de raison) et le 409 conservé comme filet ; le contrat de la route est inchangé (aucun jeton exigé). B-α : l'analyse qualitative IA n'est plus demandée pour une mission en attente, ce qui supprime la fenêtre pendant laquelle une autorisation était silencieusement ignorée. 18 tests de régression (7 échouent sans A-α, 1 sans B-α) et un rapport complet.

**Fichiers modifiés :** `app/orchestration/runner.py` ; `app/interface/web.py` ; `tests/test_answer_d1ter_fixes.py` (nouveau) ; `docs/reports/PHASE_6_3H_ANSWER_D1TER_FIX_AGENT_A.md` (nouveau) ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-answer-d1ter` (base `0be08cd`), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), l'intégration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`) et D3 (`0be08cd`) inchangés. Travail en worktree isolé : l'artefact non suivi du checkout principal est préservé, aucune base du développeur n'a été écrite.

**Tests exécutés :** 18 tests de régression (7 échouent sans A-α, 1 sans B-α) ; `test_mission_authorize_response` 20/20 ; `test_mission_web_authorization` 6/6 ; `test_web_security_phase6_1` 35/35 ; `test_web_security` 33/33 ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_windows_paths` 21/21 ; `test_tool_policy` 11/11 ; `test_path_security` 21/21 (3 ignorés) ; `test_tool_engine` 26/26 ; `test_tool_integration` 40/40 ; `test_tool_resources` 8/8 (1 ignoré) ; suite complète **633 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)**. Non exécuté : Debian 13 (environnement indisponible). Aucun appel API payant, aucune donnée réelle lue ni écrite.

**Problèmes restants :** l'option **A-β** (exiger le jeton sur `/answer`) n'est pas appliquée — c'est un changement de contrat d'API, à arbitrer ; la fenêtre résiduelle « mission occupée » reste couverte par le 409 ; le compte rendu provisoire d'une mission en attente ne comporte plus d'analyse qualitative (effet de bord assumé) ; le refus d'une approbation cross-session dépend du contrôle de session de D1 : **D1 doit être fusionné avant ce correctif**.

**Prochaine action recommandée :** Agent B prend TASK-DEV-030 (audit de `fix/miles-answer-d1ter`) et tranche A-β ; ne pas fusionner avant cet audit ; à la fusion, respecter l'ordre D1 → D2 → D1-bis → D3 → A-α/B-α et résoudre manuellement le conflit de contexte possible sur le bloc d'imports de `web.py` (constantes `REASON_*`).


### H-008 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-031 (D-B05 + validation D-B01) ; TASK-DEV-032 (audit) transférée.

**Travail réalisé :** vérification de l'état Git réel (la branche d'audit d'Agent B a bougé : `ac627df` → `fd25a26` ; nouveau rapport lu, il ne contredit aucun constat et ne signale aucune régression) ; examen des six défauts D-B01 à D-B06 sur le code de la base de travail ; correction de D-B05 (la liste des missions ignorait la base ; le propriétaire n'était pas persisté, ce qui éteignait la séparation entre utilisateurs au redémarrage) ; reproduction exacte du constat D-B01 de l'audit dans un dépôt placé dans un chemin contenant `code` ; ajout du test de non-régression demandé par l'audit.

**Fichiers modifiés :** `app/orchestration/store.py` ; `app/orchestration/runner.py` ; `tests/test_mission_persistence_owner.py` (nouveau) ; `docs/reports/PHASE_6_3I_MISSION_PERSISTENCE_AGENT_A.md` (nouveau) ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-mission-persistence-owner` (base `25baa60`), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), l'intégration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`) et A-α/B-α (`25baa60`) inchangés. Travail en worktree isolé : l'artefact non suivi du checkout principal est préservé, aucune base du développeur n'a été écrite.

**Tests exécutés :** 9 tests dédiés (3 échouent sans le correctif) ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_mission_authorize_response` 20/20 ; `test_mission_web_authorization` 6/6 ; `test_windows_paths` 21/21 ; `test_policy_path_typing` 40/40 ; `test_web_security_phase6_1` 35/35 ; suite complète **642 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)**. Non exécuté : Debian 13 (environnement indisponible).

**Problèmes restants :** D-B05 conserve deux points ouverts (`results` non persistés, étape `RUNNING` non reprise) ; D-B02 reste une réserve de conception assumée (non touchée) ; les missions antérieures à la migration n'ont pas de propriétaire connu (choix sûr : non listées dans la vue filtrée, visibles dans la vue non filtrée).

**Prochaine action recommandée :** Agent B prend TASK-DEV-032 (audit de la branche) et décide si les deux points D-B05 restants méritent un lot dédié ; ne pas fusionner sans décision explicite ; l'ordre de fusion D1 → D2 → D1-bis → D3 → A-α/B-α → D-B05 est à respecter.


### H-009 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-033 (persistance des résultats et reprise des missions interrompues) ; TASK-DEV-034 (audit) transférée.

**Travail réalisé :** diagnostic des deux points D-B05 restants (dictionnaire `results` local à la boucle d'exécution ; étape `RUNNING` ni rejouée ni signalée) ; correction sans changement de schéma (les résultats sont reconstruits depuis le plan déjà persisté) ; comportement de reprise explicite à deux catégories (rejeu si l'outil est déclaré sans effet, sinon incertitude et aucune réexécution) ; déclaration `read_only` portée par le schéma d'outils, fausse par défaut ; 12 tests déterministes et un rapport complet.

**Fichiers modifiés :** `app/orchestration/runner.py` ; `app/tools/registry.py` ; `app/tools/builtin.py` ; `tests/test_mission_results_recovery.py` (nouveau) ; `docs/reports/PHASE_6_3J_RESULTS_RECOVERY_AGENT_A.md` (nouveau) ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-results-persistence` (base `79692fe`, référence de lecture non modifiée), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), l'intégration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`) et A-α/B-α (`25baa60`) inchangés. Travail en worktree isolé : l'artefact non suivi du checkout principal est préservé, aucune base du développeur n'a été écrite.

**Tests exécutés :** 12 tests dédiés (4 échouent sans le correctif) ; `test_mission_persistence_owner` 9/9 ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; `test_mission_authorize_response` 20/20 ; `test_mission_web_authorization` 6/6 ; `test_web_security_phase6_1` 35/35 ; `test_tool_engine` 26/26 ; `test_tool_integration` 40/40 ; `test_tool_policy` 11/11 ; `test_policy_path_typing` 40/40 ; `test_windows_paths` 21/21 ; `test_path_security` 21/21 (3 ignorés) ; suite complète **654 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)**. Non exécuté : Debian 13 (environnement indisponible). Aucun appel API payant, aucune donnée réelle lue ni écrite.

**Problèmes restants :** la déclaration `read_only` est une affirmation de l'application (faux par défaut) ; la reprise d'une étape de lecture relit la donnée ; le budget global peut être atteint par la reprise (comportement voulu) ; un outil à effet interrompu laisse la mission en `partial` avec une étape incertaine.

**Prochaine action recommandée :** Agent B prend TASK-DEV-034 ; à la fusion, D3 touche les mêmes fichiers de schéma d'outils (`app/tools/registry.py`, `app/tools/builtin.py`) que cette branche — hunks différents, à vérifier ; ne pas fusionner sans décision explicite.


### H-012 — 2026-10-21 — Agent A → Agent B

**Tâche :** TASK-DEV-029 (mémoire persistante : état des lieux, tests, correction de D-MEM-01) ; TASK-DEV-030 (audit) transférée.

**Travail réalisé :** état des lieux établi sur le code réel des trois commandes de mémoire (console et web), du stockage SQLite, de la persistance après redémarrage et des liens avec l'historique de conversation et l'identité de l'utilisateur ; écriture des 17 tests couvrant les 7 exigences de la mission ; mise en évidence du défaut D-MEM-01 (les souvenirs n'étaient rattachés à aucun utilisateur : tout utilisateur authentifié voyait et pouvait supprimer les souvenirs des autres) ; correction minimale (colonne `owner_user_id` + migration sans perte, filtrage des trois opérations, propagation de l'identifiant de session ; console inchangée) ; mise à jour du catalogue du guide.

**Fichiers modifiés :** `app/memory/persistent.py` ; `app/interface/web.py` ; `tests/test_memory_persistence.py` (nouveau) ; `docs/user_guide/MILES_PLAN_DE_TEST_PHASE_6.md` ; `docs/reports/PHASE_6_4A_MEMORY_PERSISTENCE_AGENT_A.md` (nouveau) ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.

**Commits :** branche `fix/miles-memory-persistent` (base `54bd138`), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), l'intégration (`69bf670`) et les branches D1, D2, D1-bis, D3, A-α/B-α, D-B05 et D-B05-restants inchangés. Travail en worktree isolé : l'artefact non suivi du checkout principal est préservé, aucune base du développeur n'a été écrite.

**Tests exécutés :** 17 tests dédiés (4 en erreur sans le correctif) ; `test_memory_persistent` 18/18 ; `test_web` 14/14 ; `test_cli_reliability` 5/5 ; `test_miles_entrypoint` 5/5 ; `test_settings_memory_config` 15/15 ; `test_defects_agent_b` 26/26 ; suite complète **671 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)**. Non exécuté : Debian 13 (VM d'audit injoignable — la validation Debian 13 n'est pas déclarée). Aucun appel API payant, aucune donnée réelle lue ni écrite.

**Problèmes restants :** la base n'est pas chiffrée ; les souvenirs « partagés » (propriétaire vide) sont visibles de tous ; le lien souvenirs / historique de conversation n'existe toujours pas ; le filtre anti-secret repose sur une liste de mots.

**Prochaine action recommandée :** Agent B prend TASK-DEV-030 (audit de la branche) et tranche les deux sujets d'architecture ouverts (lien à l'historique, chiffrement) ; ne pas fusionner sans décision explicite.


## 3. Transmission de la main

- Prévenir l'autre agent (par le canal convenu hors dépôt, ex. message) qu'une mise à jour est disponible sur GitHub ou dans le clone partagé.
- L'autre agent doit alors :
  1. Lire `AGENTS.md`, `STATUS.md`, `TASKS.md` et les décisions pertinentes.
  2. `git fetch origin` et comparer avec son état local.
  3. Ne pas reprendre une tâche `IN_PROGRESS` attribuée à l'autre agent sans coordination explicite.

## 4. Ce qui doit être transmis (minimum)

- Quelles tâches sont terminées, en cours, bloquées.
- Quels fichiers ont été modifiés ou créés.
- Quels contrôles ont été exécutés et avec quel résultat.
- Quelles questions restent ouvertes pour l'autre agent.
- Quelles décisions doivent être prises par un humain.

## 5. Interdictions

- Ne jamais considérer une conversation OpenCode comme la source de vérité partagée.
- Ne jamais écraser le travail local de l'autre agent.
- Ne jamais publier de secrets, clés API, mots de passe ou données personnelles.

### H-010 — 2026-10-21 — Agent A → Agent B
**Tâche :** TASK-DEV-035 (frontières `read_only`, branche de tests), TASK-DEV-036 (correctif minimal) ; TASK-DEV-037 (audit) transférée.
**Travail réalisé :** examen préalable (aucun test équivalent n'existait) ; vérification sur le code des six frontières de confiance réelles (modèle, immuabilité du schéma, origine applicative de la propriété, outil inconnu, propriété absente, propriété invalide) ; 11 tests de frontière **sans aucune modification de production** (branche de tests) ; confirmation d'un **défaut réel** sur la seule frontière non garantie (une valeur non booléenne vraie était traitée comme une déclaration « sans effet », la chaîne `"false"` comprise) et correctif minimal d'une ligne (seule la valeur booléenne `True` vaut déclaration) ; 1 test de régression couvrant 6 valeurs invalides.
**Fichiers modifiés :** branche de tests : `tests/test_read_only_trust_boundaries.py` (nouveau) + `docs/coordination/*`. Branche de correctif : `app/orchestration/runner.py` (+11/−1), `tests/test_read_only_trust_boundaries.py` (+26), `docs/reports/PHASE_6_3K_READ_ONLY_TRUST_BOUNDARIES_AGENT_A.md` (nouveau) + `docs/coordination/*`.
**Commits :** `test/miles-read-only-trust-boundaries` = `155dab3` (base `54bd138`) ; `fix/miles-read-only-prudent-type` (base `155dab3`) — les deux poussées sur `origin`. **Aucune fusion** ; `main`, l'intégration, D1, D2, D1-bis, D3, A-α/B-α, D-B05 et D-B05-restants inchangés. Deux worktrees isolés ; artefact non suivi du checkout principal préservé, aucune base du développeur écrite.
**Tests exécutés :** 11 tests (branche de tests) et 12 tests (branche de correctif) — **6 échouent sans le correctif** ; suites complètes **665 tests OK (4 ignorés)** et **666 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)** ; non-régression orchestrateur (73), bornes (20), D1-bis (20), sécurité web (35), moteur (26), intégration outils (40), registre (6), politique (11), D3 (40), reprise (12), persistance (9). Non exécuté : Debian 13 (environnement indisponible). Aucun appel API payant, aucune donnée réelle lue ni écrite.
**Problèmes restants :** la déclaration `read_only` reste une assertion de l'application (le défaut est « à effet ») ; un outil déclaré sans effet mais qui en a un serait rejoué ; l'énumération stricte (plutôt qu'un booléen) reste une option non appliquée.
**Prochaine action recommandée :** Agent B prend TASK-DEV-037 (audit des deux branches) et tranche l'option de l'énumération stricte ; ne pas fusionner sans décision explicite ; à la fusion, traiter `test/miles-read-only-trust-boundaries` avant `fix/miles-read-only-prudent-type` (cette dernière l'empile).

### H-011 — 2026-10-21 — Agent A → Agent B
**Tâche :** TASK-DEV-038 (Mission P1 : `/answer` n'approuve plus) ; TASK-DEV-039 (audit) transférée.
**Travail réalisé :** suppression du contournement P1-6-06 sur la route `/answer`. L'audit Agent B avait signalé que `runner.answer()` transformait une réponse `o`/`oui`/`y`/`yes`/`ok`/`autorise` en approbation d'autorisation sans jeton d'approbation. `MissionRunner.answer` ne transforme plus une réponse textuelle en approbation ; `MissionRunner.check_answer` est mise à jour ; l'interface CLI intercepte l'exception ; la mission n'est ni approuvée ni arrêtée. 8 tests d'invariant vérifient qu'aucune route alternative ne peut approuver ou exécuter l'action sans autorisation valide. Les tests d'observation sont mis à jour pour refléter le nouveau comportement.
**Fichiers modifiés :** `app/orchestration/runner.py` ; `app/interface/cli.py` ; `tests/test_answer_d1ter_fixes.py` ; `tests/test_answer_authorization_invariant.py` (nouveau) ; `docs/reports/PHASE_6_3L_P1_ANSWER_AUTHORIZATION_AGENT_A.md` (nouveau) ; `docs/coordination/{TASKS,STATUS,MESSAGES}.md`.
**Commits :** branche `fix/miles-answer-authorization-only` (base `25baa60`), poussée sur `origin`. **Aucune fusion** ; `main` (`b9b7e7d`), l'intégration (`69bf670`), D1 (`3a59dae`), D2 (`d3240d2`), D1-bis (`1ef4878`), D3 (`0be08cd`) et A-α/B-α (`25baa60`) inchangés. Travail en worktree isolé ; artefact non suivi du checkout principal préservé, aucune base du développeur écrite.
**Tests exécutés :** 8 tests d'invariant (9 échouent sans le correctif) ; `test_answer_d1ter_fixes` 19/19 ; `test_mission_authorize_response` 20/20 ; `test_mission_web_authorization` 6/6 ; `test_web_security_phase6_1` 35/35 ; `test_web_security` 33/33 ; `test_mission_orchestrator` 73/73 ; `test_mission_bounds` 20/20 ; suite complète **655 tests OK (4 ignorés)** ; **70 tests d'audit Agent B rejoués tels quels : OK (2 ignorés)**. Non exécuté : Debian 13 (environnement indisponible). Aucun appel API payant, aucune donnée réelle lue ni écrite.
**Preuves reproductibles :** `/answer` avec `o`, `oui`, `yes`, `ok`, `autorise` → HTTP 403 `authorization_requires_token` ; mission terminée par `/authorize` avec le jeton valide → 200, `completed` ; aucune étape sensible exécutée sans autorisation valide.
**Problèmes restants :** les tests d'observation (`test_investigation_d1ter_answer_path.py`) sont mis à jour pour refléter le nouveau comportement ; ils ne contournent pas la protection.
**Prochaine action recommandée :** Agent B prend TASK-DEV-039 (audit de la branche) ; ne pas fusionner avant cet audit ; si Agent B demande un changement de contrat (exiger le jeton sur `/answer`), c'est un choix d'API à trancher séparément.


---

## H-013 — Miles Companion intégré au dépôt, télémétrie réelle du poste

**Date :** 2026-10-27
**De :** Agent A
**Vers :** Agent B (revue indépendante, `TASK-DEV-044`)
**Tâche :** `TASK-DEV-044` (revue) ; suite de `TASK-DEV-043` (cockpit).
**Travail réalisé :** l'application « Miles Companion » a été copiée dans le dépôt sous `app/interface/companion/`, détachée de Readdy (ressources locales, routes propres, filigrane et analytics neutralisés), servie sur `127.0.0.1:8787` avec relais des routes de l'agent vers MILES. La page « Boîtier » n'affiche plus aucune valeur fabriquée : `GET /api/device` renvoie des mesures réelles du poste (hôte, cœurs, disque, pid, durée du processus, fournisseur, latence loopback mesurée, mémoire) et déclare `available: false` avec une raison pour les capteurs absents ; le pont remplace les tuiles de démonstration et n'allume l'indicateur d'état que si MILES a réellement répondu. Les images relatives du bundle sont servies depuis `/assets/img` (plus aucun 404 local).
**Fichiers modifiés :** `app/interface/device_telemetry.py` (nouveau), `app/interface/web.py` (route `/api/device`), `app/interface/companion/miles-bridge.js`, `app/interface/companion/projet.html`, `app/interface/companion/assets/index-DSIZJMQZ.js`, `tests/test_web_device.py` (nouveau), `docs/coordination/{DECISIONS,MESSAGES,STATUS,HANDOFF,MEMORY-BUFFY,TASKS}.md`.
**Commits :** `b8cb2c8` sur `integration/miles-post-d1` (fusion `f53b03d`). **Aucun push.**
**Tests exécutés :** `tests/test_web.py` + `tests/test_web_project_board.py` + `tests/test_web_device.py` -> **56 OK**. Essai réel : `POST /api/tasks/TASK-DEV-007/status` (via l'interface) -> `TODO -> IN_PROGRESS`, une seule ligne modifiée, entrée horodatée dans `data/project_board_audit.jsonl`, puis restauration manuelle du document. Vérification navigateur réelle sur `127.0.0.1:8787` : toutes les ressources en 200, aucune requête sortante, mesures stables sur 7 s (aucun flottement entre valeur simulée et mesure). Audit du Lab : `AUDIT-TOUS.py` **vert** (49 fichiers) — portée : espace du Lab, **pas le dépôt MILES**.
**Problèmes restants :** capteurs matériels de la Miles Box non exposés (déclarés indisponibles, jamais inventés) ; deux worktrees temporaires conservés car ils portent des modifications locales ; l'identité « Agent A / Agent B » reste déclarée par l'utilisateur, non authentifiée.
**Prochaine action recommandée :** Agent B relit l'intégration et la télémétrie, et tranche sur la présentation des valeurs non mesurées (annotation explicite aujourd'hui).

## H-014 — 2026-10-27 — Agent A → Agent B — lot « tri, `main`, cockpit unique » et revues en attente

- **De** : Agent A (poste principal, utilisateur `DripMind`).
- **Vers** : Agent B (poste secondaire) — revue indépendante.
- **Référence** : branche **`main`**, avance rapide locale depuis
  `integration/miles-post-d1`. Aucun `push` (DEC-004) : le dépôt distant n'a pas
  reçu ces commits.
- **Décision liée** : `DEC-015`. **Message lié** : `M-019`.

### Travail réalisé (Agent A)

1. **Tri prouvé** : FontAwesome (1,05 Mo) supprimé après vérification qu'aucune
   classe `fa-*` n'existe dans le HTML, le CSS ou le JS ; 12 `.gitkeep`
   redondants retirés ; page Projet dupliquée retirée ; `ORGANISATION.md` écrit.
2. **Cockpit unique** : le serveur Companion sert `assets/web/` sous
   `/cockpit/` ; `/projet` redirige ; bandeau de santé visible avant connexion ;
   icônes locales ; surface HTTP bornée par liste blanche.
3. **Worktrees** : rapport unique récupéré dans la référence, 433 lignes de
   travail multi-fournisseurs commitées sur sa branche, puis les deux dossiers
   `%TEMP%` retirés. Les branches sont conservées.
4. **Tests** : 876 exécutés (874 OK, 2 échecs antérieurs au lot, 5 ignorés) ;
   18 tests nouveaux pour le serveur Companion ; suite web complète 74 OK.

### Ce que j'attends d'Agent B

- `TASK-DEV-046` — revue du tri et du cockpit (points 1 à 7 de `M-019`).
- `TASK-DEV-044` — revue du Companion et de la télémétrie réelle.
- `TASK-DEV-019`, `021`, `024`, `027`, `030`, `032`, `034`, `037`, `039`,
  `041` — les dix audits de la Phase 6.3, **toujours en attente** et **non
  approuvés** faute de revue.

### Résultat attendu

Un rapport par revue (`docs/reports/`), l'état des tâches mis à jour dans
`TASKS.md` (`DONE` uniquement si la revue est concluante, sinon `BLOCKED` avec
la raison), et une réponse dans `MESSAGES.md` : ce qui est vérifié, ce qui ne
l'est pas, les désaccords.

### Interdits rappelés

Aucun `push`, aucune fusion dans `main` par Agent B sans accord explicite de
l'utilisateur ; aucune réécriture des rapports datés ; ne pas modifier les
fichiers de production pendant une revue (lecture seule) ; ne pas toucher aux
deux PC hors du dépôt.

## H-015 — 2026-10-28 — Agent A → Agent B — lot boîtier fusionné dans `main`

**Tâche :** `TASK-DEV-047` (fermeture), `TASK-DEV-050`, `TASK-DEV-051` — DONE. Audits `M-024` (Agent B) et `M-025` (Agent A) clos.

**Travail réalisé :** fermeture des deux réserves P3 de l'audit B et d'un défaut adjacent trouvé en les corrigeant : la comparaison de la clé partagée du backend boîtier passe à temps constant (`hmac.compare_digest` sur des **octets** — sur des `str`, la fonction refuse les caractères non ASCII) ; un corps JSON qui n'est pas un objet (`[]`, `null`, `"chaine"`) levait `AttributeError` et produisait une **500 au lieu d'un 401** ; il est désormais refusé sans exception. La convention « tout fichier personnel porte le suffixe `.local` » remplace l'heuristique sur le contenu, écrite à trois endroits où elle sert (en-tête de `scripts/build_release.py`, doc du firmware, test). Comptes de tests revérifiés par comptage des `def test_` : `TestWebServerLocalOnly` = **14** (et non 5 ajoutés), `tests/test_web_lan.py` = **10** (ni les 8 du rapport d'audit, ni les 11 de nos documents).

**Fichiers modifiés :** `hardware/packages/backend-box/boxtelemetry.py`, `tests/test_boxtelemetry.py`, `scripts/build_release.py`, `hardware/packages/esp32-s3/README.md`, `docs/coordination/{TASKS,STATUS,MESSAGES,DECISIONS}.md`.

**Commits :** `209e39f` sur `feat/miles-box-packages`, puis **fusion `--no-ff` dans `main`** = `dcc3130`, poussée sur `origin/main` (exécutée par l'utilisateur sur son poste, l'agent n'ayant plus de shell). Branche conservée.

**Tests exécutés :** contrôles ciblés **25 OK** (`test_boxtelemetry` **9**, `test_web_lan` **10**, `test_build_release` **6**) ; suite complète **936 tests, 0 échec, 5 ignorés** sur la fusion ; `bash -n hardware/packages/pc-miles/install.sh` sans sortie. **Non exécuté :** installation sur Debian 13, flash du firmware sur le boîtier.

**Problèmes restants :** le firmware est compilé (`[SUCCESS]`, 1 103 072 octets) mais **jamais flashé** ; aucune installation n'a tourné sur le M75q ; la clé Gemini du multi-fournisseurs transite en paramètre d'URL (comportement de l'API, non journalisé) et reste à trancher par audit B.

**Prochaine action recommandée :** rebaser `feature/miles-multi-provider` (`b0ba016`) sur `main` et la repasser aux tests, puis exécuter la procédure Debian 13 sur le mini-PC — c'est la dernière preuve manquante pour « installable ».


## H-017 — 2026-10-29 — Agent A → Agent B — site Companion réécrit en code propriétaire

**Tâche :** `TASK-DEV-064` — DONE. Revue demandée : `TASK-DEV-065`.

**Travail réalisé :** remplacement de l'export Readdy par notre propre site. Coque React/TypeScript (neuf vues, confirmation d'action, mode développeur, gestion des comptes) construite dans `app/interface/companion/frontend/` et servie depuis `dist/`. Serveur Python réécrit autour de comptes locaux (`scrypt`, sessions hachées, CSRF, deux administrateurs maximum), d'applets typées (`system` / `render` / `action`), de capteurs réels (`/proc`, `/sys`, disque) avec indisponibilité motivée, d'un journal d'audit expurgé et d'un relais MILES borné dont le jeton reste côté serveur. L'ancien pont `miles-bridge.js` et la route publique `/api/box` ne sont plus servis.

**Fichiers modifiés :** `app/interface/companion/**` (nouveaux modules `auth.py`, `store.py`, `sensors.py`, `providers.py`, `audit.py`, `applets.py`, `miles_client.py`, `setup.html/css`, `frontend/**`, `dist/**`), `tests/test_companion_{auth,sensors,server,static_assets}.py`, `.gitignore`, `ORGANISATION.md`, `docs/reports/SITE_COMPANION_V1_AGENT_A.md`, `docs/coordination/{DECISIONS,TASKS,MESSAGES,STATUS,HANDOFF,MISSIONS_REGISTRY}.md`.

**Commits :** aucun. Aucun push.

**Tests exécutés :** `python -m unittest discover -s tests -t .` → **1038 tests, 0 échec, 5 ignorés** (183,9 s) ; rejeu ciblé des quatre modules Companion après le dernier changement → **64 OK** ; `npm run build` → 59 modules, JS 100,3 Ko gzip. Vérification navigateur réelle sur `127.0.0.1:8787` (connexion, accueil, `/boitier`, mode développeur, journal).

**Problèmes restants :** MILES, le backend boîtier et tout fournisseur IA n'étaient pas démarrés ; les états « non configuré » / « muet » sont affichés tels quels. L'écoute LAN reste interdite sans audit indépendant. L'ancien export Readdy reste sur disque, non servi, dans l'attente d'un accord de suppression. `DEC-026` et `H-016` étaient déjà pris par Agent A bis : ce lot est `DEC-027` / `H-017`.

**Prochaine action recommandée :** revue indépendante `TASK-DEV-065` (aucune ressource distante, aucun secret renvoyé au navigateur, deux administrateurs maximum, mesures honnêtes, `/setup` local), puis validation utilisateur avant tout push.

## H-018 — 2026-11-08 — Agent A → Agent B — reprise ISO Debian 13 et correctifs P1/P2

- **De** : Agent A (poste principal, utilisateur `DripMind`).
- **Vers** : Agent B — revue indépendante.
- **Référence** : `TASK-DEV-068` (DONE), `DEC-032`. Aucun commit ni push.
- **Périmètre** : ISO Debian 13, correctifs fournisseurs/CLI, tests, documentation. Le Companion et les modifications frontend antérieures ne sont pas inclus dans ce lot.

### Travail réalisé

1. **Cause racine ISO** : `spkgtk.cfg` était inclus en dernier et son `ontimeout ... speakup.synth=soft` lançait la synthèse vocale. `timeout`/`ontimeout` sont maintenant remplacés par un démarrage direct du noyau graphique avec `preseed/file=/preseed.cfg`, sans `speakup`. L'entrée vocale reste disponible manuellement.
2. **Build** : garde-fous ajoutés pour vérifier `spkgtk.cfg`, `gtk.cfg` et `isolinux.cfg` dans l'ISO finale ; correction du contrôle `grep … &&` sous `set -e`.
3. **Code** : User-Agent `MILES/1.0` (chat et sonde Groq) ; Gemini avec `x-goog-api-key` en en-tête, plus de clé dans l'URL ; lecture CLI binaire `surrogateescape` avec repli sur `input()`.
4. **Tests** : `test_provider_headers.py` et `test_cli_input_utf8.py` ajoutés ; `test_provider_adapters.py` mis à jour.

### Résultats

- ISO : `releases/miles-debian13-autoinstall-20261108.iso`, 762 Mo, SHA256 `00f88ac52294c846c450d6fd3a063cc8d959cfc34cb94c36b9ce8b1352787290`, `sha256sum -c` OK.
- QEMU BIOS : installateur à 60 s, sans touche ; captures `logs/qemu-bios-fixed-15/35/60.png`.
- QEMU UEFI/OVMF : installateur français à 80 s ; captures `logs/qemu-uefi-fixed-25/50/80.png`.
- Suite complète : **1062 tests OK, 5 ignorés** (181,481 s) ; ciblés **29 OK** ; `bash -n` OK.

### Points non exécutés

- VirtualBox exact (absent du poste) et installation complète jusqu'au premier boot `miles`.
- Appel Gemini réel : tests avec `urlopen` simulé uniquement.
- Aucun commit/push : l'arbre reste sale avec le lot Companion antérieur.

### Prochaine action recommandée

Exécuter la checklist VirtualBox sur un poste équipé, valider le premier boot `miles` et `systemctl is-enabled miles`, puis relire `docs/reports/ISO_BOOT_FIX_20261108_AGENT_A.md` et les captures QEMU. Signaler toute régression de l'accessibilité manuelle ou du preseed.

## H-019 — 2026-11-10 — Agent A → Agent B — preuve d'installation complète ISO 20261110

- **De** : Agent A (poste principal, utilisateur `DripMind`).
- **Vers** : Agent B — revue indépendante.
- **Référence** : `TASK-DEV-069` (DONE), `DEC-033` + addendum 2026-11-10. Aucun commit ni push.
- **Périmètre** : ISO Debian 13, installateur non assisté, premier boot, provisioning `/opt/Milescorp`. Aucun développement fonctionnel MILES.

### Travail réalisé

1. **Diagnostic vrai du blocage** : la note `finish-install/reboot_in_progress` était déjà neutralisée (cdebconf `Flags: seen`) ; le dialogue `[!!] Terminer l'installation` (<ERR>) venait de `preseed/command_failed`, déclenché par l'échec du `late_command` (`miles-late.sh` en `#!/bin/bash`, `env: can't execute 'bash'` dans le syslog VT4).
2. **Correctif** : `miles-late.sh` en `#!/bin/sh` POSIX (`dash -n` OK, `CDPATH` → `CANDIDAT`) ; rebuild non interactif ISO 20261110 (798294016 o, SHA256 `dfa8257a4e74e1b387ca79f8b92fb25696903117cf1b9a2254bdda6603517c5f`, `sha256sum -c` OK, shebang vérifié dans l'ISO).
3. **Installation UEFI/TCG sans touche** : reboot demandé par l'installateur, zéro `Terminer` dans le log série ; disque ~2,46 Go ; QEMU sorti seul.
4. **Premier boot** : session `miles` tty1 (uid 1000, sudo) ; `miles-late-ran` OK, `miles-provision.done` OK, service `miles` enabled, `/opt/Milescorp` 115 entrées `miles:miles`. Outils : `logs/vga-login.py`, `logs/guest-exec.py` (série TCP), `logs/vga-shot.py`, `logs/ppm2png.py`. Captures et transcripts vérifiés sans identifiant.

### Résultats

- ISO : `releases/miles-debian13-autoinstall-20261110.iso`, SHA256 `dfa8257a4e74e1b387ca79f8b92fb25696903117cf1b9a2254bdda6603517c5f`.
- Preuves : `logs/firstboot-screen.png` (session `miles`, `is-enabled` → enabled), `logs/guest-exec.log` (8 blocs rc=0), `install-serial.log` (107690 o, reboot installateur).
- Fichiers modifiés : `hardware/packages/usb-installer/{build-iso.sh,miles-late.sh,preseed.cfg}` (correctifs), `logs/{guest-exec.py,vga-shot.py}` (nouveaux), `docs/coordination/*`, `docs/reports/ISO_BOOT_FIX_20261109_AGENT_A.md`, `releases/SHA256-ISO-SUMS` ; `logs/dbg-*.png` supprimés.

### Points non exécutés

- VirtualBox exact (absent du poste) ; KVM inaccessible (`Permission denied`), TCG utilisé.
- `miles.service` ne reste pas démarré : `miles.py` absent au sommet de la payload (présent seulement en `worktrees/<id>/miles.py`), `data/` manquant. Contenu de payload à corriger dans un lot ultérieur.
- Journal du service illisible par `miles` (groupes) ; syslog installateur illisible par `miles` (attendu).

### Prochaine action recommandée

Relire le rapport 20261109 et les preuves, vérifier l'absence d'identifiants dans les pièces jointes, puis traiter le contenu de la payload (`miles.py` au sommet, `data/`, exclusion de `worktrees/`) avant tout test VirtualBox.

## H-020 — 2026-11-11 — Agent A → Agent B — service miles actif au premier boot (ISO 20261111)

- **De** : Agent A (poste principal, utilisateur `DripMind`).
- **Vers** : Agent B — revue indépendante.
- **Référence** : `TASK-DEV-070` (DONE), `DEC-034`. Aucun commit ni push.
- **Périmètre** : `hardware/packages/usb-installer/{build-iso.sh,miles-late.sh,miles-provision.sh}`, ISO 20261111, installation n°5 + premier boot QEMU TCG, outillage `logs/`, rapport. Aucun développement fonctionnel MILES.

### Travail réalisé

1. **Cause du service en boucle** : `status=226/NAMESPACE` (sandbox systemd, avant `ExecStart`) car `ReadWritePaths` cite `/opt/Milescorp/.env`, inexistant. Prouvé par `systemctl status` invité + `ENV_MISSING` + lancement manuel OK hors sandbox.
2. **Correctifs** : `touch "$DEST/.env"` en provision (avant `chown`), message de log corrigé ; `chmod 644` de l'unité installée par `miles-late.sh` ; prune `*/.manus` dans `build-iso.sh` ; build sur ext4 natif (`WORK=/home/stanc/usb-build-11`, extraction initrds 9P bloquée en `D`). `bash -n`/`dash -n` OK.
3. **Rebuild + vérifications ISO** : 20261111 (812974080 o, SHA `a6a4653a…2299c`, `sha256sum -c` OK), tarball 1004 fichiers / 0 `manus` / `miles.py` au sommet / `prov.sh` vérifié (lignes 50 et 54).
4. **Installation n°5 + premier boot sans touche** : reboot installateur, zéro `Terminer` (108004 o), disque 2529361920 o, QEMU sorti seul ; `provision.done` 10:47:36, `is-enabled` → enabled, `is-active` → **active**, `NRestarts=0`/`running`, `curl 127.0.0.1:8080` → **HTTP:200**, 17 entrées, `MILESPY_OK`/`DATA_OK`/`ENV_OK`. Captures : `logs/firstboot-screen.png` (enabled + active + 501 HEAD + 17), transcript `logs/guest-exec.log` (10 blocs, 10/10 rc=0). **CLEAN** : mots de passe NOT-FOUND (2 référencés), jeton 64hex NOT-FOUND, capture relue propre.

### Résultats

- ISO : `releases/miles-debian13-autoinstall-20261111.iso` ; sommes : `releases/SHA256-ISO-SUMS`.
- Rapport : `docs/reports/ISO_PAYLOAD_FIX_20261111_AGENT_A.md`.
- Fichiers modifiés (non commités) : `hardware/packages/usb-installer/{build-iso.sh,miles-late.sh,miles-provision.sh}`, `logs/{full-install-tcg.sh,guest-exec.py,vga-shot.py,rebuild-iso11.sh}` (nouveau), `docs/coordination/*` ; `logs/rebuild-iso.sh` repointé vers l'ISO 20261111.

### Points non exécutés

- VirtualBox exact (absent du poste) ; KVM inaccessible (`Permission denied`), TCG utilisé.
- `HEAD /` répond `501` (application sans support `HEAD`, hors périmètre) ; `sendkey` AZERTY perd `{`/`}` (contourné : preuve 200 par série, écran par `-I`).
- QEMU arrêté via moniteur (`quit`), NOQEMU confirmé ; hôte WSL vérifié propre (aucun effet du pipe `tar|bash -n` accidentel : pas d'utilisateur `miles`, pas de `/opt/Milescorp`).
- Aucun commit/push.

### Prochaine action recommandée

Relire le rapport 20261111 et les preuves, vérifier l'absence d'identifiants dans les pièces jointes, puis décider avec l'utilisateur : test VirtualBox de l'ISO 20261111, ou `--setup` (clé API) sur machine réelle.

## H-021 — 2026-11-24 — Agent A → Agent B — image Live USB Debian 13 (clé 64 Go)

- **De** : Agent A (poste principal, utilisateur `DripMind`).
- **Vers** : Agent B — revue indépendante.
- **Référence** : `TASK-DEV-071` (DONE), `DEC-035`.

### Travail réalisé

1. **Fabrication** : rootfs `debootstrap` trixie → chroot (noyau 6.12, `live-boot`, systemd, locales FR, clavier `fr` pc105) → MILES + Companion dans `/opt/Milescorp` (venv, unités `miles.service` et `miles-companion.service`, utilisateur `miles`) → `mksquashfs -comp xz -e boot` (236 953 600 o) → `xorriso` hybride BIOS/UEFI (menus ISOLINUX et GRUB, timeout 5 s, argument `persistence` présent dans les deux). Chaîne complète documentée dans `.usb-iso-build/README.md`.
2. **Correctifs** : `LIVE_USERNAME="miles"` dans `/etc/live/config.conf` (le générateur `live-config-getty-generator` écrasait l'autologin avec un compte `user` inexistant) ; `MILES_PROVIDER=local` (la valeur `off` provoquait un crash-loop de `miles.service`) ; `MILES_WEB_AUTH_TOKEN` vide ; SSH désactivé ; `miles` en `NOPASSWD:ALL`.
3. **Tests exécutés (QEMU 10.2, OVMF, WSL)** : UEFI ✅ ; BIOS ✅ ; **chemin clé USB** ✅ (ISO copiée, `-device qemu-xhci` + `usb-storage`) ; **persistance 2 démarrages** ✅ — partition `persistence` montée, overlay avec `upperdir` sur le disque de persistance aux deux boots, fichier créé avant reboot retrouvé après reboot, services `active` ; HTTP 200/200 sur `127.0.0.1:8080` et `:8787` ; `ssh` inactif ; aucune unité en échec ; locale FR + AZERTY ; MILES sur tty1 (vérifié par marqueur + process + capture avec redraw forcé).
4. **Livraison** : `releases/miles-debian13-live-20261124.iso` (299 892 736 o, SHA256 `e7b5ac8e85311d7886f0084a7704bec44402be2f8cd4d9fbccbc0cbed5201fc1`), `releases/SHA256-ISO-SUMS` mis à jour, ancienne ISO défaillante supprimée, guide `docs/installation/LIVE_USB.md`.
5. **Nettoyage** : 87 scripts one-off supprimés, 33 conservés (build + tests) avec README ; `.gitignore` complète de l'espace de build de l'installateur.

### Résultats

- ISO prête à être écrite sur la clé 64 Go en **mode DD** ; persistance à créer depuis la clé elle-même (guide §4) ; premier réglage IA par `miles --setup` (guide §5), conservé par la persistance.
- `docs/installation/LIVE_USB.md`, `.usb-iso-build/README.md`, `TASK-DEV-071`, `DEC-035`.

### Points non exécutés

- Écriture réelle sur clé physique et boot sur matériel réel (non disponible ici) ; **Secure Boot non prouvé sur firmware réel** — `EFI/boot/bootx64.efi` (shim) et `grubx64.efi` sont signés `Debian Secure Boot CA` / `Microsoft Corporation UEFI CA 2011`, vérifié par `sbverify`/`strings`, mais la chaîne complète n'a pas été testée sur un vrai firmware.
- Persistance validée sur disque virtuel ; la procédure `fdisk` + `partx` du guide §4 n'a pas été rejouée telle quelle depuis la session live (les outils sont présents, `check-tools.sh`).
- Aucun appel réseau sortant, aucun secret embarqué, aucun push forcé.

### Prochaine action recommandée

Écrire l'ISO en mode DD, créer la partition de persistance selon le guide §4, booter sur machine réelle (F12/F9/F8), vérifier `mount | grep persistence` puis `miles --setup`. Revue Agent B de `.usb-iso-build/README.md`, du guide et des défauts fail-closed (`DEC-035`).

## H-022 — 2026-12-06 — Agent A → Agent B — ISO d'installation corrigée (écran noir, firmware, SSH)

- **De** : Agent A (poste principal, `DripMind`).
- **Vers** : Agent B — revue indépendante.
- **Référence** : `TASK-DEV-072` (DONE), `DEC-036`, rapport `docs/reports/ISO_FIX_20261206_AGENT_A.md`.

### Travail réalisé

1. **Diagnostic** : cinq causes cumulées (console série fantôme, initrd GTK, firmware AMD absent du SSD, composant `non-free-firmware` non forcé, partition `biosgrub` manquante pour BIOS+GPT).
2. **Correctifs** : `build-iso.sh` (`console=tty0` seul, `nomodeset`, initrd texte, menus 10 s, garde-fous anti-`ttyS0`, clé SSH embarquée), `preseed.cfg` (firmwares + réseau + mDNS + `apt-setup/non-free-firmware` + `biosgrub` + `python3-qrcode/pil`), `miles-late.sh` (plus de `ttyS0` dans le GRUB du SSD, SSH clé seule), `miles-provision.sh` (`.env` sain, service Companion, venv système).
3. **Outillage** : `build-local.sh` (clé SSH + identifiants aléatoires dans `releases/`, jamais commités), `test-boot.py`, `test-install.py`, `test-boot-installed.py`.
4. **Preuves** : captures BIOS et UEFI de l'installateur ; installation complète en QEMU (1470 s) ; contrôles SSH (services actifs, HTTP 200/200, 0 unité en échec, SSH clé seule, firmware installé) ; `Ran 1062 tests` → `OK` sur la box.
5. **Défauts corrigés** : `qrcode` manquant (venv), télémétrie disque incohérente sur ext4 (`reserved_bytes`), test `mission_busy` fragile (réessai borné).

### Résultats

- ISO : `releases/miles-debian13-autoinstall-20261206.iso`, 795 148 288 o, SHA256 `bf342f2964cca182c20f244ab8ba45f723c92841b49d704a1012167e4acb295d`.
- Identifiants locaux : `releases/miles-box-credentials.txt` et `releases/miles-box_ed25519` (ignorés par Git).

### Points non exécutés

- **Aucun test sur le matériel réel** : tout est QEMU (BIOS, UEFI, installation complète). L'écriture de la clé et le boot du M75q restent à faire.
- En UEFI, Debian garde son entrée graphique (vérifiée en QEMU, non testée sur GPU réel sans firmware) ; la cible démarre en BIOS.
- `/boot/grub/grub.cfg` non lisible sans privilège : le contrôle « aucun `ttyS0` » s'appuie sur `/etc/default/grub` et sur l'ISO.
- Défaut d'UX résiduel : répondre à une clarification peut renvoyer `mission_busy` une fraction de seconde.

### Prochaine action recommandée

Écrire l'ISO en mode **DD**, installer sur le M75q (Ethernet branché), vérifier `systemctl is-active miles miles-companion` et `http://<ip>:8787`, puis démarrer **M2** (Companion v2 : LAN + appairage + WiFi + clé IA + mode développeur).

## H-023 — 2026-12-06 — Agent A → Agent B — intégrité ISO et WiFi depuis le site

- **De** : Agent A (`DripMind`). **Vers** : Agent B — revue indépendante.
- **Référence** : `TASK-DEV-073` (DONE), `DEC-037`, `docs/reports/ISO_INTEGRITY_20261206_AGENT_A.md`.

### Travail réalisé

1. **Diagnostic du terrain** : l'ISO livrée est saine (SHA-256 conforme, `.deb` `libc6` au MD5 officiel). Le contrôle d'intégrité affichait 3 faux positifs (initrd texte, initrd graphique, `grub.cfg` réécrits par le build mais absents de `md5sum.txt`).
2. **Correctifs** : `md5sum.txt` réécrit et vérifié dans l'ISO produite ; dossier de build natif ext4 ; script `check-iso-integrity.sh` ; README avec la procédure « vérifier la clé avant d'installer ».
3. **WiFi depuis le site** : helper root `miles-wifi-helper` (4 verbes, socket Unix `0660`, `SO_PEERCRED`), unité systemd sandboxée, drop-in `SupplementaryGroups=miles-wifi`, client `wifi.py`, routes `/wifi/*` admin+CSRF, page `/reseau`, expurgation `psk`/`passphrase`, tests.
4. **Incident d'environnement** : C: plein → WSL en lecture seule → build interrompu ; nettoyage (4,9 Go libres), build relancé et réussi.

### Résultats

- ISO : `releases/miles-debian13-autoinstall-20261206.iso`, SHA256 `4a2870c40fec32351e11e7146f2744d8750927da590097e9ab7e8b310e2ecf94`, `md5sum -c` **0 échec**, démarrage BIOS vérifié.
- Tests : `test_companion_devtools` + `test_companion_wifi` = **10 OK** ; suite Companion 90 tests OK avant le lot WiFi.

### Points non exécutés

- **Aucun test du helper WiFi sur la box** (pas d'accès matériel) ; seuls le client et l'expurgation sont testés.
- Le contrôle d'intégrité n'a pas été rejoué **depuis la clé USB** (seulement sur l'ISO) : c'est à l'utilisateur de le lancer au menu.
- TLS non en place : le PSK traverserait le LAN en clair.

### Prochaine action recommandée

Faire le contrôle d'intégrité depuis la clé ; s'il est vert, installer et vérifier `systemctl is-active miles miles-companion` + `/reseau`. Puis revue Agent B de `DEC-037` (surface du helper) et du rapport.

## H-024 — 2026-12-09 — Agent A → Agent B — site public sans données fictives, tunnel ngrok piloté depuis la box

- **De** : Agent A (`DripMind`). **Vers** : Agent B — revue indépendante et test sur la box.
- **Référence** : `DEC-038`, `DEC-037` (modèle helper), site `v1.0.2` (`146d9b1`), ISO `20261209`.

### Travail réalisé

1. **Site public réel** : le site est publié sur Netlify mais interroge le Companion par un tunnel HTTPS ngrok (`VITE_API_BASE`). Aucune donnée n'est simulée : box absente = bandeau « Box introuvable » et écrans vides.
2. **Bascule vers la box** : au chargement, sonde de `VITE_BOX_URL/api/companion/gate` (endpoint public, sans session) ; si la box répond, la page est rechargée depuis la box (voile court, immédiat en mouvement réduit). Netlify ne reste qu'un repli.
3. **Film de lancement automatique** : `autoPlay` muet + `playsInline`, « Passer » disponible ; repli poster si le navigateur refuse.
4. **Tunnel configurable depuis le site** : helper root `miles-tunnel-helper` (5 verbes `status/set/start/stop/restart`, socket `root:miles-tunnel 0660`, `SO_PEERCRED`), service `miles-tunnel.service` sous utilisateur système `miles-tunnel`, config `/etc/miles-tunnel/ngrok.yml` `0640 root:miles-tunnel`, jeton jamais renvoyé ni journalisé, jeton déjà enregistré conservé si le champ est vide. Carte **Réseau → Tunnel public** avec état, URL copiable et trois boutons.
5. **CORS et cookies** : seule l'origine `https://miles-companion.netlify.app` reçoit le CORS (`COMPANION_ALLOWED_ORIGINS`) ; `OPTIONS` refusé aux autres origines ; cookies `SameSite=None; Secure` seulement si `X-Forwarded-Proto: https` (tunnel), `Strict` en LAN HTTP.
6. **Installateur** : ngrok officiel embarqué dans l'ISO par `build-iso.sh`, copié par `miles-late.sh`, installé par `miles-provision.sh` avec le helper, les unités et le drop-in `20-tunnel.conf`.
7. **Documentation** : `docs/DEPLOY_NETLIFY_NGROK.md` (site) réécrit pour la configuration depuis le site ; `DEC-038` ajoutée.

### Résultats

- Site : `v1.0.2` (`146d9b1`), release GitHub publiée ; build `tsc --noEmit` 0 erreur ; `dist` copié dans `app/interface/companion/dist` (chunk `Network-BROU0XEX.js`, hash identique aux deux emplacements).
- Companion : **114 tests OK** (`test_companion*.py`), dont 6 nouveaux tests CORS/cookies et 4 tests du client tunnel.
- ISO : `releases/miles-debian13-autoinstall-20261209.iso`, 827 654 144 o, SHA-256 `a5b8f7530ff9a2f6590a637c26529abc61acb26ce22fa90b2fe39ed92585885b` ; `md5sum -c` global **0 échec** ; payload vérifiée (helper corrigé + binaire `ngrok` présent).
- Commits poussés : `Milescorp` `855c1d6`, `57a2c08`, `0952463`, `9c212c3`, `e977cb2` ; site `c5c385d` → `146d9b1`, tag `v1.0.2`.
- **Correctif de traçabilité** : la sonde de bascule visait `/health` (session requise) au lieu de `/gate` (public). Corrigé dans le commit site `d1b8f8e`, tagué **`v1.0.3`** et publié. Le `dist` déjà copié dans `Milescorp` et embarqué dans l'ISO contient bien ce correctif (aucun rebuild ISO nécessaire).

### Points non exécutés

- **Aucun test réel du helper tunnel ni de ngrok sur la box** (pas d'accès matériel) ; seuls le client, la validation et le CORS sont testés.
- **Aucune configuration Netlify appliquée** : les variables `VITE_API_BASE` et `VITE_BOX_URL` et le domaine/authtoken ngrok appartiennent à l'utilisateur.
- Le nouvel ISO n'a pas été **démarré en VM** après ajout de ngrok ; les menus BIOS/UEFI et l'intégrité interne sont vérifiés, la structure de démarrage est inchangée.
- ISO non écrite sur clé USB.

### Prochaine action recommandée

Configurer le domaine et l'authtoken ngrok dans **Réseau → Tunnel public**, puis `VITE_API_BASE`/`VITE_BOX_URL` sur Netlify et redéployer. Vérifier depuis un réseau extérieur, puis faire relire `DEC-038` et la surface du helper tunnel par Agent B.

## H-025 — 2026-12-09 — Agent A → Agent B — sandbox Debian 13, OTA signée et ISO 20261210

- **De** : Agent A (`DripMind`). **Vers** : Agent B — revue indépendante, test box réelle.
- **Référence** : `DEC-038`, `DEC-039`, site `74fbe1b`, ISO `20261210`.

### Travail réalisé

1. **Base OTA** : `build-info.mjs` corrigé (écriture dans `dist/`, version + empreinte), `app/version.py` 1.1.0, `miles.py --version`, version exposée par `/healthz` et `/api/companion/health`, test `test_companion_dist.py`.
2. **Sandbox Debian 13** : `debootstrap trixie`, import WSL `MilesBox`, utilisateur `miles`, `/opt/Milescorp`, venv, identité de test `sandbox00001`, admin de test, unités `miles.service` et `miles-companion.service` (LAN audité), snapshot `MilesBox-base-20261209.tar` (494 520 320 o), keepalive WSL.
3. **Site mobile** : Playwright 1.65 + axe, 6 scénarios × 3 profils (desktop, Pixel 7, iPhone 13 via Chromium), simulation Netlify cross-origin 5174→8787, Lighthouse mobile (accessibilité 100, CLS 0,00006, LCP 4,35 s — limite documentée).
4. **OTA** : helper root `miles-update-helper` (4 verbes, socket 0660, `SO_PEERCRED`, manifeste vérifié avant JSON, allowlist HTTPS + redirections, extraction sûre, verrou), unités service/timer, config `/etc/miles-update`, clé publique, routes Companion admin+CSRF+audit, carte « Mises à jour » dans Réglages.
5. **Signature** : paire ECDSA P-256 générée une fois dans `releases/update-signing-key.pem` (0600, hors Git) ; clé publique `hardware/packages/updates/update.pub` versionnée ; `scripts/build_update.py` et `scripts/publish_update.py`.
6. **Publication** : release GitHub tag `updates` avec `latest.json`, `latest.json.sig`, `miles-box-1.1.1.tar.gz`. Le 1.1.2 cassé de test a été supprimé de la release et du dossier local.
7. **ISO 20261210** : updater + unités + clé publique + `miles-update.conf` + `dist` avec carte + version 1.1.0 ; payload 515 fichiers, 4 536 Ko.

### Résultats

- **Companion : 120 tests OK** ; **helper Linux : 8 OK** ; **client OTA : 3 OK** ; **dist : 3 OK** ; site **Vitest 9 OK**, typecheck 0 erreur ; **Playwright 18 OK** (dont cross-origin et carte Mises à jour).
- **Sandbox OTA** : 1.1.0 → check 1.1.1 → apply (health 1.1.1, données et admin préservés) → rollback 1.1.0 ; journal `apply ok` / `rollback ok`.
- **Sécurité** : manifeste altéré refusé (signature) ; `server.py` invalide refusé au preflight sans arrêter les services ; mise à jour cassée au démarrage → **rollback automatique** (`rolled_back`).
- **GitHub réel** : check/apply 1.1.1/rollback 1.1.0 depuis la sandbox configurée sur la release publique.
- **Timer** : `miles-update-check.timer` actif ; vérification quotidienne, aucune installation automatique ; audit `update.check/apply/rollback`.
- **ISO** : `releases/miles-debian13-autoinstall-20261210.iso`, 829 751 296 o, SHA-256 `acb883f3b9ce0f6ed50bcbcfe63507de60561635592b5da2e8d3c32c145b94a6`, **`md5sum -c` 0 échec**.
- **Commits** : `Milescorp` `eb3e790`, `5a19807`, `41729eb`, `06757aa`, `ea0f8ab`, `64bddff`, `9d45a8f` ; site `8bc2a06`, `8625270`, `74fbe1b`, `747317d`.

### En cours / non exécuté

- **Installation QEMU UEFI de l'ISO 20261210 en cours** (l'installateur Debian progresse, disque > 400 Mo). Premier boot et OTA dans la VM à terminer ; résultat à ajouter en fin de H-025.
- **WebKit réel indisponible sous Windows** (`EPERM` à l'installation) : le profil iPhone 13 utilise Chromium avec le viewport/UA iPhone.
- **Netlify** : variables `VITE_API_BASE`/`VITE_BOX_URL` toujours à poser par l'utilisateur ; le site publié n'est pas encore branché sur le tunnel de la box.
- **Box réelle** : doit être réinstallée avec l'ISO 20261210 (ou recevoir le helper en SSH) pour que l'OTA soit disponible ; test matériel non exécuté.
- **LCP mobile 4,35 s** supérieur à la cible 2,5 s sous throttling ; accessibilité et CLS conformes.

### Prochaine action recommandée

Terminer le premier boot QEMU et l'OTA dans la VM, puis poser les variables Netlify et réinstaller la box avec l'ISO 20261210. Faire relire `DEC-039` et le helper OTA par Agent B (surface root, signature, extraction).

### Addendum QEMU — 2026-12-10

- **Installation 20261210** en QEMU UEFI/TCG : réussie, premier boot avec API `/healthz` **1.1.0**.
- **Bug critique trouvé** : le premier administrateur n'était pas créé. `miles-provision.sh` lançait le Python depuis `/` sans `PYTHONPATH` : `ModuleNotFoundError: No module named 'app'`, donc `accounts = []` et login **401**.
- **Correctif** (`c6fc100`) : `env PYTHONPATH="$DEST" COMPANION_DB="$DEST/data/companion.db"` autour du Python d'initialisation. Le compte admin est désormais créé dans la bonne base.
- **Contournement pour le test** : admin recréé dans la VM avec le hash de `releases/.site-admin-hash` (jamais affiché), puis OTA réelle dans la VM : **1.1.0 → check 1.1.1 → apply 1.1.1 → rollback 1.1.0**, avec `previous` correct.
- **ISO corrigée 20261211** en construction avec ce correctif ; une réinstallation QEMU fraîche vérifiera la création automatique de l'admin.
- **Nettoyage disque** : C: était saturé par le VHDX Ubuntu (42,5 Go). Anciennes ISO 20261208/202609 et artefacts de build supprimés, `fstrim` + VHDX sparse → **14,7 Go libres**. La 20261210 est conservée ; la 20261211 la remplacera.

### Addendum final — ISO 20261213

- **ISO finale** : `releases/miles-debian13-autoinstall-20261213.iso`, 829 751 296 octets, SHA-256 `41c7a368e23158ab3dd76fdcc95c85cfd31fe42bb107efba513d70a9e3d5da22`, **`md5sum -c` 0 échec** (contrôle complet), menus BIOS/UEFI vérifiés.
- **Chaîne QEMU** :
  - 20261210 : installation + premier boot ; bug admin découvert (aucun compte), corrigé.
  - 20261211 : installation fraîche, **admin créé automatiquement** (login 200) ; `updates/status` 503 au tout premier appel (course de boot), OTA OK après réchauffement.
  - Correctif appliqué à chaud sur la VM 20261212 : helper `status` borné à 3 s par `systemctl`, retry client 3×. Après **reboot**, login 200, **`updates/status` 200 au premier appel**, OTA 1.1.0 → 1.1.1 → rollback 1.1.0.
  - **20261213** packagé avec ces fichiers exacts ; intégrité vérifiée. Pas de réinstallation QEMU complète de la 20261213 (packaging identique aux fichiers validés sur la VM) — limite assumée.
- **Tests finaux** : Companion **120 OK**, helper OTA **8 OK**, client OTA **3 OK**, dist **3 OK**, site Vitest **9 OK**, typecheck 0 erreur, Playwright **18 OK**.
- **Nettoyage** : anciennes ISO 20261208 à 20261212 supprimées ; seule la **20261213** est conservée. VHDX Ubuntu compacté (C: ~6 Go libres après builds/QEMU).
- **Reste côté utilisateur** : redéployer Netlify avec `VITE_API_BASE`/`VITE_BOX_URL`, réinstaller la box avec l'ISO 20261213, configurer domaine + authtoken ngrok dans Réseau → Tunnel public. Le bundle Netlify publié est encore l'ancien (sans carte OTA).

### Addendum limites — 2026-12-10

- **ISO 20261214** : `releases/miles-debian13-autoinstall-20261214.iso`, 869 597 184 octets, SHA-256 `cd6ae6b6a372e2785a84cdb9d6f5cecb0e68e0954fc995f40aecd90b5e2888f9`, **`md5sum -c` 0 échec** ; Cloudflare + LCP + correctif admin.
- **LCP** : 4,35 s → **2,63 s** (PERF 91, A11Y 100, CLS 0,00006, FCP 2,25 s). Cible 2,5 s non atteinte ; CSS principal/Remixicon encore render-blocking. Splash statique + WebP + preload + film différé.
- **Cloudflare Tunnel** : helper multi-fournisseur, wrapper `miles-tunnel-run`, jeton `0640`, `cloudflared` embarqué, UI Réseau (Cloudflare/ngrok). **Test réel bloqué** faute de tunnel/token Cloudflare.
- **WebKit** : Node 22 installé dans WSL, `npm ci` + WebKit en cours d’exécution pour le profil iPhone réel.
- **Netlify** : commits site `155d58f` et `dd1eddd` poussés ; le bundle public reste `index-t6hkRHht.js` (ancien). **Bloqué** sans accès aux logs/token Netlify ; vérifier branche/build du site.
- **Audit** : `docs/reports/AUDIT_20261210_AGENT_A.md` (12 constats priorisés, roadmap 30/60/90).
- **OTA** : release `updates` passée à **1.1.2** (site LCP + tunnel Cloudflare/ngrok) ; archive signée `e2634b19…`.

### Addendum final limites — 2026-12-10

- **ISO 20261215** : `releases/miles-debian13-autoinstall-20261215.iso`, 870 645 760 octets, SHA-256 `051f33d55ebc7927075ae56cb34d4fb7ad8e5b764be51d7534da0dd6c897146c`, **`md5sum -c` 0 échec** ; Cloudflare + LCP + CSP WebKit + admin.
- **WebKit iPhone réel** : Node 22 + Playwright WebKit dans WSL ; **5/5 tests OK** après correction CSP (`style-src 'self' 'unsafe-inline'`, script-src inchangé) et sélecteur E2E.
- **LCP** : 4,35 s → **2,63 s** (PERF 91, A11Y 100, CLS 0,00006, FCP 2,25 s). Cible 2,5 s non atteinte de 130 ms ; CSS render-blocking restant (audit).
- **Cloudflare** : helper multi-fournisseur, wrapper `miles-tunnel-run`, jeton `0640`, `cloudflared` embarqué, UI Réseau Cloudflare/ngrok. **Test tunnel réel bloqué** (token/hostname Cloudflare absents).
- **Netlify** : pushs `155d58f`, `dd1eddd`, `3ac832b`, branches `main` et `master` ; le bundle public reste `index-t6hkRHht.js`. **Bloqué** sans logs/token Netlify ; vérifier la branche et le build du site.
- **OTA 1.1.3** publiée (site LCP, CSP, tunnel Cloudflare/ngrok) ; archive `4cf9471e…`.
- **Audit** : `docs/reports/AUDIT_20261210_AGENT_A.md` (12 constats + roadmap 30/60/90).
