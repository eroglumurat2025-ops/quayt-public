"""
Quayt — Work Order (Is Emri) — Faz 10a/b/c

ServiceRequest (talep) onaylanip is emri acildiginda olusan kayit.
Saha ekibi bu kayit uzerinden basla/duraklat/bitir der; tamamlandiginda
otomatik VesselService kaydi olusur — boylece tahakkuk akisi kapanir:

  ServiceRequest -> WorkOrder -> VesselService -> Calculation -> Invoice

State machine:
  acildi -> atandi -> basladi <-> duraklatildi -> tamamlandi -> onaylandi -> faturali
                                                              -> iptal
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


WORK_ORDER_DURUMLARI = (
    "acildi",          # WO acildi, henuz atama yok
    "atandi",          # ekipman + personel atandi, baslamadi
    "basladi",         # saha ekibi calismaya basladi
    "duraklatildi",    # ara verildi (yagmur, ariza, bekleme)
    "tamamlandi",      # is bitti, onay bekleniyor
    "onaylandi",       # acente/operasyon amiri onayladi
    "faturali",        # VesselService -> Calculation -> Invoice akisinda
    "iptal",           # iptal
)


class WorkOrder(Base):
    """Saha is emri — talepten saha gerceklesmesine kadar olan akis."""
    __tablename__ = "work_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Otomatik uretilen iş emri no — IE-2026-0001 format
    is_emri_no: Mapped[str] = mapped_column(
        String(30), unique=True, nullable=False, index=True,
    )

    # ============ Bagli kayitlar ============
    # Kaynak talep (varsa) — talep yoksa direkt iç açılan WO olabilir
    service_request_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("service_requests.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    # Hangi sefere ait
    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    # Hangi konteyner (varsa)
    container_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # ============ Hizmet tanimi ============
    # VesselService.HIZMET_TIPLERI ile uyumlu:
    # pilot|tug|bunker|provision|water|waste_marpol|lashing|pilotage_tax|other
    # ServiceRequest.kategori ile direkt eslesmeyen ek tipler de eklenebilir
    hizmet_tipi: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    baslik: Mapped[str] = mapped_column(String(200), nullable=False)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Oncelik: dusuk | normal | yuksek | acil
    oncelik: Mapped[str] = mapped_column(
        String(10), default="normal", nullable=False, index=True,
    )

    # ============ Atama ============
    # Tedarikci (firma) — Customer tablosundan
    tedarikci_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    tedarikci_unvan: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True,
    )

    # Ekipman (vinc, romorkor, vs.)
    equipment_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("equipments.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Atanan personel (liman tarafi sorumlu user — bigshot, lead)
    atanan_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    # Saha ekibi — JSON list of {user_id, ad_soyad, rol} snapshot'lari
    saha_ekibi: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # ============ Durum + zaman ============
    durum: Mapped[str] = mapped_column(
        String(20), default="acildi", nullable=False, index=True,
        server_default="acildi",
    )

    # Tahmini sure (dakika)
    tahmini_sure_dk: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Planlanan baslangic
    planlanan_basla: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Gercek zaman damgalari
    atandi_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    basladi_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duraklatildi_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duraklatma_sebebi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    tamamlandi_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    onaylandi_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    onaylayan_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    iptal_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    iptal_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Toplam aktif calisma suresi (saniye) — duraklatma harict
    aktif_sure_saniye: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Duraklatma kayitlari — JSON list of {basla, bitis, sebep}
    duraklamalar: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # ============ Sonuc / olcum ============
    # Saha ekibinin girdigi gerceklesen miktar (saat, ton, m3, vs.)
    miktar: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    birim: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    birim_fiyat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tutar: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    para_birimi: Mapped[str] = mapped_column(
        String(5), default="TRY", nullable=False,
    )

    # Tipi-spesifik detay (bunker yakit turu, pilot adi, vs.)
    detay: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Foto / belge linkleri
    foto_urls: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # Saha notlari (operatorun ekledigi)
    saha_notlari: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ============ Otomatik uretilenler ============
    # Tamamlandiginda olusan VesselService kaydi
    vessel_service_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vessel_services.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Audit
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc,
    )
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        Index("ix_wo_call_durum", "vessel_call_id", "durum"),
        Index("ix_wo_atanan_durum", "atanan_user_id", "durum"),
        Index("ix_wo_durum_oncelik", "durum", "oncelik"),
    )

    def __repr__(self) -> str:
        return f"<WorkOrder {self.is_emri_no} {self.hizmet_tipi} {self.durum}>"
