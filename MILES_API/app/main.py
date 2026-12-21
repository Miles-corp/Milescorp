"""Point d'entrée principal de l'API MILES.

Configure et expose l'application FastAPI avec toutes les routes,
la gestion du cycle de vie (démarrage/arrêt), et la surveillance
du fournisseur ESP32.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings, START_TIME
from app.providers.esp32 import ESP32Provider
from app.services.database import db
from app.services.device_monitor import esp32_monitor
from app.services.esp32_client import esp32_client
from app.routes import health, system, esp32, web, logs, sensors

logger = logging.getLogger("miles.ai_providers.remote")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Gère le cycle de vie de l'application.

    Démarre :
    - La base de données SQLite
    - Le client ESP32
    - Le connecteur de capteurs ou le moniteur historique

    Arrête proprement tout à l'extinction.
    """
    # --- Démarrage ---
    logger.info("Démarrage de MILES_API v%s", settings.MILES_API_VERSION)

    # Initialiser la base de données
    try:
        db._get_connection()
        logger.info("Base de données SQLite initialisée: %s", settings.MILES_DATABASE_PATH)
        db.log_event("startup", "Démarrage de l'API MILES")
    except Exception:
        db.close()
        logger.error("Initialisation SQLite impossible")
        raise

    connector = None
    try:
        if settings.MILES_ESP32_SENSORS_ENABLED:
            if not db.connector or not db._initialized:
                raise RuntimeError("ESP32 database unavailable")
            connector = ESP32Provider(settings, db)
            app.state.sensor_provider = connector
            connector.start()
        else:
            await esp32_monitor.start()
        yield
    finally:
        try:
            if connector:
                await connector.close()
                app.state.sensor_provider = None
            elif not settings.MILES_ESP32_SENSORS_ENABLED:
                await esp32_monitor.stop()
            await esp32_client.close()
            db.log_event("shutdown", "Arrêt de l'API MILES")
        finally:
            db.close()


# Création de l'application FastAPI
app = FastAPI(
    title="MILES_API",
    description="API centrale locale du projet MILES, assurant la communication entre le PC, l'ESP32, les interfaces logicielles et les futurs modules matériels et IA.",
    version=settings.MILES_API_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# Middleware CORS (restreint)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.MILES_CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Inclure les routes
app.include_router(health.router, prefix="/api/v1")
app.include_router(sensors.router)
app.include_router(system.router, prefix="/api/v1/system")
app.include_router(esp32.router, prefix="/api/v1/esp32")
app.include_router(web.router, prefix="/api/v1")
app.include_router(logs.router, prefix="/api/v1")


# Route racine
@app.get("/", tags=["root"], summary="Informations générales")
async def root():
    """Informations générales sur l'API MILES."""
    return {
        "service": "MILES_API",
        "version": settings.MILES_API_VERSION,
        "status": "running",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "endpoints": {
            "health": "/api/v1/health",
            "system_status": "/api/v1/system/status",
            "esp32_health": "/api/v1/esp32/health",
            "esp32_status": "/api/v1/esp32/status",
            "esp32_ping": "/api/v1/esp32/ping",
            "esp32_echo": "/api/v1/esp32/echo",
            "esp32_telemetry": "/api/v1/esp32/telemetry",
            "logs": "/api/v1/logs",
        },
    }
