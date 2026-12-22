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
