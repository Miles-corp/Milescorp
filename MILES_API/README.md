# MILES_API — Interface API centrale du projet MILES

> M048.2-S — Sans `ESP32_HOST`, le client matériel signale son indisponibilité sans envoyer de requête. Configurer cette variable dans le `.env` local ou dans le processus. Le connecteur réel exige aussi `MILES_ESP32_SENSORS_ENABLED=true` et `MILES_ESP32_DEVICE_ID`. Pour les scripts physiques, fournir `ESP32_HOST` dans le processus de diagnostic et `--esp32-url` au lanceur d’endurance. Les adresses de documentation sont fictives.

> Branche de développement v0.2.0 · [Connecteur ESP32 M046](M046_CONNECTOR.md) · [Migration SQLite v3](M046_MIGRATION.md) · [Qualification hors ligne](../MILES_M046_QUALIFICATION_REPORT.md). Le connecteur est désactivé par défaut. La documentation historique ci-dessous concerne la version stable.

Version : **0.1.1**

MILES_API est l'API centrale du projet MILES, un assistant personnel intelligent
hybride distant/local. Elle sert de pont entre le CLI Python, l'interface web,
le fournisseur IA et le matériel embarqué (ESP32).

## Architecture

```
┌─────────────┐      HTTP       ┌──────────────────┐
│   CLI       │ ◄──────────────► │   MILES_API      │
│  (Python)   │   HTTP/JSON       │  (FastAPI,      │
└─────────────┘                   │   uvicorn)       │
                                  │                  │
                                  ▼                  ▼
                          ┌─────────────────┐   ┌─────────┐
                          │   ESP32-S3      │   │  SQLite │
                          │  (Wi-Fi, port   │   │  (local)│
                          │   80)           │   │         │
                          └─────────────────┘   └─────────┘
```

## Prérequis

- Python 3.10+
- pip et venv
- Aucun paquet système supplémentaire sous Linux

## Installation

### Cloner le dépôt

```bash
git clone https://github.com/Miles-corp/Milescorp.git
cd Milescorp/MILES_API
```

### Créer l'environnement virtuel

```bash
python -m venv .venv
```

Sous Linux :
```bash
source .venv/bin/activate
```

Sous Windows (PowerShell) :
```powershell
.venv\Scripts\Activate.ps1
```

### Installer les dépendances

```bash
pip install -r requirements.txt
```

Pour les tests :
```bash
pip install -r requirements-dev.txt
```

### Configurer l'environnement

Copiez le fichier d'exemple :

```bash
cp .env.example .env
```

Puis éditez `.env` avec vos valeurs (notamment `ESP32_HOST` pour contacter un ESP32).

## Lancer l'API

### Depuis le dossier MILES_API

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

L'API sera accessible sur :
- http://127.0.0.1:8000/
- http://127.0.0.1:8000/docs (documentation Swagger)
- http://127.0.0.1:8000/api/v1/health

## Routes disponibles

| Méthode | Route | Description |
|---|---|---|
| GET | `/` | Informations générales |
| GET | `/api/v1/health` | Santé de l'API |
| GET | `/api/v1/system/status` | État du système |
| GET | `/api/v1/esp32/health` | Santé du fournisseur ESP32 |
| GET | `/api/v1/esp32/status` | État détaillé de l'ESP32 |
| GET | `/api/v1/esp32/ping` | Mesure de latence HTTP |
| POST | `/api/v1/esp32/echo` | Échange JSON avec l'ESP32 |
| GET | `/api/v1/esp32/telemetry` | Télémétrie de l'ESP32 |
| GET | `/api/v1/logs` | Événements récents |

## Exemples de requêtes

### Santé de l'API

```bash
curl http://127.0.0.1:8000/api/v1/health
```

Réponse :
```json
{
  "status": "ok",
  "service": "MILES_API",
  "version": "0.1.1",
  "uptime_seconds": 120.5,
  "esp32_online": true,
  "esp32_error": null,
  "ia_available": false
}
```

### État de l'ESP32

```bash
curl http://127.0.0.1:8000/api/v1/esp32/status
```

Réponse :
```json
{
  "device_id": "02:00:00:00:00:01",
  "firmware": "MILES_WIFI_TEST 1.2.1",
  "chip": "ESP32-D0WD-V3",
  "chip_cores": 2,
  "chip_revision": 3,
  "wifi_status": "connected",
  "ip": "192.0.2.10",
  "gateway": "192.0.2.20",
  "subnet_mask": "255.255.255.0",
  "mac_address": "02:00:00:00:00:01",
  "rssi": -45,
  "wifi_channel": 11,
  "uptime_ms": 86400000,
  "uptime": "1 jour 00:00:00",
  "connect_time_ms": 1200,
  "free_heap": 228220,
  "request_count": 17829,
  "reconnect_count": 2,
  "reconnect_attempts": 2
}
```

### Écho JSON

```bash
curl -X POST http://127.0.0.1:8000/api/v1/esp32/echo \
  -H "Content-Type: application/json" \
  -d '{"test":"hello","value":42}'
```

## Tests

### Tests unitaires (sans ESP32)

```bash
python -m pytest tests/
```

### Test d'intégration (avec ESP32 physique)

```bash
python scripts/test_integration.py
```

## Déploiement Debian 13

Voir `deployment/README.md` pour la procédure complète de déploiement avec systemd.

## Limites actuelles

- L'API écoute sur `127.0.0.1` par défaut (localhost uniquement).
- Aucune authentification n'est implémentée (à ajouter ultérieurement).
- Le module IA n'est pas encore intégré (toujours `ia_available: false`).
- Aucune commande matérielle active n'est exposée dans cette version.

## Fonctionnalités prévues

- Authentification par jeton (JWT)
- Intégration du module IA distant
- Contrôle d'outils distants (action_list_files, action_read_file, etc.)
- Interface web d'administration
