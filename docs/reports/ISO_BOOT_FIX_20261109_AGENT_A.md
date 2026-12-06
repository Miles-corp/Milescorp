# Reprise ISO Debian 13 — installation complète non assistée et premier boot

- **Date** : 2026-11-09/10
- **Agent** : Agent A (poste principal, utilisateur `DripMind`)
- **Tâche** : `TASK-DEV-069` (DONE)
- **Décision** : `DEC-033` + addendum 2026-11-10
- **Handoff** : `H-019`
- **Périmètre** : `hardware/packages/usb-installer/{build-iso.sh,preseed.cfg,miles-late.sh}`, outillage QEMU `logs/`, coordination.
- **Hors périmètre** : multi-provider, Companion, CI/CD, packaging, `memory.close()`, fichiers des autres lots, VirtualBox (absent du poste).

## 1. Objectif

Prouver une installation ISO MILES Debian 13 **entièrement non assistée**
jusqu'au premier boot : aucune touche ni réponse manuelle (QEMU headless,
KVM inaccessible donc TCG avec délais longs), avec session `miles` et
`/opt/Milescorp` accessibles. La preuve exigée est l'installation terminée
et le premier boot, pas seulement l'entrée dans l'installateur.

## 2. Fausse piste écartée : `finish-install/reboot_in_progress`

Avec l'ISO 20261109, l'installation UEFI/TCG atteignait GRUB puis restait
sur `[!!] Terminer l'installation` au corps `<ERR>`. La note
`finish-install/reboot_in_progress` a d'abord été suspectée et neutralisée
(`d-i finish-install/reboot_in_progress seen true` dans `preseed.cfg`).

Preuve live (VT2/VT4 via `sendkey` + `screendump`) que cette note n'est
**pas** la cause : la base cdebconf invitée
(`/var/lib/cdebconf/questions.dat`, entrée 1296) montre la question avec
`Value: (vide)`, `Owners: d-i, finish-install`, **`Flags: seen`** — elle ne
peut plus s'afficher. Un seul dialogue `[!!]` et un seul `Continuer`
existent dans le log série : ce n'est pas elle.

## 3. Cause racine : `late_command` en `#!/bin/bash`

Le syslog invité (VT4) montre `07preseed` exécutant le `late_command` puis
`log-output: env: can't execute 'bash'`. La lecture de
`/bin/preseed_command` confirme le mécanisme : en cas d'échec, il affiche
le dialogue **`preseed/command_failed`** (`Type: error`, `db_input
critical` + `db_go`) — description FR « Échec de l'exécution de la commande
préconfigurée » (template 93822). C'est ce dialogue qui bloque la fin
d'installation sous l'étiquette `[!!] Terminer l'installation`.

La cause : `hardware/packages/usb-installer/miles-late.sh` commençait par
`#!/bin/bash`, or l'environnement d'installation Debian ne fournit que
`dash` (`/bin/sh`) — pas de `bash`. Le shebang est honoré via exec, donc
toute la commande tardive échouait.

## 4. Correctif appliqué

- `miles-late.sh` : shebang `#!/bin/sh` + commentaire POSIX, corps
  strictement POSIX (variable `CDPATH` renommée `CANDIDAT`), vérifié
  `dash -n` → SYNTAX_OK. Le `sed` grub `\1\2` est confirmé correct.
- `/cdrom/preseed.cfg` reste la source de vérité (`preseed/file` actif sur
  les lignes noyau BIOS/UEFI) ; `S30initrd-preseed` reste neutralisé ;
  `localechooser` patché ; `finish-install/reboot_in_progress seen true`
  conservé (inoffensif).
- Rebuild non interactif (hashes SHA-512 recalculés des mêmes mots de
  passe, sels `miles1`/`miles2`), build exit 0.

## 5. Preuves exécutées

### 5.1 ISO 20261110

| Élément | Valeur |
|---|---|
| Fichier | `releases/miles-debian13-autoinstall-20261110.iso` |
| Taille | 798294016 o |
| SHA256 | `dfa8257a4e74e1b387ca79f8b92fb25696903117cf1b9a2254bdda6603517c5f` |
| Contrôle | `sha256sum -c releases/SHA256-ISO-SUMS` → OK |
| Contenu | `/files/miles-late.sh` extrait : 1re ligne `#!/bin/sh` |

### 5.2 Installation UEFI/TCG sans touche (run n°3)

Mêmes paramètres que `logs/full-install-tcg.sh` (q35, TCG multi-thread,
3072 Mo, disque 20 G, `-no-reboot`), ISO 20261110 vérifiée par SHA256 dans
le répertoire de test. Aucune touche envoyée.

- Log série 107690 o : **zéro occurrence de `Terminer`** (contre une note
  bloquante répétée avec l'ISO précédente).
- Fin de log : `Regroupement des informations pour le rapport
  d'installation...`, `The system is going down NOW!`, `Requesting system
  reboot`, `reboot: Restarting system` — l'installateur termine et
  redémarre de lui-même.
- Disque final ~2,46 Go ; QEMU sorti seul, NOQEMU confirmé.

### 5.3 Premier boot et session `miles`

`logs/firstboot-tcg.sh` (boot disque, sans CD-ROM), connexion tty1 via
`logs/vga-login.py` (`sendkey` + `screendump`, mot de passe lu dans
`releases/MILES-COMPTES-LOCAUX.txt`, jamais affiché). Capture propre
`logs/firstboot-screen.png` (1280×800) :

```text
miles@miles-box:~$ id
uid=1000(miles) gid=1000(miles) groupes=1000(miles),24(cdrom),27(sudo),...
miles@miles-box:~$ cat /var/lib/miles-late-ran
2026-11-10 08:31:57
OK
miles@miles-box:~$ cat /var/lib/miles-provision.done
2026-11-10 15:08:49
miles@miles-box:~$ systemctl is-enabled miles
enabled
miles@miles-box:~$ ls /opt/Milescorp | wc -l
115
```

Compléments via console série (`logs/guest-exec.py`, transcript
`logs/guest-exec.log`, 8 blocs rc=0) : `/opt/Milescorp` appartient à
`miles:miles` ; `.venv/bin/python3` pointe sur `/usr/bin/python3`
(PY3_OK) ; `miles.service` enabled avec
`ExecStart=... python3 miles.py --web --web-port 8080`.

## 6. Réserve constatée (lot ultérieur, hors DEC-033)

`find /opt/Milescorp -maxdepth 3 -name miles.py` ne trouve que
`worktrees/<id>/miles.py` : un répertoire d'artefact `worktrees/` est
embarqué dans la payload et le `miles.py` de sommet manque ; `data/`
manque aussi. En conséquence `miles.service`, bien que enabled, est en
boucle de redémarrage (`activating (auto-restart)`, exit-code). Le
provisioning (extraction, `chown`, unit systemd, marqueurs) est prouvé ;
le **contenu** de la payload devra être corrigé avant le test VirtualBox.
`journalctl -u miles` et le syslog installateur sont illisibles par
`miles` (groupes/attendu), pas une anomalie.

## 7. Limites

- KVM inaccessible (`Permission denied`) : TCG lent, délais non
  représentatifs de VirtualBox ; WSL s'est arrêté une fois en pleine
  installation (cause inconnue, possiblement veille hôte) — run relancé.
- Horloge WSL instable (sauts avant/arrière) : les durées ne sont pas des
  mesures fiables, seuls les états le sont.
- Aucun test VirtualBox exact ; aucun commit/push ; `logs/dbg-*.png`
  temporaires supprimés ; pièces jointes vérifiées sans identifiant
  (`guest-exec.log`, `firstboot-screen.png`, outillage : CLEAN).

## 8. Fichiers modifiés ou ajoutés

- `hardware/packages/usb-installer/miles-late.sh` (shebang POSIX)
- `hardware/packages/usb-installer/preseed.cfg` (`reboot_in_progress`)
- `hardware/packages/usb-installer/build-iso.sh` (correctifs antérieurs)
- `logs/guest-exec.py` (nouveau, commandes via série TCP)
- `logs/vga-shot.py` (nouveau, capture propre sans mot de passe)
- `logs/firstboot-screen.png`, `logs/guest-exec.log` (preuves, CLEAN)
- `logs/full-install-tcg.sh`, `logs/firstboot-tcg.sh`,
  `logs/vga-login.py`, `logs/ppm2png.py` (outillage, inchangés)
- `releases/miles-debian13-autoinstall-20261110.iso`,
  `releases/SHA256-ISO-SUMS` (entrée ajoutée par le build)
- `docs/coordination/{TASKS,STATUS,DECISIONS,HANDOFF}.md`
- ce rapport

Les identifiants locaux de test sont dans
`releases/MILES-COMPTES-LOCAUX.txt` (non versionné, jamais affiché ici).

## 9. Prochaine action

1. Agent B : relire ce rapport, `H-019`, les preuves, et vérifier
   l'absence d'identifiants dans les pièces jointes.
2. Lot ultérieur : corriger le contenu de la payload (`miles.py` au
   sommet, créer `data/`, exclure `worktrees/`), puis rejouer
   installation + premier boot et vérifier `systemctl is-active miles`.
3. Ensuite seulement : test VirtualBox avec la checklist, sur poste équipé.
