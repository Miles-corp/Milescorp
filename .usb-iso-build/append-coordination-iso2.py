#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Append des entrees Agent A — lot ISO 20261206 (integrite + WiFi)."""
import os

BASE = '/mnt/c/Users/StanC/Desktop/Milescorp/docs/coordination'

TASKS = """
| TASK-DEV-073 | ISO : intégrité vérifiable et WiFi depuis le site | Corriger le faux positif du contrôle d'intégrité (md5sum.txt non régénéré après réécriture des initrd/grub), rendre le build rapide (dossier natif), et ajouter la connexion WiFi depuis le Companion via un helper privilégié borné | DONE | Agent A | `hardware/packages/usb-installer/{build-iso.sh,build-local.sh,check-iso-integrity.sh,miles-wifi-helper,miles-wifi-helper.service,miles-companion-wifi.conf,miles-provision.sh,README.md}`, `app/interface/companion/{wifi.py,server.py,audit.py}`, `frontend/src/pages/Network.tsx`, `tests/test_companion_wifi.py`, `docs/reports/ISO_INTEGRITY_20261206_AGENT_A.md` | ISO `4a2870c40fec32351e11e7146f2744d8750927da590097e9ab7e8b310e2ecf94` ; `md5sum -c` **0 échec** ; démarrage BIOS vérifié ; payload avec helper WiFi ; routes `/wifi/*` admin+CSRF, PSK jamais journalisé ; tests 10 OK | — | 2026-12-06 | 2026-12-06 |
"""

DECISIONS = """
## DEC-037 — WiFi depuis le site : helper root à quatre verbes, PSK hors argv

- **Date** : 2026-12-06
- **Décidé par** : Agent A
- **Contexte** : la box sera sans écran ; le WiFi doit être saisi depuis le Companion. NetworkManager refuse le scan à un service systemd (pas de session logind) et `nmcli … password` exposerait le PSK dans `argv`.
- **Décision** : service root dédié `miles-wifi-helper` exposant **quatre verbes** (`status`, `scan`, `connect`, `disconnect`) sur un socket Unix `root:miles-wifi 0660`, avec vérification `SO_PEERCRED`. Le PSK est écrit dans un keyfile NetworkManager `0600` ; `nmcli` n'est appelé qu'avec des arguments constants. Le site reste `User=miles` sans privilège, avec `SupplementaryGroups=miles-wifi`.
- **Alternatives écartées** : règle polkit `settings.modify.system` (donne à tout processus `miles` le droit de modifier toutes les connexions système, et `nmcli password` expose le PSK) ; groupe `netdev` (sans effet sur la politique NM Debian 13) ; D-Bus direct (même refus polkit, surface plus large) ; sudoers/setuid (élévation générale, journalisation de la commande).
- **Conséquences** : le helper est un démon root confiné par systemd (`ProtectSystem=strict`, capacités vides, `LimitCORE=0`) ; il doit rester `root:root 0755` et toute modification exige une revue indépendante. Le PSK traverse le LAN en HTTP tant que TLS n'est pas en place : à trancher avant usage hors réseau de confiance.
"""

STATUS = """
## ISO 20261206 — intégrité vérifiable et WiFi depuis le site (Agent A, DONE 2026-12-06)

- **Tâche** : `TASK-DEV-073`. **Décision** : `DEC-037`. **Handoff** : `H-023`. **Rapport** : `docs/reports/ISO_INTEGRITY_20261206_AGENT_A.md`.
- **Constat** : l'échec réel `libc6_…deb was corrupt` ne venait pas de l'ISO (SHA et MD5 du paquet conformes) mais du **contrôle d'intégrité faussé** (3 fichiers réécrits par le build non reportés dans `md5sum.txt`) — donc clé ou RAM côté machine.
- **ISO** : `releases/miles-debian13-autoinstall-20261206.iso`, 795 M, SHA256 `4a2870c40fec32351e11e7146f2744d8750927da590097e9ab7e8b310e2ecf94` ; `md5sum -c` **0 échec** ; démarrage BIOS vérifié.
- **Build** : dossier de travail natif ext4 (`/root/miles-iso-work`) — quelques minutes au lieu de ~40.
- **WiFi** : helper root 4 verbes (socket `root:miles-wifi 0660`, `SO_PEERCRED`), PSK en keyfile `0600`, jamais en argv ; routes `/wifi/*` admin+CSRF ; page `/reseau` ; `psk`/`passphrase` expurgés de l'audit ; 10 tests OK.
- **Incident** : disque C: plein (0 o) → VHD WSL en lecture seule → build interrompu. Nettoyé (ISO live abandonnée, caches, artefacts) ; 4,9 Go libres.
- **Reste à faire** : test réel de la clé (contrôle d'intégrité du disque), test du helper WiFi sur la box, TLS avant exposition du formulaire hors réseau de confiance.
"""

HANDOFF = """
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
    print(f'  {name} : UTF-8 OK, {len(raw)} octets')
