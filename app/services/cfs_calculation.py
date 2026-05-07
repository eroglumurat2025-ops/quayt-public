"""
Quayt — CFS -> Calculation Otomatik Olusturma + Cift Odeme Onleme (Faz 12)

CfsRequest tamamlandiginda otomatik Calculation kalemi olusturulur.

Akis:
  CfsRequest.complete -> auto_create_calc_for_cfs(...)
    - Hizmet kodu mapping (CFS tipi -> Service.hizmet_kodu)
    - ServiceRate'ten birim fiyat al
    - customer_id = CFS.customer_id (acente VEYA 3.sahis)
    - vessel_call_id = CFS.service_request -> vessel_call (varsa)
    - 3.sahis -> durum=kesinlesmis (pesin odeme alindi)
    - acente -> durum=taslak (sefer kalkisinda toplu)

Cift odeme onleme:
  check_already_paid(konteyner_no, hizmet_kodu) -> CalculationItem | None
    - Onceki kesinlesmis/tahsil Calculation'larda ayni konteyner+hizmet var mi?
    - Acente toplu fatura olusurken bunu filtrele
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.models import (
    CfsRequest, Calculation, CalculationItem,
    Customer, Service, ServiceRate,
    ServiceRequest, PostaBekleme,
    Invoice, InvoiceItem,
)


# CfsRequest.tip + CFS.kategori -> hizmet_kodu prefix mapping
# Service.hizmet_kodu ile match icin (her tenant'in farkli kodlari olabilir)
TIP_HIZMET_KODU_MAP = {
    "stuffing": "STUFFING",     # Konteyner doldurma
    "stripping": "STRIPPING",   # Konteyner bosaltma
    "transit": "AKTARMA",       # Aktarma kapali depo
}

# Eger ServiceRequest kategorisinden CFS olusmussa daha spesifik mapping
SR_KATEGORI_HIZMET_MAP = {
    "ic_bosaltma": "IC_BOSALTMA",
    "ic_dolum": "IC_DOLUM",
    "stuffing": "STUFFING",
    "stripping": "STRIPPING",
    "aktarma_kapali_depo": "AKTARMA",
    "dolu_cikis": "DOLU_CIKIS",
}


def _generate_ref_no(db: Session, kullanici_adi: str = "system") -> str:
    """CALC-2026-NNNN format."""
    from app.models import RefCounter
    from app.utils.dt import now_utc

    counter = db.query(RefCounter).filter(
        RefCounter.kullanici_adi == kullanici_adi,
    ).first()
    if not counter:
        counter = RefCounter(kullanici_adi=kullanici_adi, sayac=0)
        db.add(counter)
    counter.sayac += 1
    yil = now_utc().year
    prefix = (kullanici_adi[:3] or "SYS").upper()
    return f"{prefix}-{yil}-{counter.sayac:04d}"


def _find_service_by_kod(
    db: Session, hizmet_kodu_prefix: str
) -> Optional[Service]:
    """Hizmet kodu prefix ile en uygun Service bul."""
    return (
        db.query(Service)
        .filter(Service.hizmet_kodu.like(f"%{hizmet_kodu_prefix}%"))
        .filter(Service.aktif == True)  # noqa: E712
        .first()
    )


def _service_rate_for(
    db: Session, service: Service, kont_tip: Optional[str] = None
) -> Optional[ServiceRate]:
    """ServiceRate — gecerlilik araligi + opsiyonel kont_tip'e gore.

    Mantik:
      1. Once gecerlilik tarihinde olanlari ara (today >= gecerlilik_basla
         AND (gecerlilik_bitti IS NULL OR today <= gecerlilik_bitti))
      2. Yoksa fallback: en son yil
    """
    from datetime import date as _date
    today = _date.today()
    base_q = (
        db.query(ServiceRate)
        .filter(ServiceRate.service_id == service.id)
        .filter(ServiceRate.aktif == True)  # noqa: E712
    )

    # 1) Gecerlilik araligina giren rate'ler
    valid_q = base_q.filter(
        ServiceRate.gecerlilik_basla <= today,
    ).filter(
        (ServiceRate.gecerlilik_bitti.is_(None)) |
        (ServiceRate.gecerlilik_bitti >= today)
    )

    if kont_tip:
        match = valid_q.filter(ServiceRate.kont_tip == kont_tip).first()
        if match:
            return match
    valid_match = valid_q.filter(ServiceRate.kont_tip.is_(None)).first()
    if valid_match:
        return valid_match

    # 2) Fallback: en son yil (en yakin yil)
    fallback_q = base_q.order_by(ServiceRate.yil.desc())
    if kont_tip:
        match = fallback_q.filter(ServiceRate.kont_tip == kont_tip).first()
        if match:
            return match
    return fallback_q.filter(ServiceRate.kont_tip.is_(None)).first()


def check_already_paid(
    db: Session,
    konteyner_no: str,
    hizmet_kodu: str,
    exclude_calculation_id: Optional[int] = None,
) -> Optional[CalculationItem]:
    """Konteyner icin bu hizmet daha once odenmis mi?

    Returns:
        Bulunmus CalculationItem (durum kesinlesmis veya tahsil) — odenmis demek
        None — odenmemis veya hic kalem yok

    Match mantigi:
      - CalculationItem.kapsam_aciklamasi'nda konteyner_no var
      - hizmet_kodu match
      - Calculation.durum kesinlesmis veya tahsil
    """
    if not konteyner_no or not hizmet_kodu:
        return None

    q = (
        db.query(CalculationItem)
        .join(Calculation, Calculation.id == CalculationItem.calculation_id)
        .filter(Calculation.durum.in_(("kesinlesmis", "tahsil")))
        .filter(CalculationItem.hizmet_kodu == hizmet_kodu)
    )
    if exclude_calculation_id:
        q = q.filter(Calculation.id != exclude_calculation_id)

    # Konteyner no ile eslesme:
    # 1. kapsam_aciklamasi'nda string match
    # 2. secili_konteynerler JSON listesinde container_id varsa (daha kesin)
    # En basit: kapsam_aciklamasi LIKE
    q = q.filter(
        or_(
            CalculationItem.kapsam_aciklamasi.ilike(f"%{konteyner_no}%"),
            CalculationItem.aciklama.ilike(f"%{konteyner_no}%"),
        )
    )
    return q.first()


def auto_create_calc_for_cfs(
    db: Session,
    cfs: CfsRequest,
    *,
    finalize_for_3sahis: bool = True,
) -> Optional[Calculation]:
    """CFS tamamlanunca otomatik Calculation olustur.

    Returns:
        Calculation (yeni) — idempotent: ayni CFS icin zaten varsa eski donenir
        None: zorunlu alanlar eksik (customer_id veya hizmet kodu)

    Mantik:
      1. Customer tipini kontrol et (acente vs 3.sahis)
      2. CFS tipi -> hizmet_kodu mapping
      3. Container varsa kont_tip'e gore ServiceRate
      4. Tutar = miktar * birim_fiyat
      5. customer.tip == '3_sahis' -> kesinlesmis (pesin odendi)
         customer.tip == 'acente' veya '1_sahis' -> taslak (sefer kalkisinda)
      6. vessel_call_id'yi SR -> WO veya Container -> Manifest -> Sefer'den cek
    """
    if not cfs or not cfs.customer_id:
        return None

    # Idempotency — bu CFS icin zaten Calculation var mi?
    # CalculationItem.kaynak_tip='cfs' + kaynak_id=cfs.id ile bulalim
    existing = (
        db.query(Calculation)
        .join(CalculationItem, CalculationItem.calculation_id == Calculation.id)
        .filter(CalculationItem.kaynak_tip == "cfs")
        .filter(CalculationItem.kaynak_id == cfs.id)
        .first()
    )
    if existing:
        return existing

    customer = db.query(Customer).filter(Customer.id == cfs.customer_id).first()
    if not customer:
        return None

    cust_tip = customer.tip or "1_sahis"

    # Hizmet kodu — once SR kategorisi (daha spesifik), yoksa CFS tipi
    hizmet_kodu_prefix = None
    if cfs.service_request_id:
        sr = (
            db.query(ServiceRequest)
            .filter(ServiceRequest.id == cfs.service_request_id)
            .first()
        )
        if sr and sr.kategori in SR_KATEGORI_HIZMET_MAP:
            hizmet_kodu_prefix = SR_KATEGORI_HIZMET_MAP[sr.kategori]
    if not hizmet_kodu_prefix:
        hizmet_kodu_prefix = TIP_HIZMET_KODU_MAP.get(cfs.tip, "OTHER")

    service = _find_service_by_kod(db, hizmet_kodu_prefix)

    # Konteyner detayi (kont_tip ServiceRate icin)
    from app.models import Container
    cont = None
    if cfs.container_id:
        cont = db.query(Container).filter(Container.id == cfs.container_id).first()

    # Birim fiyat
    birim_fiyat = 0.0
    hizmet_kodu_full = hizmet_kodu_prefix
    hizmet_adi = f"{cfs.tip.capitalize()} hizmeti"
    if service:
        hizmet_kodu_full = service.hizmet_kodu
        hizmet_adi = service.hizmet_adi
        rate = _service_rate_for(db, service, cont.tip if cont else None)
        if rate:
            birim_fiyat = rate.birim_fiyat_usd or 0.0

    miktar = 1.0
    if cfs.paket_sayisi:
        miktar = float(cfs.paket_sayisi)

    tutar = round(birim_fiyat * miktar, 2)

    # Cift odeme kontrolu — sadece acente/1.sahis icin (3.sahis pesin odendi)
    cift_odeme_uyari = None
    if cust_tip != "3_sahis" and cfs.konteyner_no:
        already = check_already_paid(db, cfs.konteyner_no, hizmet_kodu_full)
        if already:
            cift_odeme_uyari = (
                f"DIKKAT: Konteyner {cfs.konteyner_no} icin {hizmet_kodu_full} "
                f"hizmeti onceden odendi (CalcItem#{already.id}). Tutar 0 olarak "
                f"olusturuldu, manuel kontrol edin."
            )
            tutar = 0.0
            birim_fiyat = 0.0

    # Vessel call — service_request -> work_order veya container -> manifesto -> vessel_call
    vessel_call_id = None
    if cfs.service_request_id:
        from app.models import WorkOrder
        wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.service_request_id == cfs.service_request_id)
            .first()
        )
        if wo and wo.vessel_call_id:
            vessel_call_id = wo.vessel_call_id

    # Calculation
    durum = "taslak"
    if finalize_for_3sahis and cust_tip == "3_sahis":
        durum = "kesinlesmis"

    ref_no = _generate_ref_no(db, "cfs")

    calc = Calculation(
        tenant_id=cfs.tenant_id or 1,
        ref_no=ref_no,
        customer_id=cfs.customer_id,
        vessel_call_id=vessel_call_id,
        gemi_adi=None,
        sefer_no=None,
        durum=durum,
        kdv_pct=20.0,
        kur_usd_tl=38.5,
        kur_eur_usd=1.08,
        aciklama=(
            f"CFS {cfs.talep_no} otomatik tahakkuk "
            f"({cust_tip}, {cfs.tip}{', odenmis' if cust_tip == '3_sahis' else ''})"
            + (f" | UYARI: {cift_odeme_uyari}" if cift_odeme_uyari else "")
        ),
    )
    db.add(calc)
    db.flush()

    # Item
    kapsam_aciklamasi = (
        f"Konteyner: {cfs.konteyner_no or '—'} | CFS {cfs.talep_no}"
        + (f" | {cfs.yuk_aciklama[:50]}" if cfs.yuk_aciklama else "")
    )

    item = CalculationItem(
        calculation_id=calc.id,
        sira=1,
        kategori="konteyner",
        hizmet_kodu=hizmet_kodu_full,
        hizmet_adi=hizmet_adi,
        kont_tip=cont.tip if cont else None,
        kont_sinif=cont.sinif if cont else None,
        durum=cont.durum if cont else None,
        miktar=miktar,
        miktar_birim="adet",
        birim_fiyat=birim_fiyat,
        tutar_usd=tutar,
        tutar_tl=round(tutar * (calc.kur_usd_tl or 38.5), 2),
        kapsam_tipi="secili_konteynerler",
        kapsam_aciklamasi=kapsam_aciklamasi,
        aciklama=cift_odeme_uyari,
        kaynak_tip="cfs",
        kaynak_id=cfs.id,
        ek_bilgi={
            "cfs_tip": cfs.tip,
            "service_request_id": cfs.service_request_id,
            "konteyner_no": cfs.konteyner_no,
            "cift_odeme_uyari": cift_odeme_uyari,
        },
    )
    db.add(item)
    db.flush()

    # ============ Sprint 16 Faz III — Posta bekleme tahakkuk satiri ============
    posta_tutar = 0.0
    pb_satiri_eklendi = add_posta_bekleme_to_calc(db, cfs, calc, sira_baslangic=2)
    if pb_satiri_eklendi:
        posta_tutar = pb_satiri_eklendi

    # Totals (ana hizmet + posta bekleme)
    toplam_kalem = round(tutar + posta_tutar, 2)
    calc.toplam_usd = toplam_kalem
    calc.kdv_usd = round(toplam_kalem * (calc.kdv_pct / 100.0), 2)
    calc.genel_toplam_usd = round(calc.toplam_usd + calc.kdv_usd, 2)
    calc.genel_toplam_tl = round(calc.genel_toplam_usd * calc.kur_usd_tl, 2)

    db.flush()

    # Faz 13a — 3.sahis ise otomatik Invoice (pesin makbuz)
    if cust_tip == "3_sahis" and durum == "kesinlesmis":
        _create_invoice_for_calc_3sahis(db, calc, customer)

    return calc


# ============================================================
# Sprint 16 Faz III — Posta bekleme tahakkuk yansitma
# ============================================================


def add_posta_bekleme_to_calc(
    db: Session,
    cfs: CfsRequest,
    calc: Calculation,
    sira_baslangic: int = 2,
) -> float:
    """CFS'in tamamlanmis posta_bekleme kayitlarini tahakkuga ekle.

    Toplam dakika -> ceil(/60) saat (yukari yuvarlama).
    POSTA_BEKLEME hizmet kodunu Service tablosundan ara.
      - Bulunursa ServiceRate.birim_fiyat_usd × saat = tutar
      - Bulunamazsa 0 USD ile satir ekle, uyari log

    Aciklama: tum bekleme kayitlarinin sebeplerini birlestirir.

    Returns:
        Eklenen tutar (USD). Bekleme yoksa 0.
    """
    import math

    # Tamamlanmis posta bekleme kayitlarini topla
    rows = (
        db.query(PostaBekleme)
        .filter(PostaBekleme.cfs_request_id == cfs.id)
        .filter(PostaBekleme.durum == "tamamlandi")
        .order_by(PostaBekleme.baslangic_at)
        .all()
    )
    if not rows:
        return 0.0

    toplam_dakika = sum((r.dakika or 0) for r in rows)
    if toplam_dakika <= 0:
        return 0.0

    # Tam saate yukari yuvarla
    saat = math.ceil(toplam_dakika / 60.0)

    # POSTA_BEKLEME tarifesini bul
    service = (
        db.query(Service)
        .filter(Service.hizmet_kodu.ilike("%POSTA_BEKLEME%"))
        .first()
    )
    if not service:
        # Hizmet kodu yok — uyari log, 0 USD satir ekle
        birim_fiyat_usd = 0.0
        hizmet_adi = "Posta Bekleme (tarife tanimsiz)"
        uyari = "POSTA_BEKLEME hizmet kodu tanimli degil; 0 USD ile eklendi"
    else:
        rate = _service_rate_for(db, service)
        if rate:
            birim_fiyat_usd = rate.birim_fiyat_usd or 0.0
            hizmet_adi = service.hizmet_adi
            uyari = None
        else:
            birim_fiyat_usd = 0.0
            hizmet_adi = service.hizmet_adi
            uyari = f"POSTA_BEKLEME tarifesi {datetime.utcnow().year} yili icin yok"

    tutar = round(saat * birim_fiyat_usd, 2)

    # Sebepleri birlestir (en fazla 200 char)
    sebepler = " | ".join(
        f"{r.dakika}dk: {r.sebep[:50]}" for r in rows
    )[:300]

    item = CalculationItem(
        calculation_id=calc.id,
        sira=sira_baslangic,
        kategori="bekleme",
        hizmet_kodu="POSTA_BEKLEME",
        hizmet_adi=hizmet_adi,
        miktar=saat,
        miktar_birim="saat",
        birim_fiyat=birim_fiyat_usd,
        tutar_usd=tutar,
        tutar_tl=round(tutar * (calc.kur_usd_tl or 38.5), 2),
        kapsam_tipi="posta_bekleme",
        kapsam_aciklamasi=(
            f"CFS {cfs.talep_no} — toplam {toplam_dakika} dk "
            f"({len(rows)} kayit) -> ceil={saat}sa"
        ),
        aciklama=uyari,
        kaynak_tip="cfs_posta_bekleme",
        kaynak_id=cfs.id,
        ek_bilgi={
            "cfs_id": cfs.id,
            "cfs_talep_no": cfs.talep_no,
            "toplam_dakika": toplam_dakika,
            "saat_yukari_yuvarlak": saat,
            "kayit_sayisi": len(rows),
            "sebepler": sebepler,
            "tarife_uyari": uyari,
        },
    )
    db.add(item)
    db.flush()
    return tutar


def _next_invoice_no(db: Session) -> str:
    """FTR-YYYY-NNNN format."""
    yil = datetime.utcnow().year
    prefix = f"FTR-{yil}-"
    last = (
        db.query(Invoice)
        .filter(Invoice.fatura_no.like(prefix + "%"))
        .order_by(desc(Invoice.id))
        .first()
    )
    n = 1
    if last:
        try:
            n = int(last.fatura_no.rsplit("-", 1)[1]) + 1
        except (ValueError, IndexError):
            n = (last.id or 0) + 1
    return f"{prefix}{n:04d}"


def _create_invoice_for_calc_3sahis(
    db: Session, calc: Calculation, customer: Customer
) -> Invoice:
    """3.sahis Calculation'i icin otomatik Invoice (pesin odeme makbuzu).

    NOT: db.commit() yapilmaz — caller commit eder. Sadece flush.
    """
    fatura_no = _next_invoice_no(db)
    items = list(calc.items)

    inv = Invoice(
        tenant_id=calc.tenant_id or 1,
        fatura_no=fatura_no,
        calculation_id=calc.id,
        tarih=datetime.utcnow(),
        musteri_id=customer.id,
        musteri_unvan=customer.unvan,
        musteri_vergi_no=customer.vergi_no,
        musteri_vergi_dairesi=customer.vergi_dairesi,
        musteri_adres=customer.adres,
        gemi_adi=calc.gemi_adi,
        sefer_no=calc.sefer_no,
        ref_no=calc.ref_no,
        kdv_pct=calc.kdv_pct or 20.0,
        kur_usd_tl=calc.kur_usd_tl or 38.5,
        kur_eur_usd=calc.kur_eur_usd or 1.08,
        ara_toplam_usd=calc.toplam_usd or 0.0,
        kdv_usd=calc.kdv_usd or 0.0,
        genel_toplam_usd=calc.genel_toplam_usd or 0.0,
        genel_toplam_tl=calc.genel_toplam_tl or 0.0,
        durum="kesinlesmis",
        aciklama=(
            f"3. sahis pesin odeme. CFS otomatik makbuz. "
            f"Tahakkuk: {calc.ref_no}"
        ),
        olusturan_kullanici="system",
    )
    db.add(inv)
    db.flush()

    for idx, ci in enumerate(items, start=1):
        db.add(InvoiceItem(
            invoice_id=inv.id,
            calculation_item_id=ci.id,
            sira=idx,
            hizmet_kodu=ci.hizmet_kodu,
            hizmet_adi=ci.hizmet_adi,
            miktar=float(ci.miktar or 0),
            miktar_birim=ci.miktar_birim or "adet",
            birim_fiyat=float(ci.birim_fiyat or 0),
            tutar_usd=float(ci.tutar_usd or 0),
            tutar_tl=float(ci.tutar_tl or 0),
            aciklama=ci.aciklama,
        ))
    db.flush()
    return inv
