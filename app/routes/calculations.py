"""
Quayt - Calculation (Hesap) API Routes
Core business logic: saving price calculations with line items.

This integrates:
- Tariff engine (calculates prices)
- Customer tariffs (applies special agreements)
- Database persistence (saves records)
"""

from typing import Optional
from datetime import datetime, date as date_type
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