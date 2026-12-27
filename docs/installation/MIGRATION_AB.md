# Migration A/B d'une box MILES — procédure manuelle

- **Auteur :** Agent A
- **Date :** 2026-12-14
- **Décisions :** `DEC-043`, `DEC-044`
- **Spécification :** `docs/specs/SYSTEM_OTA_AB_V1.md`
- **Statut :** procédure préparatoire. L'ISO candidate n'est **pas** encore
  validée par une installation complète en VM. Aucune migration physique ne
  doit être lancée avant cette validation.

## 1. Pourquoi une intervention manuelle

L'installation actuelle de la box possède une seule partition racine. Elle ne
peut pas recevoir deux slots A/B par une simple mise à jour logicielle. Le
premier passage A/B est donc une **réinstallation** depuis une ISO compatible,
lancée localement au clavier (ou via un écran/console matérielle).

Le tunnel HTTPS du Companion ne donne accès ni au firmware, ni au menu de
démarrage, ni à l'installateur. **Aucune commande à distance ne peut réaliser
cette migration.**

## 2. Prérequis avant tout effacement

1. Une sauvegarde **hors de la box**, chiffrée si elle contient des secrets
   (`.env`, bases Companion, configuration de tunnel, clés SSH).
2. Une vérification de cette sauvegarde : empreinte SHA-256 notée, et un test
   de restauration sur une cible jetable.
3. Une clé USB d'installation réécrite en mode DD et vérifiée par le contrôle
   d'intégrité de l'ISO.
4. Un accès physique à la box et la confirmation explicite de l'utilisateur
   juste avant l'effacement.

Sans ces quatre points, s'arrêter.

## 3. Contenu à préserver

| Donnée | Emplacement actuel |
|---|---|
| Comptes et sessions Companion | `/opt/Milescorp/data/companion.db` |
| Identité et appairage | `/opt/Milescorp/data/box_identity.json` |
| Configuration MILES | `/opt/Milescorp/.env` |
| Clés SSH de la box | `/home/miles/.ssh` |
| Configuration du tunnel | `/etc/miles-tunnel` |
| Modèle Ollama, si conservé | volume Ollama de la box |

Le modèle Ollama peut être retéléchargé plutôt que sauvegardé : c'est un
arbitrage de temps et de taille, pas une donnée unique.

## 4. Sauvegarde et vérification

Sur la box, en tant que `miles`, sans afficher de secret :

```bash
sudo bash scripts/box_backup.sh --out /tmp/miles-backup \
  --age age1...   # facultatif : chiffrement direct vers une clé age publique
```

Le script `scripts/box_backup.sh` archive uniquement les chemins listés en
section 3, produit une archive `0600` et son empreinte SHA-256, et supprime le
clair après chiffrement réussi. Sans outil de chiffrement disponible, copier
l'archive par un canal chiffré puis la chiffrer au repos (ou utiliser `--gpg`).

Test de restauration sur une cible jetable :

```bash
bash scripts/box_restore.sh --archive backup.tar.gz --root /tmp/restauration-test
```

`scripts/box_restore.sh` vérifie l'empreinte, refuse tout chemin hors des quatre
chemins autorisés, refuse d'écraser sans `--force` et remet les modes sensibles
(`.env` 0600, `.ssh` 0700). Ne jamais déposer la sauvegarde dans le dépôt Git,
un espace public ou un journal de CI.

## 5. Installation

1. Écrire l'ISO validée sur la clé USB (mode DD).
2. Démarrer la box sur la clé (F12/F9/F8 selon le firmware) en BIOS ou UEFI.
3. L'installateur partitionne automatiquement (schéma DEC-081, preseed actuel) :
   - ESP partagée (512 Mo) et zone BIOS-GRUB (1 Mo),
   - swap 4 Go,
   - deux racines ext4 de 21 Go (A et B),
   - `MILES_DATA` 10 Go pour les données système persistantes (`/var/lib/miles-data`),
   - `MILES_AI` 12 Go pour les modèles locaux (`/var/lib/miles-data/ai`),
   - `MILES_SITE` 2 Go pour le site public servi par la box (`/var/lib/miles-data/site`),
   - `MILES_MEDIA` = espace restant (≥ 8 Go, ~41 Go sur 119 Go) pour les médias utilisateur vidéo/photo/audio à rétention quelques jours (`/var/lib/miles-data/media`).
4. Ne rien toucher. Au premier démarrage, `miles-provision` initialise les
   labels GPT, clone A vers B, installe GRUB (BIOS et UEFI), active RAUC et le
   contrôleur A/B (`miles-ab-controller`, timer `miles-ab-auto.timer` 4×/jour,
   redémarrage planifié à 03:00 par défaut).
5. Après redémarrage, vérifier (voir section 6).
6. **Mises à jour automatiques (ab7 et suivants)** : créer un jeton GitHub
   fine-grained en **lecture seule** (`Contents: Read-only`) limité à
   `Miles-corp/miles-iso-private`, puis le déposer sur la box (racine
   uniquement, jamais dans Git ni dans un log) :

   ```bash
   sudo install -d -m 0755 /etc/miles-ab-update
   sudo install -m 0600 -o root -g root /dev/stdin /etc/miles-ab-update/github.token
   # coller le jeton puis Ctrl-D
   sudo systemctl restart miles-ab-auto.timer 2>/dev/null || true
   ```

   Sans ce jeton, le contrôleur ne peut pas télécharger le bundle privé et
   reste sur la version installée.

## 6. Contrôles après installation

```bash
lsblk -o NAME,PARTN,PARTLABEL,FSTYPE,MOUNTPOINTS
findmnt /var/lib/miles-data
cat /etc/fstab
systemctl is-active miles miles-companion miles-ab-health
systemctl --failed
rauc status
ls /boot/efi/EFI/MILES/grub/
```

Attendu : labels `MILES_EFI`, `MILES_ROOT_A`, `MILES_ROOT_B`, `MILES_DATA` ;
services actifs ; `rauc status` indique le slot démarré comme sain ; GRUB et
`grubenv` présents sur l'ESP.

### Cas UEFI

L'installation écrit aussi un chargeur amovible `\EFI\BOOT\BOOTX64.EFI`. Sur une
machine UEFI qui possède déjà une entrée « debian » dans le firmware, sélectionner
explicitement le chargeur MILES (menu de démarrage) ou créer une entrée dédiée :

```bash
sudo efibootmgr -c -d /dev/nvme0n1 -p 1 -L MILES -l '\EFI\MILES\grubx64.efi'
sudo efibootmgr -v
```

La box M75q actuelle démarre en BIOS legacy : le code GRUB est réinstallé dans la
partition BIOS-GRUB et cette étape UEFI ne la concerne pas.

## 7. Restauration des données

Après installation, restaurer uniquement les fichiers listés en section 3 vers
la partition persistante, avec leurs permissions d'origine :

- `companion.db` et `box_identity.json` dans `.../miles/data/`,
- `.env` en `0600` appartenant à `miles`,
- `.ssh` en `0700`,
- configuration de tunnel avec son groupe d'origine.

Ne pas restaurer d'anciens binaires : l'installation fournit déjà MILES.

## 8. Si un démarrage échoue

- Le slot précédent reste sélectionnable dans le menu GRUB.
- `rauc status mark-bad` désactive le slot fautif ; `mark-active other`
  rebascule sur l'autre slot.
- Un échec avant l'initialisation de systemd nécessite une intervention
  physique ou un nouveau démarrage sur la clé USB.

## 9. Limites connues

- Une seule tentative est configurée par activation de slot (comportement GRUB
  de RAUC) ; un plantage franc nécessite parfois deux redémarrages.
- Le chargeur d'amorçage n'est pas mis à jour par les bundles système.
- Depuis l'ISO **ab7** (version système 1.1.0), l'OTA A/B automatique est en
  place : contrôle toutes les 6 h, bundle privé téléchargé avec le jeton box,
  installation dans le slot inactif, redémarrage planifié. Le canal reste
  dépendant du jeton box et de l'approbation à deux sur GitHub ; le test de
  bout en bout avec le workflow réel reste à faire.

## 10. Plan de reprise

Conserver l'ISO validée et le SHA-256, la sauvegarde chiffrée et sa procédure de
restauration. En cas de panne matérielle pendant la migration, la box peut être
réinstallée depuis l'ISO puis restaurée depuis la sauvegarde.
