"""
Quayt - Calculation (Hesap) API Routes
Core business logic: saving price calculations with line items.

This integrates:
- Tariff engine (calculates prices)
- Customer tariffs (applies special agreements)
- Database persistence (saves records)
"""

from typing import Optional
from datetime import datetime, date as date_type, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from pydantic import BaseModel, Field

from app.database import get_db
from app.models import (
    Customer,
    CustomerTariff,
    Calculation,
    CalculationItem,
    RefCounter,
)
from app.tariff.manager import tarife_bul, donem_bol
from app.tariff.engine import (
    _kont_ardiye_tek_donem,
    kont_yb_hesapla,
    terminal_hizmet_hesapla,
)


router = APIRouter(prefix="/api/calculations", tags=["calculations"])


# -------------------------------------------------------------------
# Helper - Reference Number Generator
# -------------------------------------------------------------------

def generate_ref_no(db: Session, kullanici_adi: str = "admin") -> str:
    """
    Generate next unique reference number: PREFIX-YYYY-NNNN
    Example: MRT-2026-0001
    """
    # Get or create counter for this user
    counter = db.query(RefCounter).filter(
        RefCounter.kullanici_adi == kullanici_adi
    ).first()
    
    if not counter:
        counter = RefCounter(kullanici_adi=kullanici_adi, sayac=0)
        db.add(counter)
    
    counter.sayac += 1
    yil = datetime.now().year
    prefix = kullanici_adi[:3].upper()
    
    ref_no = f"{prefix}-{yil}-{counter.sayac:04d}"
    db.commit()
    return ref_no


def apply_customer_discount(
    db: Session,
    customer_id: Optional[int],
    hizmet_kodu: str,
    standart_fiyat: float,
) -> tuple:
    """
    Apply customer-specific tariff if active.
    Returns: (final_price, aciklama)
    """
    if not customer_id:
        return standart_fiyat, None
    
    tariff = db.query(CustomerTariff).filter(
        CustomerTariff.customer_id == customer_id,
        CustomerTariff.hizmet_kodu == hizmet_kodu,
        CustomerTariff.iptal_tarihi.is_(None),
    ).first()
    
    if not tariff:
        return standart_fiyat, None
    
    if tariff.indirim_turu == "sabit":
        return float(tariff.deger), f"Musteri tarifesi: sabit ${tariff.deger}"
    elif tariff.indirim_turu == "yuzde":
        indirim = standart_fiyat * (float(tariff.deger) / 100)
        yeni_fiyat = round(standart_fiyat - indirim, 2)
        return yeni_fiyat, f"Musteri tarifesi: %{tariff.deger} indirim"
    
    return standart_fiyat, None


# -------------------------------------------------------------------
# Schemas - Calculation
# -------------------------------------------------------------------

class CalculationCreate(BaseModel):
    customer_id: Optional[int] = None
    gemi_adi: Optional[str] = None
    sefer_no: Optional[str] = None
    gemi_gelis: Optional[datetime] = None
    gemi_gidis: Optional[datetime] = None
    gemi_grt: Optional[int] = None
    gemi_nrt: Optional[int] = None
    aciklama: Optional[str] = None
    kdv_pct: float = 0.0
    kur_usd_tl: float = 38.5
    kur_eur_usd: float = 1.08


class CalculationUpdate(BaseModel):
    customer_id: Optional[int] = None
    gemi_adi: Optional[str] = None
    sefer_no: Optional[str] = None
    gemi_gelis: Optional[datetime] = None
    gemi_gidis: Optional[datetime] = None
    gemi_grt: Optional[int] = None
    gemi_nrt: Optional[int] = None
    aciklama: Optional[str] = None
    kdv_pct: Optional[float] = None
    kur_usd_tl: Optional[float] = None
    kur_eur_usd: Optional[float] = None


class CalculationItemResponse(BaseModel):
    id: int
    sira: int
    kategori: str
    hizmet_kodu: str
    hizmet_adi: str
    kont_tip: Optional[str] = None
    kont_sinif: Optional[str] = None
    durum: Optional[str] = None
    rejim: Optional[str] = None
    miktar: float
    miktar_birim: str
    giris_tarihi: Optional[datetime] = None
    cikis_tarihi: Optional[datetime] = None
    gun_sayisi: Optional[int] = None
    muafiyet_gun: int
    ucretli_gun: Optional[int] = None
    birim_fiyat: float
    tutar_usd: float
    tutar_tl: float
    aciklama: Optional[str] = None

    class Config:
        from_attributes = True


class CalculationResponse(BaseModel):
    id: int
    ref_no: str
    customer_id: Optional[int] = None
    customer_unvan: Optional[str] = None
    gemi_adi: Optional[str] = None
    sefer_no: Optional[str] = None
    durum: str
    kdv_pct: float
    kur_usd_tl: float
    toplam_usd: float
    kdv_usd: float
    genel_toplam_usd: float
    genel_toplam_tl: float
    aciklama: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    items: list[CalculationItemResponse] = []

    class Config:
        from_attributes = True


class CalculationSummary(BaseModel):
    """Lightweight summary for list views."""
    id: int
    ref_no: str
    customer_unvan: Optional[str] = None
    gemi_adi: Optional[str] = None
    durum: str
    genel_toplam_usd: float
    item_count: int
    created_at: datetime


# -------------------------------------------------------------------
# Item Schemas
# -------------------------------------------------------------------

class ContainerHandlingItemCreate(BaseModel):
    """Add a container loading/unloading item."""
    islem: str = Field(..., pattern="^(bosalt|yukle|tekrar|bos_yb)$")
    kont_tip: str = Field(..., pattern="^(20|40|45)$")
    kont_sinif: str = "gp"
    adet: int = Field(default=1, ge=1)
    islem_tarihi: Optional[date_type] = None


class ContainerStorageItemCreate(BaseModel):
    """Add a container storage (ardiye) item."""
    kont_tip: str = Field(..., pattern="^(20|40|45)$")
    durum: str = Field(..., pattern="^(dolu|bos)$")
    kont_sinif: str = "gp"
    rejim: str = Field(default="ithal", description="ithal/ihrac/transit/bos/vagon")
    giris_tarihi: date_type
    cikis_tarihi: date_type
    adet: int = Field(default=1, ge=1)
    muafiyet_gun: Optional[int] = None
    gecen_gun: int = 0


class TerminalServiceItemCreate(BaseModel):
    """Add a terminal service item."""
    hizmet_kodu: str
    kont_tip: Optional[str] = None
    adet: int = Field(default=1, ge=1)
    islem_tarihi: Optional[date_type] = None


# -------------------------------------------------------------------
# Calculation Endpoints
# -------------------------------------------------------------------

@router.get("/", response_model=list[CalculationSummary])
def list_calculations(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    customer_id: Optional[int] = None,
    durum: Optional[str] = Query(None, pattern="^(taslak|kesinlesmis|iptal)$"),
    db: Session = Depends(get_db),
):
    """List calculations with summary info."""
    query = db.query(Calculation)
    
    if customer_id:
        query = query.filter(Calculation.customer_id == customer_id)
    if durum:
        query = query.filter(Calculation.durum == durum)
    
    calcs = query.order_by(desc(Calculation.created_at)).offset(skip).limit(limit).all()
    
    result = []
    for c in calcs:
        result.append(CalculationSummary(
            id=c.id,
            ref_no=c.ref_no,
            customer_unvan=c.customer.unvan if c.customer else None,
            gemi_adi=c.gemi_adi,
            durum=c.durum,
            genel_toplam_usd=c.genel_toplam_usd,
            item_count=len(c.items),
            created_at=c.created_at,
        ))
    return result


@router.get("/{calc_id}", response_model=CalculationResponse)
def get_calculation(calc_id: int, db: Session = Depends(get_db)):
    """Get a calculation with all items."""
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(status_code=404, detail="Hesap bulunamadi")
    
    return CalculationResponse(
        id=calc.id,
        ref_no=calc.ref_no,
        customer_id=calc.customer_id,
        customer_unvan=calc.customer.unvan if calc.customer else None,
        gemi_adi=calc.gemi_adi,
        sefer_no=calc.sefer_no,
        durum=calc.durum,
        kdv_pct=calc.kdv_pct,
        kur_usd_tl=calc.kur_usd_tl,
        toplam_usd=calc.toplam_usd,
        kdv_usd=calc.kdv_usd,
        genel_toplam_usd=calc.genel_toplam_usd,
        genel_toplam_tl=calc.genel_toplam_tl,
        aciklama=calc.aciklama,
        created_at=calc.created_at,
        updated_at=calc.updated_at,
        items=[CalculationItemResponse.model_validate(i) for i in calc.items],
    )


@router.post("/", response_model=CalculationResponse, status_code=201)
def create_calculation(data: CalculationCreate, db: Session = Depends(get_db)):
    """
    Create a new (empty) calculation with auto-generated reference number.
    Items are added separately via /calculations/{id}/items endpoints.
    """
    # Verify customer if provided
    if data.customer_id:
        customer = db.query(Customer).filter(Customer.id == data.customer_id).first()
        if not customer:
            raise HTTPException(status_code=404, detail="Musteri bulunamadi")
    
    ref_no = generate_ref_no(db, "admin")
    
    calc = Calculation(
        ref_no=ref_no,
        **data.model_dump(),
    )
    db.add(calc)
    db.commit()
    db.refresh(calc)
    
    return CalculationResponse(
        id=calc.id,
        ref_no=calc.ref_no,
        customer_id=calc.customer_id,
        customer_unvan=calc.customer.unvan if calc.customer else None,
        gemi_adi=calc.gemi_adi,
        sefer_no=calc.sefer_no,
        durum=calc.durum,
        kdv_pct=calc.kdv_pct,
        kur_usd_tl=calc.kur_usd_tl,
        toplam_usd=calc.toplam_usd,
        kdv_usd=calc.kdv_usd,
        genel_toplam_usd=calc.genel_toplam_usd,
        genel_toplam_tl=calc.genel_toplam_tl,
        aciklama=calc.aciklama,
        created_at=calc.created_at,
        updated_at=calc.updated_at,
        items=[],
    )


@router.patch("/{calc_id}", response_model=CalculationResponse)
def update_calculation(
    calc_id: int,
    data: CalculationUpdate,
    db: Session = Depends(get_db),
):
    """Update calculation header fields."""
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(status_code=404, detail="Hesap bulunamadi")
    
    if calc.durum == "kesinlesmis":
        raise HTTPException(
            status_code=400,
            detail="Kesinlesmis hesap degistirilemez",
        )
    
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(calc, key, value)
    
    db.commit()
    _recalculate_totals(calc, db)
    db.refresh(calc)
    
    return get_calculation(calc_id, db)


@router.delete("/{calc_id}", status_code=204)
def delete_calculation(calc_id: int, db: Session = Depends(get_db)):
    """Delete calculation and all its items."""
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(status_code=404, detail="Hesap bulunamadi")
    
    db.delete(calc)
    db.commit()
    return None


@router.post("/{calc_id}/finalize", response_model=CalculationResponse)
def finalize_calculation(calc_id: int, db: Session = Depends(get_db)):
    """Mark calculation as finalized (kesinlesmis). Cannot be modified after."""
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(status_code=404, detail="Hesap bulunamadi")
    
    if not calc.items:
        raise HTTPException(
            status_code=400,
            detail="Bos hesap kesinlestirilemez",
        )
    
    calc.durum = "kesinlesmis"
    db.commit()
    return get_calculation(calc_id, db)


# -------------------------------------------------------------------
# Item Endpoints — Adding line items to calculations
# -------------------------------------------------------------------

@router.post(
    "/{calc_id}/items/container-handling",
    response_model=CalculationItemResponse,
    status_code=201,
)
def add_container_handling_item(
    calc_id: int,
    data: ContainerHandlingItemCreate,
    db: Session = Depends(get_db),
):
    """
    Add a container loading/unloading item to a calculation.
    Automatically calculates price using tariff engine + customer discounts.
    """
    calc = _get_editable_calculation(calc_id, db)
    
    islem_tarihi = data.islem_tarihi or date_type.today()
    y, t = tarife_bul(islem_tarihi.isoformat())
    
    # Calculate standard price
    tutar, birim, adi, ek = kont_yb_hesapla(
        t, data.islem, data.kont_tip, data.kont_sinif, data.adet,
    )
    
    # Determine hizmet_kodu for customer discount lookup
    etkin_tip = "40" if data.kont_tip == "45" else data.kont_tip
    rf_siniflar = ("rf", "rh")
    oog_siniflar = ("oog", "ot", "fr")
    
    if data.kont_sinif in rf_siniflar:
        hizmet_kodu = f"kont_{data.islem}_{etkin_tip}rf"
    elif data.kont_sinif in oog_siniflar:
        hizmet_kodu = f"kont_{data.islem}_{etkin_tip}oog"
    else:
        hizmet_kodu = f"kont_{data.islem}_{etkin_tip}"
    
    # Apply customer discount
    final_birim, indirim_aciklama = apply_customer_discount(
        db, calc.customer_id, hizmet_kodu, birim,
    )
    final_tutar = round(final_birim * data.adet, 2)
    
    # Build aciklama
    aciklama_parts = []
    if ek:
        aciklama_parts.append(ek)
    if indirim_aciklama:
        aciklama_parts.append(indirim_aciklama)
    aciklama = " | ".join(aciklama_parts) if aciklama_parts else None
    
    # Determine next sira
    sira = len(calc.items) + 1
    
    item = CalculationItem(
        calculation_id=calc.id,
        sira=sira,
        kategori="konteyner",
        hizmet_kodu=hizmet_kodu,
        hizmet_adi=adi,
        kont_tip=data.kont_tip,
        kont_sinif=data.kont_sinif,
        miktar=data.adet,
        miktar_birim="adet",
        giris_tarihi=datetime.combine(islem_tarihi, datetime.min.time()),
        birim_fiyat=final_birim,
        tutar_usd=final_tutar,
        tutar_tl=round(final_tutar * calc.kur_usd_tl, 2),
        aciklama=aciklama,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    
    _recalculate_totals(calc, db)
    return item


@router.post(
    "/{calc_id}/items/container-storage",
    response_model=CalculationItemResponse,
    status_code=201,
)
def add_container_storage_item(
    calc_id: int,
    data: ContainerStorageItemCreate,
    db: Session = Depends(get_db),
):
    """
    Add a container storage (ardiye) item.
    Handles multi-year periods, rejim-based exemption days, reefer/OOG surcharges.
    """
    calc = _get_editable_calculation(calc_id, db)
    
    if data.cikis_tarihi < data.giris_tarihi:
        raise HTTPException(
            status_code=400,
            detail="Cikis tarihi giris tarihinden once olamaz",
        )
    
    toplam_gun = (data.cikis_tarihi - data.giris_tarihi).days + 1
    
    # Get default exemption from rejim if not provided
    y, t = tarife_bul(data.giris_tarihi.isoformat())
    if data.muafiyet_gun is None:
        muafiyet_map = getattr(t, "KONTEYNER_ARDIYE_MUAFIYET", {})
        muafiyet_gun = int(muafiyet_map.get(data.rejim, 0))
    else:
        muafiyet_gun = data.muafiyet_gun
    
    ucretli_gun = max(0, toplam_gun - muafiyet_gun)
    
    if ucretli_gun == 0:
        # Create a zero-cost line item showing the exemption
        sira = len(calc.items) + 1
        hizmet_adi = f"Ardiye {data.kont_tip}' {data.durum} (muafiyet)"
        item = CalculationItem(
            calculation_id=calc.id,
            sira=sira,
            kategori="konteyner",
            hizmet_kodu=f"kont_ardiye_{data.kont_tip}_{data.durum}",
            hizmet_adi=hizmet_adi,
            kont_tip=data.kont_tip,
            kont_sinif=data.kont_sinif,
            durum=data.durum,
            rejim=data.rejim,
            miktar=data.adet,
            miktar_birim="gun",
            giris_tarihi=datetime.combine(data.giris_tarihi, datetime.min.time()),
            cikis_tarihi=datetime.combine(data.cikis_tarihi, datetime.min.time()),
            gun_sayisi=toplam_gun,
            muafiyet_gun=muafiyet_gun,
            ucretli_gun=0,
            birim_fiyat=0,
            tutar_usd=0,
            tutar_tl=0,
            aciklama=f"Tum gunler muafiyet icinde ({muafiyet_gun} gun {data.rejim})",
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        _recalculate_totals(calc, db)
        return item
    
    # Multi-period calculation
    donemler = donem_bol(data.giris_tarihi.isoformat(), data.cikis_tarihi.isoformat())
    
    total_tutar = 0.0
    kalan_muafiyet = muafiyet_gun
    gecen_gun = data.gecen_gun
    donem_aciklamalar = []
    
    for d in donemler:
        t = d["tarife"]
        donem_gun = d["gun"]
        donem_muafiyet = min(kalan_muafiyet, donem_gun)
        kalan_muafiyet -= donem_muafiyet
        donem_ucretli = donem_gun - donem_muafiyet
        
        if donem_ucretli <= 0:
            gecen_gun += donem_gun
            continue
        
        tutar, kademeler = _kont_ardiye_tek_donem(
            t, data.kont_tip, data.durum, donem_ucretli, data.adet,
            data.kont_sinif, gecen_gun,
        )
        total_tutar += tutar
        gecen_gun += donem_ucretli
        donem_aciklamalar.append(
            f"{d['yil']}: {donem_ucretli}g=${round(tutar, 2)}"
        )
    
    # Apply customer discount if any
    final_tutar = total_tutar
    indirim_aciklama = None
    if calc.customer_id:
        hizmet_kodu_lookup = f"kont_ardiye_{data.kont_tip}_{data.durum}"
        tariff = db.query(CustomerTariff).filter(
            CustomerTariff.customer_id == calc.customer_id,
            CustomerTariff.hizmet_kodu == hizmet_kodu_lookup,
            CustomerTariff.iptal_tarihi.is_(None),
        ).first()
        if tariff and tariff.indirim_turu == "yuzde":
            indirim = total_tutar * (float(tariff.deger) / 100)
            final_tutar = round(total_tutar - indirim, 2)
            indirim_aciklama = f"%{tariff.deger} indirim uygulandi"
    
    birim_fiyat = round(final_tutar / ucretli_gun / data.adet, 4) if ucretli_gun else 0
    
    sira = len(calc.items) + 1
    hizmet_kodu = f"kont_ardiye_{data.kont_tip}_{data.durum}"
    hizmet_adi = f"Ardiye {data.kont_tip}' {data.durum} ({ucretli_gun} gun)"
    
    aciklama_parts = donem_aciklamalar.copy()
    if indirim_aciklama:
        aciklama_parts.append(indirim_aciklama)
    aciklama = " | ".join(aciklama_parts) if aciklama_parts else None
    
    item = CalculationItem(
        calculation_id=calc.id,
        sira=sira,
        kategori="konteyner",
        hizmet_kodu=hizmet_kodu,
        hizmet_adi=hizmet_adi,
        kont_tip=data.kont_tip,
        kont_sinif=data.kont_sinif,
        durum=data.durum,
        rejim=data.rejim,
        miktar=data.adet,
        miktar_birim="gun",
        giris_tarihi=datetime.combine(data.giris_tarihi, datetime.min.time()),
        cikis_tarihi=datetime.combine(data.cikis_tarihi, datetime.min.time()),
        gun_sayisi=toplam_gun,
        muafiyet_gun=muafiyet_gun,
        ucretli_gun=ucretli_gun,
        birim_fiyat=birim_fiyat,
        tutar_usd=final_tutar,
        tutar_tl=round(final_tutar * calc.kur_usd_tl, 2),
        aciklama=aciklama,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    
    _recalculate_totals(calc, db)
    return item


@router.post(
    "/{calc_id}/items/terminal-service",
    response_model=CalculationItemResponse,
    status_code=201,
)
def add_terminal_service_item(
    calc_id: int,
    data: TerminalServiceItemCreate,
    db: Session = Depends(get_db),
):
    """Add a terminal service item (inspection, stuffing, TIR gate, etc.)."""
    calc = _get_editable_calculation(calc_id, db)
    
    islem_tarihi = data.islem_tarihi or date_type.today()
    y, t = tarife_bul(islem_tarihi.isoformat())
    
    try:
        tutar, birim, adi = terminal_hizmet_hesapla(
            t, data.hizmet_kodu, data.kont_tip, data.adet,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    # Apply customer discount
    final_birim, indirim_aciklama = apply_customer_discount(
        db, calc.customer_id, data.hizmet_kodu, birim,
    )
    final_tutar = round(final_birim * data.adet, 2)
    
    sira = len(calc.items) + 1
    item = CalculationItem(
        calculation_id=calc.id,
        sira=sira,
        kategori="terminal",
        hizmet_kodu=data.hizmet_kodu,
        hizmet_adi=adi,
        kont_tip=data.kont_tip,
        miktar=data.adet,
        miktar_birim="adet",
        giris_tarihi=datetime.combine(islem_tarihi, datetime.min.time()),
        birim_fiyat=final_birim,
        tutar_usd=final_tutar,
        tutar_tl=round(final_tutar * calc.kur_usd_tl, 2),
        aciklama=indirim_aciklama,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    
    _recalculate_totals(calc, db)
    return item


@router.delete(
    "/{calc_id}/items/{item_id}",
    status_code=204,
)
def delete_item(
    calc_id: int,
    item_id: int,
    db: Session = Depends(get_db),
):
    """Remove a line item from a calculation."""
    calc = _get_editable_calculation(calc_id, db)
    
    item = db.query(CalculationItem).filter(
        CalculationItem.id == item_id,
        CalculationItem.calculation_id == calc_id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Kalem bulunamadi")
    
    db.delete(item)
    db.commit()
    _recalculate_totals(calc, db)
    return None


# -------------------------------------------------------------------
# Internal Helpers
# -------------------------------------------------------------------

def _get_editable_calculation(calc_id: int, db: Session) -> Calculation:
    """Get calculation and verify it can be edited."""
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(status_code=404, detail="Hesap bulunamadi")
    if calc.durum == "kesinlesmis":
        raise HTTPException(
            status_code=400,
            detail="Kesinlesmis hesap degistirilemez",
        )
    if calc.durum == "iptal":
        raise HTTPException(
            status_code=400,
            detail="Iptal edilmis hesap degistirilemez",
        )
    return calc


def _recalculate_totals(calc: Calculation, db: Session):
    """Recompute calculation totals based on items."""
    toplam_usd = sum(i.tutar_usd for i in calc.items)
    kdv_usd = toplam_usd * (calc.kdv_pct / 100)
    genel_toplam_usd = toplam_usd + kdv_usd
    genel_toplam_tl = genel_toplam_usd * calc.kur_usd_tl
    
    calc.toplam_usd = round(toplam_usd, 2)
    calc.kdv_usd = round(kdv_usd, 2)
    calc.genel_toplam_usd = round(genel_toplam_usd, 2)
    calc.genel_toplam_tl = round(genel_toplam_tl, 2)
    db.commit()
    # ============================================================
# ============================================================
# BULK ADD FROM MANIFEST
# ============================================================

class BulkAddFromManifestPayload(BaseModel):
    container_ids: list[int]
    islem: str = Field(..., pattern="^(bosalt|yukle|tekrar|bos_yb)$")
    islem_tarihi: Optional[date_type] = None


@router.post("/{calc_id}/bulk-add-from-manifest")
def bulk_add_from_manifest(
    calc_id: int,
    payload: BulkAddFromManifestPayload,
    db: Session = Depends(get_db),
):
    """
    Add multiple containers from manifests as calculation items.
    Each container becomes a calculation_item with tariff-calculated price.
    Customer privileged tariff is applied when customer is set.
    """
    from app.models import Container
    
    calc = _get_editable_calculation(calc_id, db)
    
    containers = db.query(Container).filter(
        Container.id.in_(payload.container_ids)
    ).all()
    if not containers:
        raise HTTPException(400, "Konteyner bulunamadi")
    
    islem_tarihi = payload.islem_tarihi or date_type.today()
    y, t = tarife_bul(islem_tarihi.isoformat())
    
    added = []
    errors = []
    sira = len(calc.items) + 1
    
    for container in containers:
        try:
            kont_sinif = container.sinif or "gp"
            
            # Call tariff engine (positional args like other endpoints)
            tutar, birim, adi, ek = kont_yb_hesapla(
                t, payload.islem, container.tip, kont_sinif, 1,
            )
            
            # Build hizmet_kodu for customer discount lookup
            etkin_tip = "40" if container.tip == "45" else container.tip
            if kont_sinif in ("rf", "rh"):
                hizmet_kodu = f"kont_{payload.islem}_{etkin_tip}rf"
            elif kont_sinif in ("oog", "ot", "fr"):
                hizmet_kodu = f"kont_{payload.islem}_{etkin_tip}oog"
            else:
                hizmet_kodu = f"kont_{payload.islem}_{etkin_tip}"
            
            # Apply customer discount
            final_birim, indirim_aciklama = apply_customer_discount(
                db, calc.customer_id, hizmet_kodu, birim,
            )
            final_tutar = round(final_birim, 2)
            
            # Build aciklama
            aciklama_parts = [f"Konteyner: {container.konteyner_no}"]
            if ek:
                aciklama_parts.append(ek)
            if indirim_aciklama:
                aciklama_parts.append(indirim_aciklama)
            aciklama = " | ".join(aciklama_parts)
            
            item = CalculationItem(
                calculation_id=calc.id,
                sira=sira,
                kategori="konteyner",
                hizmet_kodu=hizmet_kodu,
                hizmet_adi=f"{adi} - {container.konteyner_no}",
                kont_tip=container.tip,
                kont_sinif=kont_sinif,
                durum=container.durum,
                miktar=1,
                miktar_birim="adet",
                giris_tarihi=datetime.combine(islem_tarihi, datetime.min.time()),
                birim_fiyat=final_birim,
                tutar_usd=final_tutar,
                tutar_tl=round(final_tutar * calc.kur_usd_tl, 2),
                aciklama=aciklama,
            )
            db.add(item)
            sira += 1
            
            added.append({
                "konteyner_no": container.konteyner_no,
                "hizmet_adi": adi,
                "tutar_usd": final_tutar,
            })
        except Exception as e:
            errors.append({
                "konteyner_no": container.konteyner_no,
                "error": str(e),
            })
    
    db.commit()
    _recalculate_totals(calc, db)
    
    return {
        "calc_id": calc.id,
        "added_count": len(added),
        "error_count": len(errors),
        "added": added,
        "errors": errors,
        "new_total_usd": calc.genel_toplam_usd,
    }
# ============================================================
# SERVICE-BASED ITEM (Yeni motor - Multi-tariff destekli)
# ============================================================

class ServiceBasedItemCreate(BaseModel):
    """Add an item using Service catalog with multi-tariff support."""
    service_id: int
    miktar: float = 1.0
    miktar_birim: str = "adet"
    
    # For storage/ardiye
    giris_tarihi: Optional[date_type] = None
    cikis_tarihi: Optional[date_type] = None
    muafiyet_gun: int = 0
    
    # Container info (optional)
    konteyner_no: Optional[str] = None
    kont_tip: Optional[str] = None
    kont_sinif: Optional[str] = None
    durum: Optional[str] = None
    islem: Optional[str] = None
    
    aciklama: Optional[str] = None


def hesapla_kademeli_tutar(kademeler: list, gun_sayisi: int, gecen_gun: int = 0) -> tuple:
    """Tier-based price calculation with cumulative day tracking."""
    if not kademeler:
        return 0.0, []
    
    toplam = 0.0
    detay = []
    
    for kademe in kademeler:
        den = kademe.get("den", 1)
        ke = kademe.get("ke")
        fiyat = float(kademe.get("fiyat", 0))
        
        kademe_basla = max(den, gecen_gun + 1)
        kademe_bitti = (ke if ke else gecen_gun + gun_sayisi + 999)
        
        etkin_basla = max(kademe_basla, gecen_gun + 1)
        etkin_bitti = min(kademe_bitti, gecen_gun + gun_sayisi)
        
        if etkin_bitti >= etkin_basla:
            gun = etkin_bitti - etkin_basla + 1
            ara_tutar = gun * fiyat
            toplam += ara_tutar
            detay.append(f"{etkin_basla}-{etkin_bitti}g x ${fiyat:.2f} = ${ara_tutar:.2f}")
    
    return toplam, detay


def _apply_customer_discount(tutar: float, customer_discount, miktar: float, aciklama: str) -> tuple:
    """
    Apply customer-specific tariff (CustomerTariff) on the calculated total.
    Returns (adjusted_tutar, updated_aciklama).

    The `customer_discount` arg is a dict (or None):
        {"turu": "yuzde", "deger": 20.0}    -> 20% discount on tutar
        {"turu": "sabit", "deger": 80.0}    -> override: replace per-unit price with 80
                                               and re-apply quantity (sabit price is per unit)

    Rationale for "sabit": when a customer agrees a flat per-unit price (e.g.
    "$80 per container regardless of standard tariff"), we replace the entire
    calculated tutar with `deger * miktar`. This honors contracts where the
    customer's negotiated price overrides the standard pricing entirely
    (including kademeli/multi-period). Note that `miktar` here is the
    container/unit count for service-based items (typically 1 for individual
    containers, >1 for bulk). For storage scenarios where miktar represents
    days, this still works because miktar is the multiplier applied to the
    base unit price.

    None / unrecognized turu / non-positive deger -> no change, no note.
    """
    if not customer_discount or not isinstance(customer_discount, dict):
        return tutar, aciklama

    turu = customer_discount.get("turu")
    deger = customer_discount.get("deger")

    try:
        deger = float(deger) if deger is not None else None
    except (TypeError, ValueError):
        deger = None

    if deger is None or deger <= 0:
        return tutar, aciklama

    original = tutar
    note = None

    if turu == "yuzde":
        # Defensive: cap at 100%
        yuzde = min(100.0, deger)
        indirim = tutar * (yuzde / 100.0)
        tutar = round(tutar - indirim, 2)
        note = f"MUSTERI_INDIRIMI: %{yuzde:g} -> ${original:.2f} - ${indirim:.2f} = ${tutar:.2f}"
    elif turu == "sabit":
        # Override: customer's flat per-unit price * quantity
        tutar = round(deger * (miktar or 1), 2)
        note = (
            f"MUSTERI_SABIT_FIYAT: ${deger:.2f}/birim x {miktar or 1:g} = ${tutar:.2f} "
            f"(standart hesap ${original:.2f} ezildi)"
        )
    else:
        # Unrecognized turu — silently skip
        return tutar, aciklama

    aciklama = f"{aciklama} | {note}" if aciklama else note
    return tutar, aciklama


def _apply_volume_discount(tutar: float, rate, miktar: float, aciklama: str) -> tuple:
    """
    Apply tier-based volume discount from a ServiceRate.
    Returns (discounted_tutar, updated_aciklama).

    The rate.hacim_indirimi_json field expects a list of tiers:
        [
            {"min_adet": 10, "indirim_yuzde": 5},
            {"min_adet": 50, "indirim_yuzde": 10},
            {"min_adet": 100, "indirim_yuzde": 15},
        ]

    Logic: pick the HIGHEST tier whose `min_adet` <= miktar. Apply that
    tier's `indirim_yuzde` as a percentage discount on `tutar`.

    - Empty list / None / non-list -> no discount, no note
    - miktar below the smallest tier -> no discount
    - Malformed tiers (missing keys, non-numeric) -> skipped silently
    - Negative or > 100% discounts are clamped to 0..100 range defensively
    - The aciklama is appended with an audit note when a discount fires
    """
    if rate is None:
        return tutar, aciklama

    tiers = getattr(rate, "hacim_indirimi_json", None)
    if not tiers or not isinstance(tiers, list):
        return tutar, aciklama

    # Find applicable tier: highest min_adet that is <= miktar
    best = None
    for tier in tiers:
        try:
            min_adet = float(tier.get("min_adet", 0))
            yuzde = float(tier.get("indirim_yuzde", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if min_adet <= miktar:
            if best is None or min_adet > best[0]:
                best = (min_adet, yuzde)

    if best is None or best[1] <= 0:
        return tutar, aciklama

    # Defensive clamp: 0..100
    yuzde = max(0.0, min(100.0, best[1]))
    if yuzde == 0:
        return tutar, aciklama

    original = tutar
    indirim_tutari = tutar * (yuzde / 100.0)
    tutar = tutar - indirim_tutari

    note = (
        f"HACIM_INDIRIMI: {miktar:g} adet >= {best[0]:g} esigi "
        f"-> %{yuzde:g} indirim (-${indirim_tutari:.2f}) "
        f"= ${tutar:.2f}"
    )
    aciklama = f"{aciklama} | {note}" if aciklama else note

    return tutar, aciklama


def _apply_service_clamp(tutar: float, rate, aciklama: str) -> tuple:
    """
    Apply service-level minimum/maximum charge clamp from a ServiceRate.
    Returns (clamped_tutar, updated_aciklama).

    - rate.minimum_ucret_usd: if set and tutar < min, raise tutar to min
    - rate.maksimum_ucret_usd: if set and tutar > max, cap tutar at max
    - None / non-positive bounds are ignored (treated as "not set")
    - If min > max (misconfigured tariff), clamp is skipped with a warning
    - The aciklama is appended with an audit note when clamp fires,
      so the operator can see why the final amount differs from the raw calculation.
    """
    if rate is None:
        return tutar, aciklama

    min_v = getattr(rate, "minimum_ucret_usd", None)
    max_v = getattr(rate, "maksimum_ucret_usd", None)

    # Defensive: ignore non-positive bounds
    if min_v is not None and min_v <= 0:
        min_v = None
    if max_v is not None and max_v <= 0:
        max_v = None

    if min_v is None and max_v is None:
        return tutar, aciklama

    # Misconfigured: min > max
    if min_v is not None and max_v is not None and min_v > max_v:
        warn = f"UYARI: tarife min(${min_v:.2f}) > max(${max_v:.2f}), clamp atlandi"
        return tutar, (f"{aciklama} | {warn}" if aciklama else warn)

    original = tutar
    note = None

    if min_v is not None and tutar < min_v:
        tutar = float(min_v)
        note = f"MIN_UCRET: ${original:.2f} -> ${tutar:.2f} (min ${min_v:.2f})"
    elif max_v is not None and tutar > max_v:
        tutar = float(max_v)
        note = f"MAX_UCRET: ${original:.2f} -> ${tutar:.2f} (max ${max_v:.2f})"

    if note:
        aciklama = f"{aciklama} | {note}" if aciklama else note

    return tutar, aciklama


def hesapla_service_tutar(
    service,
    rates: list,
    miktar: float,
    giris: Optional[date_type] = None,
    cikis: Optional[date_type] = None,
    muafiyet_gun: int = 0,
    kont_tip: Optional[str] = None,
    kont_sinif: Optional[str] = None,
    durum: Optional[str] = None,
    islem: Optional[str] = None,
    customer_discount: Optional[dict] = None,
) -> tuple:
    def _matches(r):
        if islem and r.islem and r.islem != islem:
            return False
        if kont_tip and r.kont_tip and r.kont_tip != kont_tip:
            return False
        if kont_sinif and r.kont_sinif and r.kont_sinif != kont_sinif:
            return False
        if durum and r.durum and r.durum != durum:
            return False
        return True
    rates = [r for r in rates if _matches(r)]
    if not rates:
        raise HTTPException(400, f"Bu kombinasyon icin tarife yok (tip={kont_tip}, sinif={kont_sinif}, durum={durum})")
    """
    Calculate price for a service using its rates.
    Handles multi-tariff periods + tier-based pricing for storage.
    Returns: (tutar, aciklama, detay_list)
    """
    # Storage / Ardiye scenario (with date range)
    if giris and cikis and service.olcum_birimi == "gun":
        toplam_gun = (cikis - giris).days + 1
        ucretli_gun = max(0, toplam_gun - muafiyet_gun)
        
        if ucretli_gun == 0:
            return 0.0, f"Tum gunler muafiyet icinde ({muafiyet_gun} gun)", []
        
        # Apply muafiyet to start
        ucretli_basla = giris + timedelta(days=muafiyet_gun)
        
        # Sort rates by start date
        rates_sorted = sorted(rates, key=lambda r: r.gecerlilik_basla or date_type(1900, 1, 1))
        
        # Build periods
        donemler = []
        for rate in rates_sorted:
            if not rate.aktif:
                continue
            r_basla = rate.gecerlilik_basla or date_type(1900, 1, 1)
            r_bitti = rate.gecerlilik_bitti or date_type(2100, 12, 31)
            
            d_basla = max(ucretli_basla, r_basla)
            d_bitti = min(cikis, r_bitti)
            
            if d_basla <= d_bitti:
                donemler.append((d_basla, d_bitti, rate))
        
        if not donemler:
            raise HTTPException(400, "Bu tarih araligi icin gecerli tarife bulunamadi")
        
        toplam = 0.0
        gecen_gun = 0
        donem_aciklamalar = []
        all_detay = []
        
        for d_basla, d_bitti, rate in donemler:
            gun = (d_bitti - d_basla).days + 1
            
            if rate.kademeli_json:
                # Tier-based
                tutar, detay = hesapla_kademeli_tutar(rate.kademeli_json, gun, gecen_gun)
                donem_aciklamalar.append(
                    f"{d_basla.strftime('%d.%m.%Y')}-{d_bitti.strftime('%d.%m.%Y')} ({gun}g) = ${tutar:.2f}"
                )
                all_detay.extend(detay)
            else:
                # Flat rate
                tutar = gun * rate.birim_fiyat_usd
                donem_aciklamalar.append(
                    f"{d_basla.strftime('%d.%m.%Y')}-{d_bitti.strftime('%d.%m.%Y')} ({gun}g x ${rate.birim_fiyat_usd:.2f}) = ${tutar:.2f}"
                )
            
            toplam += tutar
            gecen_gun += gun
        
        toplam = toplam * miktar  # Apply quantity (e.g., for multiple containers)
        aciklama = " | ".join(donem_aciklamalar)

        # Customer-specific discount (CustomerTariff): applied FIRST, BEFORE
        # volume discount and clamp. Rationale: customer contract is the
        # baseline price, then volume tier rewards bulk, then clamp enforces
        # port-wide floor/ceiling rules.
        toplam, aciklama = _apply_customer_discount(toplam, customer_discount, miktar, aciklama)

        # Volume discount: applied BEFORE clamp
        # (rationale: discount is a normal pricing rule; clamp is the floor/ceiling
        # that overrides everything, so it must be the LAST step.)
        # Use the LAST period's rate for tiers — same convention as clamp.
        last_rate = donemler[-1][2] if donemler else None
        toplam, aciklama = _apply_volume_discount(toplam, last_rate, miktar, aciklama)

        # Service-level clamp: apply min/max from the LAST period's rate
        # (rationale: the rate active at cikis_tarihi reflects the current rule).
        # If miktar > 1 (multiple containers in one line), clamp is applied
        # to the aggregated amount — interpreted as "minimum charge per service line".
        toplam, aciklama = _apply_service_clamp(toplam, last_rate, aciklama)

        return toplam, aciklama, all_detay
    
    # Simple multiplication (most services)
    else:
        # Find active rate
        bugun = date_type.today()
        active_rate = None
        for r in rates:
            if not r.aktif:
                continue
            r_basla = r.gecerlilik_basla or date_type(1900, 1, 1)
            r_bitti = r.gecerlilik_bitti or date_type(2100, 12, 31)
            if r_basla <= bugun <= r_bitti:
                active_rate = r
                break
        
        if not active_rate:
            raise HTTPException(400, "Aktif tarife bulunamadi")
        
        tutar = miktar * active_rate.birim_fiyat_usd
        aciklama = f"{miktar} x ${active_rate.birim_fiyat_usd:.2f}"

        # Customer discount applied first
        tutar, aciklama = _apply_customer_discount(tutar, customer_discount, miktar, aciklama)

        # Volume discount before clamp
        tutar, aciklama = _apply_volume_discount(tutar, active_rate, miktar, aciklama)

        # Service-level clamp: apply min/max from the active rate
        tutar, aciklama = _apply_service_clamp(tutar, active_rate, aciklama)

        return tutar, aciklama, []


@router.post("/{calc_id}/items/service-based", status_code=201)
def add_service_based_item(
    calc_id: int,
    data: ServiceBasedItemCreate,
    db: Session = Depends(get_db),
):
    """
    Add an item using Service Catalog with full multi-tariff support.
    Handles both simple services and complex storage (ardiye) scenarios.
    """
    from app.models import Service, ServiceRate
    
    calc = _get_editable_calculation(calc_id, db)
    
    service = db.query(Service).filter(Service.id == data.service_id).first()
    if not service:
        raise HTTPException(404, "Hizmet bulunamadi")
    
    rates = db.query(ServiceRate).filter(
        ServiceRate.service_id == service.id,
        ServiceRate.aktif == True,
    ).all()
    
    if not rates:
        raise HTTPException(400, "Bu hizmet icin tarife yok")
    
    # Look up customer-specific tariff (if any) to pass into the engine
    customer_discount = None
    if calc.customer_id:
        from app.models import CustomerTariff
        ct = db.query(CustomerTariff).filter(
            CustomerTariff.customer_id == calc.customer_id,
            CustomerTariff.hizmet_kodu == service.hizmet_kodu,
            CustomerTariff.iptal_tarihi.is_(None),
        ).first()
        if ct:
            customer_discount = {"turu": ct.indirim_turu, "deger": float(ct.deger)}

    # Calculate (engine handles: customer discount -> volume discount -> clamp)
    tutar_usd, aciklama_hesap, detay = hesapla_service_tutar(
        service=service,
        rates=rates,
        miktar=data.miktar,
        giris=data.giris_tarihi,
        cikis=data.cikis_tarihi,
        muafiyet_gun=data.muafiyet_gun,
        kont_tip=data.kont_tip,
        kont_sinif=data.kont_sinif,
        durum=data.durum,
        islem=data.islem,
        customer_discount=customer_discount,
    )

    final_tutar = tutar_usd

    # Build aciklama
    parts = [aciklama_hesap]
    if data.konteyner_no:
        parts.insert(0, f"Konteyner: {data.konteyner_no}")
    if data.aciklama:
        parts.append(data.aciklama)
    aciklama = " | ".join(parts)
    
    # Determine miktar/birim_fiyat for display
    if data.giris_tarihi and data.cikis_tarihi:
        toplam_gun = (data.cikis_tarihi - data.giris_tarihi).days + 1
        ucretli_gun = max(0, toplam_gun - data.muafiyet_gun)
        gosterim_miktar = ucretli_gun
        gosterim_birim = "gun"
        gosterim_fiyat = round(final_tutar / ucretli_gun, 4) if ucretli_gun else 0
    else:
        gosterim_miktar = data.miktar
        gosterim_birim = data.miktar_birim
        gosterim_fiyat = round(final_tutar / data.miktar, 4) if data.miktar else 0
    
    # Create item
    sira = len(calc.items) + 1
    item = CalculationItem(
        calculation_id=calc.id,
        sira=sira,
        kategori=service.category.kod.lower() if service.category else "diger",
        hizmet_kodu=service.hizmet_kodu,
        hizmet_adi=service.hizmet_adi,
        kont_tip=data.kont_tip,
        kont_sinif=data.kont_sinif,
        durum=data.durum,
        miktar=gosterim_miktar,
        miktar_birim=gosterim_birim,
        giris_tarihi=datetime.combine(data.giris_tarihi, datetime.min.time()) if data.giris_tarihi else None,
        cikis_tarihi=datetime.combine(data.cikis_tarihi, datetime.min.time()) if data.cikis_tarihi else None,
        gun_sayisi=(data.cikis_tarihi - data.giris_tarihi).days + 1 if (data.giris_tarihi and data.cikis_tarihi) else None,
        muafiyet_gun=data.muafiyet_gun,
        ucretli_gun=gosterim_miktar if gosterim_birim == "gun" else None,
        birim_fiyat=gosterim_fiyat,
        tutar_usd=round(final_tutar, 2),
        tutar_tl=round(final_tutar * calc.kur_usd_tl, 2),
        aciklama=aciklama,
        ek_bilgi={"donemler": detay, "aciklama_uzun": aciklama_hesap, "muafiyet_gun": data.muafiyet_gun, "ucretli_gun": gosterim_miktar if gosterim_birim == "gun" else None} if (detay or aciklama_hesap) else None,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    
    _recalculate_totals(calc, db)
    
    return {
        "id": item.id,
        "sira": item.sira,
        "hizmet_adi": item.hizmet_adi,
        "ax_kodu": service.ax_kodu,
        "tutar_usd": item.tutar_usd,
        "miktar": item.miktar,
        "birim_fiyat": item.birim_fiyat,
        "aciklama": item.aciklama,
        "detay": detay,
        "new_calc_total": calc.genel_toplam_usd,
    }