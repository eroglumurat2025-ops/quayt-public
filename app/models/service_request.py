"""
Quayt - Genel Talep + Puantor Modelleri
Faz 2C.4 ve 2C.5

ServiceRequest: musteri/acente acık talep — genel amacli
    (orn 'reefer plug istegi', 'OOG yer talebi', 'rapor talebi')

TallyRecord: puantor (kontrol/sayim) kaydı
    - Kapi puantoru: gate-in/out aninda gormeyle dogrulama
    - CFS puantoru: dolum/bosaltimda paket sayimi
    - Yard puantoru: stok kontrol
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, DateTime, Text, ForeignKey, Float, Index, JSON, Boolean,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ServiceRequest(Base):
    """Genel servis/operasyon talebi."""
    __tablename__ = "service_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    talep_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)

    # Kategori (operasyon hizmet talepleri):
    #   ic_bosaltma | ic_dolum | dolu_cikis | muayene | tam_tespit |
    #   aktarma_kapali_depo | ilaclama | yikama | tamir | numune_alma
    # Eski genel talepler (geri uyumluluk):
    #   ekipman | izin | rapor | ozel_islem | sikayet | diger |
    #   stuffing | stripping
    kategori: Mapped[str] = mapped_column(String(30), nullable=False, index=True)

    # BL referansi (acente stuffing/stripping icin BL detayli)
    bl_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)

    # Planlanan operasyon tarihi (musteri tarafindan istenen)
    # 3. sahis kurali: bugun+1, 17:00 sonrasi bugun+2
    planlanan_tarih: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)

    # Sprint 16 Faz III — Vardiya secimi:
    #   '1' -> 08:00-16:00 (1.vardiya)
    #   '2' -> 16:00-24:00 (2.vardiya)
    # Puantor posta bekleme bu saatlere gore baslatir/bitirir
    vardiya: Mapped[Optional[str]] = mapped_column(String(1), nullable=True)

    # Sprint 16 Faz V ek — Acente gemi operasyon talebi alanlari
    # kategori = 'gemi_operasyon' icin doldurulur
    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("vessel_calls.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    # tahliye | yukleme | her_ikisi
    operasyon_tipi: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    tahliye_adet: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    yukleme_adet: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vinc_sayisi: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # JSON: {"pilot_giris":bool,"pilot_cikis":bool,"tug_giris":bool,"tug_cikis":bool,
    #        "lashing":bool,"su":bool,"marpol":bool,"bunker":bool,
    #        "yanasma_talebi":bool,"kalis_talebi":bool,
    #        "vardiyalar":[1,2,3], "notes":str}
    ek_hizmetler: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Sprint 16 Faz V ek2 — Posta talebi tarih araligi
    tarih_basla: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    tarih_bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Faz 22+ — Manuel gemi yanasma talebi (musteri sistemde sefer kaydi yokken
    # yanasma talep edebilsin diye). vessel_call_id YOKKEN doldurulur.
    # Liman tarafi onayladiginda bu bilgilerle vessel_calls kaydi acar.
    manuel_gemi_adi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    manuel_imo: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    manuel_eta: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    manuel_acente: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    manuel_sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Odeme durumu — 3. sahis musteriler icin onemli:
    # 'beklemede' (varsayilan, henuz odeme yok) | 'onaylandi' (odeme alindi/anlasmali musteri) | 'iptal'
    # 3. sahis: planlanan_tarih bir gun oncesi 17:00'a kadar onaylanmazsa iptal
    odeme_durumu: Mapped[str] = mapped_column(
        String(20), default="onaylandi", nullable=False, index=True,
        server_default="onaylandi",
    )

    # Durum: yeni | atandi | islemde | tamamlandi | reddedildi | iptal
    durum: Mapped[str] = mapped_column(
        String(20), default="yeni", nullable=False, index=True
    )

    # Oncelik: dusuk | normal | yuksek | acil
    oncelik: Mapped[str] = mapped_column(
        String(10), default="normal", nullable=False, index=True
    )

    baslik: Mapped[str] = mapped_column(String(200), nullable=False)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Talep eden
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    iletisim_adi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    iletisim_telefon: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    iletisim_eposta: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Atanan kullanici (liman tarafi) — string (backwards compat)
    atanan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    # Atanan kullanici FK (Vardiya Yonetimi icin) — yanasma/posta taleplerinin
    # CFS Request ve WorkOrder ile ayni atama mantigini paylasmasi icin.
    atanan_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Iliskili kayitlar (opsiyonel)
    container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("containers.id"), nullable=True, index=True
    )
    calculation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("calculations.id"), nullable=True, index=True
    )

    yanit: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    kapanma_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ============ Sprint 16 — Yuk + paketleme + secili konteyner ============
    # Acente talep zorunlu:
    #   bl_no, yuk_cinsi, paketleme_tipi, kap_adet, tonaj_kg,
    #   konteyner_adet, konteyner_tipi (ISO kod opsiyonel)
    # 3.sahis: secili_konteynerler veya bl_no zorunlu
    yuk_cinsi: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    paketleme_tipi: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    kap_adet: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tonaj_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Acente konteyner detayi
    konteyner_adet: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    konteyner_tipi: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # '20' / '40' / '45'
    iso_kod: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # 22G1, 42G1, 45R1
    # 3.sahis konteyner secimi — JSON list[int] (Container.id'ler)
    secili_konteynerler: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    # Talep aninda hesaplanmis hizmetler (snapshot — onaya kadar kalir)
    hizmet_hesabi_snapshot: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # ============ Faz 14b — Online sanal POS odeme ============
    # 3.sahis musteri portal'dan "Online Ode" tikladiginda doldurulur
    payment_provider: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True,
    )  # 'mock' / 'iyzico' / 'paytr'
    payment_session_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, index=True,
    )
    payment_transaction_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True,
    )
    payment_status: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True,
    )  # pending / success / failed / cancelled
    payment_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    payment_paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    payment_card_masked: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    payment_raw_response: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    talep_tarihi: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    tamamlanma_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    customer = relationship("Customer")
    container = relationship("Container")

    __table_args__ = (
        Index("ix_servreq_durum_tarih", "durum", "talep_tarihi"),
        Index("ix_servreq_atanan", "atanan_kullanici", "durum"),
    )

    def __repr__(self):
        return f"<ServiceRequest {self.talep_no} {self.kategori} {self.durum}>"


class TallyRecord(Base):
    """
    Puantor kaydi — operasyonel kontrol noktasi.
    Birinin (puantor) bir noktayi sayim/kontrol kaydi.
    """
    __tablename__ = "tally_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Kontrol noktasi: kapi | cfs | yard | gemi | tank
    nokta: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Operasyon ilgisi
    container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("containers.id"), nullable=True, index=True
    )
    konteyner_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    arrival_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("arrival_requests.id"), nullable=True, index=True
    )
    cfs_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cfs_requests.id"), nullable=True, index=True
    )
    # Sprint 16 Faz II — multi-konteyner CFS: hangi konteyner satirina bagli
    cfs_container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cfs_containers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Sayim: paket adet, agirlik, durum, vs
    sayim_adet: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sayim_agirlik_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    durum_tespit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    # 'saglam', 'hasarli', 'eksik', 'fazla', 'mufeze_acik', vs.

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    fotograf_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # ============ Sprint 16 — Kapsamli tespit alanlari ============
    # Hasar (var/yok summary; detaylar 'detay' JSON'da: hasar_tipleri[], hasar_yerleri[], hasar_boyut)
    hasar_var: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # Muhur durumu (detay JSON'da muhur_no_musteri/acente/liman/gumruk)
    muhur_durumu: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # 'saglam' | 'kirik' | 'kayip' | 'degisik'
    # Tartim
    brut_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    vgm_onayli: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # DG/Reefer summary (detaylar 'detay' JSON'da)
    dg_var: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    reefer_durumu: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # 'calisiyor' | 'kapali' | 'arizali' | 'yok'
    # Multi-upload
    foto_urls: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    belge_urls: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    # Esnek detay JSON: hasar_tipleri[], hasar_yerleri[], muhur_no'lar, reefer detay,
    # DG detay (imo_class, un_no, etiket_saglam), operasyonel flag'ler
    # (ilaclama_gerekli, yikama_gerekli, tamir_gerekli, numune_alindi)
    detay: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    puantor: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    zaman: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    container = relationship("Container")

    __table_args__ = (
        Index("ix_tally_nokta_zaman", "nokta", "zaman"),
    )

    def __repr__(self):
        return f"<Tally {self.nokta} {self.puantor} {self.zaman}>"
