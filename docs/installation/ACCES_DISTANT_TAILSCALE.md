# Accès distant sécurisé à la box MILES avec Tailscale

- **État** : procédure prête ; installation sur la box à exécuter dès qu'elle est accessible (elle était injoignable le 2026-12-20).
- **Auteur** : Agent A
- **Décision liée** : `DEC-061`
- **Principe** : réseau privé WireGuard entre les appareils de confiance (PC, téléphone, box). Aucun port public, aucun tunnel public, pas de Tailscale Funnel.

## 1. Pourquoi Tailscale

- Chaque appareil rejoint un réseau privé chiffré de bout en bout (WireGuard) ; la box n'est pas exposée sur Internet.
- L'accès SSH et Companion passe par l'interface `tailscale0` uniquement, avec l'identité de l'appareil (et les ACL du tailnet).
- Aucun mot de passe n'est ouvert publiquement ; la clé SSH de la box reste en authentification par clé uniquement.
- Le Companion conserve en plus son code d'appairage et ses comptes.

## 2. Côté PC Windows (déjà téléchargé)

Installateur officiel vérifié (signature valide Tailscale Inc.) :

- `C:\Users\StanC\Downloads\Tailscale\tailscale-setup-1.106.6.exe`
- SHA-256 : `91D41E542CF8869F071E3C7CC6D4B932FC7003D32D23E61A092CFCDDEA047045`

1. Double-cliquer sur l'installateur et accepter l'élévation Windows.
2. Se connecter avec le compte Tailscale (ou en créer un).
3. Pour ajouter le téléphone : installer l'application Tailscale (App Store / Play Store), se connecter avec le **même compte**.

## 3. Côté box MILES

La box doit être allumée et connectée à Internet. Le script est dans le dépôt :

```bash
cd /opt/Milescorp
git pull
sudo bash scripts/box_tailscale_setup.sh --hostname miles-box
```

Le script :

1. installe Tailscale depuis le dépôt officiel Debian (trixie/bookworm) ;
2. exécute `tailscale up --hostname miles-box` : un lien d'autorisation `https://login.tailscale.com/a/...` s'affiche dans le terminal — l'ouvrir dans le navigateur du compte Tailscale propriétaire pour autoriser la box (aucune clé à transmettre). Optionnel : `--key-file /chemin/cle` pour une clé d'authentification racine-only, copiée en fichier temporaire 0600 puis supprimée (jamais dans les arguments) ;
3. conserve SSH par clé standard via l'interface `tailscale0`, sans exposition publique ;
4. tente `tailscale serve --bg 8787` pour publier le Companion en HTTPS **privé sur le tailnet** (jamais Funnel) ;
5. si `ufw` est actif, autorise SSH et 8787 uniquement sur `tailscale0`.

Le propriétaire du compte doit simplement ouvrir le lien d'autorisation affiché par le script (ou générer une clé dans **Settings → Keys** s'il préfère l'option `--key-file`). Ne jamais coller de clé dans un chat, un document ou un dépôt.

Si la box n'est pas joignable en SSH à distance, la personne sur place peut copier le script (clé USB) et l'exécuter directement sur la box, ou le récupérer avec `git` si le dépôt est accessible.

### Persistance et démarrage automatique (2026-12-29)

- L'état Tailscale (`tailscaled.state`, certificats, `tailscale serve`) vit dans **`/var/lib/miles-data/system/tailscale/tailscaled.state`** (partition `MILES_DATA`). Un drop-in systemd (`/etc/systemd/system/tailscaled.service.d/10-miles-persist.conf`) redirige `--state` vers ce fichier : il survit aux redémarrages, aux bascules de slot A/B et aux mises à jour OTA. Ne **pas** remplacer `/var/lib/tailscale` par un lien symbolique : l'unité Debian `tailscaled.service` utilise `StateDirectory=tailscale` et refuse de démarrer (`238/STATE_DIRECTORY`) si ce dossier est un lien.
- `miles-ab-setup` (installation), `miles-prepare.sh` (préparation automatique à chaque nouvelle version système) et `box_tailscale_setup.sh` (installation manuelle) créent/réparent ce drop-in, migrent un éventuel état rootfs existant et activent `tailscaled` au démarrage.
- Après la **première autorisation**, aucune commande n'est nécessaire à chaque allumage : `tailscaled` se reconnecte seul, le nœud reste sur le tailnet et `tailscale serve --bg 8787` est réappliqué par `miles-prepare` lors des changements de version. Recommandé dans la console Tailscale : **désactiver l'expiration de clé** pour la machine `miles-box`.
- Pour une installation neuve sans lien interactif, une clé d'authentification peut être déposée en root-only dans `/var/lib/miles-data/system/tailscale/authkey` (`chmod 600`, jamais dans Git) : `miles-prepare.sh` l'utilise si le nœud n'est pas connecté.
- Les mises à jour système normales passent par **Miles Updates** ou le contrôleur A/B automatique (`miles-ab-auto.timer`, installation sur le slot inactif + redémarrage planifié) : aucune commande manuelle n'est requise une fois la box en 1.3.1+ avec `auto_update=true`.

## 4. Vérifier et se connecter

Sur le PC Windows, après installation et connexion :

```powershell
tailscale status
tailscale ip -4
```

Sur la box (ou depuis le PC vers l'IP Tailscale de la box) :

```powershell
ssh -i "$env:USERPROFILE\.ssh\miles-box" miles@<tailscale-ip-box>
```

Companion :

- `http://<tailscale-ip-box>:8787` (réseau privé tailnet) ;
- ou `https://miles-box.<tailnet>.ts.net` si `tailscale serve` et HTTPS/MagicDNS sont actifs dans la console Tailscale.

Dans Miles Updates, renseigner l'URL distante (`http://<tailscale-ip-box>:8787` ou l'URL HTTPS privée) dans la carte de la box.

## 5. Recommandations de sécurité

- Ne pas activer **Tailscale Funnel** (exposition publique) ; `serve` suffit pour le tailnet.
- Dans la console Tailscale, désactiver l'expiration de clé pour la box ou la renouveler régulièrement ; restreindre les ACL au propriétaire et au tag `tag:miles-box`.
- SSH : uniquement par clé (`miles-box`) ; ajouter la clé publique du PC du pote dans `/home/miles/.ssh/authorized_keys` (persistant) quand elle sera fournie.
- Companion : code d'appairage actif, comptes nominatifs, jetons `status.token`/`control.token` en 0640 root:miles, jamais dans Git.
- Vérifier que le service `miles-tunnel.service` (ngrok/Cloudflare) reste arrêté si Tailscale est le seul canal retenu.
- En cas de perte d'un appareil : retirer l'appareil du tailnet dans la console Tailscale et changer le code d'appairage Companion.

## 6. Dépannage

| Symptôme | Piste |
|---|---|
| `tailscale up` refuse la clé | Clé expirée/révoquée ou tag non autorisé par les ACL |
| SSH timeout sur l'IP Tailscale | `ufw`/pare-feu local, ou `tailscaled` arrêté (`systemctl status tailscaled`) |
| Companion inaccessible | Service `miles-companion` arrêté, ou `tailscale serve` non configuré (HTTPS/MagicDNS) |
| Box absente de `tailscale status` | Box éteinte ou sans Internet |

## 7. Activer HTTPS privé (tailscale serve)

Si `tailscale serve --bg 8787` répond `Serve is not enabled on your tailnet`, ouvrir le lien d'activation affiché (console Tailscale) puis relancer la commande. Sans HTTPS, `http://<tailscale-ip>:8787` reste chiffré par WireGuard ; HTTPS est utile pour installer la PWA et autoriser les notifications navigateur.
