# Miles Admin

Application locale Windows (Tkinter) pour publier les mises à jour MILES avec
double validation par les deux fondateurs.

## Prérequis

- Windows, Python 3.12 avec Tkinter.
- Un dépôt GitHub `Miles-corp/Milescorp`.
- Un PAT GitHub fine-grained avec `Contents: Read and write` sur ce dépôt.
- Une adresse Gmail d'envoi et un **mot de passe d'application** Google
  (compte avec 2FA activée).
- Le secret GitHub `MILES_UPDATE_SIGNING_KEY` doit être configuré dans le
  dépôt (contenu de `releases/update-signing-key.pem`). Il n'est jamais
  demandé par l'application.

## Lancement

```powershell
python admin/miles_admin.py
```

Chaque fondateur installe l'application sur son propre PC.

Au premier lancement, sur chaque PC :

1. Créer **ton** compte nominatif (ton e-mail + mot de passe + TOTP).
2. Saisir l'e-mail du **second fondateur** (pour les notifications).
3. Ajouter ton secret TOTP dans Google Authenticator ou Aegis.
4. Ouvrir **Réglages** et saisir :
   - le dépôt GitHub ;
   - le PAT GitHub ;
   - l'adresse Gmail d'envoi ;
   - le mot de passe d'application Gmail ;
   - l'e-mail du second fondateur (modifiable).

Les secrets locaux (PAT, mot de passe Gmail, secrets TOTP) sont chiffrés avec
DPAPI Windows dans `%LOCALAPPDATA%\MilesAdmin`.

## Publication

### Avec ISO

1. Onglet **Nouvelle publication**, mode **ISO**.
2. Version `X.Y.Z`, notes, fichier ISO.
3. **Créer le brouillon** : l'app calcule le SHA-256, crée un draft release
   GitHub et envoie un e-mail au second fondateur.
4. Le second fondateur ouvre sa propre app, onglet **En attente**,
   **Télécharger et vérifier**, puis **Approuver et publier**.
5. La publication déclenche le workflow GitHub qui signe et publie l'OTA.

### Sans ISO (tag Git)

L'app crée le brouillon avec le tag/commit ; le workflow doit être en mode
`app` pour construire l'OTA depuis ce tag. Cette partie est en cours
d'intégration ; l'ISO reste le mode pleinement opérationnel.

## Sécurité

- Double validation : l'uploader ne peut pas approuver son propre brouillon.
- La vérification du SHA-256 (ISO) ou du tag (application) est obligatoire
  avant l'approbation.
- La clé de signature reste dans GitHub Actions.
- Le PAT GitHub et le mot de passe Gmail ne sont jamais écrits en clair.
- Limite assumée : les deux fondateurs ont les droits Write GitHub et peuvent
  contourner l'app ; le journal local et la release gardent la trace.

## Tests

```powershell
python -m unittest admin.test_miles_admin -v
```
