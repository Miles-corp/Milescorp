# Mission M-037 — Audit de compatibilité Debian

## Objectif

Analyser la compatibilité de MILES_API v0.1.1 avec Debian 13 (titre officiel : "Live USB Debian 13 : ISO hybride BIOS/UEFI, persistance et guide").

Même en l'absence de problème identifié, documenter les vérifications réellement effectuées.

---

## 1. Version Python

**Observation** : Le script `MILES_API/scripts/test_endurance_physical.py` et les autres scripts Python démarrent sous Windows avec :
```
Python 3.14.7
```
- C'est la version installée sur le PC de l'utilisateur (Windows).
- Aucune incompatibilité majeure n'a été observée dans le code Python pur (standard library utilisée : `sqlite3`, `json`, `csv`, `time`, `urllib`, `asyncio`, `logging`, `os`, `pathlib`).

**Évaluation** : Python 3.14.7 est compatible avec le code MILES_API v0.1.1. Aucune fonction Python 3.x utilisée n'est spécifique à Windows.

---

## 2. Versions des dépendances

**Dépendances natives Python (standard library)** :
- `sqlite3` : Version intégrée à Python 3.14.7. Utilisée pour `app/services/database.py`.
- `json` : Version intégrée. Utilisée pour `app/services/esp32_client.py`, `app/models/esp32.py`.
- `csv` : Version intégrée. Utilisée pour `scripts/test_endurance_physical.py`, `scripts/diagnose_timing.py`.
- `time` / `time.monotonic()` / `time.perf_clock()` : Version intégrée. Utilisée pour la temporisation dans `test_endurance_physical.py`.
- `urllib.request` / `urllib.error` : Version intégrée. Utilisée pour les requêtes HTTP vers l'API et l'ESP32.
- `asyncio` : Version intégrée. Utilisée pour `app/services/device_monitor.py`, `app/services/esp32_client.py`.
- `logging` : Version intégrée. Utilisée dans tout le code source.
- `argparse` / `sys` / `os` / `pathlib` : Standard library.

**Dépendances tierces (installées via pip)** :
- `fastapi` : Version utilisée pour l'API. Aucune dépendance Windows spécifique.
- `uvicorn` : Serveur ASGI. Compatible multi-plateforme.
- `httpx` : Client HTTP asynchrone. Compatible Windows/Linux.
- `pydantic` / `pydantic_settings` : Modèles de données et configuration. `pydantic_settings` utilise `BaseSettings` avec `env_file` — fonctionnement standard.
- `python-dotenv` : Non utilisé explicitement (configuration via `pydantic_settings` directement).
- `psutil` : Non importé dans le code source MILES_API principal (signalé dans audit fiabilité comme "non disponible", remplacé par `tasklist` Windows).
- `aiofiles` : Non utilisé.
- `uvicorn[standard]` : Non vérifié séparément.

**Évaluation** : Toutes les dépendances tierces sont multi-plateforme. Aucune n'est spécifique à Windows au niveau du code source.

---

## 3. Compatibilité Linux

**Constat** : Aucun test d'exécution sous Debian 13 n'a été réalisé (pas d'environnement Debian disponible dans l'instance actuelle).

**Risques potentiels identifiés par analyse statique** :
1. **Chemins non portables** : Le code utilise des chemins relatifs ou absolus Windows dans `app/config.py` :
   - `MILES_DATABASE_PATH: str = "./data/miles.db"` — chemin relatif, fonctionnera si le répertoire de travail est correct.
   - `MILES_LOG_PATH: str = "./logs/miles.log"` — même remarque.
   - `CSV_PATH` dans les scripts : `r'MILES_API/reports/endurance_physical.csv'` — chemin historique abrégé.
   - `CSV_PATH` dans `diagnose_timing.py` : `r'MILES_API/reports/diagnose_timing.csv'` — chemin historique abrégé.

2. **Variables d'environnement** :
   - `app/config.py` lit via `pydantic_settings` à partir de `.env` : `MILES_API_HOST`, `MILES_API_PORT`, `ESP32_HOST`, etc.
   - Sous Linux, ces variables devraient être définies dans le fichier `.env` ou exportées dans le shell avant de lancer l'application.

3. **Signal d'arrêt** :
   - Sous Windows, l'arrêt est généralement via Ctrl+C dans le terminal ou le gestionnaire de tâches.
   - Sous Debian/Linux, `SIGINT` et `SIGTERM` sont gérés de la même manière par Python (le `lifespan` de FastAPI gère l'arrêt graceful).
   - Le code `app/main.py` possède un `lifespan` asynchrone qui appelle `esp32_monitor.stop()`, `esp32_client.close()` et `db.close()` — ce mécanisme est compatible Linux.

4. **SQLite** :
   - `app/services/database.py` utilise `sqlite3.connect(self.db_path)`.
   - SQLite est disponible nativement sur Linux et fonctionne identiquement.
   - **Risque mineur** : Si le fichier `miles.db` a été créé sous Windows avec des attributs de fichier particuliers, cela pourrait causer des avertissements au premier accès sous Linux, mais les données seront lisibles/écrivables.

5. **Journalisation** :
   - `app/main.py` utilise le logger Python standard.
   - Sous Linux, les journaux iront vers la sortie standard ou le fichier spécifié par `MILES_LOG_PATH` dans `./logs/miles.log`.
   - Aucune dépendance vers le système de journalisation de Windows (Event Log).

6. **Configuration réseau** :
   - `MILES_API_HOST: str = "127.0.0.1"` — écoute sur localhost, compatible partout.
   - `MILES_API_PORT: int = 8000` — port standard, compatible partout.
   - `ESP32_HOST: str = ""` — adresse à configurer localement.

7. **Architecture processeur** :
   - Le PC actuel est x86_64 (Windows 10/11).
   - Debian 13 supportera également l'architecture x86_64.
   - Si le déploiement cible un ARM (type Raspberry Pi), des vérifications spécifiques seraient nécessaires, mais le code Python pur ne comporte aucune contrainte d'architecture.

---

## 4. Gestion des permissions

**Sous Windows** (actuel) :
- Le script s'exécute avec les privilèges de l'utilisateur `iopjk`.
- Les fichiers `data/miles.db`, `logs/miles.log`, et les CSV sont enregistrés dans l'arborescence utilisateur.
- Les permissions sont celles par défaut de Windows.

**Sous Debian/Linux** :
- Le script s'exécutera avec les privilèges de l'utilisateur qui lance la commande.
- Les fichiers sont enregistrés dans les répertoires courants de l'utilisateur (pas besoin de `sudo` pour les fichiers utilisateur).
- Si le service systemd est créé (voir D3), il s'exécutera sous un utilisateur dédié (recommandé : `miles` ou `www-data`), avec des permissions en lecture/écriture sur les répertoires qui lui sont alloués.

**Évaluation** : Aucune barrière de permission majeure n'est anticipée. La seule adaptation sera le choix de l'utilisateur sous lequel le service tourne.

---

## 5. Signaux d'arrêt

**Compatibilité** :
- Le code `app/main.py` utilise `@asynccontextmanager` avec `lifespan`.
- Au réception de `SIGTERM` ou `SIGINT`, Python appelle la fonction d'arrêt du `lifespan`.
- Ce mécanisme est identique sous Windows et Linux.
- **Testé** : L'ancienne version du script endurance a été interrompue par Ctrl+C sans erreur fatale (sauf le bug I/O corrigé en M-038).

**Évaluation** : Gestion d'arrêt compatible.

---

## 5. Base de données SQLite

**Fichier** : `./data/miles.db` (chemin relatif) ou `data/miles.db` (tel que créé par `app/config.py`).

**Compatibilité** :
- SQLite3 est inclus dans Python 3.14.7.
- Le schéma (`CREATE TABLE IF NOT EXISTS ...`) est standard.
- Les `INSERT INTO ... VALUES (?, ?, ?, ?)` avec paramètres positionnels sont compatibles.
- **Risque identifié** : Sous Windows, le fichier database peut avoir des attributs de sécurité différents. Au premier accès sous Linux, cela pourrait générer un avertissement, mais les opérations d'écriture/relecture fonctionneront.

**Évaluation** : Risque très faible. Migration SQLite vers Linux sans modification du code.

---

## 6. Journalisation

**Fichier** : `./logs/miles.log` (chemin relatif) ou personnalisable via `MILES_LOG_PATH` dans `app/config.py`.

**Compatibilité** :
- Sous Linux, le fichier sera créé dans le répertoire de travail courant ou le chemin spécifié.
- Aucun verrouillage spécifique Windows n'est utilisé.
- Le code `try/except` autour des appels `conn.commit()` dans `database.py` masque d'éventuelles erreurs de verrouillage fichier, mais ces dernières sont rares sous Linux (système de fichiers plus performant pour le multi-processus).

**Évaluation** : Compatible.

---

## 7. Configuration réseau

**Sous Windows actuel** :
- `MILES_API_HOST: "127.0.0.1"` — écoute locale uniquement.
- `MILES_API_PORT: 8000`.
- `ESP32_HOST: ""` — réseau local Wi-Fi.
- CORS configuré sur `http://127.0.0.1:8000,http://localhost:8000`.

**Sous Debian/Linux** :
- Identiques : `127.0.0.1:8000` écoute locale.
- L'ESP32 reste accessible sur le même réseau Wi-Fi.
- La configuration CORS devrait être mise à jour si l'API est exposée sur une adresse IP différente de `127.0.0.1`.

**Recommandation** : Pour un déploiement sur Debian, vérifier que `MILES_CORS_ORIGINS` dans `.env` contient les origines autorisées (par défaut `http://127.0.0.1:8000,http://localhost:8000`).

---

## 8. Variables d'environnement

**Fichier** : `app/config.py` utilise `pydantic_settings` avec `env_file=".env"`.

**Variables lues** :
- `MILES_PROVIDER` — "remote" par défaut
- `MILES_REMOTE_BASE_URL` — "http://localhost:8000"
- `MILES_API_HOST` — "127.0.0.1"
- `MILES_API_PORT` — 8000
- `ESP32_HOST` — ""
- `ESP32_PORT` — 80
- `ESP32_TIMEOUT_SECONDS` — 3
- `ESP32_POLL_INTERVAL_SECONDS` — 5
- `MILES_API_VERSION` — "0.1.1"
- `MILES_ENV` — "development"
- `MILES_LOG_LEVEL` — "INFO"
- `MILES_LOG_PATH` — "./logs/miles.log"
- `MILES_CORS_ORIGINS` — "http://127.0.0.1:8000,http://localhost:8000"

**Sous Linux** :
- Les mêmes variables peuvent être placées dans un fichier `.env` à la racine du projet.
- Ou exportées en shell : `export MILES_API_HOST="127.0.0.1"` etc.
- **Identique** au fonctionnement Windows, à l'exception près que les chemins de fichier (`MILES_LOG_PATH`, `MILES_DATABASE_PATH`) devront être adaptés au système de fichiers Linux (chemins absolus ou relatifs corrects).

---

## 9. Dépendances natives

**Aucune dépendance native Windows** (C, C++, etc.) n'est utilisée dans le code Python principal MILES_API.

**Outils systèmeoccasionnellement utilisés dans les scripts** (pas dans le code applicatif) :
- `tasklist` (Windows) — remplacé par `ps` sous Linux (voir script de diagnostic M-036).
- `wmic` (Windows) — non utilisé dans le code MILES_API.
- PowerShell scripts (`scripts/*.ps1`) — non inclus dans MILES_API (ces scripts sont pour le compagnon/site web, pas pour l'API MILES_API).

**Conclusion** : Le code MILES_API v0.1.1 est **entièrement multi-plateforme** au niveau Python. Les seules adaptations nécessaires sous Debian concerneront :
1. Le fichier `.env` avec des chemins adaptés
2. Le fichier de service systemd (voir Phase D3)
3. Éventuellement les chemins de données (base de données, logs)

---

## 10. Architecture processeur du PC cible

**PC actuel** : 
- Architecture : x86_64 (64-bit)
- Système : Windows 10/11 (début 2026)
- Processeur :identifié via les propriétés système

**Debian 13** :
- Supporte nativement l'architecture x86_64.
- Le même ISO Debian 13 fonctionnera sur ce matériel sans modification du code MILES_API.

**Si le futur déploiement cible du matériel ARM** (ex: Raspberry Pi 5) :
- Debian 13 supporte ARM64.
- Le code Python pur ne poserait pas problème.
- Vérifier les bibliothèques natives (ici : aucune utilisée dans MILES_API).
- Les scripts Bash de diagnostic devraient être adaptés.

---

## 11. Synthèse compatibilité Debian

| Aspect | Statut | Notes |
|--------|--------|-------|
| Python 3.14.7 | Compatible | Version standard, aucunes fonctions Windows-specific |
| Dépendances Python | Compatibles | Toutes multi-plateforme (fastapi, uvicorn, httpx, pydantic) |
| Chemins de fichiers | À adapter | Chemins Windows absolus dans certains scripts ; chemins relatifs dans config.py |
| Variables d'environnement | Compatibles | Même structure `.env` sous Linux |
| SQLite | Compatible | Standard Python, fonctionnement identique |
| Journalisation | Compatible | Python standard, pas de Windows Event Log |
| Réseau | Compatible | `127.0.0.1:8000`, `ESP32_HOST` identiques |
| Signaux d'arrêt | Compatibles | SIGINT/SIGTERM gérés par Python |
| Dépendances natives | Aucune | Aucun DLL/C++ requis |
| Architecture processeur | x86_64 | Debian 13 supporte x86_64 nativement |

**Global** : MILES_API v0.1.1 est **thoriquement compatible** avec Debian 13. Les seules adaptations nécessaires sont :
1. S'assurer que le fichier `.env` a des chemins de fichiers adaptés à Linux
2. Créer un fichier de service systemd approprié (Phase D3)
3. Vérifier les chemins d'accès aux données au premier lancement

Aucune modification du code applicatif MILES_API v0.1.1 n'est requise pour la compatibilité Debian.

---

## 12. Corrections recommandées (non immédiates)

1. Dans `app/config.py`, envisager de rendre les chemins de données absolus ou de les calculer dynamiquement en fonction de `os.getcwd()` ou de la variable d'environnement `XDG_DATA_HOME`.
2. Documenter la création du fichier `.env` pour le déploiement Debian/Linux.
3. Vérifier le premier lancement sous Debian pour s'assurer que les chemins d'accès aux données sont corrects.
4. Créer le service systemd (Phase D3) avec l'utilisateur approprié.

**Gravité** : Faible à Moyenne — aucune n'empêche le fonctionnement sous Debian, mais quelques ajustements de configuration seront nécessaires.