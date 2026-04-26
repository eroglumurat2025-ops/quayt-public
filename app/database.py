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
    """Creates all tables defined in models."""
    # Import all models so they register with Base
    from app.models import (  # noqa: F401
        vessel, customer, calculation, container, service, tariff_rate, user,
    )

    Base.metadata.create_all(bind=engine)
    print(f"[DB] Database initialized at: {settings.DATABASE_URL}")
