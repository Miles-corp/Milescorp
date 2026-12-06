# Reprise ISO Debian 13 — démarrage BIOS/UEFI et correctifs P1/P2

- **Date** : 2026-11-08
- **Agent** : Agent A (poste principal, utilisateur `DripMind`)
- **Tâche** : `TASK-DEV-068`
- **Décision** : `DEC-032`
- **Handoff** : `H-018`
- **Périmètre** : `hardware/packages/usb-installer/build-iso.sh`, fournisseurs IA, lecture CLI, tests, documentation de coordination.
- **Hors périmètre** : refonte du Companion, CI/CD, packaging, validation matérielle du M75q.

## 1. Objectif

Le rapport « Problèmes à régler » signalait que l'ISO Debian 13 ne démarrait
pas automatiquement dans VirtualBox. L'objectif était de reproduire le
défaut, de corriger la cause dans le build, de produire une nouvelle ISO et
de vérifier réellement son démarrage. Les correctifs P1/P2 encore absents
côté code devaient être appliqués dans la même reprise.

## 2. Cause racine du non-démarrage

La source Debian contient `isolinux/spkgtk.cfg`, inclus **en dernier** par
`menu.cfg`. Ce fichier porte :

```text
timeout 1
ontimeout /install.amd/vmlinuz ... speakup.synth=soft ...
menu autoboot Press a key, otherwise speech synthesis will be started...
```

L'`ontimeout` de la dernière configuration incluse remplace donc le menu
graphique : après une fraction de seconde, l'installateur vocal démarre et
sonde les cartes son. La capture initiale
`logs/qemu-bios-8s.png` montrait exactement
« Starting speech synthesis, please wait while we probe your sound cards… ».

Deux tentatives intermédiaires ont été testées et rejetées :

1. **Supprimer `ontimeout`** : le menu restait affiché et attendait une
   touche (`Press ENTER to boot`).
2. **`default installgui` dans `isolinux.cfg`** : isolinux s'arrêtait au
   prompt, le label n'étant pas résolu comme `default` dans cette
   configuration.

La forme qui fonctionne est celle utilisée par Debian pour l'accessibilité :
un `ontimeout` avec le **chemin direct du noyau**, l'initrd graphique et les
arguments preseed, mais **sans** `speakup.synth=soft`.

## 3. Correctif appliqué

Dans `hardware/packages/usb-installer/build-iso.sh` :

- `isolinux.cfg` reste chargé par `vesamenu.c32` ; le menu manuel est
  conservé.
- `spkgtk.cfg` conserve son entrée vocale pour un choix manuel, mais son
  `timeout`/`ontimeout` est remplacé par :

  ```text
  timeout 1
  ontimeout /install.amd/vmlinuz vga=normal \
      initrd=/install.amd/gtk/initrd.gz \
      auto=true priority=critical preseed/file=/preseed.cfg frontend=text \
      --- quiet
  ```

- Le `menu autoboot` vocal est supprimé.
- Le chemin de preseed est corrigé en `preseed/file=/preseed.cfg` (alias
  officiel `file=`).
- Des garde-fous de build vérifient, dans l'ISO finale :
  - aucun `ontimeout` ne contient `speakup` ;
  - `ontimeout` pointe sur `/install.amd/vmlinuz` avec l'initrd graphique ;
  - `gtk.cfg` garde `default installgui` ;
  - `isolinux.cfg` charge `vesamenu.c32`.
- La vérification finale est sortie du piège `grep … &&` sous `set -e`.

## 4. Preuves exécutées

### 4.1 ISO

| Élément | Valeur |
|---|---|
| Fichier | `releases/miles-debian13-autoinstall-20261108.iso` |
| Taille | 762 Mo |
| SHA256 | `00f88ac52294c846c450d6fd3a063cc8d959cfc34cb94c36b9ce8b1352787290` |
| Contrôle | `sha256sum -c releases/SHA256-ISO-SUMS` → OK |
| Build | `logs/iso-build.log` → `Menu BIOS verifie : ontimeout noyau graphique sans speakup.` |

### 4.2 QEMU BIOS

Machine QEMU BIOS (SeaBIOS), disque vierge de 20 G, ISO montée en CD-ROM,
aucune touche envoyée. Captures à 15 s, 35 s et 60 s :

- 15 s : menu Debian, « Graphical install » sélectionné, aucune synthèse
  vocale ;
- 35 s : transition d'affichage (1280×800, écran noir) ;
- 60 s : installateur Debian, étape
  « Detect and mount installation media ».

Captures : `logs/qemu-bios-fixed-15.png`,
`logs/qemu-bios-fixed-35.png`, `logs/qemu-bios-fixed-60.png`.

Le délai important entre le menu et l'installateur est dû à QEMU en TCG
(pas de KVM) ; il ne représente pas le délai d'une VM VirtualBox avec
virtualisation matérielle.

### 4.3 QEMU UEFI (OVMF)

Machine `q35`, OVMF 4M, disque vierge, ISO montée en CD-ROM. Le firmware
charge bien le DVD (`BdsDxe: starting Boot0002 "UEFI QEMU DVD-ROM"`).
Captures à 25 s, 50 s et 80 s :

- 25 s : écran Debian ;
- 50 s : transition ;
- 80 s : installateur en **français**, étape
  « Charger des composants depuis le support d'installation ».

Captures : `logs/qemu-uefi-fixed-25.png`,
`logs/qemu-uefi-fixed-50.png`, `logs/qemu-uefi-fixed-80.png`.

### 4.4 Tests Python

- Suite complète : **1062 tests, 0 échec, 5 ignorés** (181,481 s).
- Contrôles ciblés des correctifs : **29 tests OK**
  (`test_provider_headers`, `test_cli_input_utf8`,
  `test_provider_adapters`, `test_provider_availability`).
- `bash -n hardware/packages/usb-installer/build-iso.sh` : OK.
- `sha256sum -c` : OK.

## 5. Correctifs P1/P2 du rapport

| Point | État dans cette reprise |
|---|---|
| Multi-provider / perte du Companion | **Non applicable localement** : aucune branche `feature/miles-multi-provider` locale ; `main` contient déjà le Companion, `assert_listen_host` et `--web-lan`. Aucun rebasage effectué. |
| Clé Gemini en query string | **Corrigé** : `x-goog-api-key` en en-tête, URL sans clé, y compris la sonde `is_available()`. Tests dédiés. |
| VM autoinstall ne démarre pas | **Corrigé et vérifié en QEMU BIOS et UEFI**. Le test VirtualBox exact n'a pas été exécuté (VirtualBox absent du poste). |
| `hmac.compare_digest` dans `boxtelemetry.py` | **Déjà présent** dans l'arbre ; non modifié. La suite complète passe. |
| Exclusions `.local` dans `build_release.py` | **Déjà présent** (motifs `*.local.ini` et `*.ini.local`) ; non modifié. La suite complète passe. |
| Companion « corrompu » | **Non traité** : aucun élément de reproduction fourni dans cette reprise ; hors périmètre ISO. |
| Accents perdus dans les avertissements | **Non reproduit** : les tests et messages contrôlés utilisent « mémoire » ; non modifié. |
| `memory.close()` dans `finally` | **Comportement conservé** : `miles.py` ferme les ressources à la sortie du CLI/web ; le test existant l'exige. Le rapport le présente comme un défaut, mais aucun scénario d'utilisation après `main()` ne le démontre. |
| `UnicodeDecodeError` dans `input()` | **Corrigé** : lecture binaire avec `surrogateescape` sur entrée redirigée, repli après `UnicodeDecodeError`, `input()` conservé sur terminal et pour les tests qui le simulent. |
| User-Agent Groq | **Corrigé** : `User-Agent: MILES/1.0` dans le chat et la sonde. Test dédié. |
| `/root/Milescorp` inaccessible | **Non applicable au provisionnement actuel** : `miles-provision.sh` extrait dans `/opt/Milescorp` et fait `chown -R miles:miles`. Le chemin `/root/Milescorp` n'est pas utilisé par le service. |
| CI/CD, packaging | **Non traités** : hors périmètre de cette reprise. |
| VM manuelle | **Reste à faire** : test VirtualBox et installation complète jusqu'au premier boot. |

## 6. Limites

- Aucun test VirtualBox exact : VirtualBox n'est pas installé sur ce poste.
  QEMU BIOS et QEMU UEFI sont les preuves de substitution disponibles.
- L'installation complète Debian n'a pas été menée jusqu'au redémarrage :
  les captures prouvent le démarrage automatique et l'entrée dans
  l'installateur, pas la fin du partitionnement, du preseed et du premier
  boot.
- Aucun appel Gemini réel n'a été effectué : le changement d'en-tête est
  couvert par des tests à `urlopen` simulé. La compatibilité de l'endpoint
  réel doit être confirmée avec une clé utilisateur.
- Le test QEMU est en TCG, donc lent ; les délais observés ne sont pas des
  mesures VirtualBox.
- Aucun commit ni push n'a été effectué : l'arbre reste volontairement sale
  avec les modifications du lot Companion antérieur.

## 7. Fichiers modifiés ou ajoutés

- `hardware/packages/usb-installer/build-iso.sh`
- `app/ai_providers/remote.py`
- `app/ai_providers/gemini.py`
- `app/interface/cli.py`
- `tests/test_provider_adapters.py`
- `tests/test_provider_headers.py` (nouveau)
- `tests/test_cli_input_utf8.py` (nouveau)
- `docs/coordination/{TASKS,STATUS,DECISIONS,HANDOFF}.md`
- `hardware/packages/usb-installer/CHECKLIST_TEST_VM.md`
- ce rapport

Les identifiants locaux de test sont dans
`releases/MILES-COMPTES-LOCAUX.txt` (non versionné, jamais affiché ici).

## 8. Prochaine action

1. Transférer l'ISO et son SHA256 au poste VirtualBox, exécuter la checklist
   sans toucher au clavier et aller jusqu'au premier boot `miles`.
2. Vérifier `systemctl is-enabled miles` et `journalctl -u miles` après le
   redémarrage.
3. Faire relire ce lot par Agent B (revue indépendante), notamment les
   preuves QEMU et la limite VirtualBox.
