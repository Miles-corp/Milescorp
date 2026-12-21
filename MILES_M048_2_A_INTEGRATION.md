# M048.2-A • Remise à l'équipe système

**Proposition à confirmer avec Stan avant transfert** — copie hors Git sur support chiffré remis directement, avec contrôle du SHA-256 depuis le [rapport publié](MILES_M048_2_A_EVIDENCE.md) sur un canal authentifié. Aucun transfert, dépôt binaire ou accord de réception présumé. Garder l'archive séparée de miles-source.tar.gz et de sa limite de 40 Mo.

## Reproduction dans un environnement de construction jetable

Utiliser Debian 13 amd64, CPython 3.13.5, python3-venv et python3-packaging. Préparer un dossier vide pour les 19 wheels, en dehors des sources. Seule la récupération initiale nécessite une source de dépendances. Le constructeur lit un export Git LF propre. La provenance passée à --source doit être exactement celle de l'export.

```sh
set -eu
rev=83227fc5f95b2649c38f861363c74b68c20c251b
mkdir export
git -c core.autocrlf=false -c core.eol=lf archive "$rev" -- MILES_API/app MILES_API/requirements.txt deploy/m048 > source.tar
tar xf source.tar -C export
cd export
python3 -m venv ../builder
../builder/bin/python -m pip download --only-binary=:all: --require-hashes -r deploy/m048/requirements.lock -d ../wheels
python3 deploy/m048/package.py ../wheels --source "$rev" --output ../miles-api-0.2.0-M048.2-A-amd64.tar.gz
```

Comparer les empreintes avant extraction. Pour reproduire le banc, utiliser le script de vérification **de la livraison finale** avec l'archive en argument dans deux conteneurs jetables Debian 13 avec systemd installé et réseau désactivé. Monter les sources et l'archive en lecture seule hors de /opt. Premier essai avec un volume anonyme vide sur /var/lib/miles-data, second sans ce volume. Ne jamais utiliser un volume réel.

## Contrat de déploiement ultérieur

Suivre le [guide du paquet](deploy/m048/README.md) et [l'unité](deploy/m048/miles-api-m048.service.in). Préparer les chemins finaux avant duplication du slot. Aucun venv préconstruit à déplacer. Ne pas écraser un service existant.

- Compte statique miles-api 950:950 sans sudo ni groupe additionnel. Une collision bloque l'intégration. Code /opt/miles-api-m048/app et venv /opt/miles-api-m048/venv non modifiables par le service.
- Montage dédié /var/lib/miles-data avec accès de traversée au parent. Seul miles-api-m048/ est autorisé en écriture persistante sous 950:950, mode 0700. qualification.db et ses annexes en 0600. Fichier system/miles-api-m048/private.env en 0600 root:root, dossier 0700 root:root. Le fournir via EnvironmentFile uniquement. Ne pas substituer de variables de développement.
- HTTP 127.0.0.1:18471. CPUQuota 15 %, MemoryMax 256M, TasksMax 64, UMask 0077. IPAddressDeny=any et exception localhost. En B, seul Stan prépare /run/systemd/system/miles-api-m048.service.d/20-network.conf avec le /32 privé validé. Contrôler le filtrage effectif sur la cible.
- ConditionPathIsMountPoint fausse entraîne une unité ignorée, sans lancement du processus. RequiresMountsFor peut aussi échouer en dépendance. Si le montage existe, une erreur de configuration ou de base peut faire échouer le lancement. Examiner ConditionResult, Result, ActiveState, ExecMainStatus et le journal séparément. Type=exec ne prouve pas la disponibilité applicative.

## Retour arrière

Sauvegarder et vérifier l'état SQLite avant changement. Ne jamais copier uniquement le fichier principal pendant les écritures WAL. Ne pas lancer deux écrivains de slots concurrents. Le retour logique testé reste à version identique. En cas de schéma inconnu, arrêter, préserver les fichiers et faire valider la restauration ou la compatibilité du lecteur précédent. Aucune suppression, conversion descendante ou bascule automatique. B reste à autoriser, C devra vérifier la persistance et le retour réel.
