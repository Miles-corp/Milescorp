"""Configuration de MILES_API via variables d'environnement.

Toutes les variables sont lues depuis le fichier .env ou l'environnement
du processus. Les valeurs par défaut sont conçues pour un développement
local sur localhost.
"""

import os
import time
from ipaddress import IPv4Address, IPv4Network
from pydantic import Field, model_validator
from app.models.esp32_sensors import DEVICE
from pydantic_settings import BaseSettings, SettingsConfigDict


# Temps de démarrage de l'API (défini au premier import du module config)
START_TIME = time.monotonic()


class Settings(BaseSettings):
    """Configuration de MILES_API.

    Les variables peuvent être surchargées par un fichier .env ou par
    l'environnement du processus.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # --- Fournisseur IA ---
    MILES_PROVIDER: str = "remote"
    MILES_REMOTE_BASE_URL: str = "http://localhost:8000"
    MILES_REMOTE_MODEL: str = "miles-default"
    MILES_REMOTE_TIMEOUT: int = 30
    MILES_REMOTE_API_KEY: str | None = None

    # --- Configuration fournisseur local ---
    MILES_LOCAL_BASE_URL: str = "http://localhost:11434"
    MILES_LOCAL_MODEL: str = "miles-local"
    MILES_LOCAL_TIMEOUT: int = 60
    MILES_LOCAL_API_KEY: str | None = None

    # --- Configuration API MILES ---
    MILES_API_HOST: str = "127.0.0.1"
    MILES_API_PORT: int = 8000
    MILES_API_VERSION: str = "0.2.0"
    MILES_ENV: str = "development"

    # --- Configuration ESP32 (firmware MILES_WIFI_TEST) ---
    ESP32_HOST: str = ""
    ESP32_PORT: int = 80
    ESP32_TIMEOUT_SECONDS: int = 3
    ESP32_POLL_INTERVAL_SECONDS: int = 5

    MILES_ESP32_SENSORS_ENABLED: bool = False
    MILES_ESP32_DEVICE_ID: str = ""
    MILES_SENSOR_TIMEOUT: float = Field(3, ge=0.1, le=30)
    MILES_SENSOR_INTERVAL: float = Field(2, ge=0.25, le=300)
    MILES_SENSOR_BACKOFF_MAX: float = Field(30, ge=1, le=600)

    @model_validator(mode="after")
    def check_connector(self):
        if self.MILES_ENV not in {"development", "test", "production"}:
            raise ValueError("Invalid MILES_ENV")
        if self.MILES_ENV == "production":
            from app.services.storage import DATABASE, LOG

            required = {
                "MILES_API_HOST", "MILES_API_PORT", "MILES_DATABASE_PATH", "MILES_LOG_PATH",
                "MILES_ESP32_SENSORS_ENABLED", "MILES_ESP32_DEVICE_ID", "ESP32_HOST",
                "ESP32_PORT", "MILES_SENSOR_INTERVAL", "MILES_SENSOR_TIMEOUT",
                "MILES_SENSOR_BACKOFF_MAX",
            }
            if not required.issubset(self.model_fields_set):
                raise ValueError("Incomplete production configuration")
            if (self.MILES_API_HOST != "127.0.0.1" or self.MILES_API_PORT != 18471
                    or self.MILES_API_VERSION != "0.2.0"
                    or self.MILES_DATABASE_PATH != str(DATABASE)
                    or self.MILES_LOG_PATH != str(LOG)
                    or not self.MILES_ESP32_SENSORS_ENABLED):
                raise ValueError("Invalid production configuration")
        if self.MILES_ESP32_SENSORS_ENABLED:
            if "ESP32_HOST" not in self.model_fields_set or not self.ESP32_HOST.strip():
                raise ValueError("Configure ESP32_HOST explicitly")
            ip = IPv4Address(self.ESP32_HOST)
            if not any(ip in IPv4Network(net) for net in (
                    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12",
                    "192.168.0.0/16", "169.254.0.0/16")):
                raise ValueError("ESP32 requires a local IPv4 address")
            if self.MILES_ENV == "production" and (ip.is_loopback or ip.is_link_local):
                raise ValueError("Production requires a private LAN device")
            if not DEVICE.fullmatch(self.MILES_ESP32_DEVICE_ID):
                raise ValueError("Missing or invalid expected ESP32 identity")
            if not 1 <= self.ESP32_PORT <= 65535 or self.MILES_SENSOR_BACKOFF_MAX < self.MILES_SENSOR_INTERVAL:
                raise ValueError("Invalid connector port or backoff")
        return self

    # --- Base de données SQLite ---
    MILES_DATABASE_PATH: str = "./data/miles.db"

    # --- Journaux ---
    MILES_LOG_LEVEL: str = "INFO"
    MILES_LOG_PATH: str = "./logs/miles.log"

    # --- Sécurité ---
    MILES_CORS_ORIGINS: str = "http://127.0.0.1:8000,http://localhost:8000"


# In production only systemd supplies configuration. Never load a nearby .env.
settings = Settings(_env_file=None) if os.getenv("MILES_ENV") == "production" else Settings()
