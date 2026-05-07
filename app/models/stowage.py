"""
Quayt - Stowage / BAPLIE / Container Move Models (Faz 2)

Konteyner gemilerinin bay-row-tier yerlesim plani ve operasyon hareketleri.

BAPLIE (Bay Plan / EDIFACT): UN/EDIFACT formatinda gemi konteyner stowage'i.
COARRI (Container Discharge/Load Report): operasyon sonrasi rapor formati.

Yasam dongusu:
  1. Acente inbound BAPLIE yukler -> StowagePlan (yon=inbound) + StowageSlot[]
  2. Operator drag-drop ile discharge sirasi belirler / outbound load atar
     -> StowagePlan (yon=outbound) yeni surum
  3. Vinc operatoru her hareket icin ContainerMove kaydi olusturur
     (manuel veya OCR/RFID otomatik)
  4. Sefer bitince outbound BAPLIE export edilir + COARRI raporu uretilir

Tablolar:
  - baplie_files            yuklenen / uretilen EDI dosyalari
  - stowage_plans           bir vessel_call icin yerlesim plani (versiyonlu)
  - stowage_slots           bay/row/tier hucreleri (cell)
  - container_moves         tek bir konteyner hareketi (discharge/load/restow)
  - crane_assignments       gemi-vinc eslesmesi (vardiya bazli)
  - vardiya_postalari       vardiya kaydi (00-08 / 08-16 / 16-24)
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Integer, String, Float, DateTime, Text, Boolean,
    ForeignKey, Index, JSON,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


# Sabitler
BAPLIE_FORMATLARI = ("BAPLIE_2_0", "BAPLIE_2_2", "BAPLIE_3_0", "COARRI", "MOVINS")
BAPLIE_YONLERI = ("inbound", "outbound", "actual", "coarri", "movins")
# 'actual' = gemiden alinan revize plan (BAPLIE'den farkli olabilir, comparison icin)
PARSE_STATUSLARI = ("pending", "success", "partial", "failed")

STOWAGE_PLAN_YONLERI = ("inbound", "outbound", "current")
STOWAGE_SLOT_DURUMLARI = (
    "empty",                  # bos hucre
    "onboard_inbound",        # gelen yukle dolu
    "discharged",             # bosaltildi (yard'a indi)
    "loaded",                 # yard'dan yuklendi (outbound)
    "onboard_outbound",       # giden yukle dolu (load complete)
    "restow_planned",         # restow plani var
)
SLOT_YON_TIPLERI = ("discharge", "load", "restow", "transit")  # transit=gecis (kalir)

MOVE_TIPLERI = ("discharge", "load", "restow_off", "restow_on", "shifting")


class BaplieFile(Base):
    """Yuklenen veya uretilen EDIFACT dosyasi (BAPLIE/COARRI/MOVINS)."""
    __tablename__ = "baplie_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )

    # Dosya bilgileri
    dosya_adi: Mapped[str] = mapped_column(String(255), nullable=False)
    dosya_format: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    yon: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    dosya_hash: Mapped[Optional[str]] = mapped_column(
        String(64), unique=True, nullable=True, index=True,
    )
    dosya_boyut: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Parse durumu
    parse_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True,
    )
    parser_version: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    parsed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    parse_log: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    konteyner_sayisi: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Ham metin (kucuk dosyalar icin DB'de tutulabilir; buyukleri filesystem'a)
    ham_metin: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Audit
    yukleyen_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )


class StowagePlan(Base):
    """Bir sefer icin gemi yerlesim plani — versiyonlu.

    Inbound = acentenin gonderdigi gelis plani.
    Outbound = terminalin uretigi cikis plani (discharge + new load).
    Current = anlik durum (operasyon sirasinda).
    """
    __tablename__ = "stowage_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    yon: Mapped[str] = mapped_column(
        String(20), nullable=False, default="inbound", index=True,
    )
    surum: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Kaynak BAPLIE (varsa)
    kaynak_baplie_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("baplie_files.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Aktif mi (current snapshot — sadece bir tane "current" olur sefer basina)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Sprint 16 Faz V — Sanal yukleme plan teyidi
    # Teyit edildikten sonra BAPLIE export edilip gemiye gonderilir,
    # operasyon teyit sonrasi yuklemeye baslanir
    teyit_edildi: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    teyit_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    teyit_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)


class StowageSlot(Base):
    """Bay/row/tier hucre (gemi cell).

    Slot kodu konvansiyonu (ISO 9711-1 / BAPLIE LOC+147):
      bbbrrtt = bay (3 hane) + row (2 hane) + tier (2 hane)
    Ornek: 0050286 -> bay=005, row=02, tier=86

    Bay: 001-999 (cift = 40', tek = 20' ozellikli)
    Row: 00-99 (00 ortada, cift sancak, tek iskele)
    Tier: 02-92 (02-08 deck alti, 80-92 deck ustu)
    """
    __tablename__ = "stowage_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    stowage_plan_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stowage_plans.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    # Lokasyon
    slot_kodu: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    bay: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    row: Mapped[int] = mapped_column(Integer, nullable=False)
    tier: Mapped[int] = mapped_column(Integer, nullable=False)
    deck_ustu: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Konteyner bilgisi (slot dolu ise)
    konteyner_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    container_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Konteyner ozellikleri (BAPLIE'den parse)
    iso_tip: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # 22G1, 42G1, ...
    boy_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 20, 40, 45
    operator_kod: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    pol: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # port of loading
    pod: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # port of discharge
    weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Bayraklar
    is_full: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_dg: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # dangerous goods
    is_reefer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_oog: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # out of gauge
    imdg_class: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    un_no: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Durum
    durum: Mapped[str] = mapped_column(
        String(30), default="onboard_inbound", nullable=False, index=True,
    )
    yon: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)

    # Operasyonel timestamp'ler
    discharged_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    loaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Ek not / serbest alan (BAPLIE'den parse edilemeyen FTX vb.)
    ftx_notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)

    __table_args__ = (
        Index("ix_stowage_slot_plan_kodu", "stowage_plan_id", "slot_kodu", unique=True),
        Index("ix_stowage_slot_plan_bay", "stowage_plan_id", "bay"),
    )


class ContainerMove(Base):
    """Tek konteyner hareketi (vinc move).

    Operasyon sirasinda her bir discharge/load/restow hareketi kaydedilir.
    Productivity KPI ve COARRI raporu icin temel veri.
    """
    __tablename__ = "container_moves"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    # Konteyner referansi
    konteyner_no: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    container_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Hareket
    hareket: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True,
    )

    # Slot referansi (gemi tarafi)
    slot_kodu: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    stowage_slot_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("stowage_slots.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Vinc + vardiya
    crane_assignment_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("crane_assignments.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    operator_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Yard tarafi (varsa)
    yard_slot_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("yard_slots.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # KPI alanlari
    sure_saniye: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ============ BAPLIE Mismatch Tracking ============
    # Saha tahliyesinde operatorun girdigi konteyner BAPLIE'deki ile farkli mi?
    # True ise expected_konteyner_no BAPLIE'deki orijinal degeri tutar.
    mismatch_baplie: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True,
    )
    expected_konteyner_no: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True,
    )


class CraneAssignment(Base):
    """Vinc gemi atamasi — vardiya bazli."""
    __tablename__ = "crane_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    equipment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("equipments.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )

    vardiya_postasi_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vardiya_postalari.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    basla: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # KPI auto-calculate (denormalized)
    hareket_sayisi: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class VardiyaPostasi(Base):
    """Vardiya kaydi — gun + posta (00-08 / 08-16 / 16-24)."""
    __tablename__ = "vardiya_postalari"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    tarih: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    posta: Mapped[str] = mapped_column(String(10), nullable=False)  # 00-08, 08-16, 16-24

    vardiya_amiri_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)

    __table_args__ = (
        Index("ix_vardiya_tarih_posta", "tarih", "posta", unique=True),
    )
