# ISO Debian 13 — payload démarrable et service miles actif au premier boot

- **Date** : 2026-11-11
- **Agent** : Agent A (poste principal, utilisateur `DripMind`)
- **Tâche** : `TASK-DEV-070` (DONE)
- **Décision** : `DEC-034`
- **Handoff** : `H-020`
- **Périmètre** : `hardware/packages/usb-installer/{build-iso.sh,miles-late.sh,miles-provision.sh}`, ISO 20261111, installation n°5 + premier boot QEMU TCG, outillage `logs/`, coordination.
- **Hors périmètre** : développement fonctionnel MILES, `--setup` (clé API), VirtualBox (absent du poste), multi-provider, Companion.

## 1. Objectif

Obtenir un premier boot où le service `miles` est **stable et actif**, pas
seulement `enabled`. Avec l'ISO 20261110, la payload embarquait `miles.py`
au sommet et `data/`, le service était `enabled`, mais restait en boucle
`auto-restart` malgré `miles-provision.done`.

## 2. Cause racine : `ReadWritePaths` vers un `.env` inexistant (226/NAMESPACE)

Invité (premier boot ISO 20261110) :

- `systemctl is-active miles` → `activating`, `systemctl show miles` →
  `NRestarts=128`, `ActiveState=activating`, `SubState=auto-restart`.
- `systemctl status miles` :
  `Process: ExecStart=... (code=exited, status=226/NAMESPACE)` —
  l'échec a lieu dans le sandbox systemd, **avant** tout `ExecStart`.
- `/opt/Milescorp/miles.py` présent, `/opt/Milescorp/data/` présent
  (avec `conversations.db`, `missions.db`), mais `/opt/Milescorp/.env`
  **absent** (`ENV_MISSING`, seul `.env.example` existe).
- L'unité porte
  `ReadWritePaths=/opt/Milescorp/data /opt/Milescorp/.env` :
  systemd refuse un chemin `ReadWritePaths` inexistant.
- Contre-preuve : lancement manuel hors sandbox
  (`.venv/bin/python3 miles.py --web --web-port 8081`) → jeton affiché,
  `Interface web MILES sur http://127.0.0.1:8081`. L'application est saine ;
  seul le sandbox échoue.
- Le commentaire historique « premier démarrage en échec (normal si .env
  absent) » est donc faux : l'échec est définitif et précède `--setup`.

## 3. Correctifs appliqués (non commités)

- `miles-provision.sh` : `touch "$DEST/.env"` (fichier vide, clé API
  saisie plus tard via `--setup`) avant le `chown miles:miles` + message
  de log corrigé. `bash -n` OK.
- `miles-late.sh` : `chmod 644` de `miles-provision.service` après copie
  (supprime l'avertissement systemd « marked executable »). `dash -n` OK.
- `build-iso.sh` : prune `*/.manus` à tout niveau (le garde-fou rejetait
  l'ISO à cause de `CLIP/.manus/…` apparu depuis la v2).
- Build sur ext4 natif (`WORK=/home/stanc/usb-build-11`, ISO Debian mise
  en cache copiée) : l'extraction des initrds sur le montage 9P `/mnt/c`
  restait bloquée en état `D` (>15 min pour le seul initrd texte).
  ISO 20261111 construite en ~2 min.

## 4. Vérifications de l'ISO 20261111

- `releases/miles-debian13-autoinstall-20261111.iso`, 812974080 o,
  SHA256 `a6a4653ae59a0cd2deec6fa25b126851449dc6bc9871f836c8a629416fd2299c`
  (`releases/SHA256-ISO-SUMS`, `sha256sum -c` OK).
- Tarball `/files/miles-source.tar.gz` : **1004 fichiers, 0 `manus`**,
  `miles.py` au sommet, `prov.sh` vérifié (`mkdir -p "$DEST/data"`
  ligne 50, `touch "$DEST/.env"` ligne 54, `bash -n` OK).

## 5. Preuves exécutées (QEMU headless, sans touche)

**Installation n°5** (UEFI/OVMF, TCG, `-no-reboot`) : l'installateur demande
lui-même le reboot (`Requesting system reboot`), **zéro `Terminer`** dans
`install-serial.log` (108004 o) ; disque 2529361920 o ; QEMU sorti seul
(NOOEMO confirmé, arrêt via moniteur pour le firstboot).

**Premier boot** (série TCP 127.0.0.1:5555, `logs/guest-exec.py`, 10 sondes,
transcript `logs/guest-exec.log`, 10 blocs, 10/10 rc=0) :

| # | Sonde | Résultat |
|---|-------|----------|
| 0 | `cat /var/lib/miles-late-ran` | `2026-11-11 09:31:46`, `OK` |
| 1 | `cat /var/lib/miles-provision.done` | `2026-11-11 10:47:36` |
| 2 | `test -f /opt/Milescorp/miles.py` | `MILESPY_OK` |
| 3 | `test -d /opt/Milescorp/data` | `DATA_OK` |
| 4 | `test -f /opt/Milescorp/.env` | `ENV_OK` |
| 5 | `systemctl is-enabled miles` | `enabled` |
| 6 | `systemctl is-active miles` | **`active`** |
| 7 | `systemctl show miles -p NRestarts,SubState,ActiveState` | `NRestarts=0`, `ActiveState=active`, `SubState=running` |
| 8 | `curl 127.0.0.1:8080` | **`HTTP:200`** |
| 9 | `ls /opt/Milescorp \| wc -l` | `17` |

**Capture écran** (`logs/firstboot-screen.png`, 1280x800, relue) :
`is-enabled` → enabled, `is-active` → active, `curl -sI` → réponse HTTP du
serveur, 17 entrées. relue propre, aucun secret.

**CLEAN** : `guest-exec.log` et `install-serial.log` → mots de passe
NOT-FOUND (2 référencés dans le fichier comptes), jeton 64hex NOT-FOUND ;
aucun contenu de `.env` affiché (tests d'existence uniquement).

## 6. Limites et observations

- `curl -sI` (HEAD) répond `HTTP/1.0 501 Unsupported method ('HEAD')` :
  l'application ne gère pas `HEAD` (hors périmètre), mais le serveur
  répond — la preuve `200` est portée par le `GET` série.
- `sendkey` QEMU sur keymap FR invité perd `{`/`}` (la commande
  `-w HTTP:%{http_code}` a été tapée sans accolades) : preuve HTTP
  chiffrée portée par la série (octets bruts), écran par `curl -sI`.
  `vga-shot.py` ne retape plus le mot de passe (session tty1 réutilisée).
- QEMU arrêté via le moniteur (`quit`) ; hôte WSL vérifié propre
  (un pipe `tar|bash -n` accidentel pendant la vérification n'a rien
  exécuté d'effet : ni utilisateur `miles`, ni `/opt/Milescorp`).
- KVM indisponible (`Permission denied`), TCG utilisé ; horloge invitée
  en retard sur l'hôte (seuls les états comptent, pas les heures).
- Aucun commit/push (arbre déjà sale des lots précédents, inchangé).

## 7. Reproduction

```bash
# Build (hashes repris de l'ISO courante, jamais affichés)
bash logs/rebuild-iso11.sh
# Installation + premier boot (QEMU TCG, sans touche)
bash logs/full-install-tcg.sh   # attendre « Requesting system reboot »
bash logs/firstboot-tcg.sh
python3 logs/guest-exec.py      # 10 sondes, transcript logs/guest-exec.log
python3 logs/vga-shot.py        # capture logs/firstboot-screen.png
```
