# Miles ISO Drop — glisser, vérifier, envoyer une ISO

> **Intégré dans Miles Updates unifié (v3)** : l’application unique des deux
> fondateurs accepte par glisser-déposer une **ISO** ou un bundle `.raucb`,
> vérifie le fichier et lance une **demande d’approbation** à l’autre fondateur
> (`publish-iso.yml` ou `publish-ab-update.yml`). Ce document décrit l’ancien
> outil autonome, conservé pour compatibilité.

Petit outil Windows pour les fondateurs : déposer une ISO MILES, la vérifier
localement, puis l'envoyer dans un **dépôt GitHub privé** partagé avec ton
collègue.

## Ce que fait l'outil

1. Glisser-déposer (ou parcourir) une ISO.
2. Calcule son SHA-256.
3. Vérifie sa structure : `preseed.cfg`, payload MILES (`miles.py`, version),
   présence de l'installation A/B et du certificat RAUC.
4. Envoie l'ISO et son empreinte `.sha256` dans la release `isos` d'un dépôt
   GitHub **privé**.

L'interface principale est une application **pywebview** (WebView2) :
`tools/webui/` (HTML/CSS/JS) et `tools/miles_web_apps.py` (API Python locale),
avec fenêtre sombre sans cadre, flou/dégradés animés, transitions fluides,
toasts auto-masqués et résultat ISO en pastilles. Repli automatique sur
l'interface Tkinter (`tools/miles_ui.py`) si pywebview est absent ; forcer
Tkinter avec `MILES_UI=tk`.

L'icône est générée depuis `tools/assets/miles-logo-source.png` par
`tools/build_miles_icons.py` (détourage arrondi précis, coins transparents,
export ICO multi-tailles + PNG pour l'interface).

## Sécurité

- L'ISO contient l'identité d'appairage et le hash administrateur de la box :
  **ne jamais la publier**.
- L'outil **refuse tout dépôt public** (vérification de l'attribut `private`
  via l'API GitHub avant l'envoi).
- Le jeton GitHub est chiffré localement par **DPAPI Windows** dans
  `%LOCALAPPDATA%\MilesIsoDrop\config.json`. Il n'est jamais affiché, jamais
  journalisé, jamais commité.
- Aucune clé de signature OTA n'est stockée par l'outil.

## Installation (une fois par PC)

1. Windows 11 avec Python 3.12 (Tkinter inclus).
2. Installer la dépendance de glisser-déposer :

```powershell
python -m pip install -r tools/requirements-iso-drop.txt
```

3. Le dépôt privé **`Miles-corp/miles-iso-private`** est déjà créé avec la release `isos` ; y inviter ton collègue (Settings → Collaborators).
4. Sur github.com → Settings → Developer settings → Fine-grained tokens :
   créer un jeton limité à ce dépôt privé avec **Contents: Read and write**.
5. Lancer `python tools/miles_iso_drop.py` (ou le raccourci bureau
   « Miles ISO Drop »). Coller le dépôt et le jeton dans les réglages, puis
   **Enregistrer les réglages**.

## Utilisation

1. Glisser l'ISO sur la zone (ou cliquer pour choisir le fichier).
2. Lire le verdict : **ISO complète — prête à envoyer** (SHA-256, version, A/B).
3. Cliquer **Envoyer l'ISO au dépôt privé**. Ton collègue la retrouve dans
   l'onglet Releases du dépôt privé (tag `isos`).

Le raccourci existant sur ce PC pointe vers `tools/miles_iso_drop.py` avec
l'icône `tools/assets/miles-logo.ico` (ou `tools/miles-iso-drop.ico`, même
logo détouré).

## Tests

```powershell
python -m unittest tests.test_miles_iso_drop -v
python tools/miles_iso_drop.py --check releases/<iso>.iso
```
