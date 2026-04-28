"""
Quayt - Database Setup
SQLAlchemy engine, session, and base model.

Uses SQLite for development. Switching to PostgreSQL is a 1-line change.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from typing import Generator

from app.config import settings


# SQLite-specific: need this flag for multi-threaded FastAPI
connect_args = (
    {"check_same_thread": False}
    if settings.DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=settings.DEBUG,  # logs SQL queries in debug mode
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


class Base(DeclarativeBase):
    """Base class for all database models."""
    pass


def get_db() -> Generator[Session, None, None]:
    """
    Dependency for FastAPI routes.
    Yields a database session and closes it after use.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """
    Tum tablolari olusturur (varsa atlar).

    Race condition fix: birden fazla uvicorn worker varsa eski versiyon
    iki worker da ayni anda CREATE TABLE calistirip biri DuplicateError
    aliyordu. PostgreSQL advisory lock ile lockla — bir worker calisir,
    digerleri bekler, sonra wake up edip create_all'i no-op olarak gorur.
    """
    # Import all models so they register with Base
    from app.models import (  # noqa: F401
        vessel, customer, calculation, container, service, tariff_rate, user,
        payment, invoice, yard, gate, berth, equipment, event_log,
        arrival_request, cfs, liquid, service_request, page_visit, tenant,
        email_log,
    )

    is_postgres = settings.DATABASE_URL.startswith("postgresql")

    if is_postgres:
        from sqlalchemy import text
        # Sabit lock id (hash("quayt.init_db") -> bigint).
        # Iki worker da ayni id ile lock ister: ilki alir, ikincisi bekler.
        LOCK_ID = 8472913526
        with engine.connect() as conn:
            conn.execute(text(f"SELECT pg_advisory_lock({LOCK_ID})"))
            try:
                Base.metadata.create_all(bind=engine)
            finally:
                conn.execute(text(f"SELECT pg_advisory_unlock({LOCK_ID})"))
                conn.commit()
    else:
        Base.metadata.create_all(bind=engine)

    print(f"[DB] Database initialized at: {settings.DATABASE_URL}")
