"""
Alembic env — Quayt configuration.

Quayt models are imported from app.database.Base + tüm app.models alt modülleri.
DATABASE_URL env'den alınır (.env veya container env).
"""

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool
from alembic import context

# Proje kökünü Python path'ine ekle ki app.* import edilebilsin
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Tum modelleri import et — Base.metadata onları görsün
from app.database import Base  # noqa: E402
from app.models import (  # noqa: E402, F401
    vessel, customer, calculation, container, service, tariff_rate, user,
    payment, invoice, yard, gate, berth, equipment, event_log,
    arrival_request, cfs, liquid, service_request, page_visit, tenant,
    email_log,
)

# Alembic Config object — alembic.ini'den
config = context.config

# DATABASE_URL env'den geliyorsa override et
db_url = os.getenv("DATABASE_URL")
if db_url:
    # SQLAlchemy 2.0+ postgresql:// kullan, postgres:// degil
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    config.set_main_option("sqlalchemy.url", db_url)

# Logging config (alembic.ini'den)
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Autogenerate'in kullanacagi metadata
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Offline mode — sadece SQL output uretir, DB'ye baglanmaz."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,  # Sutun tipi degisikliklerini de yakala
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Online mode — gercek DB baglantisi ile migration calistir."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
