# Miles Updates — publication et approbation à deux fondateurs

Application Windows (Tkinter) pour envoyer un bundle de mise à jour A/B signé et
faire approuver sa publication par l'autre fondateur.

> **Application unique et identique pour les deux fondateurs** : **Miles Updates**
> gère désormais **les ISO MILES (.iso) ET les bundles OTA (.raucb)**. Le même
> paquet `Miles Updates a donner` est installé sur les deux PC ; seul le jeton
> GitHub personnel (DPAPI) diffère localement. L’ancien outil séparé
> « Miles ISO Drop » est intégré (son script reste disponible pour compatibilité).

## Interface

L’interface principale est une application **pywebview** (WebView2 sous
Windows 11) : `tools/webui/` (HTML/CSS/JS) et `tools/miles_web_apps.py`
(API Python locale). Elle offre une fenêtre sombre sans cadre avec barre de
titre personnalisée, flou/verre dépoli, dégradés animés, transitions
fluides, progression lissée, timeline d’étapes animée, toasts auto-masqués
(4,6 s), badge d’approbations et boîte de confirmation accessible. La
logique métier et les tests restent dans `miles_updates_console.py`.

Si pywebview n’est pas installé, l’application bascule automatiquement sur
l’interface Tkinter (`tools/miles_ui.py`). Forcer Tkinter :
`MILES_UI=tk`. Dépendance : `tools/requirements-webui.txt` (`pywebview==6.2.1`).

L'icône est générée par `tools/build_miles_icons.py` (recadrage précis de la
tuile arrondie, coins transparents, ICO 16→256 + PNG dans `tools/assets/`).

## Infrastructure GitHub (déjà en place)

- **Stockage privé** : `Miles-corp/miles-iso-private`, release `bundles` — les
  bundles RAUC n'y sont pas publics. `iopjkl` y est invité comme collaborateur
  (invitation à accepter).
- **Publication** : dépôt `Miles-corp/Milescorp`, workflow
  `.github/workflows/publish-ab-update.yml`. L'environnement `ota-production`
  exige l'approbation d'un reviewer (`DripMind` ou `iopjkl`) et interdit
  l'auto-approbation (`prevent_self_review`).
- **Signature** : après approbation seulement, GitHub Actions signe le
  manifeste `ab-latest.json` avec le secret `MILES_UPDATE_SIGNING_KEY` et le
  publie (avec `.sig`) sur la release publique `updates`.
- **Version** : le manifeste signé indique le dépôt privé, le tag `bundles` et
  le nom de l'asset ; le bundle reste privé.

## Parcours

Au premier lancement sans jeton enregistré, l'app s'ouvre sur **Réglages**.
Pour **approuver** une demande, aucun fichier n’est nécessaire (onglet
**Approbations**). Sur l’écran **Publier**, le glisser-déposer accepte :

- une **ISO MILES** (`.iso`) : analyse preseed/payload/version/A/B/RAUC +
  SHA-256, envoi dans la release privée `isos`, puis demande d’approbation via
  `.github/workflows/publish-iso.yml` (manifeste signé `iso-latest.json`) ;
- un **bundle OTA** (`miles-ab-X.Y.Z.raucb`) : SHA-256, envoi dans la release
  privée `bundles`, puis demande d’approbation via
  `.github/workflows/publish-ab-update.yml` (manifeste signé `ab-latest.json`).

Le glisser-déposer utilise le pont DOM natif de pywebview/WebView2
(`_register_drop_handler`) ; le clic sur la zone ouvre la boîte de dialogue.

1. Le fondateur A prépare son fichier (ISO ou bundle `.raucb`), le glisse dans
   **Miles Updates → Publier**, vérifie les contrôles affichés, saisit des
   notes puis clique sur le bouton d’envoi.
2. L’app envoie le fichier dans le dépôt privé et déclenche le workflow
   correspondant (`publish-iso.yml` ou `publish-ab-update.yml`).
3. Le fondateur B reçoit l’e-mail GitHub et/ou voit la demande dans l’onglet
   **Approbations** (badge `ISO` ou `Bundle OTA`, notification). Il sélectionne
   la demande puis **Approuver** ou **Refuser**.
4. Après approbation, Actions signe et publie le manifeste correspondant
   (`iso-latest.json` ou `ab-latest.json`) sur la release publique `updates`.
5. Pour un bundle `.raucb`, les box (contrôleur A/B, `auto_update: true`)
   vérifient toutes les 6 h, téléchargent le bundle depuis le dépôt privé avec
   leur jeton en lecture seule (`/etc/miles-ab-update/github.token`, 0600
   root), l’installent sur le slot inactif et planifient le redémarrage à
   l’heure configurée (`auto_reboot_hour`, 03:00 par défaut). Le rollback
   santé reste actif. Une ISO validée reste téléchargeable dans la release
   privée `isos` pour flash manuel.

## Jeton GitHub de chaque poste

Créer un jeton **fine-grained** (https://github.com/settings/personal-access-tokens/new) :

- Repository access : `Miles-corp/miles-iso-private` et `Miles-corp/Milescorp` ;
- Permissions : `Contents: Read and write` (dépôt privé), `Actions: Read and
  write` (dépôt public), `Metadata: Read-only` (automatique).

Le coller dans l'onglet **Réglages** de l'app puis **Enregistrer le jeton** : il
est chiffré par DPAPI Windows, jamais affiché ni journalisé.

## Jeton de lecture des box

Chaque box a besoin d'un jeton **fine-grained en lecture seule** (Contents:
Read-only) limité à `Miles-corp/miles-iso-private`, stocké racine uniquement :

```bash
sudo install -m 0600 -o root -g root /dev/stdin /etc/miles-ab-update/github.token
# coller le jeton puis Ctrl-D
```

Sans ce jeton, la box refuse proprement le téléchargement privé et reste sur
sa version actuelle.

## Installation sur un PC

Depuis le dépôt :

```powershell
powershell -ExecutionPolicy Bypass -File tools/install-miles-updates.ps1
```

Le script crée le raccourci bureau **Miles Updates** (Python 3.12 requis,
Tkinter inclus).

## Paquet autonome à donner au collègue

```powershell
powershell -ExecutionPolicy Bypass -File tools/build_miles_updates_package.ps1 -Zip
```

Crée par défaut `Bureau\Miles Updates a donner\` et `Bureau\Miles Updates a donner.zip`
avec l'application, `miles_ui.py`, `miles_web_apps.py`, le dossier `webui\`
(interface pywebview), l'installateur, le dossier `assets\` (logo détouré et
icône), `requirements-webui.txt`, `LISEZ-MOI.txt` et
`Installer Miles Updates.cmd`. Le collègue garde tous les fichiers ensemble,
puis double-clique sur `Installer Miles Updates.cmd` après avoir accepté les
invitations GitHub et installé Python 3.12.

**Prérequis côté collègue** : accepter les invitations Write sur
`Miles-corp/Milescorp` et `Miles-corp/miles-iso-private`. Sans cela il ne peut
ni créer de jeton donnant accès au dépôt privé, ni être ajouté comme reviewer
de l'environnement `ota-production` (l'API GitHub ignore un reviewer qui n'est
pas encore collaborateur).

## Tests

```powershell
python -m unittest tests.test_miles_updates tests.test_ab_controller -v
```
