# usb-installer — la clé USB qui installe Debian 13 **et** MILES, toute seule

## Principe

```
build-local.sh (WSL)  →  Rufus mode DD  →  mini-PC (BIOS ou UEFI)
                                            →  installation sans touche (~20 min)
                                            →  premier boot : MILES + Companion
```

Une **ISO unique** fait tout : Debian 13 s'installe automatiquement, puis au
**premier boot** `miles-provision.sh` dépose MILES dans `/opt/Milescorp`,
lance la suite de tests, installe `miles.service` (8080) et
`miles-companion.service` (8787).

## Contenu du paquet

| Fichier | Rôle |
|---|---|
| `build-local.sh` | **Point d'entrée** : génère (une fois) la clé SSH et les mots de passe dans `releases/`, puis appelle `build-iso.sh` |
| `build-iso.sh` | Fabrique l'ISO (vérifie le SHA256 officiel, injecte preseed + payload + clé SSH, repacke les deux initrd, régénère l'ISO hybride) |
| `preseed.cfg` | Réponses de l'installateur (français, disque auto-détecté, utilisateur `miles`, firmwares AMD/WiFi, mDNS) |
| `miles-late.sh` | `late_command` : payload + clé SSH + « SSH clé uniquement » |
| `miles-provision.sh` | Au 1er boot : code MILES, venv, tests, services systemd |
| `test-boot.py` | Preuve que l'installateur **affiche** quelque chose (BIOS/UEFI) |
| `test-install.py` | Installation complète en QEMU + contrôles par SSH |
| `CHECKLIST_TEST_VM.md` | Checklist de test virtuel avant le matériel réel |

---

## 1. Construire l'ISO (WSL, ~10 min)

```bash
sudo apt install -y xorriso cpio        # une seule fois
cd hardware/packages/usb-installer
bash build-local.sh
```

`build-local.sh` crée **une seule fois** (jamais commité, `releases/` est
ignoré par Git) :

| Fichier | Contenu |
|---|---|
| `releases/miles-box_ed25519` | clé **privée** SSH de secours (0600) |
| `releases/miles-box_ed25519.pub` + `miles-box-authorized_keys` | clé publique embarquée dans l'ISO |
| `releases/miles-box-credentials.txt` | mot de passe `miles` + secours root (aléatoires) |

Sortie : `releases/miles-debian13-autoinstall-<date>.iso` (~790 Mo) et
`releases/SHA256-ISO-SUMS`.

> **Aucun secret dans l'ISO** : la clé API IA se saisit après l'installation,
> depuis le Companion (mode développeur) ou avec `miles --setup`.

## 2. Écrire la clé (Windows)

1. Branche la clé (8 Go minimum), lance **Rufus**.
2. *Sélection d'amorçage* → l'ISO de `releases/`.
3. Quand Rufus propose le mode : **DD image** (pas « mode ISO »).
4. Attendre la fin, vérification comprise.

⚠️ Rufus efface la clé.

## 3. Installer sur le mini-PC

> ⚠️ **Effacement intégral du SSD.**

1. **Ethernet branché** (indispensable : la netinst télécharge les paquets).
2. Clé branchée → menu de boot (**F12** Lenovo, **F9** HP, **F8** ASUS).
   - **BIOS legacy** : menu bleu ISOLINUX, entrée par défaut après 10 s ;
   - **UEFI** : menu GRUB, même entrée.
3. **Ne plus rien toucher** (~15-25 min). Le PC redémarre seul.
4. Le système installé démarre : console de connexion `miles` (mot de passe
   dans `releases/miles-box-credentials.txt`).

### Vérifier la clé AVANT d'installer (2 minutes, fortement recommandé)

Une clé mal écrite rend des octets faux : `debootstrap` échoue alors sur un
`.deb` « corrompu » (`libc6_…_amd64.deb was corrupt`) alors que l'ISO est
saine. Le contrôle intégré permet de trancher :

1. Au menu de démarrage (visible 10 s), choisir **Options avancées…** puis
   **Vérifier l'intégrité du disque**.
2. Le contrôle doit annoncer **0 fichier en échec**.
3. S'il signale des erreurs : réécrire la clé en **mode DD** (Rufus) ou avec
   **balenaEtcher** (qui vérifie après écriture), si possible sur un autre
   port USB, puis refaire le contrôle.
4. Si le contrôle passe mais que l'installation échoue encore sur un `.deb`,
   suspecter la **mémoire vive** (memtest) — c'est la seconde cause classique.

## 4. Après l'installation

| Accès | Comment |
|---|---|
| SSH | `ssh -i releases/miles-box_ed25519 miles@<ip>` — **clé uniquement**, mot de passe refusé, root interdit |
| MILES | `http://<ip>:8080` (jeton dans l'interface) |
| Companion | `http://<ip>:8787` — site de contrôle |
| Nom réseau | `miles.local` (mDNS, si le client le résout) |

Vérifications utiles :

```bash
systemctl is-active miles miles-companion
systemctl --failed
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8787/
```

## 5. Dépannage

| Symptôme | Cause / solution |
|---|---|
| **Écran noir** après le menu | C'était la régression corrigée en 2026-12 : `console=ttyS0` en dernier détournait `/dev/console` vers un port série inexistant, et l'initrd GTK mourait sans pilote graphique. L'ISO courante utilise `console=tty0` seul, l'initrd **texte** et `nomodeset` en BIOS |
| `… .deb was corrupt` pendant « Installer le système de base » | La clé rend des octets faux (ou la RAM). L'ISO est vérifiée en interne : refaire le **contrôle d'intégrité du disque** (ci-dessus), réécrire en **DD** sur un autre port, sinon memtest |
| `amdgpu ... raven_gpu_info.bin` au boot du système installé | Le firmware doit être installé : c'est dans `pkgsel/include` depuis 2026-12 (`firmware-amd-graphics`) |
| WiFi absent | `nmcli device wifi list` ; firmwares Realtek/Intel/Atheros/MediaTek installés par défaut |
| L'installation s'arrête sur une question | Le preseed n'a pas été lu : reconstruire l'ISO et ré-écrire la clé |
| `miles` ne démarre pas | `journalctl -u miles -f` ; `.env` doit contenir `MILES_PROVIDER=local` |
| Pas d'accès SSH | Vérifier `~/.ssh/authorized_keys` et `/etc/ssh/sshd_config.d/10-miles.conf` |

## 6. Récupérer la clé (revenir à une clé USB normale)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\restore-usb.ps1
```

Disque amovible uniquement (4-256 Go), confirmation « OUI » obligatoire.

---

## Sécurité — ce qui est respecté

- **Aucun secret dans l'ISO** : la clé SSH publique n'est pas un secret, les
  mots de passe ne sont présents que sous forme de hashes SHA-512 ;
- disque cible auto-détecté, clé d'installation exclue de l'effacement
  (Debian bug #847166) ;
- **SSH : clé uniquement**, `PasswordAuthentication no`, `PermitRootLogin no`,
  `AllowUsers miles` ;
- MILES et Companion écoutent **127.0.0.1** tant que l'exposition LAN n'a pas
  été validée (audit B) ;
- `releases/` (ISO, clés, identifiants) n'est **jamais commité**.

## Limites assumées

- l'installation Debian exige le **réseau** (miroir officiel) ;
- test matériel réel à la charge de l'utilisateur (les tests QEMU couvrent le
  BIOS, l'UEFI et l'installation complète) ;
- firmware ESP32 : hors périmètre de cette ISO (compilation séparée).
