"""
Quayt — Tahakkuk API (Faz 7)

Operasyon raporundan tahakkuk olusturma + manuel duzeltme akisi.

Endpoints:
  GET  /api/vessel-calls/{id}/tahakkuk-onerisi
       Operasyon raporundan otomatik tahakkuk kalemi onerisi (DB'ye yazmaz).

  GET  /api/vessel-calls/{id}/tahakkuklar
       Bu sefere bagli olusturulmus Calculation'lar listesi.

  POST /api/vessel-calls/{id}/tahakkuk
       Onerilen veya manuel duzenlenmis kalemler ile yeni Calculation olustur.

  POST /api/calculations/{id}/items/manuel
       Mevcut Calculation'a manuel kalem ekle (Faz 7'nin "manuel duzeltme" sarti).

  POST /api/calculations/{id}/items/from-move
       Belirli bir ContainerMove'den manuel kalem turet (sadece o move).

  POST /api/calculations/{id}/items/from-service
       Belirli bir VesselService'den manuel kalem turet.

  POST /api/calculations/{id}/refresh-from-operations
       Mevcut tahakkuktaki kaynak_tip='move'|'service' kalemlerini operasyon
       verisine gore guncelle (yeni move'lar varsa ekle, silinenleri kaldir).
       Sadece taslak (durum='taslak') tahakkukta calisir.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import require_admin
from app.models import (
    VesselCall, Calculation, CalculationItem, User,
    ContainerMove, VesselService, Container, Customer, Vessel,
)
from app.routes.calculations import generate_ref_no, _recalculate_totals
from app.services.tahakkuk_suggestion import (
    suggest_for_vessel_call,
    HAREKET_ISLEM_MAP,
    HAREKET_TR,
    HIZMET_TIPI_PREFIX,
    _find_service_rate,
    _find_service_by_prefix,
)
from app.services.tahakkuk_pdf import generate_tahakkuk_pdf


router = APIRouter(tags=["tahakkuk"])


# ============ Schemas ============

class TahakkukKalem(BaseModel):
    """Onerilen veya manuel girilen kalem (POST body icinde)."""
    kategori: str = Field(default="manuel", max_length=50)
    hizmet_kodu: str = Field(..., max_length=50)
    hizmet_adi: str = Field(..., max_length=200)
    kont_tip: Optional[str] = None
    kont_sinif: Optional[str] = None
    durum: Optional[str] = None
    rejim: Optional[str] = None
    miktar: float = 1.0
    miktar_birim: str = "adet"
    birim_fiyat: float = 0.0
    tutar_usd: float = 0.0
    kapsam_tipi: str = "manuel"
    kapsam_aciklamasi: Optional[str] = None
    aciklama: Optional[str] = None
    kaynak_tip: Optional[str] = Field(None, pattern="^(move|service|manuel)$")
    kaynak_id: Optional[int] = None
    ek_bilgi: Optional[dict] = None


class TahakkukCreate(BaseModel):
    """Vessel call icin yeni Calculation (tahakkuk) olustur."""
    customer_id: Optional[int] = None
    aciklama: Optional[str] = None
    kdv_pct: float = 0.0
    kur_usd_tl: float = 38.5
    kur_eur_usd: float = 1.08
    kalemler: list[TahakkukKalem]


class ManualItemAdd(BaseModel):
    hizmet_kodu: Optional[str] = None
    hizmet_adi: str = Field(..., min_length=1, max_length=200)
    kategori: str = Field(default="manuel", max_length=50)
    miktar: float = Field(default=1.0, gt=0)
    miktar_birim: str = "adet"
    birim_fiyat: float = Field(default=0.0, ge=0)
    aciklama: Optional[str] = None


class FromMovePayload(BaseModel):
    move_id: int


class FromServicePayload(BaseModel):
    service_id: int  # VesselService.id


# ============ Helpers ============

def _get_editable(calc_id: int, db: Session) -> Calculation:
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    if calc.durum in ("kesinlesmis", "iptal"):
        raise HTTPException(400, f"{calc.durum} tahakkuk degistirilemez")
    return calc


def _next_sira(calc: Calculation) -> int:
    if not calc.items:
        return 1
    return max((i.sira or 0) for i in calc.items) + 1


def _make_item(
    calc: Calculation,
    sira: int,
    *,
    kategori: str,
    hizmet_kodu: str,
    hizmet_adi: str,
    miktar: float,
    miktar_birim: str,
    birim_fiyat: float,
    tutar_usd: float,
    kont_tip: Optional[str] = None,
    kont_sinif: Optional[str] = None,
    durum: Optional[str] = None,
    rejim: Optional[str] = None,
    kapsam_tipi: str = "manuel",
    kapsam_aciklamasi: Optional[str] = None,
    aciklama: Optional[str] = None,
    kaynak_tip: Optional[str] = None,
    kaynak_id: Optional[int] = None,
    ek_bilgi: Optional[dict] = None,
) -> CalculationItem:
    tutar_tl = round(tutar_usd * (calc.kur_usd_tl or 1.0), 2) if tutar_usd else 0.0
    return CalculationItem(
        calculation_id=calc.id,
        sira=sira,
        kategori=kategori,
        hizmet_kodu=hizmet_kodu,
        hizmet_adi=hizmet_adi,
        kont_tip=kont_tip,
        kont_sinif=kont_sinif,
        durum=durum,
        rejim=rejim,
        kapsam_tipi=kapsam_tipi,
        kapsam_aciklamasi=kapsam_aciklamasi,
        miktar=miktar,
        miktar_birim=miktar_birim,
        birim_fiyat=birim_fiyat,
        tutar_usd=tutar_usd,
        tutar_tl=tutar_tl,
        aciklama=aciklama,
        kaynak_tip=kaynak_tip,
        kaynak_id=kaynak_id,
        ek_bilgi=ek_bilgi,
    )


def _serialize_calc(calc: Calculation) -> dict:
    return {
        "id": calc.id,
        "ref_no": calc.ref_no,
        "vessel_call_id": calc.vessel_call_id,
        "customer_id": calc.customer_id,
        "customer_unvan": calc.customer.unvan if calc.customer else None,
        "gemi_adi": calc.gemi_adi,
        "sefer_no": calc.sefer_no,
        "durum": calc.durum,
        "kdv_pct": calc.kdv_pct,
        "kur_usd_tl": calc.kur_usd_tl,
        "kur_eur_usd": calc.kur_eur_usd,
        "toplam_usd": calc.toplam_usd,
        "kdv_usd": calc.kdv_usd,
        "genel_toplam_usd": calc.genel_toplam_usd,
        "genel_toplam_tl": calc.genel_toplam_tl,
        "aciklama": calc.aciklama,
        "created_at": calc.created_at.isoformat() if calc.created_at else None,
        "kalem_sayisi": len(calc.items),
        "items": [_serialize_item(i) for i in calc.items],
    }


def _serialize_item(i: CalculationItem) -> dict:
    return {
        "id": i.id,
        "sira": i.sira,
        "kategori": i.kategori,
        "hizmet_kodu": i.hizmet_kodu,
        "hizmet_adi": i.hizmet_adi,
        "kont_tip": i.kont_tip,
        "kont_sinif": i.kont_sinif,
        "durum": i.durum,
        "rejim": i.rejim,
        "miktar": i.miktar,
        "miktar_birim": i.miktar_birim,
        "birim_fiyat": i.birim_fiyat,
        "tutar_usd": i.tutar_usd,
        "tutar_tl": i.tutar_tl,
        "kapsam_tipi": i.kapsam_tipi,
        "kapsam_aciklamasi": i.kapsam_aciklamasi,
        "aciklama": i.aciklama,
        "kaynak_tip": i.kaynak_tip,
        "kaynak_id": i.kaynak_id,
        "ek_bilgi": i.ek_bilgi,
    }


# ============ Endpoints ============

@router.get("/api/vessel-calls/{call_id}/tahakkuk-onerisi")
def get_tahakkuk_onerisi(call_id: int, db: Session = Depends(get_db)):
    """Operasyon raporundan otomatik tahakkuk kalemi onerisi (read-only)."""
    return suggest_for_vessel_call(db, call_id)


@router.get("/api/vessel-calls/{call_id}/tahakkuklar")
def list_tahakkuklar(call_id: int, db: Session = Depends(get_db)):
    """Bu sefere bagli olusturulmus tahakkuklar."""
    rows = (
        db.query(Calculation)
        .filter(Calculation.vessel_call_id == call_id)
        .order_by(Calculation.created_at.desc())
        .all()
    )
    return [{
        "id": c.id,
        "ref_no": c.ref_no,
        "customer_unvan": c.customer.unvan if c.customer else None,
        "durum": c.durum,
        "kalem_sayisi": len(c.items),
        "toplam_usd": c.toplam_usd,
        "genel_toplam_usd": c.genel_toplam_usd,
        "genel_toplam_tl": c.genel_toplam_tl,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    } for c in rows]


@router.post("/api/vessel-calls/{call_id}/tahakkuk", status_code=201)
def create_tahakkuk(
    call_id: int,
    payload: TahakkukCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Vessel call icin yeni tahakkuk (Calculation) olustur — onerilen veya
    manuel duzeltilmis kalemlerle.
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    if not payload.kalemler:
        raise HTTPException(400, "En az bir kalem gerekli")

    ref_no = generate_ref_no(db, current_user.kullanici_adi or "admin")

    # Vessel snapshot
    vessel = call.vessel  # SQLAlchemy relationship
    gemi_adi = vessel.name if vessel else None
    sefer_no = call.sefer_no

    calc = Calculation(
        tenant_id=current_user.tenant_id,
        ref_no=ref_no,
        customer_id=payload.customer_id,
        vessel_call_id=call_id,
        gemi_adi=gemi_adi,
        sefer_no=sefer_no,
        # NOT: VesselCall'da actual_arrival/departure yok — ata/atd kullanilir
        gemi_gelis=call.ata or call.eta,
        gemi_gidis=call.atd or call.etd,
        aciklama=payload.aciklama or f"Tahakkuk — {gemi_adi or ''} sefer #{call_id}",
        durum="taslak",
        kdv_pct=payload.kdv_pct,
        kur_usd_tl=payload.kur_usd_tl,
        kur_eur_usd=payload.kur_eur_usd,
    )
    db.add(calc)
    db.flush()  # id atansin

    sira = 1
    for k in payload.kalemler:
        # Tutar miktar*birim_fiyat ile cakistir (kullanici override ettiyse koru)
        tutar = k.tutar_usd
        if not tutar and k.miktar and k.birim_fiyat:
            tutar = round(k.miktar * k.birim_fiyat, 2)

        item = _make_item(
            calc, sira,
            kategori=k.kategori,
            hizmet_kodu=k.hizmet_kodu,
            hizmet_adi=k.hizmet_adi,
            miktar=k.miktar,
            miktar_birim=k.miktar_birim,
            birim_fiyat=k.birim_fiyat,
            tutar_usd=tutar,
            kont_tip=k.kont_tip,
            kont_sinif=k.kont_sinif,
            durum=k.durum,
            rejim=k.rejim,
            kapsam_tipi=k.kapsam_tipi,
            kapsam_aciklamasi=k.kapsam_aciklamasi,
            aciklama=k.aciklama,
            kaynak_tip=k.kaynak_tip,
            kaynak_id=k.kaynak_id,
            ek_bilgi=k.ek_bilgi,
        )
        db.add(item)
        sira += 1

    db.flush()
    _recalculate_totals(calc, db)
    db.refresh(calc)
    return _serialize_calc(calc)


@router.post("/api/calculations/{calc_id}/items/manuel", status_code=201)
def add_manuel_item(
    calc_id: int,
    payload: ManualItemAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tahakkuk'a manuel kalem ekle — Faz 7 'manuel duzeltme' sarti icin."""
    calc = _get_editable(calc_id, db)

    miktar = payload.miktar
    birim_fiyat = payload.birim_fiyat
    tutar = round(miktar * birim_fiyat, 2)

    item = _make_item(
        calc, _next_sira(calc),
        kategori=payload.kategori,
        hizmet_kodu=payload.hizmet_kodu or f"MAN-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        hizmet_adi=payload.hizmet_adi,
        miktar=miktar,
        miktar_birim=payload.miktar_birim,
        birim_fiyat=birim_fiyat,
        tutar_usd=tutar,
        aciklama=payload.aciklama,
        kapsam_tipi="manuel",
        kaynak_tip="manuel",
    )
    db.add(item)
    db.flush()
    _recalculate_totals(calc, db)
    db.refresh(item)
    return _serialize_item(item)


@router.post("/api/calculations/{calc_id}/items/from-move", status_code=201)
def add_from_move(
    calc_id: int,
    payload: FromMovePayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Belirli bir ContainerMove'den manuel kalem turet."""
    calc = _get_editable(calc_id, db)
    move = db.query(ContainerMove).filter(ContainerMove.id == payload.move_id).first()
    if not move:
        raise HTTPException(404, "Move bulunamadi")

    # Idempotency — ayni move icin zaten kalem var mi?
    exists = (
        db.query(CalculationItem)
        .filter(CalculationItem.calculation_id == calc_id)
        .filter(CalculationItem.kaynak_tip == "move")
        .filter(CalculationItem.kaynak_id == move.id)
        .first()
    )
    if exists:
        raise HTTPException(400, f"Bu move icin zaten kalem var (item #{exists.id})")

    cont = (
        db.query(Container).filter(Container.konteyner_no == move.konteyner_no).first()
    )
    kont_tip = cont.tip if cont else None
    kont_sinif = cont.sinif if cont else None
    durum = cont.durum if cont else None
    islem = HAREKET_ISLEM_MAP.get(move.hareket, move.hareket)
    yil = (move.timestamp or datetime.utcnow()).year

    match = _find_service_rate(db, yil, kont_tip, kont_sinif, durum, islem)
    if match:
        srv, rate = match
        birim_fiyat = rate.birim_fiyat_usd or 0.0
        hizmet_kodu = srv.hizmet_kodu
        hizmet_adi = srv.hizmet_adi
    else:
        birim_fiyat = 0.0
        hizmet_kodu = f"AUTO-{kont_tip or '?'}-{kont_sinif or 'gp'}-{durum or '?'}-{move.hareket}"
        hizmet_adi = f"{(durum or '').capitalize()} {kont_tip or '?'}' {(kont_sinif or 'gp').upper()} {HAREKET_TR.get(move.hareket, move.hareket)}"

    item = _make_item(
        calc, _next_sira(calc),
        kategori="konteyner",
        hizmet_kodu=hizmet_kodu,
        hizmet_adi=hizmet_adi,
        miktar=1.0,
        miktar_birim="adet",
        birim_fiyat=birim_fiyat,
        tutar_usd=birim_fiyat,
        kont_tip=kont_tip,
        kont_sinif=kont_sinif,
        durum=durum,
        kapsam_tipi="secili_konteynerler",
        kapsam_aciklamasi=f"Konteyner: {move.konteyner_no}",
        kaynak_tip="move",
        kaynak_id=move.id,
        ek_bilgi={"hareket": move.hareket, "konteyner_no": move.konteyner_no},
    )
    db.add(item)
    db.flush()
    _recalculate_totals(calc, db)
    db.refresh(item)
    return _serialize_item(item)


@router.post("/api/calculations/{calc_id}/items/from-service", status_code=201)
def add_from_service(
    calc_id: int,
    payload: FromServicePayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Belirli bir VesselService'den manuel kalem turet."""
    calc = _get_editable(calc_id, db)
    vs = db.query(VesselService).filter(VesselService.id == payload.service_id).first()
    if not vs:
        raise HTTPException(404, "VesselService bulunamadi")

    exists = (
        db.query(CalculationItem)
        .filter(CalculationItem.calculation_id == calc_id)
        .filter(CalculationItem.kaynak_tip == "service")
        .filter(CalculationItem.kaynak_id == vs.id)
        .first()
    )
    if exists:
        raise HTTPException(400, f"Bu hizmet icin zaten kalem var (item #{exists.id})")

    prefix = HIZMET_TIPI_PREFIX.get(vs.hizmet_tipi, "OTH")
    srv = _find_service_by_prefix(db, prefix)

    if srv:
        hizmet_kodu = srv.hizmet_kodu
        hizmet_adi = srv.hizmet_adi
    else:
        hizmet_kodu = f"AUTO-{vs.hizmet_tipi.upper()}"
        hizmet_adi = f"Yardimci hizmet — {vs.hizmet_tipi}"

    miktar = vs.miktar or 1.0
    birim_fiyat = vs.birim_fiyat or 0.0
    tutar = vs.tutar if vs.tutar is not None else round(miktar * birim_fiyat, 2)

    item = _make_item(
        calc, _next_sira(calc),
        kategori="gemi",
        hizmet_kodu=hizmet_kodu,
        hizmet_adi=hizmet_adi,
        miktar=miktar,
        miktar_birim=vs.birim or "adet",
        birim_fiyat=birim_fiyat,
        tutar_usd=tutar,
        kapsam_tipi="manuel",
        kapsam_aciklamasi=(
            f"{vs.tedarikci_unvan or '—'} | {miktar} {vs.birim or ''} × "
            f"{birim_fiyat} {vs.para_birimi or 'TRY'}"
        ),
        kaynak_tip="service",
        kaynak_id=vs.id,
        ek_bilgi={
            "hizmet_tipi": vs.hizmet_tipi,
            "para_birimi": vs.para_birimi,
            "tedarikci_id": vs.tedarikci_id,
        },
    )
    db.add(item)
    db.flush()
    _recalculate_totals(calc, db)
    db.refresh(item)
    return _serialize_item(item)


@router.post("/api/calculations/{calc_id}/refresh-from-operations")
def refresh_from_operations(
    calc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Mevcut tahakkuktaki otomatik kalemleri operasyon verisine gore guncelle.

    - Yeni move/service kayitlari (kalem yok) -> ekle
    - Silinmis move/service (kalem var ama kaynak yok) -> isaretle (silmez)
    - Mevcut kalemler korunur (manuel duzenleme kayipsiz)
    """
    calc = _get_editable(calc_id, db)
    if not calc.vessel_call_id:
        raise HTTPException(400, "Bu tahakkuk bir sefere bagli degil")

    onerisi = suggest_for_vessel_call(db, calc.vessel_call_id)
    onerilen = onerisi["kalemler"]

    # Mevcut kalemlerin (kaynak_tip, kaynak_id) seti
    mevcut_keys: set[tuple] = set()
    for it in calc.items:
        if it.kaynak_tip and it.kaynak_id:
            mevcut_keys.add((it.kaynak_tip, it.kaynak_id))

    eklendi = 0
    sira = _next_sira(calc)

    for k in onerilen:
        kt = k.get("kaynak_tip")
        kid = k.get("kaynak_id")
        # Idempotency — kaynak_id verilmemisse (move group) atla, kullanici tekrar
        # eklemek istiyorsa /items/from-move ile tek tek eklesin.
        if not kt or not kid:
            continue
        if (kt, kid) in mevcut_keys:
            continue

        tutar = k.get("tutar_usd") or 0.0
        item = _make_item(
            calc, sira,
            kategori=k["kategori"],
            hizmet_kodu=k["hizmet_kodu"],
            hizmet_adi=k["hizmet_adi"],
            miktar=k["miktar"],
            miktar_birim=k["miktar_birim"],
            birim_fiyat=k["birim_fiyat"],
            tutar_usd=tutar,
            kont_tip=k.get("kont_tip"),
            kont_sinif=k.get("kont_sinif"),
            durum=k.get("durum"),
            kapsam_tipi=k.get("kapsam_tipi", "manuel"),
            kapsam_aciklamasi=k.get("kapsam_aciklamasi"),
            kaynak_tip=kt,
            kaynak_id=kid,
            ek_bilgi=k.get("ek_bilgi"),
        )
        db.add(item)
        sira += 1
        eklendi += 1

    db.flush()
    _recalculate_totals(calc, db)
    db.refresh(calc)
    return {
        "calculation_id": calc.id,
        "eklendi": eklendi,
        "uyarilar": onerisi.get("uyarilar", []),
        "yeni_toplam_usd": calc.genel_toplam_usd,
    }


@router.get("/api/calculations/{calc_id}/pdf-tahakkuk")
def download_tahakkuk_pdf(
    calc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tahakkuk fisi PDF — taslak veya kesinlesmis hesaplar icin."""
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(404, "Tahakkuk bulunamadi")

    customer = (
        db.query(Customer).filter(Customer.id == calc.customer_id).first()
        if calc.customer_id else None
    )
    vessel = None
    if calc.vessel_call_id:
        vc = db.query(VesselCall).filter(VesselCall.id == calc.vessel_call_id).first()
        if vc:
            vessel = db.query(Vessel).filter(Vessel.id == vc.vessel_id).first()

    pdf = generate_tahakkuk_pdf(calc, list(calc.items), customer=customer, vessel=vessel)
    filename = f"Tahakkuk_{calc.ref_no}.pdf"
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )
