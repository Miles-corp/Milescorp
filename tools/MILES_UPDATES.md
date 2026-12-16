# Miles Updates — publication et approbation à deux fondateurs

Application Windows (Tkinter) pour envoyer un bundle de mise à jour A/B signé et
faire approuver sa publication par l'autre fondateur.

> **Miles Updates** (cette app) sert aux **mises à jour**. **Miles ISO Drop**
> sert uniquement à envoyer les **images ISO** d'installation.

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
Un bundle RAUC signé n'est demandé que pour **proposer** une mise à jour :
pour **approuver** une demande, aucun bundle n'est nécessaire (onglet
**Approbations**). Le bundle est un **fichier** `miles-ab-X.Y.Z.raucb` (jamais
un dossier) ; il n'est pas lié à l'installation de l'ISO.

1. Le fondateur A construit un bundle RAUC signé `miles-ab-X.Y.Z.raucb`.
2. Dans **Miles Updates**, onglet **Publier**, il dépose ou choisit le fichier
   (la version est détectée), saisit quelques notes, clique
   **Envoyer le bundle →**. L'app calcule le SHA-256, envoie le bundle dans la
   release privée `bundles` et déclenche le workflow.
3. Le fondateur B reçoit le mail GitHub et/ou voit la demande dans l'onglet
   **Approbations** (badge animé + notification). Il sélectionne la ligne puis
   clique **Approuver** ou **Refuser**.
4. Après approbation, Actions signe et publie le manifeste. Le job peut aussi
   être approuvé directement dans GitHub (Actions → run → Review deployments).
5. Les box (contrôleur A/B, `auto_update: true`) vérifient toutes les 6 h,
   téléchargent le bundle depuis le dépôt privé avec leur jeton en lecture
   seule (`/etc/miles-ab-update/github.token`, 0600 root), l'installent sur le
   slot inactif et planifient le redémarrage à l'heure configurée
   (`auto_reboot_hour`, 03:00 par défaut). Le rollback santé reste actif.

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
