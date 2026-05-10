"""
Quayt - Configuration Module
Reads environment variables from .env file
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Application settings loaded from environment variables."""

    # App metadata
    APP_NAME: str = os.getenv("APP_NAME", "Quayt")
    APP_VERSION: str = os.getenv("APP_VERSION", "0.1.0")
    DEBUG: bool = os.getenv("DEBUG", "False").lower() == "true"
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://quayt:quayt123@localhost:5432/quayt_db",
    )

    # Auth / JWT
    # IMPORTANT: production'da .env'de gerçek bir secret olmalı (en az 32 karakter rastgele)
    # Backward-compatible: eski kurulumlarda JWT_SECRET kullanilmis olabilir.
    SECRET_KEY: str = (
        os.getenv("SECRET_KEY")
        or os.getenv("JWT_SECRET")
        or "quayt-development-secret-change-in-prod-2026"
    )

    # AIS Stream API
    AISSTREAM_API_KEY: str = os.getenv("AISSTREAM_API_KEY", "")

    # Alsancak Port Coordinates (default geofence center)
    DEFAULT_PORT_LAT: float = 38.4399
    DEFAULT_PORT_LNG: float = 27.1490
    DEFAULT_PORT_NAME: str = "Alsancak Port, Izmir"

    # Geofence perimeter in nautical miles
    GEOFENCE_RADIUS_NM: float = 12.0


# Singleton instance
settings = Settings()
