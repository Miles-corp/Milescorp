# Autonomie MILES — 2027-01-01 (2 h 30)

Automation active : `aut_2d20148a4001V6d9wWWTNgBlFv` — « MILES autonomie 2h30 + réponses Telegram » (toutes les 3 min, expire ~19:42 Paris).
Consigne utilisateur : ne pas s'arrêter sans raison pendant 2 h 30 ; ne demander aucune réponse ; décider par défaut et documenter.

## Fait (dernier passage)
- **Site** : rétabli le thème bleu/violet MILES sur `/systeme` (le thème nature reste uniquement `/carte` et `/soutenir`), **modèle 3D BoxFilm restauré** (plus de différé) et **musique automatique restaurée** ; page `/systeme` et panneau Roomba Companion conservés. Commit site `bb19d84`, public `dist` et `companion/dist` reconstruits et synchronisés (empreinte `ddf392b53ece349f`).
- **Telegram** : veilles automatiques Reddit supprimées (`Veille Reddit MILES 09:00/12:30/18:30/21:30` supprimées). Nouveau flux entrant : l'utilisateur envoie un commentaire dans Telegram → `tools/telegram_inbox.py --fetch` → réponse proposée envoyée avec `--reply`. Un message en attente (« lemonade quoi. y'a un NPU ? ») a reçu une réponse proposée (sans NPU, CPU AMD, qwen2.5:3b local, cloud optionnel).
- **Posts Reddit J2/J3** : automations de publication conservées actives (ne jamais publier de commentaire Reddit à la place de l'utilisateur).
- **Roomba** : découverte, mise en service automatisée (AP de setup + Wi-Fi + retour maison + contrôle local), helper Wi-Fi étendu, API Companion admin et panneau admin Réseau livrés et testés (91 tests Companion/Roomba/helper OK ; test dist 3/3 OK). Validation réelle box + Roomba restant à faire (Roomba non détectée sur le réseau le 2027-01-01).

## Mise à jour passage 2 (17:25)
- **Roomba outils MILES** : ajout de `app/tools/roomba_tools.py` (outils lecture seule `roomba_list` et `roomba_state`, permission `lecture_systeme`, LOW, aucun secret) + `roomba.list_credential_metadata()` factorisé ; `tests/test_roomba_tools.py` + `test_miles_hardware_tools` + `test_companion_roomba` + `test_roomba*` = **68 tests OK**, `test_mission_orchestrator` = **73 tests OK**. Commit Milescorp `ce9c509` poussé.
- **QA panneau Roomba Companion** (build `companion/dist`, API mockée Playwright) : recherche → Roomba 675 affichée, plan → action HOME+SPOT affichée, formulaire → job (confirmation + PSK) → progression → « Roomba prête », PSK vidé, 0 erreur console.
- **QA site restauré** : `/systeme` thème bleu MILES (`--sys-mint #5aa7ff`), 0 son, 0 média, 0 canvas, axe 0 desktop/mobile, capture vue ; `/carte` conserve le thème nature (forêt + `circuit-vine.svg` + `card-immersive`) ; accueil : BoxFilm qualité 3 prêt (canvas 1 dans `.mp-boxfilm`), musique auto `aria-pressed=true`. `tests.test_companion_dist` = 3/3 OK.
- **ISO ab18 (QEMU)** : `releases/QEMU-1.4.1-AB18-CHECK.txt` — version 1.4.1, 0 unité en échec, `miles-prepare-1.4.1.done`, provider local `qwen2.5:3b`, ancien `qwen3:1.7b` supprimé, Ollama actif, fstab `nofail`, Companion HTTP 200. Attente compte rendu final sous-agent ISO/film.
- **Film** : `shot07.mp4` encodé/vérifié (9,3 Mo, PNG nettoyés) ; `shot08` en cours (~90/360 PNG à 17:22) ; `shot04` 134 images locales.
- **Box** : toujours hors ligne (`100.91.145.90:8787` muet), watcher en attente.

## Mise à jour passage 3 (17:27)
- Telegram : aucun message en attente (`new: []`).
- Site : `/carte` vérifié en navigateur — thème nature intact (`mp--card-immersive`, `circuit-vine.svg`, gradients forêt) ; `/soutenir` OK ; `/systeme` bleu MILES, axe 0 desktop/mobile.
- ISO : le sous-agent ISO a reconstruit `releases/miles-debian13-autoinstall-20270101-ab18.iso` et `SHA256-ISO-SUMS` à 17:25 (taille ~859,3 Mo) — attendre son compte rendu final pour vérifier le nouveau SHA-256 et la cause du rebuild avant toute publication.
- Film : `shot08` ~95/360 PNG (17:26), rendu PC1 en cours ; PC Adam non utilisé (hors fenêtre).
- Box : toujours hors ligne (`100.91.145.90:8787` muet).

## Mise à jour passage 4 (17:36)
- **ISO/bundle 1.4.1 ab18 corrigés et publiés** :
  - compte rendu sous-agent ISO reçu : défaut `.env` incomplet corrigé, `miles-provision.sh`/`miles-prepare.sh` migrent `.env` et nettoient les anciens modèles, attente Companion 30 s, `backend.env` + doc matériel ; commit `08fd2c7` poussé sur `origin/main`.
  - SHA-256 ISO vérifié sur disque : `1b6a427f73da1bdad0914ea5464c440906f90be66e2c695e0b64a8acaf517b90` (901 054 464 o) ; SHA-256 bundle vérifié : `c5d87204d9269bebb779deeb71e0083a47432dfb831e59ed52fb4938ced45f70` (1 102 706 087 o).
  - **Bundle corrigé renvoyé** dans la release privée `Miles-corp/miles-iso-private` tag `bundles` (asset `miles-ab-1.4.1.raucb`, état `uploaded`, digest GitHub = `sha256:c5d87204…`).
  - **Manifeste public mis à jour** sur `Miles-corp/Milescorp` tag `updates` (`ab-latest.json` + `.sig`) ; vérifié par téléchargement public : `version=1.4.1`, `sha256=c5d87204…`, `size=1102706087`. L'ancien manifeste pointait le bundle défectueux `d338946c…` : c'est réparé.
  - ISO corrigée gardée localement dans `releases/` (pas d'upload `isos` effectué) ; validation « hello » réel restant à faire sur la box physique (hors ligne) ou CPU natif.
- Telegram : aucun message en attente.
- Film : `shot08` ~106/360 PNG à 17:34 ; PC1 continue, PC Adam non utilisé.

## Mise à jour passage 5 (17:40)
- Telegram : aucun message en attente.
- **Publication OTA confirmée** : téléchargement public de `ab-latest.json` = `version 1.4.1`, `sha256 c5d87204…`, `size 1102706087` ; asset privé `miles-ab-1.4.1.raucb` `uploaded` avec digest identique.
- **Point à vérifier avant flash box** : le rapport ISO ab18 mentionne un `dist/build-info.json` embarqué `source_hash = e7314cf…` alors que le `companion/dist` courant (Roomba UI/API + thème bleu) a `source_hash = ddf392b5…`. Vérifier sur la box ou dans l'ISO que le Companion embarqué contient bien le panneau Roomba et l'API `roomba/*` ; sinon reconstruire ISO/bundle avec le dépôt courant avant flash (le bundle publié corrige déjà le défaut IA locale `.env`).
- **Watcher box** : le script temporaire `%TEMP%\opencode\box_push_141.py` n'existe plus (nettoyage `%TEMP%`) ; la box reste hors ligne (`100.91.145.90:8787` muet). Au retour : appliquer le bundle 1.4.1 corrigé, vérifier `.env`/Ollama/`hello` local et le panneau Roomba.
- **Film** : `shot08` ~110/360 PNG à 17:38 ; PC1 continue (PC Adam non utilisé hors fenêtre).
- Aucune action Netlify.

## Mise à jour passage 6 (17:44)
- Telegram : aucun message en attente.
- **Sous-agent ISO relancé** : vérifier si l'ISO/bundle 1.4.1 embarquent le Companion courant (`companion/dist` `ddf392b5…`, routes/panneau Roomba, thème bleu `/systeme`) ; si absent, reconstruire ISO/bundle avec le dépôt courant (sans publier), mettre à jour rapports/hash, nettoyer les intermédiaires et rendre compte. Ne pas publier tant que le nouveau hash n'est pas vérifié.
- **DEC-105 ajoutée** (DECISIONS.md) : correctif 1.4.1/OTA, Roomba automatisée + outils lecture seule, identité/confiance, Telegram entrant. Commit `a488e6c`.
- **Publication OTA** : bundle privé + manifeste public corrigés confirmés (sha256 `c5d87204…`) ; reste à remplacer si le sous-agent reconstruit avec le Companion courant.
- Film : `shot08` ~110/360 (17:38) ; PC Adam non utilisé.

## Mise à jour passage 7 (17:46)
- Telegram : aucun message en attente.
- Sous-agent ISO en cours (WSL actif) pour vérifier/reconstruire ISO+bundle avec le Companion courant (Roomba + thème bleu) ; ne pas lancer d'autre build lourd en parallèle. C: ~10,5 Go libres.
- Film : `shot08` ~118/360 PNG (17:43) ; PC Adam non utilisé (hors fenêtre).
- Box : Tailscale `miles-box` vu hors ligne depuis ~20 h ; port 8787 fermé. Manifeste OTA corrigé publié : la box devrait pouvoir prendre 1.4.1 au prochain tick `miles-ab-auto.timer` quand elle sera rallumée (ou application manuelle du bundle corrigé).
- DEC-105 et journal poussés (`a488e6c`, `ea429d3`).

## Mise à jour passage 8 (17:52)
- Telegram : aucun message en attente ; **2 tests hors-ligne ajoutés** pour `telegram_inbox.py` (filtre chat/commandes, offset sans doublon, réponse `reply_to_message_id`, pending vidé) → **2/2 OK** (`tools/test_telegram_inbox.py`).
- Sous-agent ISO toujours en cours (vérification/reconstruction Companion dans ISO/bundle) ; pas d'interférence.
- Film : `shot08` en cours (~118+ PNG) ; PC Adam non utilisé.

## Mise à jour passage 9 (17:55)
- Telegram : aucun message ; sous-agent ISO toujours en cours (WSL actif, pas de nouveau rapport) ; film `shot08` en cours ; box hors ligne. Aucune nouvelle action nécessaire côté site/Companion (déjà vérifiés).

## Mise à jour passage 10 (17:57)
- Telegram : aucun message en attente.
- Sous-agent ISO : ISO ab18 reconstruite à 17:47 (nouveau SHA-256 `8d3d1b35c0536e76083dc99395fd89efdb546545dc8c55884402508b5792117a`) ; bundle `miles-ab-1.4.1.raucb` en cours de reconstruction (fichier partiel ~230 Mo à 17:52) ; vérifications `verify_rootfs.py` en cours. Attendre son compte rendu avant toute publication ou test.
- Film : `shot08` ~133/360 PNG (17:52), PC1 continue.
- Box : hors ligne.

## Mise à jour passage 11 (18:00)
- Telegram : aucun message en attente.
- Sous-agent ISO : bundle reconstruit à 17:53 (~1053 Mo), manifeste/signature/.sha256 régénérés à 17:53, `verify_final_artifacts.py` en cours ; attendre son compte rendu pour vérifier les nouveaux SHA-256 et mettre à jour la publication privée/publique (actuellement le canal publié pointe encore la version `c5d87204…`).
- Film : `shot08` ~138/360 PNG (17:55).
- Box : hors ligne.

## Mise à jour passage 12 (18:05)
- Telegram : aucun message en attente.
- **ISO/bundle 1.4.1 définitifs avec Companion courant + Roomba** (compte rendu sous-agent ISO) :
  - ISO : 901 054 464 o, SHA-256 `8d3d1b35c0536e76083dc99395fd89efdb546545dc8c55884402508b5792117a` ; payload 849 fichiers, `companion/dist` `ddf392b5…` (195 fichiers), `roomba_api.py`, `roomba_tools.py`, `miles-wifi-helper` (`setup_ap_enter/leave`), `md5sum -c` 0 divergent ; l'ISO précédente `1b6a427f…` était déjà conforme côté Companion mais le rapport citait l'ancien hash par erreur ; reconstruite pour cohérence.
  - Bundle : 1 104 471 412 o, SHA-256 `a35a0f941979bb917cd2b5cfe47fdea20008a4eec783dc8d86a344199c300553` ; signature RAUC vérifiée ; rootfs `798fa470…`, Companion `ddf392b5…` + Roomba + thème bleu ; remplace l'ancien bundle obsolète `c5d87204…` (sans Roomba UI/API).
  - **Publication mise à jour** : bundle privé `miles-ab-1.4.1.raucb` uploadé (digest GitHub `sha256:a35a0f94…`, taille 1 104 471 412) et manifeste public `ab-latest.json`/`.sig` remplacé ; téléchargement public vérifié : `sha256=a35a0f94…`, `size=1104471412`. `ab-latest.json` re-signé et vérifié par le sous-agent.
  - ISO non uploadée dans `isos` (reste locale dans `releases/`).
  - Limite : une box déjà en 1.4.1 avec l'ancien bundle ne verra pas automatiquement un bundle 1.4.1 corrigé (RAUC exige version >) ; elle a déjà le bon Companion si ISO `1b6a…`/`8d3d…` ou rsync ; sinon mise à jour manuelle/1.4.2. Box hors ligne.
- Film : `shot08` ~146/360 PNG (17:59).

## Mise à jour passage 13 (18:07)
- Telegram : aucun message en attente.
- DEC-105 réécrite proprement (sans caractères de contrôle) avec les hashes finaux ISO `8d3d1b35…` et bundle `a35a0f94…` publiés ; commit `1e017b4`.
- Film : `shot08` ~148/360 PNG (18:01) ; PC Adam non utilisé ; box hors ligne.
- Aucune nouvelle action site/Companion nécessaire ; l'ISO/bundle finaux et le manifeste public sont cohérents.

## Mise à jour passage 14 (18:12)
- Telegram : aucun message en attente.
- **Frontière de confiance cloud** : `WebApp.send_message(identity=True)` transmet désormais uniquement le message courant + prompt d'identité MILES à un fournisseur distant (jamais l'historique brut ni les réponses précédentes) ; le fournisseur local (Ollama) conserve l'historique local. Tests `tests/test_cloud_context_boundary.py` + identité/local = **15 tests OK**. Commit à suivre.
- Film : `shot08` en cours (~150/360) ; box hors ligne.

## Mise à jour passage 15 (18:15)
- Telegram : aucun message en attente.
- **Non-régression sécurité/Companion** : 61 tests OK (`test_cloud_context_boundary`, `test_plans_keyvault`, `test_local_provider_http`, `test_companion_local_provider`, `test_companion_server`, `test_miles_routing_production`) après le durcissement frontière cloud.
- Film : `shot08` en cours ; box hors ligne ; aucun nouveau message/événement.

## Mise à jour passage 16 (18:18)
- Telegram : aucun message en attente.
- Documentation : spécification `MILES_IDENTITY_AND_TRUST_V1.md` mise à jour (frontière cloud message courant implémentée, Roomba décrit) + DEC-106 ajoutée ; commit `fd12d48`.
- Film : en cours ; box hors ligne ; aucune nouvelle alerte.

## Mise à jour passage 17 (18:21)
- Telegram : aucun message en attente.
- Nouvelle procédure `docs/installation/VALIDATION_BOX_1.4.1.md` (artefacts/hashs finaux, précautions slot/marqueur 1.4.1, application bundle, vérifications version/services/Ollama/Companion/hello/A-B/Roomba, limites connues) prête pour le retour en ligne de la box.
- Film : en cours ; box hors ligne.

## Mise à jour passage 18 (18:24)
- Telegram : aucun message en attente.
- **Test e2e ajouté** côté site : `e2e/systeme.spec.ts` (titre, thème bleu `#5aa7ff`, 0 média hors polices, 0 canvas, pas de bouton Son, 0 débordement, révélation complète, axe 0) → **1 passed** (4,2 s, desktop-chrome) ; commit site à pousser.
- Film : en cours ; box hors ligne.

## Mise à jour passage 19 (18:27)
- Telegram : aucun message en attente.
- **Film — preuve ffprobe** : les 8 plans finaux présents (`shot01,02,03,05,06,07,09,10`) sont tous **3840×2160, 120 i/s**, avec le bon nombre d'images (300/360/540) et durées cohérentes ; tailles 6,3–10 Mo. Restent `shot08` (~181/360 PNG à 18:19, rendu PC1 en cours) et `shot04` (134 images locales, PC Adam hors fenêtre).
- Box : hors ligne.

## Mise à jour passage 20 (18:30)
- Telegram : aucun message en attente ; preview site `http://127.0.0.1:4181/systeme` répond 200.
- Film : `shot08` ~186/360 PNG (18:21) ; box hors ligne (`100.91.145.90:8787` fermé).
- Aucune nouvelle action requise ; tâches non bloquantes restantes : attente fin `shot08`/`shot04`/film, retour box.

## Mise à jour passage 21 (18:33)
- Telegram : aucun message ; aucune nouvelle alerte ; en attente de la fin `shot08` (PC1), `shot04` (fenêtre Adam) et du retour box. Aucune tâche non bloquante restante côté site/Companion/ISO (publiés et vérifiés).

## Mise à jour passage 22 (18:36)
- Telegram : aucun message ; film `shot08` ~197/360 PNG (18:28) ; box hors ligne. Aucune autre action possible sans ressource externe (fin film, fenêtre Adam, rallumage box).

## Mise à jour passage 23 (18:39)
- Telegram : aucun message ; film `shot08` ~203/360 PNG (18:31) ; box hors ligne ; aucun changement d'artefact depuis la publication `a35a0f94…`.

## Mise à jour passage 24 (18:42)
- Telegram : aucun message ; film `shot08` ~208/360 PNG (18:33) ; box hors ligne. Aucune action nouvelle.

## Mise à jour passage 25 (18:45)
- Telegram : aucun message ; film `shot08` ~214/360 PNG (18:37) ; box hors ligne ; aucune nouvelle action.

## Mise à jour passage 26 (18:48)
- Telegram : aucun message ; film `shot08` ~219/360 PNG (18:40) ; box hors ligne.

## Mise à jour passage 27 (18:51)
- Telegram : aucun message ; film `shot08` ~224/360 PNG (18:42) ; box hors ligne.

## Mise à jour passage 28 (18:54)
- Telegram : aucun message ; film `shot08` ~230/360 PNG (18:45) ; box hors ligne.

## Mise à jour passage 29 (18:57)
- Telegram : aucun message ; film `shot08` ~236/360 PNG (18:49) ; box hors ligne ; C: ~17,2 Go libres.

## Mise à jour passage 30 (19:00)
- Telegram : aucun message ; film `shot08` ~241/360 PNG (18:52) ; box hors ligne.

## Mise à jour passage 31 (19:03)
- Telegram : aucun message ; film `shot08` ~246/360 PNG (18:54) ; box hors ligne.

## Mise à jour passage 32 (19:06)
- Telegram : aucun message ; film `shot08` ~252/360 PNG (18:57) ; box hors ligne.

## Mise à jour passage 33 (19:09)
- Telegram : aucun message ; film `shot08` ~257/360 PNG (19:00) ; box hors ligne.

## Mise à jour passage 34 (19:12)
- Telegram : aucun message.
- Film : `shot08` tentative 1 expirée à 3 h après 256 images (0-255) ; `resume_film_storage.py` a automatiquement relancé les 104 manquantes (256-359, chunk 12) à 19:00 ; un seul Blender actif, image 256 écrite à 19:01 ; suite en cours.
- Box hors ligne.

## Mise à jour passage 35 (19:15)
- Telegram : aucun message ; film `shot08` ~262/360 PNG (19:06, reprise 256→ en cours) ; box hors ligne.

## Mise à jour passage 36 (19:18)
- Telegram : aucun message ; film `shot08` ~268/360 PNG (19:10) ; box hors ligne.

## Mise à jour passage 37 (19:21)
- Telegram : aucun message ; film `shot08` ~274/360 PNG (19:13) ; box hors ligne.

## Mise à jour passage 38 (19:24)
- Telegram : aucun message ; film `shot08` ~279/360 PNG (19:15) ; box hors ligne.

## Mise à jour passage 39 (19:27)
- Telegram : aucun message ; film `shot08` ~285/360 PNG (19:18) ; box hors ligne.

## Mise à jour passage 40 (19:30)
- Telegram : aucun message ; film `shot08` ~291/360 PNG (19:22) ; box hors ligne.

## Mise à jour passage 41 (19:33)
- Telegram : aucun message ; film `shot08` ~297/360 PNG (19:25) ; box hors ligne.

## Mise à jour passage 42 (19:36)
- Telegram : aucun message ; film `shot08` ~302/360 PNG (19:28) ; box hors ligne.

## Mise à jour passage 43 (19:39)
- Telegram : aucun message ; film `shot08` ~308/360 PNG (19:31) ; box hors ligne.

## Mise à jour passage 44 (19:42 — fin de fenêtre)
- Telegram : aucun message ; film `shot08` ~313/360 PNG (19:33) ; box hors ligne.

## Synthèse de l'autonomie (17:07 → 19:42)
- **Site** : `/systeme` en thème bleu MILES (0 média/canvas, axe 0, e2e `systeme.spec.ts`), thème nature conservé sur `/carte`, modèle 3D BoxFilm et musique auto restaurés, preview 4181 OK. Commits site : `bb19d84`, `4c08ab4`.
- **Roomba** : découverte/modèle/MQTT local, mise en service automatisée (scan, AP setup, mot de passe local, Wi-Fi, retour maison), helper Wi-Fi `setup_ap_enter/leave`, API admin Companion + panneau `/reseau` testé Playwright, outils MILES lecture seule `roomba_list`/`roomba_state`. Tests Companion/Roomba/helper/tools/UI OK.
- **IDENTITÉ / CONFIANCE** : prompt MILES v2, frontière cloud (message courant seulement en mode identité), spec + DEC-105/106 ; 61 tests de non-régression OK.
- **ISO/OTA 1.4.1** : ISO finale `8d3d1b35…`, bundle final `a35a0f94…` (Companion `ddf392b5…` + Roomba + thème bleu), publiés (privé `bundles` + manifeste public `updates` vérifié). Correctif `.env` local/modèles/fstab/attente Companion inclus. `hello` réel restant à valider sur CPU natif/box ; ISO non uploadée dans `isos`.
- **Télégram** : veilles auto supprimées ; flux entrant `telegram_inbox.py` + 2 tests hors-ligne ; réponse envoyée au commentaire « lemonade/NPU » ; automation d'autonomie expirée ce soir.
- **Film** : 8 plans finaux vérifiés `ffprobe` (3840×2160, 120 i/s) ; `shot08` en cours (~313/360, reprise auto après timeout 3 h) ; `shot04` 134 images locales ; PC Adam non utilisé (fenêtre 01h30–07h30, arrêt max 06h30 dès le 5 janvier).
- **Box** : toujours hors ligne ; procédure `docs/installation/VALIDATION_BOX_1.4.1.md` prête pour le retour en ligne.
- **Limites** : ISO/bundle publiés antérieurs au durcissement frontière cloud (DEC-106) → prochain build/1.4.2 ; `MILES_API` attend un firmware ESP32 serveur absent ; aucun flash matériel testé ; Netlify non déployé (bloqué jusqu'au 12 janvier 09:00 + validation).

## Après l'autonomie
- Automation permanente ajoutée : `aut_2d2885210001QG9wKUoVwJAp7E` — « MILES Telegram entrant (réponses proposées) », toutes les 3 min, sans expiration : vérifie la file Telegram et répond aux commentaires envoyés par l'utilisateur (proposition uniquement, jamais de publication Reddit). Les veilles automatiques de commentaires restent supprimées.

## Mise à jour passage 45 (19:45)
- Telegram : aucun message ; film `shot08` ~319/360 PNG (19:36) ; box hors ligne. L'automation d'autonomie arrive à expiration (19:42) ; l'automation Telegram permanente reste active.

## Clôture (19:42)
- Automation d'autonomie expirée et retirée de la liste active ; automation Telegram permanente active.
- Dernier état film : `shot08` ~325/360 PNG (19:40) ; PC Adam non utilisé ; box hors ligne. Telegram : aucun message en attente.

## Tâches autonomes suivantes (par ordre)
1. **Telegram** : à chaque passage, `python C:\Users\StanC\Desktop\Nexus\workspaces\promotion-reddit\tools\telegram_inbox.py --fetch` ; répondre aux messages en attente selon `GUIDE-REPONSES-QUALITE.md` (2–4 phrases, 45–90 mots, faits autorisés, jamais publier sur Reddit), puis marquer via `--reply`.
2. **QA site après restauration** : vérifier `http://127.0.0.1:4181/` (accueil : 3D BoxFilm + musique auto), `/systeme` (thème bleu, 0 média/canvas, axe 0), `/carte` et `/soutenir` (thème nature conservé) ; desktop + mobile 390 ; corriger si régression puis commit/push.
3. **Sous-agents film / ISO** : récupérer les comptes rendus ; vérifier les preuves (`ffprobe`, tests) ; mettre à jour `releases/` et `docs/coordination/`. Film PC1 : ne jamais lancer deux rendus lourds ; PC Adam : arrêt aujourd'hui, fenêtre 01h30–07h30 (max 06h30 à partir du mardi 5 janvier). ISO : ne pas committer les fichiers matériels modifiés par le sous-agent ISO sans leur accord/revue ; ISO ab18 déjà construite et vérifiée.
4. **Box réelle** : watcher `C:\Users\StanC\AppData\Local\Temp\opencode\box_push_141.py` + `box_push_141.log` ; box hors ligne (Tailscale `100.91.145.90`), ne pas bloquer ; dès retour : pousser 1.4.1, vérifier `miles-prepare-1.4.1.done`, test « hello » local via Companion + Ollama qwen2.5:3b, Roomba.
5. **Tests / hygiène** : `python -m unittest tests.test_companion_dist`, tests Companion/Roomba ; garder `C:` propre (artefacts QA uniquement) ; ne jamais exposer de secret ni déployer Netlify avant 2027-01-12 09:00 Paris + validation explicite.

## Blocages connus
- Box MILES hors ligne (power cycle physique nécessaire).
- Roomba non détectée sur le Wi-Fi actuel (probablement en veille / hors réseau) ; validation réelle de la bascule AP à faire sur la box avec le robot allumé.
- Netlify interdit jusqu'au 2027-01-12 09:00 + validation utilisateur.
- PC Adam indisponible hors fenêtre 01h30–07h30 (max 06h30 dès le 5 janvier).

## ARRÊT PC (demande utilisateur 2027-01-01 20:02)
- Travail arrêté sur ce PC ; processus film (resume/puller/Blender), preview 4181, MCP brevo et WSL/Docker arrêtés ; automations Telegram + Reddit J2/J3 mises en pause.
- Film : shot08.mp4 encodé/vérifié (360 images, 9 975 306 o) ; shot04 interrompu (139-599). Ne pas relancer sans demande utilisateur.
- Arrêt propre de Windows programmé.

## REPRISE (2027-01-01 21:03, demande utilisateur : « j'ai changé de réseau avec le roomba connecté »)
- PC reconnecté sur le nouveau Wi-Fi `Bbox-647F0C98` (5 GHz, IP 192.168.1.141, passerelle Bbox 192.168.1.254) ; l'ancien réseau Freebox-3CBAE1 n'est plus visible.
- Automations Telegram entrant + Reddit J2/J3 réactivées ; Telegram : aucun message en attente.
- **Roomba** : aucune réponse sur `192.168.1.0/24` (scan UDP `irobotmcs` 5678, balayage ARP/ping, ports 8883/80/443/5678) ; seuls la Bbox (.254) et un appareil à MAC aléatoire (.162, probable téléphone) répondent. L'AP de configuration `iRobot-5EBA` a été aperçu brièvement vers 20:45-20:50 puis n'est plus visible (veille ou hors réseau). Veille de détection iRobot/Roomba relancée en arrière-plan ; aucun contrôle réel possible tant que le robot n'est pas joignable.
- **Correctif découverte** : `roomba.discover_roombas` ne s'arrête plus sur `WSAECONNRESET` (Windows, `SIO_UDP_CONNRESET`) ; test de non-régression ajouté (`test_decouverte_survit_a_un_reset_udp_windows`, 64 tests Roomba OK).
- Box `miles-box` : Tailscale toujours `NoState`/hors ligne ; film non relancé (hors fenêtre 01h30-07h30).
- **Constat réseau (21:15)** : après scans forcés (`WlanScan`), la Bbox-647F0C98 n'émet plus que sur 5 GHz (BSSID `ec:be:dd:ed:a2:34`, 3 stations) ; le BSSID 2,4 GHz `ec:be:dd:ed:a2:30` n'apparaît plus. La Roomba (2,4 GHz) n'est donc pas joignable. L'utilisateur indique « on fait avec un autre appareil » pour la suite ; relancer la détection (AP `iRobot-5EBA` ou scan LAN) dès que le 2,4 GHz Bbox est rétabli ou que la Roomba redevient visible.

## PC1 ÉTEIGNABLE PENDANT LE RENDU PC ADAM (2027-01-01 21:45)
- Tailscale PC1 rétabli en lançant `tailscale-ipn.exe` (daemon bloqué en `NoState` après reboot/changement de réseau) ; PC Adam (`LAPTOP-J6OQNQ1T`, 100.64.241.25) en ligne.
- **PC1** : chaîne film arrêtée proprement à 21:44 ; `shot04` = 400 PNG valides (0-399). Puller actif + auto-start au logon via `%APPDATA%\...\Startup\MILES-puller-autostart.vbs` (attend `E:` et instance unique). Aucun processus film requis sur PC1 : le PC peut être éteint.
- **PC Adam** : tâche planifiée `MILES-Film-Window-Guard` (iopjk, S4U, Highest ; toutes les 2 min + quotidien 01:30 + logon) -> `C:\Users\iopjk\miles-worker-kit\miles-window-agent.ps1` ; config `window-job.json` = shot04 400-599 asc ; log `C:\Users\iopjk\miles-worker-out\window-agent.log`.
  - Hors fenêtre : tue tout rendu/worker film ; dans la fenêtre : lance le superviseur qui rend 1 frame à la fois (worker-render.ps1), valide les PNG (IEND) et s'arrête ~150 s avant la fin.
  - Fenêtre 01:30-07:30, puis 01:30-06:30 à partir du 2027-01-05 (bornes testées en dryrun). Veille AC 0 + capot AC « ne rien faire » + `SetThreadExecutionState`.
  - Vérifs : syntaxe OK, dryrun `nextMissing=400`, superviseur hors fenêtre sans rendu, guard hors fenêtre tue un faux processus `render_film.py`, tâche `LastTaskResult=0`.
- Suite : au rallumage de PC1, le puller rapatrie les frames 400..N rendues par Adam ; finir les dernières frames restantes, encoder `shot04`, assembler et vérifier `ffprobe`.

## 2027-01-02 : film final, ISO 1.4.2, site relancé
- **Site** : preview build `http://127.0.0.1:4181/` + dev Vite `http://127.0.0.1:5173/` relancés ; dépôt site propre (`4c08ab4`), aucune modification.
- **Film v3 terminé** : nuit PC Adam = 163 images `shot04` 400-562 (01:32-07:28, arrêt propre) ; puller -> PC1 ; 37 dernières images 563-599 rendues ; `shot04.mp4` 600 images ; assemblage final `E:\02-Projets\MILES-film-v3\final\MILES_v3_1-idee-prend-corps_3840x2160_120fps.mp4` (94 179 140 o, 3840x2160, 120 i/s, 3840 images, 32,0 s, H.264 + AAC 48 kHz stéréo, ffprobe OK). Tâche autonome `MILES-Film-Window-Guard` désactivée sur PC Adam ; puller arrêté et autostart retiré.
- **ISO 1.4.2** : version bump commité/poussé `cff92b6` ; ISO `releases/miles-debian13-autoinstall-20270102-ab19.iso` (901 054 464 o, SHA-256 `97b962025a2f6d043a6de4e40abca2eed5cbb38cdf75297786014a272fd0eab1`) ; bundle `releases/updates-1.4.2/miles-ab-1.4.2.raucb` (1 104 483 668 o, SHA-256 `7848760d801ce5db84da852e402200fa89a3c0decf603d1e3178731408d372cc`) + manifeste signé vérifié (`rauc info` version 1.4.2, signature inline OK) ; 82 tests OK ; rapport `releases/BUILD-1.4.2-AB19-REPORT.md`. **NON PUBLIÉ** (staging `releases/updates-1.4.2/`, 1.4.1 intact) ; publication GitHub à décider/valider.
