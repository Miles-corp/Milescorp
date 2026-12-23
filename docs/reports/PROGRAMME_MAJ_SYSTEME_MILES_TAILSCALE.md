# Programme complet — prochaine mise à jour système MILES (bundle 1.3.1 / ISO ab13)

- **Date** : 2026-12-23
- **Auteur** : Agent A
- **Périmètre** : M048.2-B (ISO 1.3.1 + bundle OTA 1.3.1 avec MILES_API 0.2.0), préparation de M048.2-C, aucune modification du PC MILES physique, aucun redémarrage/bascule réelle, aucune publication sans validation QEMU et approbation du second fondateur.
- **État tunnel Tailscale** : `tailscale status` répond actuellement `NoState` sur le PC de travail ; la box n'est donc **pas accessible** pour le moment. Ce document prépare la session dès que le tunnel revient et liste les artefacts prêts à envoyer en attendant.

## 1. Artefacts prêts à envoyer (corrigés le 2026-12-23)

| Artefact | Fichier local | Taille | SHA-256 | Destination d'envoi |
|---|---|---:|---|---|
| Bundle OTA 1.3.1 corrigé | `releases/updates/miles-ab-1.3.1.raucb` | 1 036 477 702 o | `9941b727aa74580728ec27a4ad8aeb8b2d7e6f6c245e2e747afa1e314a6619f0` | Release privée `bundles` — `Miles-corp/miles-iso-private` via **Miles Updates** |
| Manifeste du bundle | `releases/updates/ab-latest.json` + `ab-latest.json.sig` | — | signature ECDSA vérifiée (`Verified OK`) | Même envoi / workflow `publish-ab-update.yml` |
| ISO d'installation ab13 corrigée | `releases/miles-debian13-autoinstall-20261223-ab13.iso` | 876 937 216 o | `c2f4a750ef95aa8cd4a2a423686e720c9b12fb5ddac447fb55817a79c4f5365b` | Release privée `isos` — `Miles-corp/miles-iso-private` via **Miles Updates** |
| Empreintes ISO | `releases/SHA256-ISO-SUMS`, `releases/SHA256-miles-debian13-autoinstall-20261223-ab13.txt` | — | — | À joindre à l'envoi |

**Adresse de dépôt / d'approbation**
- Dépôt privé (dépôt des fichiers) : `https://github.com/Miles-corp/miles-iso-private/releases/tag/bundles` pour le `.raucb` et `https://github.com/Miles-corp/miles-iso-private/releases/tag/isos` pour l'ISO.
- Publication après approbation du second fondateur (`ota-production`) :
  - bundle : workflow `publish-ab-update.yml` → `https://github.com/Miles-corp/Milescorp/releases/download/updates/miles-ab-1.3.1.raucb` et `ab-latest.json` ;
  - ISO : workflow `publish-iso.yml` → manifeste `iso-latest.json` sur la release publique `updates`.
- En pratique : ouvrir **Miles Updates**, glisser-déposer le `.raucb` puis l'ISO, demander l'approbation du second fondateur. Aucun fichier n'est publié automatiquement sans cette approbation.

**Corrections contenues dans ces artefacts (remplacent les précédents)**
1. Contrôleur `apply()` : ajout de `rauc status mark-active other` après `miles-ab-grub-refresh` (sinon le redémarrage restait sur le slot A).
2. Rootfs du bundle : les répertoires de points de montage `./dev ./proc ./sys ./run ./tmp ./mnt ./media` sont présents (l'ancien tar les excluait → panique du slot B et retour sur A).
3. Modèle GRUB : `insmod loadenv`, `load_env --file ($miles_efi)/EFI/MILES/grub/grubenv`, `save_env --file ... A_TRY A_OK B_TRY B_OK ORDER`.
4. `scripts/build_ab_bundle.py` : garde-fou `validate_rootfs_tar` (refuse une archive sans les points de montage) + tests.
5. ISO ab13 reconstruite avec la payload à jour : contrôleur corrigé, modèle GRUB durci, version système 1.3.1, paquet MILES_API 0.2.0 M048.2-A vérifié (SHA-256 `efb9c94e...`).

**Statut de validation à ne pas surestimer**
- Le bundle corrigé est **signé et vérifié** (`rauc info` : signature valide `CN = MILES System Update Signing`, compatible `miles-x86_64-ab-v1`, version 1.3.1, format verity, rootfs checksum `b97ba637...`) et `validate_rootfs_tar` passe.
- Le cycle **QEMU complet A → B → A + rollback + persistance + 7 outils** sur ces artefacts corrigés **n'est pas encore rejoué** : c'est l'étape 1 du programme ci-dessous avant toute publication ou installation physique.
- L'ancien bundle `402c5551...` et l'ancienne ISO ab12 `3f112d99...` sont **obsolètes** et retirés de `releases/`.
- Tests ciblés exécutés le 2026-12-23 : `tests/test_ab_controller.py`, `tests/test_build_ab_bundle.py`, `tests/test_miles_api_integration.py`, `tests/test_box_prepare.py` → **52 passed**.

## 2. Programme quand l'accès au tunnel Tailscale de la box est disponible

### Phase 0 — Reprise en lecture seule (aucune modification, aucun redémarrage)

1. Vérifier le tunnel depuis le PC :
   ```powershell
   tailscale status
   tailscale ping miles-box
   ```
   Attendu : `miles-box` en ligne. Si `NoState`/timeout, arrêter ici et utiliser la section 1 (envoi des fichiers).
2. Ouvrir une session SSH de lecture seule (clé locale, aucun secret affiché) :
   ```powershell
   ssh -i "$env:USERPROFILE\.ssh\miles-box" miles@miles-box
   ```
3. Relever l'état réel de la box (commandes non modifiantes) :
   ```bash
   cat /etc/miles-system-version
   cat /proc/cmdline
   rauc status
   grub-editenv /boot/efi/EFI/MILES/grub/grubenv print
   systemctl --failed
   systemctl status miles miles-companion miles-api-m048 miles-ab-controller miles-ab-auto.timer --no-pager
   curl -sS -o /dev/null -w 'companion=%{http_code}\n' http://127.0.0.1:8787/healthz
   curl -sS -o /dev/null -w 'api=%{http_code}\n' http://127.0.0.1:18471/api/v1/system/status
   ```
4. Si la box est déjà en **1.3.1** (ancienne ISO/bundle de test), ne pas tenter d'installer le bundle 1.3.1 (version non strictement supérieure) : prévoir une réinstallation par l'ISO ab13 ou une version 1.3.2. Si elle est en 1.2.0/1.3.0, le bundle 1.3.1 est le bon chemin.
5. Consigner l'état (version, slot actif, `ORDER`, services) dans `docs/reports/M048_2_B_AGENT_A.md` avant toute action.

### Phase 1 — Validation QEMU des artefacts corrigés (obligatoire avant publication)

À exécuter dans WSL/QEMU (les scripts de la VM ab12 sont dans `/home/stanc/`, à adapter pour ab13) :

1. **Installation fraîche ISO ab13** :
   ```bash
   # disque QEMU neuf, OVMF/BIOS, ISO releases/miles-debian13-autoinstall-20261223-ab13.iso
   # même harnais que qtest-ab12-install.sh, avec MILES_ISO_DATE=20261223-ab13
   ```
   Contrôles : installation sans intervention, code 0, `/etc/miles-system-version` = `1.3.1`, provisionnement OK, `miles`, `miles-companion`, `miles-api-m048` actifs, HTTP 200 sur `127.0.0.1:18471/api/v1/system/status`, compte `miles-api` 950:950, dossiers `0700`/`private.env` `0600`, `miles-api-m048-prepare` idempotent, 0 unité en échec.
2. **SQLite / persistance** : `user_version 3`, `integrity_check ok`, marqueur de qualification présent, événements `startup`/`shutdown` ajoutés après redémarrage.
3. **Bundle corrigé** : copier `releases/updates/miles-ab-1.3.1.raucb` dans la VM, préparer `state.json` (version 1.3.1, sha256 `9941b727...`, taille 1 036 477 702), lancer `apply` via le socket contrôleur puis `reboot`. Vérifier :
   - `rauc status` : slot B installé puis actif ;
   - `/proc/cmdline` contient `rauc.slot=B` et `root=PARTLABEL=MILES_ROOT_B` ;
   - rootfs B contient `/dev /proc /sys /run /tmp /mnt /media` ;
   - `miles-ab-health` marque B good et écrit `ORDER=B A`, `A_TRY=0`, `B_TRY=0` ;
   - MILES_API 0.2.0 HTTP 200, SQLite identique + marqueur conservé, 7 outils testés (6 OK, `read_motion` sans ESP32), permissions/drop-in `/run` identiques.
4. **Rollback B → A** : commande contrôleur `rollback`, vérifier démarrage A, version/API/SQLite, puis ré-appliquer vers B pour l'état final ; vérifier 0 unité en échec et journaux.
5. **Marquer la phase validée** dans `docs/reports/M048_2_B_AGENT_A.md` (preuves, logs, durées) et mettre à jour `TASKS.md` / `DECISIONS.md` / `STATUS.md`. **Aucune publication ni action sur la box physique avant cette étape verte.**

### Phase 2 — Publication par Miles Updates et approbation à deux

1. Envoyer le bundle corrigé via **Miles Updates** (glisser-déposer `miles-ab-1.3.1.raucb`) : dépôt dans `Miles-corp/miles-iso-private` release `bundles`, puis demande d'approbation `publish-ab-update.yml` (environnement `ota-production`).
2. Envoyer l'ISO ab13 via **Miles Updates** (`miles-debian13-autoinstall-20261223-ab13.iso`) : dépôt release `isos`, demande `publish-iso.yml`.
3. Le **second fondateur** approuve les deux runs. Vérifier les manifestes publics :
   - `ab-latest.json` : version 1.3.1, SHA-256 `9941b727...`, taille 1 036 477 702, signature valide ;
   - `iso-latest.json` : version 1.3.1, asset ab13, SHA-256 `c2f4a750...`.
4. Ne jamais publier avant l'approbation ; ne jamais partager la clé privée ni les jetons.

### Phase 3 — Mise à jour de la box physique via Tailscale (après phases 1 et 2 vertes)

1. **Sauvegarde hors box obligatoire** :
   ```bash
   sudo bash /opt/Milescorp/scripts/box_backup.sh --out /tmp/miles-backup --age <clé-publique-age> # ou --gpg
   ```
   Copier l'archive chiffrée + SHA-256 hors de la box ; tester `box_restore.sh --archive ... --root /tmp/restauration-test`. Ne jamais committer la sauvegarde ni afficher de secret.
2. **Pré-vol** : vérifier `/etc/miles-ab-update/github.token` (lecture seule, 0600 root), le socket contrôleur, l'espace disque, la connexion Internet/GitHub, l'état `status` du contrôleur ; vérifier la sauvegarde.
3. **Installation du bundle** :
   - option recommandée depuis **Miles Updates** (carte Box, Vérifier → Installer) ou sur la box via le contrôleur :
     ```bash
     # vérifier d'abord l'état (lecture seule)
     sudo python3 - <<'PY'
     import socket
     s = socket.socket(socket.AF_UNIX); s.connect("/run/miles-ab/control.sock")
     s.sendall(b'{"cmd":"status"}\n'); print(s.recv(65536).decode())
     PY
     # puis téléchargement + installation + planification du redémarrage
     sudo python3 - <<'PY'
     import socket
     s = socket.socket(socket.AF_UNIX); s.connect("/run/miles-ab/control.sock")
     s.sendall(b'{"cmd":"auto_now"}\n'); print(s.recv(65536).decode())
     PY
     ```
   - attendre `ready_to_reboot` / redémarrage planifié, puis déclencher le redémarrage contrôlé (`reboot_now` via contrôleur ou action Miles Updates) après accord explicite de l'utilisateur.
4. **Contrôles post-bascule** (SSH Tailscale + Companion) :
   - `/proc/cmdline` : `rauc.slot=B` ; `/etc/miles-system-version` : `1.3.1` ; `rauc status` : B good ; `grubenv` : `ORDER=B A`, `A_TRY=0`, `B_TRY=0` ;
   - services : `miles`, `miles-companion`, `miles-api-m048`, `miles-ab-controller`, `miles-ab-health`, `miles-backend-box`, `rauc` actifs ; 0 unité en échec ;
   - `miles-api-m048` : `127.0.0.1:18471` HTTP 200, compte 950:950, permissions 0700/0600, drop-in réseau `/run`, SQLite `user_version 3`, `integrity_check ok`, marqueur conservé, 7 outils (via HTTP uniquement) ;
   - Companion `/healthz`, actions box, journal ; aucune régression voix/caméra/Ollama/Companion.
5. **Test de rollback contrôlé** (fenêtre M048.2-C, avec accord explicite) : `rollback` → vérifier démarrage A + services + SQLite, puis revenir sur B ; en cas d'échec, laisser le rollback actif et s'arrêter.
6. **Clôture** : mettre à jour `docs/reports/M048_2_B_AGENT_A.md` (preuves réelles), `TASKS.md` (TASK-DEV-106/107), `STATUS.md`, `DECISIONS.md`, `MESSAGES.md`. M048.3 (7 outils réels) ne démarre qu'après M048.2-C.

### Phase 4 — En cas d'indisponibilité persistante du tunnel

- Envoyer le bundle et l'ISO via **Miles Updates** à l'autre fondateur pour dépôt/approbation (section 1) ; l'ISO ab13 peut être gravée sur clé USB pour une installation locale si nécessaire, après validation QEMU.
- Ne pas flasher la box physique sans sauvegarde et accord explicite ; ne pas utiliser l'ancienne ISO ab12 ni l'ancien bundle `402c5551...`.

## 3. Points de vigilance

- Le tunnel Tailscale est actuellement `NoState` : aucune commande distante n'a été exécutée sur la box pendant cette préparation.
- Le bundle et l'ISO corrigés ne sont pas encore validés par un cycle QEMU complet : les étiqueter « à valider QEMU » avant toute diffusion.
- Si la box est déjà en 1.3.1, ne pas installer un bundle 1.3.1 (règle de version strictement supérieure) : réinstaller l'ISO ab13 ou construire 1.3.2.
- Aucun changement firmware, aucune bascule A/B physique, aucune publication automatique sans approbation du second fondateur.
