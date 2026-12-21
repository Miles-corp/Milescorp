# Mission M-037 — Audit Technique Intégral de MILES_API v0.1.1

## Diagramme d'Architecture Mermaid

```mermaid
graph TD
    %% API Layer
    subgraph API [FastAPI Application]
        direction TB
        M[Main Entry Point app/main.py]
        L[Lifespan Management]
        C[CORSMiddleware]
        RO1[Router health: /api/v1/health]
        RO2[Router system: /api/v1/system/status]
        RO3[Router esp32: /api/v1/esp32/*]
        RO4[Router web: /api/v1/web/*]
        RO5[Router logs: /api/v1/logs]
        ROOT[Root: /]
    end

    %% Services Layer
    subgraph Services [Services]
        direction TB
        DB[Database Service app/services/database.py]
        EC[ESP32 Client app/services/esp32_client.py]
        EM[ESP32 Monitor app/services/device_monitor.py]
    end

    %% Models Layer
    subgraph Models [Pydantic Models]
        direction TB
        HR[HealthResponse app/models/responses.py]
        SR[SystemStatus app/models/system.py]
        ER[ESP32Health app/models/esp32.py]
        ES[ESP32Status app/models/esp32.py]
        ET[ESP32Telemetry app/models/esp32.py]
        ER2[EchoRequest/Response app/models/esp32.py]
    end

    %% Configuration
    subgraph Config [Configuration]
        direction TB
        SET[Settings app/config.py]
        ENV[.env variables]
    end

    %% External Systems
    subgraph Ext [External Systems]
        direction TB
        ESP[ESP32 Physical Device ESP32_HOST]
        PC[Windows PC / Hardware]
        DB_FILE[SQLite Database ./data/miles.db]
        LOG_FILE[Log Files ./logs/]
    end

    %% Connections
    M --> L --> C
    M --> RO1 --> HR
    M --> RO2 --> SR
    M --> RO3 --> ES --> EC --> ESP
    M --> RO4
    M --> RO5
    M --> ROOT

    %% Service connections
    RO1 --> EM
    RO2 --> EM
    RO3 --> EM
    EC --> DB
    EM --> EC
    EM --> DB

    %% Configuration flows
    SET --> ESP32_HOST
    SET --> ESP32_PORT
    SET --> ESP32_TIMEOUT_SECONDS
    SET --> ESP32_POLL_INTERVAL_SECONDS
    SET --> MILES_API_HOST
    SET --> MILES_API_PORT
    SET --> MILES_CORS_ORIGINS

    %% Style
    classDef api fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    classDef service fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    classDef model fill:#fff3e0,stroke:#ef6c00,stroke-width:2px
    classDef config fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    classDef external fill:#eceff1,rgba(0,0,0,0.1),stroke:#546e78,stroke-width:1px,stroke-dasharray: 5 5
```

---

### Description de l'Architecture

**Couche API (FastAPI)** :
- Point d'entrée unique via `app/main.py`
- Cycle de vie (`lifespan`) : initialisation SQLite, démarrage surveillance ESP32, arrêt propre
- Middleware CORS restreint à localhost et l'API locale
- 6 routes organisées sous des routers avec préfixe `/api/v1`

**Couche de Services** :
- **Database** : SQLite avec 3 tables (system_events, esp32_state_changes, communication_errors)
- **ESP32 Client** : Client HTTP asynchrone avec réutilisation de connexion `httpx.AsyncClient`
- **ESP32 Monitor** : Tâche async qui sonde périodiquement l'ESP32, maintient l'état `is_available` et compte les transitions

**Modèles Pydantic** :
- **HealthResponse** : Santé globale de l'API
- **SystemStatus** : État complet incluant ESP32 et base de données
- **ESP32Health/ESP32Status/ESP32Telemetry** : Détails du firmware ESP32

**Configuration** :
- Toutes les variables via `pydantic_settings.BaseSettings` à partir de `.env`
- Par défauts pour développement local (localhost:8000, ESP32_HOST vide)
- Système de timeout configurables

**Système Externe** :
- ESP32 physique joignable à ESP32_HOST
- Base de données SQLite persistante
- Fichiers de journalisation

---

### Points d'Entée et de Sortie

| Composant | Point d'entrée | Sortie |
|-----------|---------------|--------|
| `app/main.py` | `uvicorn main:app` | Application FastAPI configurée |
| `esp32_client.py` | `ESP32Client()` | Client HTTP reusable |
| `device_monitor.py` | `esp32_monitor.start()` | Tâche async périodique |
| `database.py` | `Database(db_path)` | Connexion SQLite singleton |

---

### Routes HTTP Documentées

| Route | Méthode | Description | Modèle de réponse |
|-------|---------|-------------|------------------|
| `/api/v1/health` | GET | Santé API + état ESP32 | `HealthResponse` |
| `/api/v1/system/status` | GET | État système global | `SystemStatus` |
| `/api/v1/esp32/health` | GET | Santé du firmware ESP32 | `ESP32Health` |
| `/api/v1/esp32/status` | GET | État détaillé ESP32 | `ESP32Status` |
| `/api/v1/esp32/ping` | GET | Mesure latence HTTP | JSON dict |
| `/api/v1/esp32/echo` | POST | Test écho JSON | `ESP32EchoResponse` |
| `/api/v1/esp32/telemetry` | GET | Télémétrie ESP32 | `ESP32Telemetry` |
| `/api/v1/logs` | GET | Journaux système | Non modélisé |

---

### Dépendances Clé

- `fastapi` + `uvicorn` : Framework API
- `httpx` : Client HTTP asynchrone avec connexion réutilisée
- `pydantic_settings` : Configuration via variables d'environnement
- `sqlite3` : Base de données locale
- `asyncio` : Tâches de fond pour surveillance ESP32
- `logging` : Journalisation structurée