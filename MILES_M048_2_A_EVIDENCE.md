# M048.2-A • Preuves expurgées

## Plateforme et résultats observés

Conteneur local Debian 13 trixie amd64, CPython 3.13.5, SQLite 3.46.1, systemd 257. Les téléchargements ont précédé la qualification. Pour l'installation et les essais, Docker avec `--network none`, seule interface lo. Le volume jetable ext4 a un numéro de périphérique distinct de celui de la racine. Aucune donnée client injectée.

| Lancement dans MILES_API | Résultat |
|---|---|
| python tests/qualification/run_qualification.py | TOTAL 325, PASS 325, FAILED CAMPAIGNS 0 |
| python -m pytest -q tests/test_m046.py tests/test_m046_1.py tests/test_m048_2_s.py | 156 passed, 2 warnings |
| python -m pytest -q tests/test_m048_2_a.py | 22 passed, 2 warnings |

Les dix campagnes couvrent respectivement 45, 30, 34, 20, 52, 24, 22, 22, 46 et 30 contrôles. Les deux avertissements de dépréciation concernent OpenTelemetry et le client de test Starlette/httpx. Les 19 fichiers de dépendances d'exécution de l'environnement de test correspondent octet pour octet aux wheels du paquet. Les dépendances de test restent hors paquet.

Les 22 cas couvrent 12 configurations invalides ou incomplètes, 5 bases refusées et conservées, 4 appels CLI rejetés et une interruption. Le processus enfant quitte avec le code 77 avant la mise à jour de user_version. Réouverture en v2 sans la nouvelle table, deux migrations vers v3 et marqueur initial conservé. Cette interruption de processus ne reproduit pas une perte électrique.

## Vérification de l'archive

| Objet | SHA-256 |
|---|---|
| `miles-api-0.2.0-M048.2-A-amd64.tar.gz` | `efb9c94e020aecf93e73b4c16cfb3e1533ea8f711ca1c1b1ba786480ac574280` |
| requirements.lock | `fea8161507f647d5bbdbbb59c737e84ac248e66c0db956b94768cb68d5c0787d` |
| MANIFEST.json | `bb99fe6fb3b2e72906365203a0c15b3ae6b95db9f9eef32c233b44e23192f502` |
| SHA256SUMS | `4ab93ddb566cc00674f1fce017278f04c7915eac729e6cf4b7a12c49a386424b` |

Deux constructions et comparaison binaire identique. 53 fichiers, dont 28 sources Python, 19 wheels et 6 fichiers de contrôle, configuration, unité et guide. Comparaison directe des sources, du guide, de l'unité, du modèle et du verrou avec les blobs Git du commit indiqué dans le manifeste. SHA256SUMS couvre les 52 autres membres. 5 dépendances directes, 14 transitives. 18 wheels py3-none-any, une pydantic-core cp313 manylinux x86_64. Vérification des noms, versions, métadonnées, tags compatibles et CRC.

Résultats de [verify_container.py](deploy/m048/verify_container.py) dans deux conteneurs vides, avec puis sans volume sur /var/lib/miles-data.

```text
archive OK 53
No broken requirements found.
offline OK, modified wheel rejected
unit verify OK
missing config OK
missing state OK
wrong owner OK
inaccessible OK
symlink OK
slot A OK
slot B OK
return A OK
exposed database OK
orphan wal OK
rootfs refused OK
```

Le test altère une copie décompressée, puis relance pip avec vérification obligatoire des empreintes. Trois processus sous 950:950 sans groupe supplémentaire chargent deux copies du même code et le même venv. Chaque processus vérifie la santé par GET /api/v1/health dans ASGI, la version 3, integrity_check, les événements précédents et les modes 0600 de SQLite, WAL et SHM. Aucun répertoire data ou logs créé dans les deux copies. Le test sans montage vérifie aussi l'absence de création du répertoire d'état. Aucun démarrage systemd, socket LAN, disque de production ou slot réel testé.

## Incidents du banc

Le premier export Windows en CRLF a été rejeté par comparaison du verrou. Export corrigé en LF. Le premier essai positif comparait un sqlite3.Row à un tuple. Correction du contrôle pour lire la colonne scalaire, puis succès sur la même archive. Aucun assouplissement du contrôle de version ou d'intégrité.

L'audit des fichiers suivis a retrouvé 31 candidats génériques déjà présents hors des chemins modifiés. Contrôles des types de fichiers, marqueurs de secrets, affectations sensibles, objets SQLite et anciennes valeurs en mémoire. Aucun nouvel élément confidentiel identifié. Les sorties privées et les bases restent hors Git.
