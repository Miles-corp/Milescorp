# ISO 20261206 — intégrité vérifiable et WiFi depuis le site

- **Agent** : Agent A (`DripMind`)
- **Date** : 2026-12-06
- **Périmètre** : `hardware/packages/usb-installer/`, `app/interface/companion/`
- **Décisions** : `DEC-037` (WiFi), `DEC-036` (console/firmware, lot précédent)
- **Tâches** : `TASK-DEV-073`

## 1. Symptôme rapporté (matériel réel)

Sur le Lenovo ThinkCentre M75q Tiny, l'installation s'arrête sur :

```
Avertissement de debootstrap
file:///cdrom/pool/main/g/glibc/libc6_2.41-12+deb13u4_amd64.deb was corrupt
Impossible d'installer le système de base
```

## 2. Investigation

| Vérification | Résultat |
|---|---|
| SHA-256 du fichier ISO livré | conforme |
| MD5 du `.deb` **dans l'ISO** | identique au paquet Debian officiel (`55595819…`) |
| `md5sum -c md5sum.txt` sur l'ISO | **3 échecs** : les 2 initrd et `grub.cfg`, réécrits par le build |

Conclusion : **l'ISO n'est pas corrompue**. Les 3 échecs sont des faux positifs
qui rendaient le contrôle d'intégrité de l'installateur inutilisable pour
diagnostiquer la clé. La corruption observée vient de la **clé** (écriture en
mode ISO au lieu de DD, clé défectueuse) ou de la **RAM**.

## 3. Correctifs

| Fichier | Changement |
|---|---|
| `build-iso.sh` | `md5sum.txt` réécrit pour les 3 fichiers modifiés puis **vérifié dans l'ISO produite** ; `CLIP/` exclu de la payload |
| `build-local.sh` | dossier de travail **natif ext4** (`/root/miles-iso-work`) : le repack sur `/mnt/c` prenait ~40 min, il prend ~5 min |
| `check-iso-integrity.sh` | vérifie SHA-256, le `.deb` en cause et l'arbre complet |

## 4. Preuves

| Contrôle | Résultat |
|---|---|
| SHA-256 de l'ISO finale | `4a2870c40fec32351e11e7146f2744d8750927da590097e9ab7e8b310e2ecf94` |
| `md5sum -c md5sum.txt` | **tous les fichiers conformes (0 échec)** |
| Démarrage BIOS (QEMU) | installateur visible (capture, 31 %) |
| Payload | helper WiFi + page Réseau présents |

## 5. Procédure utilisateur

1. Écrire en **mode DD** (Rufus) ou avec balenaEtcher.
2. Menu → **Options avancées → Vérifier l'intégrité du disque** : 0 échec attendu.
3. En cas d'échec : réécrire (autre port/clé) ; si le contrôle passe mais que
   l'installation échoue encore, tester la **RAM**.

## 6. WiFi depuis le site (DEC-037)

Conception issue d'une recherche dédiée, retenue contre polkit, `netdev`,
sudo et D-Bus direct :

- **helper root** `miles-wifi-helper` : 4 verbes (`status`, `scan`, `connect`,
  `disconnect`), socket Unix `root:miles-wifi 0660`, `SO_PEERCRED` ;
- le **PSK ne passe jamais en argv** : il est écrit dans un keyfile
  NetworkManager `0600` ; `nmcli` n'est appelé qu'avec des arguments constants ;
- sandbox systemd (`ProtectSystem=strict`, capacités vides, `LimitCORE=0`) ;
- le site reste `User=miles`, sans privilège, avec `SupplementaryGroups=miles-wifi` ;
- routes `/wifi/*` réservées aux administrateurs, CSRF, PSK jamais journalisé
  (`psk` et `passphrase` ajoutés à l'expurgation d'audit) ;
- page `/reseau` : état Wi-Fi/Ethernet, scan, connexion (mot de passe masqué),
  déconnexion, avertissement de perte de lien.

## 7. Limites

- Le helper n'est **pas testé sur la box** (pas de matériel accessible pendant
  le développement) : tests unitaires du client et expurgation seulement.
- WPA2-PSK / WPA3-SAE uniquement ; un seul profil géré (`miles-wifi`).
- Le PSK traverse le LAN en HTTP : TLS à prévoir avant usage hors réseau de
  confiance (décision à prendre).
