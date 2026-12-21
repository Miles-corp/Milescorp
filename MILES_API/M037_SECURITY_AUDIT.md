# Mission M-037 — Audit de Sécurité Défensif de MILES_API v0.1.1

## Portée

Audit statique du code source MILES_API v0.1.1, sans scan réseau actif ni exploitation.
Focus sur les configurations, les entrées/sorties, et les dépendances.
Aucune donnée sensible ni secret n'a été révélé durant l'audit.

---

## 1. Exposition Rése de l'API

### 1.1 Écoute Adresse

**Fichier**: `app/config.py`, ligne 44
```python
MILES_API_HOST: str = "127.0.0.1"
```
- **Évaluation**: L'API écoute par défaut sur `127.0.0.1` (localhost uniquement)
- **Risque**: Faible pour le déploiement local
- **Condition**: Si `MILES_API_HOST` est modifié sur une adresse IP externe, l'API devient accessible réseau

**Fichier**: `app/config.py`, ligne 50-51
```python
ESP32_HOST: str = ""
ESP32_PORT: int = 80
```
- **Évaluation**: À renseigner localement (plage 192.168.x.x)
- **Risque**: Aucun — plage réservée usage privé

### 1.2 Configuration CORS

**Fichier**: `app/main.py`, lignes 71-77
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.MILES_CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
```
- **Origines autorisées**: `http://127.0.0.1:8000,http://localhost:8000` (définissent dans config.py ligne 63)
- **Évaluation**: Restreint aux origines attendues
- **Moyenne**:
  - `allow_headers=["*"]` autorise tous les headers — potentiellement large
  - `allow_credentials=True` avec `allow_origins` restreint est acceptable
  - Méthodes limitées à GET/POST/OPTIONS (raisonnable)

### 1.3 Authentification

**Fichier**: `app/config.py`, lignes 31-35, 38-41
```python
MILES_REMOTE_API_KEY: str | None = None
MILES_LOCAL_API_KEY: str | None = None
```
- **Évaluation**: Les clés API sont définies à `None` par défaut
- **Risque**: Aucune authentification n'est requise par défaut
- **Condition**: Pour production, ces valeurs doivent être définies dans le fichier `.env`
- **Gravité**: Moyenne — manque d'authentification dans le déploiement actuel

### 1.4 URL Configurables

**Fichier**: `app/config.py` :
- `MILES_REMOTE_BASE_URL: str = "http://localhost:8000"` — fournisseur IA distant
- `ESP32_HOST: str = ""` — adresse ESP32
- Ces URL sont **statiques** (non entrées utilisateur runtime)

**Risque**: Si ces URLs sont modifiées vers des adresses externes malveillantes, les requêtes HTTP pourraient être redirigées.
**Atténuation**: Les URLs sont codées en dur et ne proviennent pas d'entrée utilisateur.

---

## 2. Validation des Entrées et des Réponses

### 2.1 Validation des Entrées (Side of API Routes)

**Routes ESP32** (`app/routes/esp32.py`) :
- `/echo` (POST) valide via modèle Pydantic `EchoRequest`
- Les autres routes GET ne prennent pas de body utilisateur
- **Évaluation**: Validation correcte pour les routes définies

**Routes Health** (`app/routes/health.py`) :
- Aucune entrée utilisateur
- **Évaluation**: Aucune entrée à valider

### 2.2 Validation des Réponses ESP32

**Fichier**: `app/services/esp32_client.py`, `_request()` méthode :
- Vérifie `resp.status_code >= 400` pour les erreurs HTTP
- Gère `json.JSONDecodeError` si la réponse n'est pas JSON valide
- Gère `httpx.TimeoutException`, `ConnectError`, `HTTPError`
- **Évaluation**: Gestion d'erreurs robuste
- **Moyenne**: La fonction `_request` retourne `data = None` en cas d'échec de parsing JSON, ce qui pourrait causer des `AttributeError` si les codes appelants n'ont pas de guards nil.

**Exemple** (`app/services/esp32_client.py`, santé méthode, ligne 118) :
```python
"firmware_version": data.get("firmware") if data else None,
```
- **Démontré**: Le code gère le cas `data = None` correctement.

### 2.3 Informations Sensibles dans les Réponses HTTP

**Observations** à partir des tests d'endurance :

| Point de terminaison | Données potentielles sensibles |
|---------------------|--------------------------------|
| `/api/v1/esp32/status` | `rssi` (puissance signal, publique), `uptime`, `free_heap` (mémoire) |
| `/api/v1/health` | `esp32_online`, `esp32_error` (état de connexion) |

**Évaluation** :
- `rssi` et `free_heap` sont des informations d'état standard, pas secrets
- `uptime` est couramment exposé par les appareils embarqués
- **Aucune donnée personnelle, clé API ou mot de passe** détectée dans les réponses

---

## 3. Protection des Journaux

### 3.1 Configuration Journaux

**Fichier**: `app/config.py`, lignes 59-60
```python
MILES_LOG_LEVEL: str = "INFO"
MILES_LOG_PATH: str = "./logs/miles.log"
```

**Fichier**: `app/main.py` :
- Aucune configuration de rotation de journal explicite
- Utilisation du logger standard Python

**Fichier**: `app/services/database.py`, `log_event()` méthode :
```python
try:
    # INSERT INTO system_events
    conn.commit()
except Exception:
    # Ne jamais faire planter l'API à cause d'une erreur de journalisation
    pass
```
- **Évaluation**: Les erreurs de journalisation sont atténuées — l'API ne plantera pas si la BD est pleine/verrouillée
- **Moyenne**: Les erreurs silencieuses masquent potentiellement des problèmes de débogage

### 3.2 Données dans la Base de Données

**Tables** (`app/services/database.py`) :
- `system_events` : Type d'événement, message, détails
- `esp32_state_changes` : Ancien/nouvel état, détails
- `communication_errors` : Route, type d'erreur, message

**Évaluation** :
- Aucun champ mot de passe, clé API ou donnée personnelle observé
- Les messages d'erreur contiennent des informations de débogage uniquement
- **Moyenne**: Les détails pourraient contenir de la trace d'erreur utilisateur si non nettoyés en amont

---

## 4. Gestion des Secrets

**Fichier**: `app/config.py`, lignes 35, 41 :
```python
MILES_REMOTE_API_KEY: str | None = None
MILES_LOCAL_API_KEY: str | None = None
```
- **Évaluation**: Aucune clé par défaut — les valeurs `None` signifient "non configuré"
- **Pour production**: Définir ces valeurs dans `.env` fichier
- **Gravité**: Faible — le code est conçu pour supporter des clés optionnelles

### 4.1 Fichier .env

**État** : Non vérifié si `.env` existe dans l'instance de test actuelle.
- **Note** : Le projet `.gitignore` inclut `.env` (voir M-036 publish restrictions)
- **Recommandation**: S'assurer que `.env` n'est jamais commité au dépôt

---

## 5. Permissions Fichiers

**État** : Répertoire `MILES_API/` contient :
- `data/miles.db` — base de données SQLite
- `logs/` — répertoire de journaux
- `.gitignore` — exclut `data/*.json`, `data/*.db`, `logs/*.log`

**Permissions** :
- Les CSV de test et rapports sont en état "untracked" (non commités)
- Les fichiers sources ont permissions par défaut du système

**Évaluation** :
- La base de données SQLite contient des événements système et état ESP32
- Aucun secret n'est stocké en clair dans la BD (observé)
- **Moyenne**: La DB pourrait contenir des messages d'erreur utilisateur si non nettoyés

---

## 6. Requêtes SQL Paramétrées

**Fichier**: `app/services/database.py` :

Toutes les requêtes utilisent des paramètres positionnels `?` :
```python
cursor.execute(
    "INSERT INTO system_events (timestamp, event_type, message, details) VALUES (?, ?, ?, ?)",
    (datetime.now(timezone.utc).isoformat(), event_type, message, details),
)
```
- **Évaluation**: **Correcte** — toutes les requêtes sont paramétrées
- **Gravité**: Aucune — protection contre injection SQL démontrée

---

## 7. Dépendances et Versions

**Fichier**: `app/config.py` :
```python
from pydantic_settings import BaseSettings, SettingsConfigDict
import httpx
```

**Dépendances notables** :
- `fastapi` / `uvicorn` : Framework API
- `pydantic_settings` : Gestion configuration
- `httpx` : Client HTTP asynchrone
- `sqlite3` : Base de données locale (standard library Python)

**Aucune dépendance native Windows** détectée dans le code (tout est multi-plateforme).
- `asyncio` : Standard library
- `time` : Standard library
- `json` : Standard library

---

## 8. Risques liés aux URL Configurables

| URL | Valeur par défaut | Risque | Atténuation |
|-----|-----------------|--------|-------------|
| `MILES_REMOTE_BASE_URL` | `http://localhost:8000` | Faible | Codée en dur, non utilisateur entrée |
| `ESP32_HOST` | vide | Faible | À renseigner localement |
| `MILES_API_HOST` | `127.0.0.1` | Faible | Écoute localhost uniquement |

**Conclusion** : Aucun risque démontré d'injection URL ou de redirection vers des serveurs externes malveillants dans la configuration actuelle.

---

## 9. Synthèse Sécurité

| Catégorie | Gravité | Statut |
|-----------|---------|--------|
| Exposition réseau | Moyenne | CORS restreint, écoute localhost |
| Authentification | Moyenne | Clés API None par défaut — à configurer pour prod |
| Validation entrées | Faible | Modèles Pydantic pour entrées utilisateur |
| Réponses ESP32 | Faible | Pas de données sensibles détectées |
| Journaux | Moyenne | Gestion d'erreurs basique |
| Secrets | Faible | Aucune clé par défaut, conçus pour .env |
| Permissions | Faible | Structure de fichiers correcte |
| SQL injection | Aucune | Toutes les requêtes paramétrées |
| URL configurables | Faible | Codées en dur, non utilisateur |

**Recommandations Prioritaires** :
1. Documenter la configuration `.env` requise pour le déploiement production
2. Considérer l'ajout d'authentification API clé pour le déploiement production
3. Ajouter rotation de journaux pour production
4. Maintenir la restriction CORS actuelle

---

## 10. Risques Hypothétiques (Non-démontrés)

| Risque | Probabilité | Impact | Note |
|--------|-------------|--------|------|
| Accès non autorisé si exposé réseau | Faible | Élevé | Si `MILES_API_HOST` changé d'`127.0.0.1` vers adresse externe |
| Fuite mémoire httpx client | Moyenne | Moyen | Client réutilisé, mais pas de mécanisme de fermeture automatique à l'extinction |
| Corrélation des données ESP32 avec utilisateur | Très faible | Faible | Données d'état (rssi, uptime) seulement, aucune donnée utilisateur |
| Attaque via endpoint /echo | Faible | Moyen | Validation Pydantic en place, nécessite payload malformé |

---

## 11. Corrections Recommandées (Non immédiates)

1. Ajouter exemple `.env` avec placeholders (sans valeurs réelles)
2. Optionnel : Ajouter authentification API clé pour production
3. Optionnel : Ajouter rotation de journaux (RotatingFileHandler)
4. Optionnel : Rendre `MILES_REMOTE_API_KEY` obligatoire en production
5. Optionnel : Ajouter guard `data is not None` dans tous les appels `data.get()` (démontré déjà géré)