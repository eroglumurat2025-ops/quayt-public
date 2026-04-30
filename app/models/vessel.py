"""
Quayt - Vessel Models
Database models for vessels, positions, and tracking events.
"""

from datetime import datetime
from app.utils.dt import now_utc
from sqlalchemy import (
    Integer, String, Float, DateTime, 
    ForeignKey, Boolean, Text, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional

from app.database import Base


class Vessel(Base):
    """
    Master record for a vessel.
    One row per unique IMO number.
    """
    __tablename__ = "vessels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Identifiers
    imo: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    mmsi: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)
    call_sign: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    
    # Basic info
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    ship_type: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    flag: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    
    # Dimensions (meters)
    length_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    width_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    
    # Capacity
    teu: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    # Relationships
    positions: Mapped[list["VesselPosition"]] = relationship(
        "VesselPosition", back_populates="vessel", cascade="all, delete-orphan"
    )
    subscriptions: Mapped[list["VesselSubscription"]] = relationship(
        "VesselSubscription", back_populates="vessel", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Vessel(imo={self.imo}, name='{self.name}')>"


class VesselPosition(Base):
    """
    Historical position records. 
    New row for each AIS position update.
    """
    __tablename__ = "vessel_positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    vessel_id: Mapped[int] = mapped_column(
        ForeignKey("vessels.id"), index=True, nullable=False
    )
    
    # Position data
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    speed_knots: Mapped[float] = mapped_column(Float, default=0.0)
    course_deg: Mapped[float] = mapped_column(Float, default=0.0)
    heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    nav_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Computed fields
    distance_to_port_nm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    zone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    
    # Timing
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    vessel: Mapped["Vessel"] = relationship("Vessel", back_populates="positions")

    __table_args__ = (
        Index("idx_position_vessel_time", "vessel_id", "timestamp"),
    )


class VesselSubscription(Base):
    """
    Tracks which vessels customers/agents want to monitor.
    When a subscribed vessel enters a zone, we notify the subscriber.

    Acente kullanici takip listesine eklerken customer_id ile baglanir;
    boylece login yapan acente sadece kendi taleplerini gorur.
    """
    __tablename__ = "vessel_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    vessel_id: Mapped[int] = mapped_column(
        ForeignKey("vessels.id"), index=True, nullable=False
    )

    # Acente / musteri bagi (login yapip kendi gemilerini gorebilmek icin).
    # Eski abonelikler null olabilir (geriye uyum).
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True,
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True,
    )

    # Subscriber info (free-form, customer/user yoksa fallback)
    subscriber_name: Mapped[str] = mapped_column(String(200), nullable=False)
    subscriber_email: Mapped[str] = mapped_column(String(200), nullable=False)

    # Preferences
    notify_perimeter: Mapped[bool] = mapped_column(Boolean, default=True)   # 50 NM yaklasma
    notify_near: Mapped[bool] = mapped_column(Boolean, default=True)        # 20 NM yakin
    notify_anchor: Mapped[bool] = mapped_column(Boolean, default=True)      # demir alaninda
    notify_berthing: Mapped[bool] = mapped_column(Boolean, default=True)    # yanasti
    notify_departure: Mapped[bool] = mapped_column(Boolean, default=False)  # cikti

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    vessel: Mapped["Vessel"] = relationship("Vessel", back_populates="subscriptions")


class VesselEvent(Base):
    """
    Zone transition events (e.g., vessel entered PERIMETER).
    Used for notifications and analytics.
    """
    __tablename__ = "vessel_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    vessel_id: Mapped[int] = mapped_column(
        ForeignKey("vessels.id"), index=True, nullable=False
    )
    
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    zone_from: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    zone_to: Mapped[str] = mapped_column(String(20), nullable=False)
    
    distance_nm: Mapped[float] = mapped_column(Float, nullable=False)
    eta_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    
    notifications_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    vessel: Mapped["Vessel"] = relationship("Vessel")