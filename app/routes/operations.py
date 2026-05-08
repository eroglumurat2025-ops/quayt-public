"""
Quayt - Faz 2C.2-5 Operasyonel API'ler
CFS, Sıvı Yük, Talepler, Puantor (kompakt tek dosya).
"""

from datetime import datetime, date as date_type
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.events import record_event
from app.models import (
    CfsRequest, CfsContainer, LiquidTank, LiquidOperation,
    ServiceRequest, TallyRecord, Container, User, PostaBekleme,
)


# ============================================================
# CFS (Faz 2C.2)
# ============================================================

cfs_router = APIRouter(prefix="/api/cfs", tags=["cfs"])


class CfsCreate(BaseModel):
    tip: str = Field(..., pattern="^(stuffing|stripping|transit)$")
    container_id: Optional[int] = None
    konteyner_no: Optional[str] = Field(default=None, max_length=20)
    customer_id: Optional[int] = None
    acente: Optional[str] = None
    yuk_aciklama: Optional[str] = None
    toplam_agirlik_kg: Optional[float] = Field(default=None, ge=0)
    paket_sayisi: Optional[int] = Field(default=None, ge=0)
    hs_kod: Optional[str] = None
    rejim: Optional[str] = Field(default=None, pattern="^(ihrac|ithal|transit)$")
    aciklama: Optional[str] = None


def _next_cfs_no(db: Session) -> str:
    yil = now_utc().year
    prefix = f"CFS-{yil}-"
    last = (
        db.query(CfsRequest)
        .filter(CfsRequest.talep_no.like(prefix + "%"))
        .order_by(CfsRequest.talep_no.desc())
        .first()
    )
    n = 1
    if last:
        try:
            n = int(last.talep_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = db.query(CfsRequest).filter(CfsRequest.talep_no.like(prefix + "%")).count() + 1
    return f"{prefix}{n:06d}"


@cfs_router.post("/requests", status_code=201)
def cfs_create(
    data: CfsCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = CfsRequest(
        talep_no=_next_cfs_no(db),
        durum="acik",
        olusturan_kullanici=current_user.kullanici_adi,
        **data.model_dump(),
    )
    db.add(r); db.flush()
    record_event(
        db, tip="cfs.created",
        mesaj=f"CFS {r.talep_no}: {r.tip} (konteyner {r.konteyner_no or '?'})",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


def _cfs_resp(r: CfsRequest) -> dict:
    return {
        "id": r.id, "talep_no": r.talep_no, "tip": r.tip, "durum": r.durum,
        "container_id": r.container_id, "konteyner_no": r.konteyner_no,
        "customer_id": r.customer_id, "acente": r.acente,
        "yuk_aciklama": r.yuk_aciklama,
        "toplam_agirlik_kg": r.toplam_agirlik_kg, "paket_sayisi": r.paket_sayisi,
        "hs_kod": r.hs_kod, "rejim": r.rejim,
        "talep_tarihi": r.talep_tarihi.isoformat(),
        "operasyon_tarihi": r.operasyon_tarihi.isoformat() if r.operasyon_tarihi else None,
        "tamamlanma_tarihi": r.tamamlanma_tarihi.isoformat() if r.tamamlanma_tarihi else None,
        "aciklama": r.aciklama,
        "olusturan_kullanici": r.olusturan_kullanici,
        "atanan_user_id": r.atanan_user_id,  # Faz 15a
        # Sprint 16 ek
        "duraklatildi_at": r.duraklatildi_at.isoformat() if r.duraklatildi_at else None,
        "son_durum_sebebi": r.son_durum_sebebi,
    }


@cfs_router.get("/requests")
def cfs_list(
    durum: Optional[str] = None,
    tip: Optional[str] = None,
    konteyner_no: Optional[str] = None,
    atanan_user_id: Optional[int] = None,
    sadece_atanmis: Optional[bool] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """CFS request listesi.

    Sprint 16 ek - sanal durum filtreleri:
      - 'aktif'    -> acik|onaylandi|operasyonda|duraklatildi
      - 'kapanmis' -> tamamlandi|iptal|reddedildi

    Yeni filtreler:
      - atanan_user_id: belirli puantore atanmis CFS'ler
      - sadece_atanmis: True -> atanan_user_id IS NOT NULL
    """
    q = db.query(CfsRequest)
    if durum:
        if durum == "aktif":
            q = q.filter(CfsRequest.durum.in_(
                ("acik", "onaylandi", "operasyonda", "duraklatildi")
            ))
        elif durum == "kapanmis":
            q = q.filter(CfsRequest.durum.in_(
                ("tamamlandi", "iptal", "reddedildi")
            ))
        else:
            q = q.filter(CfsRequest.durum == durum)
    if tip: q = q.filter(CfsRequest.tip == tip)
    if konteyner_no:
        q = q.filter(CfsRequest.konteyner_no.ilike(f"%{konteyner_no.upper()}%"))
    if atanan_user_id:
        q = q.filter(CfsRequest.atanan_user_id == atanan_user_id)
    if sadece_atanmis:
        q = q.filter(CfsRequest.atanan_user_id.isnot(None))
    rows = q.order_by(desc(CfsRequest.talep_tarihi)).limit(limit).all()
    return [_cfs_resp(r) for r in rows]


@cfs_router.post("/requests/{req_id}/approve")
def cfs_approve(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r: raise HTTPException(404, "CFS bulunamadi")
    if r.durum != "acik":
        raise HTTPException(400, f"Sadece 'acik' onaylanir, mevcut: {r.durum}")
    r.durum = "onaylandi"
    r.onaylayan_kullanici = current_user.kullanici_adi
    record_event(
        db, tip="cfs.approved",
        mesaj=f"CFS {r.talep_no} onaylandi",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


# Faz 15a — CFS saha puantorune ata
class CfsAssignPayload(BaseModel):
    atanan_user_id: Optional[int] = None  # None -> atamayi kaldir


@cfs_router.post("/requests/{req_id}/assign")
def cfs_assign(
    req_id: int,
    payload: CfsAssignPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """CFS'i saha puantorune ata (vardiya amiri).

    atanan_user_id None gonderilirse atamayi kaldir.
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")
    if r.durum in ("tamamlandi", "iptal", "reddedildi"):
        raise HTTPException(400, f"{r.durum} durumdaki CFS'e atama yapilamaz")

    if payload.atanan_user_id:
        u = db.query(User).filter(User.id == payload.atanan_user_id).first()
        if not u:
            raise HTTPException(404, "Kullanici bulunamadi")
        # Sadece saha veya her_ikisi puantor tipi atanabilir
        if u.puantor_tipi not in ("saha", "her_ikisi"):
            raise HTTPException(
                400,
                "Sadece saha puantörü veya 'her_ikisi' tipindeki kullanici atanabilir",
            )

    r.atanan_user_id = payload.atanan_user_id
    record_event(
        db, tip="cfs.assigned",
        mesaj=(
            f"CFS {r.talep_no} -> kullanici #{payload.atanan_user_id or '—'}"
        ),
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


@cfs_router.post("/requests/{req_id}/start")
def cfs_start(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r: raise HTTPException(404, "CFS bulunamadi")
    if r.durum != "onaylandi":
        raise HTTPException(400, f"Onaylanmis olmali, mevcut: {r.durum}")
    r.durum = "operasyonda"
    r.operasyon_tarihi = now_utc()
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


@cfs_router.post("/requests/{req_id}/complete")
def cfs_complete(
    req_id: int,
    force: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r: raise HTTPException(404, "CFS bulunamadi")
    if r.durum not in ("operasyonda", "onaylandi"):
        raise HTTPException(400, f"Tamamlamak icin operasyonda/onaylandi olmali")

    # Sprint 16 Faz II — multi-konteyner: hepsi 'tamam' mi?
    if not force:
        bekleyen = (
            db.query(CfsContainer)
            .filter(CfsContainer.cfs_request_id == req_id)
            .filter(CfsContainer.durum != "tamam")
            .count()
        )
        if bekleyen > 0:
            toplam = (
                db.query(CfsContainer)
                .filter(CfsContainer.cfs_request_id == req_id)
                .count()
            )
            raise HTTPException(
                400,
                f"{bekleyen}/{toplam} konteyner henuz 'tamam' degil. "
                f"Zorla tamamlamak icin ?force=true",
            )
    r.durum = "tamamlandi"
    r.tamamlanma_tarihi = now_utc()
    record_event(
        db, tip="cfs.completed",
        mesaj=f"CFS {r.talep_no} tamamlandi",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )

    # Faz 12a — Otomatik Calculation olustur
    auto_calc = None
    try:
        from app.services.cfs_calculation import auto_create_calc_for_cfs
        auto_calc = auto_create_calc_for_cfs(db, r)
        if auto_calc:
            record_event(
                db, tip="calculation.auto_from_cfs",
                mesaj=(
                    f"CFS {r.talep_no} -> Tahakkuk {auto_calc.ref_no} "
                    f"({auto_calc.durum}, {auto_calc.genel_toplam_usd:.2f} USD)"
                ),
                entity_tipi="calculation", entity_id=auto_calc.id,
                kullanici=current_user.kullanici_adi, seviye="info",
            )
    except Exception as e:
        # Tahakkuk hatasi CFS tamamlamayi engellemesin — log at, devam et
        record_event(
            db, tip="calculation.auto_failed",
            mesaj=f"CFS {r.talep_no} tahakkuk olusturulamadi: {e}",
            entity_tipi="cfs_request", entity_id=r.id,
            kullanici=current_user.kullanici_adi, seviye="warning",
        )

    db.commit(); db.refresh(r)
    resp = _cfs_resp(r)
    if auto_calc:
        # Faz 13a: 3.sahis icin Invoice'i de bul (cfs_calculation.py olusturdu)
        from app.models import Invoice, Customer, ServiceRequest
        auto_inv = (
            db.query(Invoice)
            .filter(Invoice.calculation_id == auto_calc.id)
            .filter(Invoice.durum == "kesinlesmis")
            .first()
        )
        resp["tahakkuk"] = {
            "id": auto_calc.id,
            "ref_no": auto_calc.ref_no,
            "durum": auto_calc.durum,
            "tutar_usd": auto_calc.genel_toplam_usd,
        }
        if auto_inv:
            resp["fatura"] = {
                "id": auto_inv.id,
                "fatura_no": auto_inv.fatura_no,
                "genel_toplam_usd": auto_inv.genel_toplam_usd,
                "pdf_url": f"/api/invoices/{auto_inv.id}/pdf",
            }

        # Faz 14c — Notification: CFS tamamlandi + (varsa) fatura
        try:
            from app.services.notification import notify
            cust = db.query(Customer).filter(Customer.id == r.customer_id).first() \
                if r.customer_id else None
            sr = (
                db.query(ServiceRequest).filter(ServiceRequest.id == r.service_request_id).first()
                if r.service_request_id else None
            )
            iletisim_email = sr.iletisim_eposta if sr else (cust.eposta if cust else None)
            iletisim_tel = sr.iletisim_telefon if sr else (cust.telefon if cust else None)

            notify(
                db=db,
                template="cfs.completed",
                context={
                    "musteri_unvan": cust.unvan if cust else "Musteri",
                    "talep_no": sr.talep_no if sr else "—",
                    "cfs_no": r.talep_no,
                },
                email=iletisim_email,
                phone=iletisim_tel,
            )

            if auto_inv:
                notify(
                    db=db,
                    template="invoice.created",
                    context={
                        "musteri_unvan": cust.unvan if cust else "Musteri",
                        "fatura_no": auto_inv.fatura_no,
                        "tutar_tl": f"{auto_inv.genel_toplam_tl:.2f}",
                        "tutar_usd": f"{auto_inv.genel_toplam_usd:.2f}",
                        "tarih": auto_inv.tarih.strftime("%d.%m.%Y") if auto_inv.tarih else "—",
                        "pdf_url": f"https://tos.quayt.io/api/invoices/{auto_inv.id}/pdf",
                    },
                    email=iletisim_email,
                    phone=iletisim_tel,
                )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"CFS notification: {e}")

    return resp


# ============================================================
# Sprint 16 ek — CFS aksiyon paritesi: pause / resume / cancel / reject
# ============================================================


class CfsSebepPayload(BaseModel):
    sebep: str = Field(..., min_length=2, max_length=500)


@cfs_router.post("/requests/{req_id}/pause")
def cfs_pause(
    req_id: int,
    payload: CfsSebepPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Operasyondaki CFS'i duraklat (mola, ekipman bekleme, vb.).

    operasyonda -> duraklatildi
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")
    if r.durum != "operasyonda":
        raise HTTPException(
            400,
            f"Sadece 'operasyonda' durumdaki CFS duraklatilabilir, mevcut: {r.durum}",
        )
    r.durum = "duraklatildi"
    r.duraklatildi_at = now_utc()
    r.son_durum_sebebi = payload.sebep
    record_event(
        db, tip="cfs.paused",
        mesaj=f"CFS {r.talep_no} duraklatildi: {payload.sebep[:80]}",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


@cfs_router.post("/requests/{req_id}/resume")
def cfs_resume(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Duraklatilmis CFS'i tekrar operasyona al.

    duraklatildi -> operasyonda
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")
    if r.durum != "duraklatildi":
        raise HTTPException(
            400,
            f"Sadece 'duraklatildi' durumdaki CFS devam edebilir, mevcut: {r.durum}",
        )
    r.durum = "operasyonda"
    r.duraklatildi_at = None  # devam ettirildi -> temizle
    record_event(
        db, tip="cfs.resumed",
        mesaj=f"CFS {r.talep_no} devam ettirildi",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


@cfs_router.post("/requests/{req_id}/cancel")
def cfs_cancel(
    req_id: int,
    payload: CfsSebepPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """CFS'i iptal et (vazgecildi, yapilamiyor, vb.).

    acik|onaylandi|operasyonda|duraklatildi -> iptal
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")
    if r.durum in ("tamamlandi", "iptal", "reddedildi"):
        raise HTTPException(
            400,
            f"{r.durum} durumdaki CFS iptal edilemez",
        )
    r.durum = "iptal"
    r.son_durum_sebebi = payload.sebep
    record_event(
        db, tip="cfs.cancelled",
        mesaj=f"CFS {r.talep_no} iptal: {payload.sebep[:80]}",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


@cfs_router.post("/requests/{req_id}/reject")
def cfs_reject(
    req_id: int,
    payload: CfsSebepPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Talep yapilan CFS'i reddet (onay asamasinda — atama yapilmadan).

    acik -> reddedildi
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")
    if r.durum != "acik":
        raise HTTPException(
            400,
            f"Sadece 'acik' durumdaki CFS reddedilebilir, mevcut: {r.durum}",
        )
    r.durum = "reddedildi"
    r.son_durum_sebebi = payload.sebep
    record_event(
        db, tip="cfs.rejected",
        mesaj=f"CFS {r.talep_no} reddedildi: {payload.sebep[:80]}",
        entity_tipi="cfs_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit(); db.refresh(r)
    return _cfs_resp(r)


# ============================================================
# Sprint 16 Faz II — Multi-konteyner CFS (CfsContainer)
# ============================================================


def _cc_resp(cc: CfsContainer) -> dict:
    """CfsContainer JSON serializer."""
    return {
        "id": cc.id,
        "cfs_request_id": cc.cfs_request_id,
        "container_id": cc.container_id,
        "sira_no": cc.sira_no,
        "konteyner_no": cc.konteyner_no,
        "konteyner_tipi": cc.konteyner_tipi,
        "iso_kod": cc.iso_kod,
        "durum": cc.durum,
        "muhur_no_acente": cc.muhur_no_acente,
        "muhur_no_liman": cc.muhur_no_liman,
        "muhur_no_gumruk": cc.muhur_no_gumruk,
        "brut_kg": cc.brut_kg,
        "net_kg": cc.net_kg,
        "paket_sayisi": cc.paket_sayisi,
        "baslangic_at": cc.baslangic_at.isoformat() if cc.baslangic_at else None,
        "bitis_at": cc.bitis_at.isoformat() if cc.bitis_at else None,
        "foto_urls": cc.foto_urls or [],
        "belge_urls": cc.belge_urls or [],
        "detay": cc.detay or {},
        "notlar": cc.notlar,
    }


@cfs_router.get("/requests/{req_id}/full")
def cfs_full(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """CFS detayi: talep + konteynerler + tally + service_request +
    tahakkuk + fatura. Tek istekte tum operasyon detayi.

    Tamamlanmis/iptal CFS'lerde de calisir (read-only kullanim).
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")

    # Konteyner satirlari
    containers = (
        db.query(CfsContainer)
        .filter(CfsContainer.cfs_request_id == req_id)
        .order_by(CfsContainer.sira_no)
        .all()
    )

    # Tally kayitlari (cfs_request_id'a bagli)
    tallies = (
        db.query(TallyRecord)
        .filter(TallyRecord.cfs_request_id == req_id)
        .order_by(desc(TallyRecord.zaman))
        .all()
    )

    # Service request
    sr = None
    if r.service_request_id:
        sr_row = db.query(ServiceRequest).filter(
            ServiceRequest.id == r.service_request_id
        ).first()
        if sr_row:
            sr = {
                "id": sr_row.id,
                "talep_no": sr_row.talep_no,
                "kategori": sr_row.kategori,
                "baslik": sr_row.baslik,
                "bl_no": sr_row.bl_no,
                "yuk_cinsi": sr_row.yuk_cinsi,
                "paketleme_tipi": sr_row.paketleme_tipi,
                "tonaj_kg": sr_row.tonaj_kg,
                "kap_adet": sr_row.kap_adet,
                "konteyner_adet": sr_row.konteyner_adet,
                "iletisim_adi": sr_row.iletisim_adi,
            }

    # Tahakkuk + fatura: CalculationItem.kaynak_tip='cfs' + kaynak_id=cfs.id
    tahakkuk = None
    fatura = None
    try:
        from app.models import Calculation, CalculationItem, Invoice
        ci = (
            db.query(CalculationItem)
            .filter(CalculationItem.kaynak_tip == "cfs")
            .filter(CalculationItem.kaynak_id == req_id)
            .order_by(desc(CalculationItem.id))
            .first()
        )
        if ci:
            calc = db.query(Calculation).filter(
                Calculation.id == ci.calculation_id
            ).first()
            if calc:
                tahakkuk = {
                    "id": calc.id,
                    "ref_no": calc.ref_no,
                    "durum": calc.durum,
                    "tutar_usd": calc.genel_toplam_usd,
                }
                inv = (
                    db.query(Invoice)
                    .filter(Invoice.calculation_id == calc.id)
                    .first()
                )
                if inv:
                    fatura = {
                        "id": inv.id,
                        "fatura_no": inv.fatura_no,
                        "tutar_tl": inv.genel_toplam_tl,
                        "tutar_usd": inv.genel_toplam_usd,
                        "pdf_url": f"/api/invoices/{inv.id}/pdf",
                    }
    except Exception:
        pass

    # Tally serializer (sadeleştirilmiş)
    def _t(t):
        return {
            "id": t.id, "nokta": t.nokta,
            "konteyner_no": t.konteyner_no,
            "cfs_container_id": t.cfs_container_id,
            "sayim_adet": t.sayim_adet,
            "sayim_agirlik_kg": t.sayim_agirlik_kg,
            "brut_kg": t.brut_kg,
            "durum_tespit": t.durum_tespit,
            "hasar_var": t.hasar_var,
            "muhur_durumu": t.muhur_durumu,
            "puantor": t.puantor,
            "zaman": t.zaman.isoformat(),
            "foto_urls": t.foto_urls or [],
            "notlar": t.notlar,
        }

    # Sprint 16 Faz III — Posta bekleme kayitlari + ozet
    pb_rows = (
        db.query(PostaBekleme)
        .filter(PostaBekleme.cfs_request_id == req_id)
        .order_by(PostaBekleme.baslangic_at)
        .all()
    )
    import math
    pb_toplam_dakika = sum((p.dakika or 0) for p in pb_rows if p.durum == "tamamlandi")
    pb_saat_yukari = math.ceil(pb_toplam_dakika / 60.0) if pb_toplam_dakika > 0 else 0

    return {
        "cfs": _cfs_resp(r),
        "containers": [_cc_resp(c) for c in containers],
        "tally_records": [_t(t) for t in tallies],
        "posta_bekleme": [_pb_resp(p) for p in pb_rows],
        "service_request": sr,
        "tahakkuk": tahakkuk,
        "fatura": fatura,
        "ozet": {
            "toplam_konteyner": len(containers),
            "tamamlanan": sum(1 for c in containers if c.durum == "tamam"),
            "dolduruluyor": sum(1 for c in containers if c.durum == "dolduruluyor"),
            "bekleyen": sum(1 for c in containers if c.durum == "bekliyor"),
            "hatali": sum(1 for c in containers if c.durum == "hata"),
            "toplam_brut_kg": sum((c.brut_kg or 0) for c in containers),
            "toplam_paket": sum((c.paket_sayisi or 0) for c in containers),
            "posta_bekleme_kayit": len(pb_rows),
            "posta_bekleme_devam": sum(1 for p in pb_rows if p.durum == "devam_ediyor"),
            "posta_bekleme_toplam_dakika": pb_toplam_dakika,
            "posta_bekleme_saat_yukari": pb_saat_yukari,
        },
    }


class CfsContainerCreate(BaseModel):
    konteyner_no: Optional[str] = Field(default=None, max_length=20)
    konteyner_tipi: Optional[str] = Field(default=None, max_length=10)
    iso_kod: Optional[str] = Field(default=None, max_length=10)
    container_id: Optional[int] = None  # yard'da var olan
    sira_no: Optional[int] = Field(default=None, ge=1)


@cfs_router.post("/requests/{req_id}/containers", status_code=201)
def cfs_container_add(
    req_id: int,
    data: CfsContainerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """CFS'e manuel olarak konteyner satiri ekle.

    CFS tamamlandi/iptal/reddedildi durumda olamaz.
    sira_no verilmezse mevcut max + 1 atanir.
    """
    r = db.query(CfsRequest).filter(CfsRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "CFS bulunamadi")
    if r.durum in ("tamamlandi", "iptal", "reddedildi"):
        raise HTTPException(
            400, f"{r.durum} durumdaki CFS'e konteyner eklenemez"
        )

    # sira_no
    if data.sira_no:
        sira = data.sira_no
        # cakisma kontrolu
        clash = (
            db.query(CfsContainer)
            .filter(CfsContainer.cfs_request_id == req_id)
            .filter(CfsContainer.sira_no == sira)
            .first()
        )
        if clash:
            raise HTTPException(400, f"sira_no {sira} zaten mevcut")
    else:
        from sqlalchemy import func as sa_func
        max_sira = (
            db.query(sa_func.coalesce(sa_func.max(CfsContainer.sira_no), 0))
            .filter(CfsContainer.cfs_request_id == req_id)
            .scalar()
        )
        sira = (max_sira or 0) + 1

    # container_id verildiyse yard'dan prefill
    konteyner_no = data.konteyner_no
    iso_kod = data.iso_kod
    konteyner_tipi = data.konteyner_tipi
    if data.container_id:
        cont = db.query(Container).filter(Container.id == data.container_id).first()
        if cont:
            konteyner_no = konteyner_no or cont.konteyner_no
            iso_kod = iso_kod or cont.iso_kod
            konteyner_tipi = konteyner_tipi or cont.tip

    cc = CfsContainer(
        tenant_id=r.tenant_id or 1,
        cfs_request_id=req_id,
        container_id=data.container_id,
        sira_no=sira,
        konteyner_no=(konteyner_no or "").upper() or None,
        konteyner_tipi=konteyner_tipi,
        iso_kod=iso_kod,
        durum="bekliyor",
    )
    db.add(cc)
    db.commit()
    db.refresh(cc)

    record_event(
        db, tip="cfs.container_added",
        mesaj=f"CFS {r.talep_no} -> kont #{sira} ({konteyner_no or 'TBD'})",
        entity_tipi="cfs_container", entity_id=cc.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit()
    return _cc_resp(cc)


class CfsContainerPatch(BaseModel):
    konteyner_no: Optional[str] = Field(default=None, max_length=20)
    konteyner_tipi: Optional[str] = Field(default=None, max_length=10)
    iso_kod: Optional[str] = Field(default=None, max_length=10)
    durum: Optional[str] = Field(
        default=None,
        pattern="^(bekliyor|dolduruluyor|tamam|hata)$",
    )
    muhur_no_acente: Optional[str] = Field(default=None, max_length=50)
    muhur_no_liman: Optional[str] = Field(default=None, max_length=50)
    muhur_no_gumruk: Optional[str] = Field(default=None, max_length=50)
    brut_kg: Optional[float] = Field(default=None, ge=0)
    net_kg: Optional[float] = Field(default=None, ge=0)
    paket_sayisi: Optional[int] = Field(default=None, ge=0)
    foto_urls: Optional[list] = None
    belge_urls: Optional[list] = None
    detay: Optional[dict] = None
    notlar: Optional[str] = None


@cfs_router.patch("/containers/{cc_id}")
def cfs_container_patch(
    cc_id: int,
    data: CfsContainerPatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """CFS konteyner satirini guncelle.

    Durum gecisleri:
      bekliyor    -> dolduruluyor: baslangic_at otomatik set
      dolduruluyor -> tamam:        bitis_at otomatik set
                                    + muhur (acente VEYA liman) zorunlu
      * -> hata: serbest
    """
    cc = db.query(CfsContainer).filter(CfsContainer.id == cc_id).first()
    if not cc:
        raise HTTPException(404, "CFS konteyneri bulunamadi")

    # CFS durum kontrolu
    cfs = db.query(CfsRequest).filter(CfsRequest.id == cc.cfs_request_id).first()
    if cfs and cfs.durum in ("tamamlandi", "iptal", "reddedildi"):
        raise HTTPException(
            400, f"CFS {cfs.durum} durumda — konteyner guncellenemez"
        )

    payload = data.model_dump(exclude_unset=True)
    eski_durum = cc.durum

    # Durum gecisi yan etkileri
    if "durum" in payload:
        yeni_durum = payload["durum"]
        if eski_durum == "bekliyor" and yeni_durum == "dolduruluyor":
            cc.baslangic_at = now_utc()
        elif yeni_durum == "tamam":
            # En az bir muhur verilmis olmali (mevcut + payload kombine)
            muhur_acente = payload.get("muhur_no_acente", cc.muhur_no_acente)
            muhur_liman = payload.get("muhur_no_liman", cc.muhur_no_liman)
            if not (muhur_acente or muhur_liman):
                raise HTTPException(
                    400, "Tamam icin en az bir muhur (acente veya liman) gerekli"
                )
            cc.bitis_at = now_utc()
        cc.durum = yeni_durum
        del payload["durum"]

    # Geri kalan alanlar
    for k, v in payload.items():
        if k == "konteyner_no" and v:
            v = v.upper()
        setattr(cc, k, v)

    db.commit()
    db.refresh(cc)

    if eski_durum != cc.durum:
        record_event(
            db, tip="cfs.container_durum",
            mesaj=(
                f"CFS kont #{cc.sira_no} ({cc.konteyner_no or 'TBD'}): "
                f"{eski_durum} -> {cc.durum}"
            ),
            entity_tipi="cfs_container", entity_id=cc.id,
            kullanici=current_user.kullanici_adi,
            seviye="success" if cc.durum == "tamam" else "info",
        )
        db.commit()

    return _cc_resp(cc)


@cfs_router.delete("/containers/{cc_id}", status_code=204)
def cfs_container_delete(
    cc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """CFS konteyner satirini sil.

    Sadece bekliyor durumda olan konteynerler silinebilir.
    CFS operasyonda/duraklatildi degilse silmek tehlikeli olabilir,
    yine de bekliyor durumdaysa izin veriyoruz.
    """
    cc = db.query(CfsContainer).filter(CfsContainer.id == cc_id).first()
    if not cc:
        raise HTTPException(404, "CFS konteyneri bulunamadi")
    if cc.durum != "bekliyor":
        raise HTTPException(
            400, f"Sadece 'bekliyor' durumdaki konteyner silinebilir, "
                 f"mevcut: {cc.durum}"
        )
    cfs_id = cc.cfs_request_id
    sira = cc.sira_no
    konteyner_no = cc.konteyner_no
    db.delete(cc)
    db.commit()

    record_event(
        db, tip="cfs.container_removed",
        mesaj=f"CFS kont #{sira} ({konteyner_no or 'TBD'}) silindi",
        entity_tipi="cfs_request", entity_id=cfs_id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit()
    return None


# ============================================================
# Sprint 16 Faz III — Posta Bekleme (operasyon bekleme kayitlari)
# ============================================================

posta_bekleme_router = APIRouter(prefix="/api/posta-bekleme", tags=["posta-bekleme"])


def _pb_resp(p: PostaBekleme) -> dict:
    return {
        "id": p.id,
        "cfs_request_id": p.cfs_request_id,
        "cfs_container_id": p.cfs_container_id,
        "puantor_user_id": p.puantor_user_id,
        "vardiya": p.vardiya,
        "sebep": p.sebep,
        "baslangic_at": p.baslangic_at.isoformat() if p.baslangic_at else None,
        "bitis_at": p.bitis_at.isoformat() if p.bitis_at else None,
        "dakika": p.dakika,
        "durum": p.durum,
        "notlar": p.notlar,
    }


class PostaBeklemeStart(BaseModel):
    cfs_request_id: int
    cfs_container_id: Optional[int] = None
    sebep: str = Field(..., min_length=2, max_length=500)


@posta_bekleme_router.post("/start", status_code=201)
def posta_bekleme_start(
    data: PostaBeklemeStart,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Posta bekleme baslat — bekleme aciliyor.

    CFS operasyonda veya duraklatildi durumda olmali.
    Ayni CFS'de devam eden bekleme varsa 400.
    """
    cfs = db.query(CfsRequest).filter(CfsRequest.id == data.cfs_request_id).first()
    if not cfs:
        raise HTTPException(404, "CFS bulunamadi")
    if cfs.durum not in ("operasyonda", "duraklatildi", "onaylandi"):
        raise HTTPException(
            400, f"Bekleme baslatmak icin CFS operasyonda/duraklatildi olmali, "
                 f"mevcut: {cfs.durum}"
        )

    # Devam eden bekleme var mi?
    devam = (
        db.query(PostaBekleme)
        .filter(PostaBekleme.cfs_request_id == data.cfs_request_id)
        .filter(PostaBekleme.durum == "devam_ediyor")
        .first()
    )
    if devam:
        raise HTTPException(
            400,
            f"CFS {cfs.talep_no}'de zaten devam eden bekleme var (#{devam.id}). "
            f"Once bitir."
        )

    # cfs_container_id verildiyse dogrula
    if data.cfs_container_id:
        cc = db.query(CfsContainer).filter(
            CfsContainer.id == data.cfs_container_id
        ).first()
        if not cc or cc.cfs_request_id != data.cfs_request_id:
            raise HTTPException(400, "CFS konteyneri gecersiz")

    # ServiceRequest'ten vardiya snapshot
    vardiya_snap = None
    if cfs.service_request_id:
        sr = db.query(ServiceRequest).filter(
            ServiceRequest.id == cfs.service_request_id
        ).first()
        if sr:
            vardiya_snap = sr.vardiya

    p = PostaBekleme(
        tenant_id=cfs.tenant_id or 1,
        cfs_request_id=data.cfs_request_id,
        cfs_container_id=data.cfs_container_id,
        puantor_user_id=current_user.id,
        vardiya=vardiya_snap,
        sebep=data.sebep,
        baslangic_at=now_utc(),
        durum="devam_ediyor",
    )
    db.add(p); db.commit(); db.refresh(p)

    record_event(
        db, tip="posta_bekleme.started",
        mesaj=f"CFS {cfs.talep_no}: posta bekleme basladi ({data.sebep[:60]})",
        entity_tipi="posta_bekleme", entity_id=p.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit()
    return _pb_resp(p)


class PostaBeklemeEnd(BaseModel):
    notlar: Optional[str] = None


@posta_bekleme_router.post("/{pb_id}/end")
def posta_bekleme_end(
    pb_id: int,
    data: PostaBeklemeEnd,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Posta bekleme bitir — dakika otomatik hesaplanir.

    devam_ediyor -> tamamlandi
    """
    p = db.query(PostaBekleme).filter(PostaBekleme.id == pb_id).first()
    if not p:
        raise HTTPException(404, "Posta bekleme bulunamadi")
    if p.durum != "devam_ediyor":
        raise HTTPException(
            400, f"Sadece 'devam_ediyor' durumdaki bekleme bitirilebilir, "
                 f"mevcut: {p.durum}"
        )

    p.bitis_at = now_utc()
    delta = (p.bitis_at - p.baslangic_at).total_seconds() / 60.0
    p.dakika = max(1, int(round(delta)))  # En az 1 dakika
    p.durum = "tamamlandi"
    if data.notlar:
        p.notlar = data.notlar
    db.commit(); db.refresh(p)

    record_event(
        db, tip="posta_bekleme.ended",
        mesaj=f"Posta bekleme bitti — {p.dakika} dk ({p.sebep[:60]})",
        entity_tipi="posta_bekleme", entity_id=p.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit()
    return _pb_resp(p)


@posta_bekleme_router.get("/cfs/{cfs_id}")
def posta_bekleme_list(
    cfs_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """CFS'in tum posta bekleme kayitlari + ozet."""
    rows = (
        db.query(PostaBekleme)
        .filter(PostaBekleme.cfs_request_id == cfs_id)
        .order_by(PostaBekleme.baslangic_at)
        .all()
    )
    items = [_pb_resp(r) for r in rows]
    toplam_dakika = sum((r.dakika or 0) for r in rows if r.durum == "tamamlandi")
    import math
    toplam_saat_yukari = math.ceil(toplam_dakika / 60) if toplam_dakika > 0 else 0
    return {
        "items": items,
        "ozet": {
            "kayit_sayisi": len(items),
            "devam_eden": sum(1 for r in rows if r.durum == "devam_ediyor"),
            "tamamlanan": sum(1 for r in rows if r.durum == "tamamlandi"),
            "toplam_dakika": toplam_dakika,
            "toplam_saat_yukari_yuvarlak": toplam_saat_yukari,
        },
    }


@posta_bekleme_router.delete("/{pb_id}", status_code=204)
def posta_bekleme_delete(
    pb_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Posta bekleme kaydi sil — sadece yanlis baslatilmis 'devam_ediyor' icin.

    'tamamlandi' kayitlar audit gerektigi icin silinemez.
    """
    p = db.query(PostaBekleme).filter(PostaBekleme.id == pb_id).first()
    if not p:
        raise HTTPException(404, "Posta bekleme bulunamadi")
    if p.durum != "devam_ediyor":
        raise HTTPException(
            400, "Sadece 'devam_ediyor' durumdaki bekleme silinebilir "
                 "(tamamlanmis kayitlar audit nedeniyle korunur)"
        )
    cfs_id = p.cfs_request_id
    db.delete(p); db.commit()

    record_event(
        db, tip="posta_bekleme.deleted",
        mesaj=f"Posta bekleme #{pb_id} silindi (devam_ediyor)",
        entity_tipi="cfs_request", entity_id=cfs_id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit()
    return None


# ============================================================
# Sıvı Yuk (Faz 2C.3)
# ============================================================

liquid_router = APIRouter(prefix="/api/liquid", tags=["liquid"])


class TankCreate(BaseModel):
    kod: str = Field(..., min_length=1, max_length=20)
    ad: str = Field(..., min_length=1, max_length=100)
    akiskan_tipi: str = Field(..., pattern="^(petrol_urunleri|kimyasal|lpg|lng|bitkisel_yag|diger)$")
    kapasite_m3: float = Field(..., gt=0)
    berth_id: Optional[int] = None
    aciklama: Optional[str] = None


class LiquidOpCreate(BaseModel):
    yon: str = Field(..., pattern="^(tahliye|yukleme)$")
    tank_id: int
    gemi_adi: str = Field(..., min_length=1, max_length=100)
    imo: Optional[int] = None
    sefer_no: Optional[str] = None
    acente: Optional[str] = None
    akiskan_tipi: str
    plan_miktar_m3: float = Field(..., gt=0)
    plan_basla: Optional[datetime] = None
    plan_bitis: Optional[datetime] = None
    aciklama: Optional[str] = None


def _next_liquid_op_no(db: Session) -> str:
    yil = now_utc().year
    prefix = f"SVI-{yil}-"
    last = (
        db.query(LiquidOperation)
        .filter(LiquidOperation.operasyon_no.like(prefix + "%"))
        .order_by(LiquidOperation.operasyon_no.desc())
        .first()
    )
    n = 1
    if last:
        try: n = int(last.operasyon_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = db.query(LiquidOperation).filter(
                LiquidOperation.operasyon_no.like(prefix + "%")).count() + 1
    return f"{prefix}{n:06d}"


@liquid_router.post("/tanks", status_code=201)
def tank_create(
    data: TankCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if db.query(LiquidTank).filter(LiquidTank.kod == data.kod).first():
        raise HTTPException(400, f"Tank kodu '{data.kod}' zaten var")
    t = LiquidTank(**data.model_dump())
    db.add(t); db.commit(); db.refresh(t)
    return {"id": t.id, "kod": t.kod, "ad": t.ad, "kapasite_m3": t.kapasite_m3, "doluluk_pct": t.doluluk_pct}


@liquid_router.get("/tanks")
def tanks_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = db.query(LiquidTank).filter(LiquidTank.aktif.is_(True)).order_by(LiquidTank.kod).all()
    return [
        {"id": t.id, "kod": t.kod, "ad": t.ad, "akiskan_tipi": t.akiskan_tipi,
         "kapasite_m3": t.kapasite_m3, "mevcut_m3": t.mevcut_m3, "doluluk_pct": t.doluluk_pct,
         "berth_id": t.berth_id}
        for t in rows
    ]


@liquid_router.post("/operations", status_code=201)
def liquid_op_create(
    data: LiquidOpCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    tank = db.query(LiquidTank).filter(LiquidTank.id == data.tank_id).first()
    if not tank: raise HTTPException(404, "Tank bulunamadi")
    op = LiquidOperation(
        operasyon_no=_next_liquid_op_no(db),
        olusturan_kullanici=current_user.kullanici_adi,
        **data.model_dump(),
    )
    db.add(op); db.flush()
    record_event(
        db, tip="liquid.operation_created",
        mesaj=f"Sıvı op {op.operasyon_no}: {op.yon} {op.plan_miktar_m3}m³ {op.akiskan_tipi}",
        entity_tipi="liquid_operation", entity_id=op.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(op)
    return _liquid_resp(op)


def _liquid_resp(op: LiquidOperation) -> dict:
    return {
        "id": op.id, "operasyon_no": op.operasyon_no,
        "yon": op.yon, "durum": op.durum,
        "tank_id": op.tank_id, "tank_kod": op.tank.kod if op.tank else None,
        "gemi_adi": op.gemi_adi, "imo": op.imo, "sefer_no": op.sefer_no,
        "akiskan_tipi": op.akiskan_tipi,
        "plan_miktar_m3": op.plan_miktar_m3, "gerceklesen_m3": op.gerceklesen_m3,
        "plan_basla": op.plan_basla.isoformat() if op.plan_basla else None,
        "plan_bitis": op.plan_bitis.isoformat() if op.plan_bitis else None,
        "gercek_basla": op.gercek_basla.isoformat() if op.gercek_basla else None,
        "gercek_bitis": op.gercek_bitis.isoformat() if op.gercek_bitis else None,
        "aciklama": op.aciklama,
    }


@liquid_router.get("/operations")
def liquid_ops_list(
    durum: Optional[str] = None,
    yon: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(LiquidOperation)
    if durum: q = q.filter(LiquidOperation.durum == durum)
    if yon: q = q.filter(LiquidOperation.yon == yon)
    rows = q.order_by(desc(LiquidOperation.created_at)).limit(limit).all()
    return [_liquid_resp(op) for op in rows]


@liquid_router.post("/operations/{op_id}/start")
def liquid_op_start(
    op_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    op = db.query(LiquidOperation).filter(LiquidOperation.id == op_id).first()
    if not op: raise HTTPException(404, "Operasyon bulunamadi")
    if op.durum != "planli":
        raise HTTPException(400, f"Planli olmali, mevcut: {op.durum}")
    op.durum = "basladi"; op.gercek_basla = now_utc()
    db.commit(); db.refresh(op)
    return _liquid_resp(op)


class LiquidCompleteRequest(BaseModel):
    gerceklesen_m3: float = Field(..., gt=0)


@liquid_router.post("/operations/{op_id}/complete")
def liquid_op_complete(
    op_id: int,
    data: LiquidCompleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    gerceklesen_m3 = data.gerceklesen_m3
    op = db.query(LiquidOperation).filter(LiquidOperation.id == op_id).first()
    if not op: raise HTTPException(404, "Operasyon bulunamadi")
    if op.durum != "basladi":
        raise HTTPException(400, f"Basladi olmali, mevcut: {op.durum}")
    op.durum = "tamamlandi"
    op.gerceklesen_m3 = gerceklesen_m3
    op.gercek_bitis = now_utc()
    # Tank stogu guncelle
    if op.tank:
        if op.yon == "tahliye":
            op.tank.mevcut_m3 = min(op.tank.mevcut_m3 + gerceklesen_m3, op.tank.kapasite_m3)
        else:  # yukleme
            op.tank.mevcut_m3 = max(op.tank.mevcut_m3 - gerceklesen_m3, 0)
    record_event(
        db, tip="liquid.operation_completed",
        mesaj=f"Sıvı op {op.operasyon_no} tamam: {gerceklesen_m3}m³",
        entity_tipi="liquid_operation", entity_id=op.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )
    db.commit(); db.refresh(op)
    return _liquid_resp(op)


# ============================================================
# Service Requests / Talepler (Faz 2C.4)
# ============================================================

servreq_router = APIRouter(prefix="/api/service-requests", tags=["service-requests"])


class ServiceRequestCreate(BaseModel):
    # 10 yeni operasyon hizmeti + eski genel + stuffing/stripping (geriye uyum)
    kategori: str = Field(
        ...,
        pattern="^(ic_bosaltma|ic_dolum|dolu_cikis|muayene|tam_tespit|aktarma_kapali_depo|ilaclama|yikama|tamir|numune_alma|ekipman|izin|rapor|ozel_islem|sikayet|diger|stuffing|stripping)$",
    )
    baslik: str = Field(..., min_length=3, max_length=200)
    aciklama: Optional[str] = None
    oncelik: str = Field(default="normal", pattern="^(dusuk|normal|yuksek|acil)$")
    customer_id: Optional[int] = None
    iletisim_adi: Optional[str] = None
    iletisim_telefon: Optional[str] = None
    iletisim_eposta: Optional[str] = None
    container_id: Optional[int] = None
    calculation_id: Optional[int] = None
    bl_no: Optional[str] = Field(None, max_length=50)
    planlanan_tarih: Optional[str] = None  # YYYY-MM-DD


class ServiceRequestUpdate(BaseModel):
    """Operator/admin talep duzenleme — kullanici sonradan duzeltebilsin."""
    baslik: Optional[str] = Field(None, min_length=3, max_length=200)
    aciklama: Optional[str] = None
    oncelik: Optional[str] = Field(None, pattern="^(dusuk|normal|yuksek|acil)$")
    bl_no: Optional[str] = Field(None, max_length=50)
    planlanan_tarih: Optional[str] = None
    iletisim_telefon: Optional[str] = None


class OdemeOnay(BaseModel):
    """3. sahis odeme onay — operatorun '$ alindi' isaretlemesi."""
    durum: str = Field(..., pattern="^(onaylandi|iptal)$")
    not_: Optional[str] = Field(None, alias="not", max_length=200)


class ServiceRequestAssign(BaseModel):
    atanan_kullanici: str = Field(..., min_length=1, max_length=50)
    atanan_user_id: Optional[int] = None  # Vardiya Yonetimi FK (opsiyonel)


class ServiceRequestResolve(BaseModel):
    yanit: str = Field(..., min_length=3)


def _next_servreq_no(db: Session) -> str:
    yil = now_utc().year
    prefix = f"TLP-{yil}-"
    last = (
        db.query(ServiceRequest)
        .filter(ServiceRequest.talep_no.like(prefix + "%"))
        .order_by(ServiceRequest.talep_no.desc())
        .first()
    )
    n = 1
    if last:
        try: n = int(last.talep_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = db.query(ServiceRequest).filter(
                ServiceRequest.talep_no.like(prefix + "%")).count() + 1
    return f"{prefix}{n:06d}"


def _sr_resp(r: ServiceRequest) -> dict:
    return {
        "id": r.id, "talep_no": r.talep_no, "kategori": r.kategori,
        "durum": r.durum, "oncelik": r.oncelik,
        "baslik": r.baslik, "aciklama": r.aciklama,
        "customer_id": r.customer_id,
        "iletisim_adi": r.iletisim_adi,
        "iletisim_telefon": r.iletisim_telefon,
        "iletisim_eposta": r.iletisim_eposta,
        "atanan_kullanici": r.atanan_kullanici,
        "atanan_user_id": r.atanan_user_id,  # Faz: Vardiya Yonetimi atama uyumu
        "container_id": r.container_id, "calculation_id": r.calculation_id,
        "bl_no": r.bl_no,
        "planlanan_tarih": r.planlanan_tarih.isoformat() if r.planlanan_tarih else None,
        "odeme_durumu": r.odeme_durumu,
        "yanit": r.yanit, "kapanma_sebebi": r.kapanma_sebebi,
        "talep_tarihi": r.talep_tarihi.isoformat(),
        "tamamlanma_tarihi": r.tamamlanma_tarihi.isoformat() if r.tamamlanma_tarihi else None,
        "olusturan_kullanici": r.olusturan_kullanici,
        # Sprint 16 Faz V — Gemi yanasma + posta talebi alanlari
        "vessel_call_id": r.vessel_call_id,
        "operasyon_tipi": r.operasyon_tipi,
        "tahliye_adet": r.tahliye_adet,
        "yukleme_adet": r.yukleme_adet,
        "vinc_sayisi": r.vinc_sayisi,
        "ek_hizmetler": r.ek_hizmetler,
        "tarih_basla": r.tarih_basla.isoformat() if r.tarih_basla else None,
        "tarih_bitis": r.tarih_bitis.isoformat() if r.tarih_bitis else None,
        "vardiya": r.vardiya,
    }


@servreq_router.post("/", status_code=201)
def sr_create(
    data: ServiceRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = ServiceRequest(
        talep_no=_next_servreq_no(db),
        durum="yeni",
        olusturan_kullanici=current_user.kullanici_adi,
        **data.model_dump(),
    )
    db.add(r); db.flush()
    record_event(
        db, tip="service_request.created",
        mesaj=f"Talep {r.talep_no}: {r.baslik[:60]} ({r.kategori})",
        entity_tipi="service_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi,
        seviye="warning" if r.oncelik in ("yuksek", "acil") else "info",
    )
    db.commit(); db.refresh(r)
    return _sr_resp(r)


@servreq_router.get("/")
def sr_list(
    durum: Optional[str] = None,
    kategori: Optional[str] = None,
    oncelik: Optional[str] = None,
    atanan: Optional[str] = None,
    atanan_user_id: Optional[int] = None,  # Faz: Vardiya Yonetimi filter
    sadece_atanmis: bool = False,           # Faz: atanmis olanlari listele
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(ServiceRequest)
    if durum: q = q.filter(ServiceRequest.durum == durum)
    if kategori: q = q.filter(ServiceRequest.kategori == kategori)
    if oncelik: q = q.filter(ServiceRequest.oncelik == oncelik)
    if atanan: q = q.filter(ServiceRequest.atanan_kullanici == atanan)
    if atanan_user_id is not None:
        q = q.filter(ServiceRequest.atanan_user_id == atanan_user_id)
    if sadece_atanmis:
        q = q.filter(ServiceRequest.atanan_user_id.isnot(None))
    rows = q.order_by(desc(ServiceRequest.talep_tarihi)).limit(limit).all()
    return [_sr_resp(r) for r in rows]


@servreq_router.post("/{req_id}/assign")
def sr_assign(
    req_id: int,
    data: ServiceRequestAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = db.query(ServiceRequest).filter(ServiceRequest.id == req_id).first()
    if not r: raise HTTPException(404, "Talep bulunamadi")
    r.atanan_kullanici = data.atanan_kullanici
    # Faz: Vardiya Yonetimi atama uyumu — user_id varsa kaydet, yoksa
    # username'den lookup yap (eski API uyumu)
    if data.atanan_user_id is not None:
        r.atanan_user_id = data.atanan_user_id
    else:
        u = db.query(User).filter(
            User.tenant_id == current_user.tenant_id,
            User.kullanici_adi == data.atanan_kullanici,
        ).first()
        if u:
            r.atanan_user_id = u.id
    if r.durum == "yeni":
        r.durum = "atandi"
    db.commit(); db.refresh(r)
    return _sr_resp(r)


@servreq_router.post("/{req_id}/start")
def sr_start(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = db.query(ServiceRequest).filter(ServiceRequest.id == req_id).first()
    if not r: raise HTTPException(404, "Talep bulunamadi")
    if r.durum not in ("yeni", "atandi"):
        raise HTTPException(400, f"Mevcut durum: {r.durum}")
    r.durum = "islemde"
    db.commit(); db.refresh(r)
    return _sr_resp(r)


@servreq_router.post("/{req_id}/resolve")
def sr_resolve(
    req_id: int,
    data: ServiceRequestResolve,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    r = db.query(ServiceRequest).filter(ServiceRequest.id == req_id).first()
    if not r: raise HTTPException(404, "Talep bulunamadi")
    r.durum = "tamamlandi"
    r.yanit = data.yanit
    r.tamamlanma_tarihi = now_utc()
    record_event(
        db, tip="service_request.resolved",
        mesaj=f"Talep {r.talep_no} cozumlendi",
        entity_tipi="service_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )
    db.commit(); db.refresh(r)
    return _sr_resp(r)


@servreq_router.patch("/{req_id}")
def sr_update(
    req_id: int,
    data: ServiceRequestUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Operator/admin talebi duzenler (baslik/aciklama/oncelik/tarih/BL)."""
    from datetime import datetime
    r = db.query(ServiceRequest).filter(ServiceRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "Talep bulunamadi")
    if r.durum in ("tamamlandi", "iptal"):
        raise HTTPException(400, "Bu talep duzenlenemez")
    if data.baslik is not None: r.baslik = data.baslik
    if data.aciklama is not None: r.aciklama = data.aciklama
    if data.oncelik is not None: r.oncelik = data.oncelik
    if data.bl_no is not None: r.bl_no = data.bl_no.strip() or None
    if data.iletisim_telefon is not None: r.iletisim_telefon = data.iletisim_telefon
    if data.planlanan_tarih is not None:
        try:
            r.planlanan_tarih = datetime.fromisoformat(
                data.planlanan_tarih + ("T00:00:00" if "T" not in data.planlanan_tarih else "")
            )
        except ValueError:
            raise HTTPException(400, "Gecersiz planlanan_tarih formati")
    db.commit(); db.refresh(r)
    return _sr_resp(r)


@servreq_router.post("/{req_id}/cancel")
def sr_cancel(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Talebi iptal et."""
    r = db.query(ServiceRequest).filter(ServiceRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "Talep bulunamadi")
    if r.durum == "tamamlandi":
        raise HTTPException(400, "Tamamlanmis talep iptal edilemez")
    r.durum = "iptal"
    record_event(
        db, tip="service_request.cancelled",
        mesaj=f"Talep {r.talep_no} iptal edildi",
        entity_tipi="service_request", entity_id=r.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit(); db.refresh(r)
    return _sr_resp(r)


@servreq_router.post("/{req_id}/odeme-onay")
def sr_odeme_onay(
    req_id: int,
    data: OdemeOnay,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """3. sahis musteri odemesi alindi mi onayla.
    durum=onaylandi -> talep ertesi gun programa girer.
    durum=iptal -> talep iptal (zaten odeme deadline'i kaciris)."""
    r = db.query(ServiceRequest).filter(ServiceRequest.id == req_id).first()
    if not r:
        raise HTTPException(404, "Talep bulunamadi")
    auto_cfs = None
    if data.durum == "onaylandi":
        r.odeme_durumu = "onaylandi"
        record_event(
            db, tip="service_request.payment_approved",
            mesaj=f"Talep {r.talep_no} odemesi alindi (operator: {current_user.kullanici_adi})",
            entity_tipi="service_request", entity_id=r.id,
            kullanici=current_user.kullanici_adi, seviye="success",
        )
        # Faz 11a — Stuffing/stripping kategorili talep -> otomatik CFS
        from app.services.cfs_auto import auto_create_cfs_for_request
        auto_cfs = auto_create_cfs_for_request(db, r, created_by_user=current_user)
        if auto_cfs:
            record_event(
                db, tip="cfs.auto_created",
                mesaj=f"Talep {r.talep_no} -> CFS {auto_cfs.talep_no} otomatik olusturuldu",
                entity_tipi="cfs_request", entity_id=auto_cfs.id,
                kullanici=current_user.kullanici_adi, seviye="info",
            )
    else:
        r.odeme_durumu = "iptal"
        r.durum = "iptal"
        record_event(
            db, tip="service_request.payment_failed",
            mesaj=f"Talep {r.talep_no} odeme iptal — talep programa alinmiyor",
            entity_tipi="service_request", entity_id=r.id,
            kullanici=current_user.kullanici_adi, seviye="warning",
        )
    db.commit(); db.refresh(r)
    resp = _sr_resp(r)
    if auto_cfs:
        resp["cfs"] = {
            "id": auto_cfs.id, "talep_no": auto_cfs.talep_no, "durum": auto_cfs.durum,
        }
    return resp


@servreq_router.get("/program")
def sr_daily_program(
    tarih: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Verilen tarih icin operasyon hizmet programi (default: yarin).
    Sadece odeme_durumu='onaylandi' VE durum NOT IN ('iptal','tamamlandi')
    olanlar listelenir. 3. sahis kuralini otomatik uygular: odenmemis
    talepler programda gozukmez.
    """
    from datetime import datetime, timedelta, date as date_cls

    if tarih:
        try:
            target_date = datetime.fromisoformat(tarih).date()
        except ValueError:
            raise HTTPException(400, "Tarih formati YYYY-MM-DD olmali")
    else:
        target_date = (now_utc() + timedelta(days=1)).date()

    start = datetime.combine(target_date, datetime.min.time())
    end = start + timedelta(days=1)

    rows = (
        db.query(ServiceRequest)
        .filter(
            ServiceRequest.planlanan_tarih >= start,
            ServiceRequest.planlanan_tarih < end,
            ServiceRequest.odeme_durumu == "onaylandi",
            ServiceRequest.durum.notin_(["iptal", "tamamlandi"]),
        )
        .order_by(
            ServiceRequest.oncelik.desc(),  # acil > yuksek > normal > dusuk
            ServiceRequest.talep_tarihi.asc(),
        )
        .all()
    )

    # Kategori bazli grupla
    KAT_LABEL = {
        "ic_bosaltma": "İç Boşaltma",
        "ic_dolum": "İç Dolum",
        "dolu_cikis": "Konteyner Dolu Çıkış",
        "muayene": "Muayene",
        "tam_tespit": "Tam Tespit",
        "aktarma_kapali_depo": "Aktarma Kapalı Depoya",
        "ilaclama": "İlaçlama",
        "yikama": "Yıkama",
        "tamir": "Tamir",
        "numune_alma": "Numune Alma",
        "stuffing": "Stuffing (eski)",
        "stripping": "Stripping (eski)",
    }
    grouped = {}
    for r in rows:
        key = r.kategori
        grouped.setdefault(key, []).append(_sr_resp(r))

    # Customer unvani da iliskele (frontend rapor icin)
    cust_map = {}
    cust_ids = list({r.customer_id for r in rows if r.customer_id})
    if cust_ids:
        from app.models import Customer
        for c in db.query(Customer).filter(Customer.id.in_(cust_ids)).all():
            cust_map[c.id] = {"unvan": c.unvan, "tip": c.tip or "1_sahis"}

    # Her kayda customer ekle
    out_groups = []
    for kat, items in grouped.items():
        for it in items:
            it["customer"] = cust_map.get(it.get("customer_id"))
        out_groups.append({
            "kategori": kat,
            "kategori_label": KAT_LABEL.get(kat, kat),
            "adet": len(items),
            "talepler": items,
        })
    out_groups.sort(key=lambda g: KAT_LABEL.get(g["kategori"], g["kategori"]))

    return {
        "tarih": target_date.isoformat(),
        "toplam_talep": len(rows),
        "kategori_sayisi": len(grouped),
        "gruplar": out_groups,
    }


# ============================================================
# Tally Records / Puantor (Faz 2C.5)
# ============================================================

tally_router = APIRouter(prefix="/api/tally", tags=["tally"])


class TallyCreate(BaseModel):
    nokta: str = Field(..., pattern="^(kapi|cfs|yard|gemi|tank)$")
    container_id: Optional[int] = None
    konteyner_no: Optional[str] = Field(default=None, max_length=20)
    arrival_request_id: Optional[int] = None
    cfs_request_id: Optional[int] = None
    cfs_container_id: Optional[int] = None  # Sprint 16 Faz II — multi-konteyner
    sayim_adet: Optional[int] = Field(default=None, ge=0)
    sayim_agirlik_kg: Optional[float] = Field(default=None, ge=0)
    durum_tespit: Optional[str] = Field(default=None, max_length=50)
    notlar: Optional[str] = None
    fotograf_url: Optional[str] = Field(default=None, max_length=500)
    zaman: Optional[datetime] = None
    # ============ Sprint 16 — Kapsamli tespit ============
    hasar_var: Optional[bool] = None
    muhur_durumu: Optional[str] = Field(
        default=None, pattern="^(saglam|kirik|kayip|degisik)$"
    )
    brut_kg: Optional[float] = Field(default=None, ge=0)
    vgm_onayli: Optional[bool] = None
    dg_var: Optional[bool] = None
    reefer_durumu: Optional[str] = Field(
        default=None, pattern="^(calisiyor|kapali|arizali|yok)$"
    )
    foto_urls: Optional[list] = None  # list[str]
    belge_urls: Optional[list] = None  # list[str]
    detay: Optional[dict] = None
    # Esnek detay JSON'u: hasar_tipleri[], hasar_yerleri[],
    # muhur_no_musteri/acente/liman/gumruk, reefer detay (set_temp, real_temp),
    # DG detay (imo_class, un_no, etiket_saglam),
    # operasyonel flag'ler (ilaclama_gerekli, yikama_gerekli, tamir_gerekli, numune_alindi)


@tally_router.post("/", status_code=201)
def tally_create(
    data: TallyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    t = TallyRecord(
        puantor=current_user.kullanici_adi,
        zaman=data.zaman or now_utc(),
        **{k: v for k, v in data.model_dump().items() if k != "zaman"},
    )
    db.add(t); db.flush()
    # Uyari seviyesi: hasar/eksik durum tespit, hasar_var True,
    # muhur kirik/kayip, reefer arizali -> warning
    seviye = "info"
    if t.durum_tespit in ("hasarli", "eksik"):
        seviye = "warning"
    elif t.hasar_var:
        seviye = "warning"
    elif t.muhur_durumu in ("kirik", "kayip"):
        seviye = "warning"
    elif t.reefer_durumu == "arizali":
        seviye = "warning"
    record_event(
        db, tip="tally.recorded",
        mesaj=f"Puantor: {t.nokta} {t.konteyner_no or ''} {t.durum_tespit or ''}",
        entity_tipi="tally", entity_id=t.id,
        kullanici=current_user.kullanici_adi,
        seviye=seviye,
    )
    db.commit(); db.refresh(t)
    return _tally_resp(t)


def _tally_resp(t: TallyRecord) -> dict:
    return {
        "id": t.id, "nokta": t.nokta,
        "container_id": t.container_id, "konteyner_no": t.konteyner_no,
        "arrival_request_id": t.arrival_request_id, "cfs_request_id": t.cfs_request_id,
        "cfs_container_id": t.cfs_container_id,
        "sayim_adet": t.sayim_adet, "sayim_agirlik_kg": t.sayim_agirlik_kg,
        "durum_tespit": t.durum_tespit, "notlar": t.notlar,
        "fotograf_url": t.fotograf_url,
        "puantor": t.puantor, "zaman": t.zaman.isoformat(),
        # Sprint 16 — kapsamli tespit
        "hasar_var": t.hasar_var,
        "muhur_durumu": t.muhur_durumu,
        "brut_kg": t.brut_kg,
        "vgm_onayli": t.vgm_onayli,
        "dg_var": t.dg_var,
        "reefer_durumu": t.reefer_durumu,
        "foto_urls": t.foto_urls or [],
        "belge_urls": t.belge_urls or [],
        "detay": t.detay or {},
    }


@tally_router.get("/")
def tally_list(
    nokta: Optional[str] = None,
    konteyner_no: Optional[str] = None,
    puantor: Optional[str] = None,
    durum_tespit: Optional[str] = None,
    hasar_var: Optional[bool] = None,
    muhur_durumu: Optional[str] = None,
    reefer_durumu: Optional[str] = None,
    dg_var: Optional[bool] = None,
    tarih: Optional[date_type] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(TallyRecord)
    if nokta: q = q.filter(TallyRecord.nokta == nokta)
    if konteyner_no:
        q = q.filter(TallyRecord.konteyner_no.ilike(f"%{konteyner_no.upper()}%"))
    if puantor: q = q.filter(TallyRecord.puantor == puantor)
    if durum_tespit: q = q.filter(TallyRecord.durum_tespit == durum_tespit)
    if hasar_var is not None: q = q.filter(TallyRecord.hasar_var == hasar_var)
    if muhur_durumu: q = q.filter(TallyRecord.muhur_durumu == muhur_durumu)
    if reefer_durumu: q = q.filter(TallyRecord.reefer_durumu == reefer_durumu)
    if dg_var is not None: q = q.filter(TallyRecord.dg_var == dg_var)
    if tarih:
        from sqlalchemy import func
        q = q.filter(func.date(TallyRecord.zaman) == tarih)
    rows = q.order_by(desc(TallyRecord.zaman)).limit(limit).all()
    return [_tally_resp(t) for t in rows]
