# Mises à jour en ligne de la box MILES (OTA)

## Principe

```
Box (Companion, utilisateur miles)
  └── Réglages → Mises à jour
        │ socket Unix /run/miles-update/control.sock (root:miles-update 0660)
        ▼
  miles-update-helper (root)
        │ HTTPS + signature ECDSA P-256 + SHA-256
        ▼
  GitHub Releases (dépôt public Miles-corp/Milescorp, tag `updates`)
        latest.json + latest.json.sig + miles-box-X.Y.Z.tar.gz
```

Le helper **vérifie la signature avant de lire le JSON**, vérifie le SHA-256
avant d'extraire, refuse les chemins `..`, les liens symboliques et les
downgrades. Il installe l'archive dans `/opt/Milescorp`, préserve `data/`,
`.env`, `.venv`, `config/`, `logs/`, redémarre les services et effectue un
health check. En cas d'échec, il **rollback** automatiquement.

La clé privée ne quitte jamais le poste de fabrication (`releases/`, ignoré par
Git). Seule la clé publique est dans le dépôt et dans l'ISO.

## Construire et signer une mise à jour

```bash
# une seule fois : clé de signature (ECDSA P-256)
openssl ecparam -name prime256v1 -genkey -noout -out releases/update-signing-key.pem
chmod 600 releases/update-signing-key.pem
openssl ec -in releases/update-signing-key.pem -pubout \
  -out hardware/packages/updates/update.pub

# à chaque version
python3 scripts/build_update.py --version 1.1.1 \
  --notes "Corrections et améliorations" \
  --out releases/updates
```

Produit :

- `releases/updates/miles-box-1.1.1.tar.gz` ;
- `latest.json` (version, canal, min_version, sha256, taille, URL, notes) ;
- `latest.json.sig`.

`build_update.py` injecte la version dans `app/version.py` de l'archive ;
le reste du dépôt (tests, hardware, docs, données) n'est pas embarqué.

> Sauvegarder `releases/update-signing-key.pem` hors du dépôt (gestionnaire de
> secrets). Sans elle, aucune nouvelle mise à jour ne peut être signée.

## Publier sur GitHub

La release porte le tag fixe **`updates`** et contient trois assets :

| Asset | Rôle |
|---|---|
| `latest.json` | manifeste signé |
| `latest.json.sig` | signature ECDSA |
| `miles-box-X.Y.Z.tar.gz` | archive |

Créer/mettre à jour la release (API GitHub, jeton jamais dans Git) :

```bash
# release `updates` (une seule fois)
curl -X POST -H "Authorization: Bearer $GITHUB_TOKEN" \
  https://api.github.com/repos/Miles-corp/Milescorp/releases \
  -d '{"tag_name":"updates","name":"Mises à jour MILES","body":"Canal stable"}'

# remplacer les assets (supprimer les anciens du même nom, puis uploader)
curl -X POST -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Content-Type: application/octet-stream" \
  --data-binary @releases/updates/latest.json \
  "https://uploads.github.com/repos/Miles-corp/Milescorp/releases/<ID>/assets?name=latest.json"
```

Le helper télécharge :

```
https://github.com/Miles-corp/Milescorp/releases/download/updates/latest.json
```

## Côté box

L'ISO 20261210 installe :

- `/usr/local/libexec/miles-update-helper` (root) ;
- `miles-update-helper.service` (socket) ;
- `miles-update-check.service` + `.timer` (vérification quotidienne, sans
  installation automatique) ;
- `/etc/miles-update/config.json` et `/etc/miles-update/update.pub` ;
- le drop-in `30-update.conf` (groupe `miles-update` pour le Companion).

Dans le site : **Réglages → Mises à jour de la box**

- **Vérifier** : télécharge et vérifie le manifeste, affiche la version
  disponible et les notes ;
- **Installer** : confirmation admin, redémarrage, attente de reconnexion ;
- **Revenir à X** : double clic de confirmation, rollback vers la version
  précédente.

## Vérifier à la main

```bash
systemctl status miles-update-helper miles-update-check.timer
journalctl -u miles-update-helper -n 50 --no-pager
cat /var/lib/miles-update/state.json
cat /var/lib/miles-update/history.jsonl

# signature du manifeste publié
curl -fsSL -o /tmp/latest.json \
  https://github.com/Miles-corp/Milescorp/releases/download/updates/latest.json
curl -fsSL -o /tmp/latest.json.sig \
  https://github.com/Miles-corp/Milescorp/releases/download/updates/latest.json.sig
openssl dgst -sha256 -verify /etc/miles-update/update.pub \
  -signature /tmp/latest.json.sig /tmp/latest.json
```

## Tests

| Test | Commande |
|---|---|
| Client (Windows) | `python -m unittest tests.test_companion_updates -v` |
| Helper (Linux) | `python3 tests/test_update_helper.py -v` |
| Simulation locale | serveur HTTP 8089 + config `allow_loopback: true` |
| Vrai GitHub | `check` + `apply` depuis la sandbox avec la config de production |
| Échecs | signature altérée, SHA faux, downgrade, archive `../`, lien symbolique |

## Limites assumées

- **La première OTA exige l'ISO 20261210** (ou l'installation manuelle du
  helper) : l'ISO 20261209 n'a pas l'updater.
- Le helper privilégié n'est **pas** mis à jour par l'OTA (il vit dans
  `/usr/local/libexec`) ; une modification du helper impose une nouvelle ISO.
- Le rollback conserve une seule version précédente.
- GitHub est un point de disponibilité : sans Internet, `check` échoue
  proprement et la box reste sur sa version installée.
