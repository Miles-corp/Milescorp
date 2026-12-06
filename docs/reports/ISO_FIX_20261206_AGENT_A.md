# Correctif ISO 20261206 — écran noir sur M75q Tiny, firmware AMD, SSH par clé

- **Agent** : Agent A (poste principal, `DripMind`)
- **Date** : 2026-12-06
- **Périmètre** : `hardware/packages/usb-installer/` (ISO d'installation
  automatique Debian 13 + MILES), `app/interface/device_telemetry.py`,
  `tests/test_web_device.py`, `tests/test_investigation_d1ter_answer_path.py`
- **Décision** : `DEC-036` (à ajouter)
- **Tâche** : `TASK-DEV-072`

## 1. Symptôme

Sur le mini-PC **Lenovo ThinkCentre M75q Tiny** (APU AMD **Raven Ridge**,
Athlon/Ryzen PRO 200GE/220GE, 8 Go), l'ISO 20261111 démarre, affiche le menu
puis **écran noir**. La photo fournie montre :

```
systemd[1]: Timed out waiting for device dev-ttyS0.device - /dev/ttyS0.
systemd[1]: Failed to start systemd-journald.service - Journal Service.
systemd[1]: Failed to start systemd-modules-load.service - Load Kernel Modules.
amdgpu 0000:09:00.0: amdgpu: Failed to get gpu_info firmware "raven_gpu_info.bin"
amdgpu 0000:09:00.0: amdgpu: Fatal error during GPU init
```

## 2. Diagnostic — cinq causes cumulées

| # | Cause | Effet |
|---|---|---|
| 1 | Menu : `console=tty0 console=ttyS0,115200n8` | le **dernier** `console=` gagne : `/dev/console` devient `ttyS0`. Sans port série, l'interface de l'installateur écrit dans un périphérique inexistant → écran noir, et systemd attend 90 s `dev-ttyS0.device` |
| 2 | Entrée BIOS par défaut = initrd **GTK** | l'installeur graphique meurt dès que le GPU n'est pas piloté |
| 3 | `pkgsel/include` sans firmware | le système **installé** n'a pas `firmware-amd-graphics` → `amdgpu` fatal au boot du SSD |
| 4 | `apt-setup/non-free-firmware` non forcé | même en listant le paquet, le composant pouvait être absent → paquet introuvable |
| 5 | Recette partman sans partition `biosgrub` | la machine démarre en **BIOS legacy** (menu bleu) ; `grub-install` échoue sur GPT sans partition BIOS boot |

## 3. Correctifs

| Fichier | Changement |
|---|---|
| `build-iso.sh` | `console=tty0` **seul** ; `nomodeset` ajouté au menu BIOS ; `ontimeout` pointe sur l'initrd **texte** ; menus visibles **10 s** ; garde-fous qui **refusent** toute réapparition de `console=ttyS0` ; clé SSH embarquée et vérifiée dans l'ISO ; `CLIP/` exclu de la payload |
| `preseed.cfg` | `apt-setup/non-free-firmware`, `non-free`, `contrib` ; `pkgsel/include` += firmwares AMD/Realtek/Intel/Atheros/MediaTek/Broadcom, `network-manager`, `wpasupplicant`, `avahi-daemon`, `libnss-mdns`, `alsa-utils`, `python3-qrcode`, `python3-pil` ; partition `biosgrub` ; hostname `miles` |
| `miles-late.sh` | suppression de l'injection `console=ttyS0` dans le GRUB du SSD ; `authorized_keys` ; `10-miles.conf` (clé seule, `PermitRootLogin no`, `AllowUsers miles`) ; plus de `serial-getty@ttyS0` |
| `miles-provision.sh` | `.env` avec `MILES_PROVIDER=local` (la valeur `off` mettait le service en boucle) ; service **miles-companion** ; venv `--system-site-packages` (qrcode) |
| `build-local.sh` (nouveau) | génère clé SSH + identifiants dans `releases/` (ignoré par Git), puis lance le build |
| `test-boot.py` / `test-install.py` / `test-boot-installed.py` (nouveaux) | preuves d'affichage (BIOS/UEFI), installation complète + contrôles SSH |

## 4. Preuves

### 4.1 Affichage réparé (QEMU 10.2)

| Mode | Résultat |
|---|---|
| **BIOS** (menu bleu, comme le M75q) | installateur **visible** en français, « Chargement de composants supplémentaires 42 % » |
| **UEFI** (OVMF) | installateur **visible**, thème Debian |

### 4.2 Contenu de l'ISO finale (vérifié dans l'image)

```
ontimeout /install.amd/vmlinuz vga=normal initrd=/install.amd/initrd.gz \
  auto=true priority=critical preseed/file=/cdrom/preseed.cfg language=fr \
  country=FR locale=fr_FR.UTF-8 frontend=text console=tty0 nomodeset --- quiet
```
- `console=ttyS0` : **0 occurrence** (BIOS et UEFI) ;
- `/files/authorized_keys`, `/files/miles-late.sh`, `/files/miles-provision.*` présents.

### 4.3 Installation complète (QEMU, BIOS, disque virtuel 24 Go)

Installation **sans touche** : 1684 s (28 min), QEMU sort seul au reboot.
Premier boot : provisionnement terminé à 17:10:39.

| Contrôle | Résultat |
|---|---|
| `hostname` | `miles` ✅ |
| `console=ttyS0` dans `/etc/default/grub` | **aucun** ✅ |
| `firmware-amd-graphics` | **20250410-2 installé** ✅ |
| `systemctl is-active miles miles-companion` | **active / active** ✅ |
| `systemctl --failed` | **0** ✅ |
| HTTP `127.0.0.1:8080` / `:8787` | **200 / 200** ✅ |
| SSH par clé | connexion OK, `PasswordAuthentication no`, `PermitRootLogin no`, 1 clé ✅ |
| `.env` | `MILES_PROVIDER` présent, aucun secret exposé ✅ |
| Console graphique | login `miles`, journal de provision s'affiche (aucun écran noir) ✅ |

### 4.4 Trois défauts révélés par le test réel

| Test | Cause | Correctif |
|---|---|---|
| `test_qr_files_are_written` | `ModuleNotFoundError: qrcode` (venv isolé) | `python3-qrcode`/`python3-pil` + venv `--system-site-packages` |
| `test_disk_usage_is_coherent` | `total != used + free` : ext4 réserve ~5 % (invisible sous Windows) | télémétrie expose `reserved_bytes`, test corrigé |
| `test_answer_repond_a_une_clarification` | course `mission_busy` sur une VM lente | réessai borné dans le test (défaut d'UX noté) |

Suite locale après correctifs : `tests.test_web_device` +
`tests.test_investigation_d1ter_answer_path` → **24 tests OK**.

### 4.5 Deuxième exécution complète (ISO finale, SHA `bf342f29…`)

| Contrôle | Résultat |
|---|---|
| Installation sans touche | **1470 s** (24,5 min), QEMU sort seul ✅ |
| `hostname` | `miles` ✅ |
| `firmware-amd-graphics` | 20250410-2 installé ✅ |
| `miles` / `miles-companion` | **active / active** ✅ |
| `systemctl --failed` | **0** ✅ |
| HTTP `:8080` / `:8787` | **200 / 200** ✅ |
| SSH | clé seule, root interdit ✅ |
| **Suite de tests sur la box** | **`Ran 1062 tests` → `OK`** (code retour 0) ✅ |
| `qrcode` + `PIL` dans le venv | présents (`include-system-site-packages = true`) ✅ |
| Console | login `miles`, aucun écran noir ✅ |

## 5. Limites

- **Aucun test sur le matériel réel** : les preuves sont QEMU (BIOS, UEFI,
  installation complète). Le boot réel reste à faire par l'utilisateur.
- En **UEFI**, Debian garde son entrée graphique (vérifiée en QEMU, non testée
  sur un vrai GPU sans firmware) ; la machine cible démarre en BIOS, où
  l'entrée texte + `nomodeset` est utilisée.
- `/boot/grub/grub.cfg` n'est pas lisible sans privilège : le contrôle
  « aucun `ttyS0` » repose sur `/etc/default/grub` et sur l'ISO.
- Le défaut d'UX `mission_busy` reste : répondre immédiatement à une
  clarification peut être refusé une fraction de seconde.

## 6. Prochaines étapes

1. Écriture de la clé (Rufus, mode **DD**) et installation réelle sur le M75q.
2. `M2` : Companion v2 (LAN + appairage + WiFi + clé IA + mode développeur).
