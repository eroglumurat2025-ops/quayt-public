"""
Container, BL, Manifesto models.
Core entities for port operations.
"""

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, Date, ForeignKey, Text, Index
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


# ============================================================
# MANIFESTO (upload record)
# ============================================================

class Manifesto(Base):
    """
    A manifesto upload. One file = one manifesto record.
    Keeps audit trail: who uploaded, when, from what file.
    """
    __tablename__ = "manifestos"

    id = Column(Integer, primary_key=True)
    # Multi-tenant izolasyon
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Source file info
    dosya_adi = Column(String(255), nullable=False)
    dosya_boyut = Column(Integer, nullable=True)  # bytes
    dosya_hash = Column(String(64), unique=True, nullable=False, index=True)  # SHA256
    dosya_format = Column(String(20), nullable=False)  # pdf, xlsx, txt, coprar, baplie, codeco...
    
    # Parsing info
    parser_version = Column(String(20), nullable=True)
    parsed_at = Column(DateTime(timezone=True), nullable=True)
    parse_status = Column(String(20), default="pending")  # pending, success, partial, failed
    parse_log = Column(Text, nullable=True)  # errors, warnings
    
    # Content metadata (extracted)
    manifesto_no = Column(String(100), nullable=True, index=True)
    gemi_adi = Column(String(200), nullable=True, index=True)
    sefer_no = Column(String(100), nullable=True)
    gemi_gelis = Column(Date, nullable=True)
    gemi_gidis = Column(Date, nullable=True)
    acente = Column(String(200), nullable=True)
    
    # Stats
    toplam_konteyner = Column(Integer, default=0)
    toplam_bl = Column(Integer, default=0)
    
    # Audit
    yukleyen = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Vessel Call (sefer) baglantisi — opsiyonel; backfill sonrasi
    # operasyonel kayitlar VesselCall'a baglanir.
    vessel_call_id = Column(
        Integer, ForeignKey("vessel_calls.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    bls = relationship("BL", back_populates="manifesto", cascade="all, delete-orphan")
    containers = relationship("Container", back_populates="manifesto", cascade="all, delete-orphan")


# ============================================================
# BILL OF LADING
# ============================================================

class BL(Base):
    """
    Bill of Lading (Konşimento). One BL can have multiple containers.
    """
    __tablename__ = "bls"

    id = Column(Integer, primary_key=True)
    # Multi-tenant izolasyon
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )
    manifesto_id = Column(Integer, ForeignKey("manifestos.id"), nullable=True, index=True)
    
    bl_no = Column(String(100), nullable=False, index=True)
    bl_tipi = Column(String(20), nullable=True)  # MBL, HBL (Master/House)
    
    # Shipper / Consignee / Notify
    shipper = Column(String(500), nullable=True)
    consignee = Column(String(500), nullable=True)
    notify_party = Column(String(500), nullable=True)
    
    # Routing
    pol = Column(String(100), nullable=True)  # Port of Loading
    pod = Column(String(100), nullable=True)  # Port of Discharge
    final_destination = Column(String(200), nullable=True)
    
    # Commercial
    acente = Column(String(200), nullable=True, index=True)
    musteri_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    
    # Cargo description
    cargo_description = Column(Text, nullable=True)
    agirlik_kg = Column(Float, nullable=True)
    olcu_m3 = Column(Float, nullable=True)
    paket_sayisi = Column(Integer, nullable=True)
    paket_tipi = Column(String(50), nullable=True)
    
    # Regime (rejim)
    rejim = Column(String(20), nullable=True)  # ithal, ihrac, transit
    
    aciklama = Column(Text, nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    manifesto = relationship("Manifesto", back_populates="bls")
    containers = relationship("Container", back_populates="bl", cascade="all, delete-orphan")
    customer = relationship("Customer")

    __table_args__ = (
        Index("ix_bl_no_manifesto", "bl_no", "manifesto_id"),
    )


# ============================================================
# CONTAINER
# ============================================================

class Container(Base):
    """
    Physical container. Has full lifecycle tracking via ContainerEvent.
    """
    __tablename__ = "containers"

    id = Column(Integer, primary_key=True)
    # Multi-tenant izolasyon
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )
    # Optimistic locking — concurrent edit conflict yakalama
    version = Column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}

    manifesto_id = Column(Integer, ForeignKey("manifestos.id"), nullable=True, index=True)
    bl_id = Column(Integer, ForeignKey("bls.id"), nullable=True, index=True)
    
    # Container identification
    konteyner_no = Column(String(20), nullable=False, index=True)  # e.g. TCLU1234567
    iso_kod = Column(String(4), nullable=True)  # e.g. 22G1, 45R1
    
    # Size & Type
    tip = Column(String(10), nullable=False)  # 20, 40, 45
    sinif = Column(String(10), default="gp")  # gp, hc, rf, oog, tk, fr, ot, bd
    
    # Status
    durum = Column(String(10), nullable=False, index=True)  # dolu, bos
    rejim = Column(String(20), nullable=True)  # ithal, ihrac, transit, vagon
    
    # Physical
    mhlo_kg = Column(Float, nullable=True)  # Max ladeable weight
    net_agirlik_kg = Column(Float, nullable=True)
    darak_agirlik_kg = Column(Float, nullable=True)  # Tare
    
    # Sealing
    muhur_no = Column(String(50), nullable=True)
    muhur2_no = Column(String(50), nullable=True)
    
    # Cargo
    cargo_description = Column(Text, nullable=True)
    imco_class = Column(String(20), nullable=True)  # Dangerous goods
    un_no = Column(String(10), nullable=True)
    
    # OOG dimensions
    oog_over_length_cm = Column(Float, nullable=True)
    oog_over_width_cm = Column(Float, nullable=True)
    oog_over_height_cm = Column(Float, nullable=True)
    
    # Reefer
    reefer_set_temp = Column(Float, nullable=True)
    reefer_vent = Column(String(10), nullable=True)
    reefer_humidity = Column(Float, nullable=True)
    
    # POL/POD (overrides BL if set)
    pol = Column(String(100), nullable=True)
    pod = Column(String(100), nullable=True)
    
    aciklama = Column(Text, nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    manifesto = relationship("Manifesto", back_populates="containers")
    bl = relationship("BL", back_populates="containers")
    events = relationship("ContainerEvent", back_populates="container", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_cont_no_manifesto", "konteyner_no", "manifesto_id"),
    )


# ============================================================
# CONTAINER EVENT (lifecycle tracking)
# ============================================================

class ContainerEvent(Base):
    """
    Physical movements of a container. Used for ardiye calculation,
    gate pass, discharge/load operations, etc.
    """
    __tablename__ = "container_events"

    id = Column(Integer, primary_key=True)
    container_id = Column(Integer, ForeignKey("containers.id"), nullable=False, index=True)
    
    # Event type
    tip = Column(String(30), nullable=False, index=True)
    # Types: GATE_IN, GATE_OUT, DISCHARGE, LOAD, SHIFTING, INSPECTION,
    #        STUFFING, STRIPPING, REEFER_PLUG, REEFER_UNPLUG,
    #        WASH, SEAL_CHECK, WEIGHING, CUSTOMS_HOLD, CUSTOMS_RELEASE
    
    # When & Where
    zaman = Column(DateTime(timezone=True), nullable=False, index=True)
    konum = Column(String(100), nullable=True)  # Yard position, gate, berth
    
    # Who
    operator = Column(String(100), nullable=True)
    sirket = Column(String(100), nullable=True)  # TIR company, stevedore
    
    # Reference
    hesap_id = Column(Integer, ForeignKey("calculations.id"), nullable=True, index=True)  # If linked to a calc
    tir_plaka = Column(String(20), nullable=True)
    soforler = Column(String(200), nullable=True)
    
    aciklama = Column(Text, nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    container = relationship("Container", back_populates="events")