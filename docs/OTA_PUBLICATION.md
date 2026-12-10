# Publier une mise à jour OTA (toutes les box)

Ce document décrit la page GitHub qui transforme une nouvelle ISO en mise à
jour signée pour toutes les box MILES.

## Ce que fait la page

Le workflow `.github/workflows/publish-update.yml` :

1. télécharge l'ISO attachée à une release GitHub ;
2. extrait `files/miles-source.tar.gz` de l'ISO (le code exact installé) ;
3. construit `miles-box-X.Y.Z.tar.gz` et `latest.json` ;
4. signe le manifeste en ECDSA P-256 avec la clé privée stockée dans le
   secret GitHub `MILES_UPDATE_SIGNING_KEY` ;
5. vérifie la signature avec la clé publique du dépôt
   (`hardware/packages/updates/update.pub`) ;
6. publie les trois assets sur la release fixe `updates`.

Les box vérifient cette release une fois par jour. La mise à jour est ensuite
**confirmée par l'administrateur** dans Réglages → Mises à jour ; il n'y a
jamais d'installation automatique.

## Préparation unique (une seule fois)

1. **Secret de signature** : GitHub → Settings → Secrets and variables →
   Actions → New repository secret.
   - Nom : `MILES_UPDATE_SIGNING_KEY`
   - Valeur : le contenu complet de `releases/update-signing-key.pem`
     (clé privée ECDSA, à sauvegarder hors ligne).
   - Ne jamais committer ce fichier ni le copier dans le site.

2. **Environnement protégé (recommandé)** : Settings → Environments →
   New environment → `ota-production`.
   - Ajouter une règle **Required reviewers** avec ton compte.
   - Le workflow attendra ton approbation avant de signer et publier.
   - Le secret peut être placé au niveau de cet environnement plutôt qu'au
     niveau du dépôt.

3. Vérifier que la clé publique du dépôt correspond à la clé privée :
   `hardware/packages/updates/update.pub`.

## Procédure normale : uploader l'ISO

1. GitHub → **Releases** → **Draft a new release**.
2. Tag : `iso-AAAAMMJJ` (ex. `iso-20261216`), titre libre.
3. Attacher l'ISO (`miles-debian13-autoinstall-AAAAMMJJ.iso`).
4. **Publish release**.
5. Le workflow **Publier une mise a jour OTA** démarre seul.
   - S'il est protégé par l'environnement `ota-production`, approuver
     l'exécution dans l'onglet Actions.
6. À la fin, la release `updates` contient :
   - `latest.json`
   - `latest.json.sig`
   - `miles-box-X.Y.Z.tar.gz`
7. Sur chaque box : Réglages → Mises à jour → **Vérifier**, puis
   **Installer** et confirmer le redémarrage.

## Procédure alternative : depuis l'onglet Actions

1. GitHub → **Actions** → **Publier une mise a jour OTA** →
   **Run workflow**.
2. Renseigner :
   - `release_tag` : tag de la release qui contient l'ISO ;
   - `version` : version OTA `X.Y.Z` (vide = lue dans l'ISO) ;
   - `notes` : texte affiché à l'administrateur.
3. Lancer, puis approuver si l'environnement est protégé.

## Règles de version

- Le format est `X.Y.Z`.
- La nouvelle version doit être **strictement supérieure** à celle de
  `latest.json` ; sinon le workflow s'arrête avant de signer.
- La version est injectée dans `app/version.py` de l'archive : la box
  répondra avec cette version après installation.
- Pour une nouvelle ISO, incrémenter `app/version.py` **avant** de la
  construire, puis publier la release.

## Clavier français (ISO)

L'ISO force le clavier français AZERTY de deux façons :

- preseed : `keyboard-configuration` et `console-setup` en `fr` / `pc105` ;
- `miles-late.sh` écrit `/etc/default/keyboard` et `/etc/vconsole.conf`
  dans le système installé au moment de l'installation.

Aucune configuration manuelle du clavier n'est nécessaire après
l'installation.

## Dépannage

| Message | Cause | Correction |
|---|---|---|
| `Aucune ISO attachee a la release` | La release ne contient pas d'ISO | Attacher l'ISO puis republier |
| `Plusieurs ISO trouvees` | Plusieurs fichiers `.iso` | Renseigner `asset_name` |
| `miles-source.tar.gz absent de l'ISO` | ISO étrangère ou incomplète | Utiliser une ISO MILES |
| `La version X doit etre superieure` | Version déjà publiée | Incrémenter `app/version.py` et reconstruire l'ISO |
| `Secret MILES_UPDATE_SIGNING_KEY absent` | Secret non configuré | Ajouter le secret (voir préparation) |
| `Verification failure` | Clé publique et clé privée ne correspondent pas | Restaurer la bonne clé privée |

## Sécurité

- La clé privée ne quitte jamais le secret GitHub et le poste de
  construction ; elle n'est jamais dans le navigateur, le site ou Git.
- Le workflow ne peut publier que sur la release `updates` du dépôt.
- Une release nommée `updates` est ignorée par le déclencheur pour éviter
  toute boucle.
- En cas de doute, supprimer les assets de la release `updates` : les box
  ne verront plus de nouvelle version.
