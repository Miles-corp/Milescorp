# Rapport M048.2-B — intégration ISO 1.3.1 et bundle OTA (Agent A)

- **Date** : 2026-12-22
- **Périmètre** : QEMU uniquement (aucune modification du PC MILES physique, aucun redémarrage/bascule réelle, aucune publication, aucun changement firmware).
- **Statut** : PARTIEL — intégration ISO/bundle et API validées ; **deux défauts A/B découverts** empêchent la validation complète A → B → A.

## 1. Artefacts construits et vérifiés

| Artefact | Taille | SHA-256 |
|---|---|---|
| `releases/miles-debian13-autoinstall-20261222-ab12.iso` | 876 937 216 o | `3f112d991107b09d0feda03109127e6c658d33872b297f9629727250f2a5dda3` |
| `rootfs-1.3.1-ab12.tar.gz` (extrait de la VM ab12) | 1 028 808 953 o | `e93fb7771545bf2283b6f3a5402060e5e273c6b25b5b56ec5d6dd7a70ec58d33` |
| `releases/updates/miles-ab-1.3.1.raucb` | 1 033 012 467 o | `402c555187a644ba41e25bcf56d0f32b1b3b100fc58c0f7d319590bd3111b5bb` |

- ISO ab12 : payload vérifiée (version 1.3.1, paquet MILES_API M048.2-A, `miles-api.sysusers.conf`, `miles-api-m048-prepare.*`, contrôleur avec `miles-ab-grub-refresh`, `ReadWritePaths=/boot/efi/EFI/MILES/grub`).
- Bundle 1.3.1 : `rauc info --keyring rauc-cert.pem` OK — signature valide `CN = MILES System Update Signing`, Compatible `miles-x86_64-ab-v1`, Version `1.3.1`, Format `verity`, rootfs checksum `e93fb777...` ; manifeste `ab-latest.json` + `.sig` générés et copiés dans `releases/updates/`.

## 2. Qualification QEMU ab12

- Installation QEMU fraîche : **1498 s**, code 0 ; provisionnement OK ; version `1.3.1`.
- Slot A : MILES_API 0.2.0 active sur `127.0.0.1:18471` (HTTP 200), compte `miles-api` 950:950, dossiers `0700` (950:950 et root:root), `private.env` `0600 root:root`, drop-in `/run` régénéré (`IPAddressAllow=192.168.1.90/32`), aucun repli rootfs, 0 unité en échec.
- SQLite : `user_version 3`, `integrity_check ok`, marqueur de qualification conservé (`markers 1`), événements `startup`/`shutdown` ajoutés à chaque démarrage (3 → 6 → 8).
- 7 outils IA (via `app.tools.miles_hardware` sur l'API réelle) : `hardware_status`, `list_sensors`, `read_distance`, `read_button`, `actuator_status`, `sensor_history` répondent (état `timeout`/`unavailable` sans ESP32 en QEMU) ; `read_motion` renvoie « Capteur correspondant introuvable dans MILES_API » (inventaire ESP32 limité à `distance_01`/`button_01` sans matériel).
- Contrôleur (socket) : `apply` OK, **UUID du slot B changé** (`60379fab-...` → `17109b81-...`), `grub.cfg` régénéré avec le nouvel UUID (correctif GRUB/RAUC confirmé). `rollback` OK.

## 3. Défauts découverts (bloquants pour A → B → A)

1. **`miles-ab-controller apply()` n'activait pas le slot cible** : après `rauc install` + régénération `grub.cfg`, le contrôleur ne faisait pas `rauc status mark-active other`. Le redémarrage restait donc sur le slot A. Correctif appliqué dans `hardware/packages/usb-installer/miles-ab-controller` (appel `mark-active other` après `miles-ab-grub-refresh`) + test ajouté ; `tests/test_ab_controller.py` + `test_miles_api_integration.py` : **43 passed**. Le bundle `402c5551...` a été construit **avant** ce correctif : il faudra reconstruire un bundle après validation complète.
2. **GRUB BIOS (QEMU) ne suit pas `ORDER`** : avec `grubenv` contenant `ORDER=B A`, `A_OK=1`, `B_OK=1`, le menu GRUB met toujours en avant `MILES slot A` et démarre A, malgré plusieurs essais (`load_env`, chemin explicite, `search --file`/`--fs-uuid --set=root`). Le rollback (qui appelle `mark-active other`) reste donc lui aussi sur A. Piste : la sélection `ORDER`/`load_env` dans `miles-ab-grub.cfg` ou le chemin `grubenv` lu par GRUB BIOS ; à corriger et valider sur une VM neuve avant M048.2-C.

## 4. Preuves conservées (hors dépôt)

- Logs et journaux : `/home/stanc/qtest-ab12/` (`cycle-resume.log`, `qualif-A1c.log`, `qualif-B1.log`, `qualif-A2.log`, `apply-result.txt`, `grub-after-apply.txt`, `rauc-info-bundle.txt`).
- Bundle et rootfs : `/home/stanc/bundle-1.3.1-ab12/`, `/home/stanc/rootfs-1.3.1-ab12.tar.gz`.

## 5. Suite

1. Corriger la sélection GRUB BIOS (`miles-ab-grub.cfg` / `miles-ab-setup` / `miles-ab-grub-refresh`) et vérifier que `ORDER=B A` démarre bien B.
2. Reconstruire rootfs + bundle avec le contrôleur corrigé (`mark-active other`), refaire le cycle complet A → B → A, rollback, persistance SQLite et 7 outils sur B puis A.
3. Mettre à jour le rapport avec les preuves finales, puis soumettre le bundle via **Miles Updates** et faire approuver par le second fondateur (aucune publication automatique).


## 6. Mise à jour 2026-12-23 — artefacts corrigés prêts à envoyer

Les défauts identifiés en §3 ont été corrigés et les artefacts reconstruits hors dépôt :

| Artefact corrigé | Chemin | Taille | SHA-256 |
|---|---|---:|---|
| Bundle OTA 1.3.1 (contrôleur `mark-active other`, rootfs avec points de montage, GRUB durci) | `releases/updates/miles-ab-1.3.1.raucb` | 1 036 477 702 o | `9941b727aa74580728ec27a4ad8aeb8b2d7e6f6c245e2e747afa1e314a6619f0` |
| Manifeste + signature | `releases/updates/ab-latest.json`, `ab-latest.json.sig` | 466 o + 72 o | signature `Verified OK` |
| ISO ab13 reconstruite avec la payload à jour | `releases/miles-debian13-autoinstall-20261223-ab13.iso` | 876 937 216 o | `c2f4a750ef95aa8cd4a2a423686e720c9b12fb5ddac447fb55817a79c4f5365b` |
| Rootfs corrigé (hors dépôt, preuve) | `/home/stanc/rootfs-1.3.1-ab12-fixed.tar.gz` | 1 032 318 437 o | `b97ba6370a6f92329c9747c3ef80439b25db3b59eda7a92c2480b8b59644fa51` |

- `rauc info --keyring hardware/packages/updates/rauc-cert.pem releases/updates/miles-ab-1.3.1.raucb` : signature valide `CN = MILES System Update Signing`, compatibilité `miles-x86_64-ab-v1`, version `1.3.1`, format `verity`, checksum rootfs `b97ba637...` ; `validate_rootfs_tar` OK ; manifeste/signature vérifiés (`Verified OK`).
- Payload extraite de l'ISO ab13 vérifiée : `miles-ab-controller` avec `rauc status mark-active other`, `miles-ab-grub.cfg` avec `insmod loadenv` / `load_env --file` / `save_env --file`, `miles-system-version` = `1.3.1`, paquet MILES_API M048.2-A présent.
- Tests ciblés : `tests/test_ab_controller.py`, `tests/test_build_ab_bundle.py`, `tests/test_miles_api_integration.py`, `tests/test_box_prepare.py` → **52 passed**.
- L'ancienne ISO ab12 (`3f112d99...`) et l'ancien bundle (`402c5551...`) sont obsolètes et retirés de `releases/`.
- **Reste avant diffusion** : rejouer le cycle QEMU complet A → B → A + rollback + persistance + 7 outils sur ces artefacts corrigés (voir programme). Le bundle et l'ISO corrigés sont prêts à être envoyés via Miles Updates (release privée `Miles-corp/miles-iso-private`, tags `bundles` et `isos`) puis soumis à l'approbation du second fondateur.
- **Programme complet et adresses d'envoi** : `docs/reports/PROGRAMME_MAJ_SYSTEME_MILES_TAILSCALE.md`. Tunnel Tailscale constaté indisponible (`NoState`) le 2026-12-23 ; aucune action sur la box physique.
