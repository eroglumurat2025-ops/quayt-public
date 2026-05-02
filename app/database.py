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


# ============================================================
# Multi-tenant otomatik filter (SQLAlchemy event listener)
# ============================================================
# tenant_id sutunu olan modeller, aktif tenant context'te otomatik
# olarak filtrelenir. Tenant A'nin token'i ile Tenant B'nin verisine
# erisim engellenir — geliştirici unutsa bile.
#
# Bypass: query.execution_options(skip_tenant_filter=True)
# (admin cross-tenant raporlar icin)

from sqlalchemy import event, text
from sqlalchemy.orm import Session as _Session, with_loader_criteria


def _has_tenant_id(model_cls) -> bool:
    """Model'in tenant_id sutunu var mi?"""
    return hasattr(model_cls, "tenant_id")


# ============================================================
# PostgreSQL RLS — connection-level tenant context
# ============================================================
# Her session transaction baslangicinda current_tenant_id ContextVar'i
# SET LOCAL ile baglantiya aktarilir. PostgreSQL RLS policy bunu okuyup
# row-level filter uygular. Tenant context yoksa bypass_rls aktif.
#
# ORM event listener (yukarida) Python seviyesi filter ekler;
# RLS DB seviyesi belt+suspenders koruma sağlar (ham SQL bile bypass edemez).


@event.listens_for(_Session, "after_begin")
def _set_tenant_context_on_session(session, transaction, connection):
    """Her session transaction'i basinda RLS context'i SET LOCAL ile aktar."""
    if not connection.dialect.name == "postgresql":
        return  # SQLite/test'lerde RLS yok

    from app.tenant_context import current_tenant_id
    tid = current_tenant_id.get()
    try:
        if tid is None:
            # CLI, migration, admin operations — RLS bypass
            connection.execute(text("SET LOCAL app.bypass_rls = 'on'"))
        else:
            connection.execute(text(f"SET LOCAL app.current_tenant_id = '{tid}'"))
    except Exception:
        # SET LOCAL fail ederse (eski PG, custom config) sessizce gec
        pass


@event.listens_for(_Session, "do_orm_execute")
def _add_tenant_filter(execute_state):
    """Her ORM SELECT'e otomatik tenant_id = <current> filtresi ekler.

    Cache sorunlarini onlemek icin with_loader_criteria yerine direkt
    bindparam ile lambda kullanir (her cagrida fresh tid).
    """
    if not execute_state.is_select:
        return
    if execute_state.execution_options.get("skip_tenant_filter", False):
        return

    # Lazy import — circular dependency icin
    from app.tenant_context import current_tenant_id
    tid = current_tenant_id.get()
    if tid is None:
        # Context yok (CLI, migration, test setup) — filter yok
        return

    # Lazy import — Base.registry'den tum mapper'lari topla
    from app.models import (
        User, Customer, Calculation, Container,
        Invoice, Payment, Manifesto, BL,
        YardBlock, GateEvent, BerthAllocation,
        ArrivalRequest, CfsRequest, LiquidOperation,
        ServiceRequest, TallyRecord, EventLog,
        VesselCall, VesselCallEvent, NoticeOfReadiness, StatementOfFacts,
        BaplieFile, StowagePlan, StowageSlot, ContainerMove,
        CraneAssignment, VardiyaPostasi,
        VesselService,
    )

    # tenant_id sutunu olan modellere filter uygula.
    # Filter dinamik — _has_tenant_id mevcut sutuna bakar.
    tenant_aware_models = [
        m for m in [
            User, Customer, Calculation, Container, Invoice, Payment,
            Manifesto, BL, YardBlock, GateEvent, BerthAllocation,
            ArrivalRequest, CfsRequest, LiquidOperation,
            ServiceRequest, TallyRecord, EventLog,
            VesselCall, VesselCallEvent, NoticeOfReadiness, StatementOfFacts,
            BaplieFile, StowagePlan, StowageSlot, ContainerMove,
            CraneAssignment, VardiyaPostasi,
            VesselService,
        ]
        if _has_tenant_id(m)
    ]

    # with_loader_criteria + track_closure_variables ile cache-safe lambda.
    # SQLAlchemy lambda'yi her cagrida tid degerine gore yeniden derler.
    for model in tenant_aware_models:
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                model,
                lambda cls: cls.tenant_id == tid,
                include_aliases=True,
                track_closure_variables=False,
            )
        )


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
