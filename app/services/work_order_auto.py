"""
Quayt — Otomatik Is Emri (Work Order) olusturma — Faz 10h

Acente/3.sahis musterilerin actigi ServiceRequest onaylandiginda otomatik
WorkOrder olusturur. Boylece operator manuel /promote yapmaya gerek kalmaz.

Tetikleyici noktalar:
  1. portal.create_request: Acente acar (odeme_durumu='onaylandi') -> otomatik WO
  2. operations.sr_odeme_onay: 3.sahis odemesi onaylanir -> otomatik WO

Idempotency: ayni service_request_id icin zaten WO varsa atla.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models import (
    ServiceRequest, WorkOrder, User,
)


# ServiceRequest.kategori -> WorkOrder.hizmet_tipi mapping
# (VesselService.HIZMET_TIPLERI ile uyumlu olmali)
KATEGORI_HIZMET_MAP = {
    "ic_bosaltma": "other",
    "ic_dolum": "other",
    "dolu_cikis": "other",
    "muayene": "other",
    "tam_tespit": "other",
    "aktarma_kapali_depo": "other",
    "ilaclama": "other",
    "yikama": "other",
    "tamir": "other",
    "numune_alma": "other",
    "stuffing": "lashing",
    "stripping": "lashing",
    # Eski genel talepler (geri uyumluluk)
    "ekipman": "other",
    "izin": "other",
    "rapor": "other",
    "ozel_islem": "other",
    "sikayet": "other",
    "diger": "other",
}


def _generate_is_emri_no(db: Session) -> str:
    """IE-YYYY-NNNN format."""
    yil = datetime.utcnow().year
    prefix = f"IE-{yil}-"
    last = (
        db.query(WorkOrder)
        .filter(WorkOrder.is_emri_no.like(f"{prefix}%"))
        .order_by(desc(WorkOrder.id))
        .first()
    )
    next_n = 1
    if last:
        try:
            n = int(last.is_emri_no.rsplit("-", 1)[1])
            next_n = n + 1
        except Exception:
            next_n = (last.id or 0) + 1
    return f"{prefix}{next_n:04d}"


def auto_create_work_order_for_request(
    db: Session,
    sr: ServiceRequest,
    *,
    created_by_user: Optional[User] = None,
    vessel_call_id: Optional[int] = None,
) -> Optional[WorkOrder]:
    """ServiceRequest icin otomatik WorkOrder olustur.

    Returns:
        - Yeni WorkOrder (idempotent: ayni SR icin zaten varsa eski WO doner)
        - None: SR tipi WO yapilamayacak durumda (ornegin sadece rapor/sikayet)

    Yan etki: ServiceRequest.durum 'atandi' yapilir (henuz 'yeni' ise).
    """
    if not sr:
        return None

    # Sadece operasyonel kategoriler WO'ya cevriliyor.
    # Bilgi/sikayet/rapor talepleri WO yaratmaz, manuel takip edilir.
    OPERASYONEL = {
        "ic_bosaltma", "ic_dolum", "dolu_cikis", "muayene", "tam_tespit",
        "aktarma_kapali_depo", "ilaclama", "yikama", "tamir", "numune_alma",
        "stuffing", "stripping", "ekipman", "ozel_islem",
    }
    if sr.kategori not in OPERASYONEL:
        return None

    # Idempotency
    existing = (
        db.query(WorkOrder)
        .filter(WorkOrder.service_request_id == sr.id)
        .first()
    )
    if existing:
        return existing

    hizmet_tipi = KATEGORI_HIZMET_MAP.get(sr.kategori, "other")
    is_emri_no = _generate_is_emri_no(db)

    tenant_id = sr.tenant_id or 1

    w = WorkOrder(
        tenant_id=tenant_id,
        is_emri_no=is_emri_no,
        service_request_id=sr.id,
        vessel_call_id=vessel_call_id,
        container_id=sr.container_id,
        hizmet_tipi=hizmet_tipi,
        baslik=sr.baslik or f"{sr.kategori} - {sr.talep_no}",
        aciklama=sr.aciklama,
        oncelik=sr.oncelik or "normal",
        tedarikci_id=sr.customer_id,  # talep eden musteri/acente
        planlanan_basla=sr.planlanan_tarih,
        notlar=(
            f"Talep {sr.talep_no} onaylandi -> otomatik IE acildi "
            f"({(sr.iletisim_adi or '').strip() or 'system'})"
        ),
        durum="acildi",
        created_by_user_id=created_by_user.id if created_by_user else None,
    )
    db.add(w)

    # Talebi 'atandi' durumuna gecir (henuz yeni ise)
    if sr.durum == "yeni":
        sr.durum = "atandi"

    db.flush()
    return w
