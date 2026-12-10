# Site Miles Companion — build et intégration

Le site vit désormais dans son **dépôt dédié** :

> **https://github.com/Miles-corp/miles-companion-site**

Le dépôt `Milescorp` ne contient plus les sources du site : il héberge le
**serveur** Companion (Python), qui sert un dossier `dist/` statique.

## Pourquoi deux dépôts

- le site évolue vite (design, animations) sans toucher au cœur MILES ;
- les issues et la revue du site restent séparées ;
- le serveur et l'ISO restent stables pendant les refontes visuelles.

## Construire et intégrer

```bash
git clone https://github.com/Miles-corp/miles-companion-site.git
cd miles-companion-site
npm install
npm run build            # produit dist/

# copier le build dans le dépôt principal
rsync -a --delete dist/ ../Milescorp/app/interface/companion/dist/
```

Puis, dans `Milescorp` :

```bash
# ISO (la payload embarque app/interface/companion/dist)
bash hardware/packages/usb-installer/build-local.sh

# ou mise à jour d'une box déjà installée
scp -r dist/* miles@<ip>:/tmp/dist/
ssh -i releases/miles-box_ed25519 miles@<ip> \
  'sudo rm -rf /opt/Milescorp/app/interface/companion/dist && sudo mv /tmp/dist /opt/Milescorp/app/interface/companion/dist && sudo systemctl restart miles-companion'
```

## Vérifier avant de livrer

```bash
npm run build            # tsc --noEmit + vite build
npm test                 # vitest
```

Le dossier `app/interface/companion/dist/` est **ignoré par Git** dans
`Milescorp` : un clone frais ne contient pas de site. C'est normal — le build
vient du dépôt dédié.

## Ce qui reste dans `Milescorp`

| Élément | Rôle |
|---|---|
| `app/interface/companion/server.py` | API HTTP, auth, porte, appairage, WiFi |
| `app/interface/companion/dist/` | build du site (non versionné) |
| `app/interface/companion/assets/` | polices, icônes, médias partagés |
| `app/interface/companion/setup.html` | page de configuration locale `/setup` |

## Mises à jour de la box (OTA)

Le site inclut la carte **Réglages → Mises à jour de la box** (vérifier, installer,
rollback). La construction de l'archive, la signature ECDSA et la publication
GitHub sont décrites dans [OTA.md](OTA.md).

L'ISO 20261213 embarque le helper OTA, sa clé publique et le timer de
vérification quotidienne.