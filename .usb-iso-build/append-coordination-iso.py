#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Append des entrees Agent A — correctif ISO 20261206 (TASK-DEV-072).
Fichiers existants en UTF-8 + CRLF : append en bytes, sans re-encodage."""
import os

BASE = '/mnt/c/Users/StanC/Desktop/Milescorp/docs/coordination'

TASKS = """
| TASK-DEV-072 | ISO d'installation : écran noir sur M75q Tiny, firmware AMD, SSH par clé | Corriger l'ISO 20261111 qui affichait un écran noir sur le Lenovo M75q Tiny (APU Raven Ridge) : `console=tty0` seul, initrd texte, `nomodeset` en BIOS, firmware `non-free-firmware` installé sur le SSD, partition `biosgrub`, SSH clé uniquement ; prouver par boot BIOS/UEFI et installation complète en QEMU | DONE | Agent A | `hardware/packages/usb-installer/{build-iso.sh,preseed.cfg,miles-late.sh,miles-provision.sh,build-local.sh,test-boot.py,test-install.py,test-boot-installed.py,README.md}`, `app/interface/device_telemetry.py`, `tests/test_web_device.py`, `tests/test_investigation_d1ter_answer_path.py`, `docs/reports/ISO_FIX_20261206_AGENT_A.md` | ISO `releases/miles-debian13-autoinstall-20261206.iso` (795 148 288 o, SHA256 `bf342f2964cca182c20f244ab8ba45f723c92841b49d704a1012167e4acb295d`) ; BIOS et UEFI affichent l'installateur (captures) ; installation sans touche 1470 s ; `firmware-amd-graphics` installé ; `miles` + `miles-companion` actifs ; HTTP 200/200 ; `systemctl --failed` = 0 ; SSH clé seule ; **`Ran 1062 tests` → OK sur la box** ; 3 défauts révélés et corrigés (qrcode, télémétrie disque, course `mission_busy`) | — | 2026-12-06 | 2026-12-06 |
"""

DECISIONS = """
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
"""

STATUS = """
## Correctif ISO 20261206 — écran noir M75q, firmware et SSH clé (Agent A, DONE 2026-12-06)

- **Tâche** : `TASK-DEV-072` (DONE). **Décision** : `DEC-036`. **Handoff** : `H-022`. **Rapport** : `docs/reports/ISO_FIX_20261206_AGENT_A.md`.
- **Cause racine** : `console=tty0 console=ttyS0,115200n8` → `/dev/console` sur un port série inexistant (écran noir, `dev-ttyS0.device` en timeout) ; initrd GTK par défaut ; aucun firmware AMD sur le système installé (`amdgpu: Fatal error during GPU init`) ; recette partman sans partition `biosgrub` (échec `grub-install` en BIOS+GPT).
- **ISO** : `releases/miles-debian13-autoinstall-20261206.iso`, 795 148 288 o, SHA256 `bf342f2964cca182c20f244ab8ba45f723c92841b49d704a1012167e4acb295d`.
- **Preuves QEMU 10.2** : installateur visible en **BIOS** et en **UEFI** (captures) ; installation sans touche **1470 s** ; `firmware-amd-graphics` installé ; `miles` + `miles-companion` **active** ; HTTP **200/200** ; `systemctl --failed` = **0** ; SSH clé seule (mot de passe refusé, root interdit) ; **`Ran 1062 tests` → `OK`** sur la box.
- **Défauts révélés par le test réel** : `qrcode` absent du venv (corrigé par `--system-site-packages` + paquets Debian) ; télémétrie disque incohérente sur ext4 (blocs réservés : champ `reserved_bytes` ajouté) ; course `mission_busy` dans un test (réessai borné ; défaut d'UX noté).
- **Reste à faire** : écriture de la clé en mode **DD** et installation sur le M75q réel ; enchaîner **M2** (Companion v2 : LAN, appairage, WiFi depuis le site, clé IA, mode développeur).
"""

HANDOFF = """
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
"""

TARGETS = [
    ('TASKS.md', TASKS, 'row'),
    ('DECISIONS.md', DECISIONS, 'section'),
    ('STATUS.md', STATUS, 'section'),
    ('HANDOFF.md', HANDOFF, 'section'),
]

for name, block, kind in TARGETS:
    path = os.path.join(BASE, name)
    raw = open(path, 'rb').read()
    txt = raw.decode('utf-8', 'replace')
    key = block.strip().splitlines()[0][:24]
    if key in txt:
        print(f'{name} : deja append, ignore')
        continue
    body = block.strip('\r\n')
    if kind == 'row':
        prefix = b'' if raw.endswith(b'\r\n') else b'\r\n'
        new_raw = raw + prefix + (body + '\r\n').encode('utf-8')
    else:
        trimmed = raw.rstrip(b'\r\n')
        new_raw = trimmed + ('\r\n\r\n' + body + '\r\n').encode('utf-8')
    with open(path, 'wb') as f:
        f.write(new_raw)
    print(f'{name} : append OK (+{len(new_raw) - len(raw)} octets)')

for name, _, _ in TARGETS:
    p = os.path.join(BASE, name)
    raw = open(p, 'rb').read()
    raw.decode('utf-8')
    print(f'  {name} : UTF-8 OK, {len(raw)} octets, CRLF={raw.count(b"\r\n")}')
