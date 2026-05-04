"""
Quayt — ServiceRequest -> CfsRequest otomatik baglama (Faz 11a)

Acente / 3. sahis musteriden gelen stuffing/stripping kategorili
talepler onaylandiginda otomatik CfsRequest olusur. Puantor el
terminalinden bu CfsRequest'i gerceklestirir.

Idempotent — ayni service_request icin zaten CfsRequest varsa eskiyi doner.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models import (
    ServiceRequest, CfsRequest, CfsContainer, Customer, User, Container,
)


# ServiceRequest.kategori -> CfsRequest.tip mapping
KATEGORI_CFS_MAP = {
    "stuffing": "stuffing",
    "stripping": "stripping",
    # Aktarma kapali depo: ya stripping ya transfer
    "aktarma_kapali_depo": "transit",
    "ic_dolum": "stuffing",
    "ic_bosaltma": "stripping",
}


def _next_cfs_no(db: Session) -> str:
    yil = datetime.utcnow().year
    prefix = f"CFS-{yil}-"
    last = (
        db.query(CfsRequest)
        .filter(CfsRequest.talep_no.like(prefix + "%"))
        .order_by(desc(CfsRequest.id))
        .first()
    )
    n = 1
    if last:
        try:
            n = int(last.talep_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = (last.id or 0) + 1
    return f"{prefix}{n:06d}"


def auto_create_cfs_for_request(
    db: Session,
    sr: ServiceRequest,
    *,
    created_by_user: Optional[User] = None,
) -> Optional[CfsRequest]:
    """ServiceRequest icin otomatik CfsRequest olustur.

    Sadece stuffing/stripping/aktarma_kapali_depo/ic_dolum/ic_bosaltma
    kategorileri CFS'e cevrilir. Diger kategoriler atlanir (None doner).

    Returns:
        CfsRequest (yeni veya mevcut idempotent)
        None: kategori CFS'e uygun degil
    """
    if not sr or sr.kategori not in KATEGORI_CFS_MAP:
        return None

    # Idempotency
    existing = (
        db.query(CfsRequest)
        .filter(CfsRequest.service_request_id == sr.id)
        .first()
    )
    if existing:
        return existing

    cfs_tip = KATEGORI_CFS_MAP[sr.kategori]

    # Acente unvanini SR'dan veya customer'dan cek
    acente_unvan = sr.iletisim_adi
    if not acente_unvan and sr.customer_id:
        c = db.query(Customer).filter(Customer.id == sr.customer_id).first()
        if c:
            acente_unvan = c.unvan

    # Sprint 16 — yuk + konteyner detaylari talepten CFS'e akar
    yuk_aciklama_parts = []
    if sr.yuk_cinsi:
        yuk_aciklama_parts.append(f"Yuk: {sr.yuk_cinsi}")
    if sr.paketleme_tipi:
        yuk_aciklama_parts.append(f"Paket: {sr.paketleme_tipi}")
    if sr.kap_adet:
        yuk_aciklama_parts.append(f"{sr.kap_adet} kap")
    # Konteyner detayi
    konteyner_info = []
    if sr.konteyner_adet:
        konteyner_info.append(f"{sr.konteyner_adet}x")
    if sr.konteyner_tipi:
        konteyner_info.append(f"{sr.konteyner_tipi}'")
    if sr.iso_kod:
        konteyner_info.append(f"({sr.iso_kod})")
    if konteyner_info:
        yuk_aciklama_parts.append("Konteyner: " + " ".join(konteyner_info))
    if sr.aciklama:
        yuk_aciklama_parts.append(sr.aciklama)
    yuk_aciklama_full = " | ".join(yuk_aciklama_parts) if yuk_aciklama_parts else sr.aciklama

    cfs = CfsRequest(
        tenant_id=sr.tenant_id or 1,
        talep_no=_next_cfs_no(db),
        tip=cfs_tip,
        durum="acik",
        service_request_id=sr.id,
        container_id=sr.container_id,
        konteyner_no=None,  # talep formundan konteyner_no gelmiyorsa, sonradan girilir
        customer_id=sr.customer_id,
        acente=acente_unvan,
        yuk_aciklama=yuk_aciklama_full,
        # Sprint 16 — Acente talep alanlarindan akit
        paket_sayisi=sr.kap_adet,
        toplam_agirlik_kg=sr.tonaj_kg,
        rejim=None,
        operasyon_tarihi=sr.planlanan_tarih,
        aciklama=(
            f"Talep {sr.talep_no}'dan otomatik olusturuldu "
            f"({sr.baslik or ''})".strip()
        ),
        olusturan_kullanici=(
            created_by_user.kullanici_adi if created_by_user else "system"
        ),
    )
    db.add(cfs)
    db.flush()

    # Sprint 16 Faz II — Multi-konteyner expand
    expand_cfs_containers(db, sr, cfs)
    return cfs


def expand_cfs_containers(
    db: Session,
    sr: ServiceRequest,
    cfs: CfsRequest,
) -> int:
    """ServiceRequest -> CfsContainer satirlarini olustur.

    Iki kaynaktan biri:
      1) sr.secili_konteynerler (3.sahis): Container.id list -> her id icin satir
         Mevcut konteynerden konteyner_no/iso_kod/tipi prefill
      2) sr.konteyner_adet (Acente): N adet bos satir (sira_no 1..N)
         konteyner_tipi/iso_kod talep alanlarindan ortak doldurulur

    Idempotent: cfs zaten container'a sahipse atla.
    Returns: olusturulan satir sayisi.
    """
    # Idempotency: zaten varsa atla
    existing = (
        db.query(CfsContainer)
        .filter(CfsContainer.cfs_request_id == cfs.id)
        .count()
    )
    if existing > 0:
        return 0

    created = 0

    # 1) 3.sahis: secili_konteynerler list (Container.id'ler)
    secili = sr.secili_konteynerler if isinstance(sr.secili_konteynerler, list) else None
    if secili:
        for sira, container_id in enumerate(secili, start=1):
            cont = db.query(Container).filter(Container.id == container_id).first()
            cc = CfsContainer(
                tenant_id=cfs.tenant_id or 1,
                cfs_request_id=cfs.id,
                container_id=container_id if cont else None,
                sira_no=sira,
                konteyner_no=cont.konteyner_no if cont else None,
                iso_kod=cont.iso_kod if cont else None,
                konteyner_tipi=cont.tip if cont else None,
                durum="bekliyor",
            )
            db.add(cc)
            created += 1
        db.flush()
        return created

    # 2) Acente: konteyner_adet -> N adet bos satir
    adet = sr.konteyner_adet or 0
    if adet > 0:
        for sira in range(1, adet + 1):
            cc = CfsContainer(
                tenant_id=cfs.tenant_id or 1,
                cfs_request_id=cfs.id,
                sira_no=sira,
                konteyner_tipi=sr.konteyner_tipi,
                iso_kod=sr.iso_kod,
                durum="bekliyor",
            )
            db.add(cc)
            created += 1
        db.flush()
        return created

    return 0
