"""
Quayt - Tariff Calculation API
Endpoints for calculating port service fees.

Powered by the proven calculation engine from PortTrack.
"""

from typing import Optional
from datetime import date as date_type
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.tariff.manager import (
    tarife_bul,
    donem_bol,
    tarife_bilgisi_listesi,
)
from app.tariff.engine import _kont_ardiye_tek_donem


router = APIRouter(prefix="/api/tariff", tags=["tariff"])


# -------------------------------------------------------------------
# Schemas
# -------------------------------------------------------------------

class TariffYear(BaseModel):
    """Summary of a yearly tariff."""
    yil: int
    genelge: str
    baslangic: str
    bitis: str


class ContainerStorageRequest(BaseModel):
    """Request for container storage (ardiye) calculation."""
    kont_tip: str = Field(
        ..., description="'20', '40', or '45'", pattern="^(20|40|45)$"
    )
    durum: str = Field(
        ..., description="'dolu' or 'bos'", pattern="^(dolu|bos)$"
    )
    kont_sinif: str = Field(
        default="gp",
        description="Container class: gp, hc, rf, rh, ot, fr, tk, oog",
    )
    giris_tarihi: date_type = Field(..., description="Entry date (YYYY-MM-DD)")
    cikis_tarihi: date_type = Field(..., description="Exit date (YYYY-MM-DD)")
    adet: int = Field(default=1, ge=1, le=1000, description="Container count")
    muafiyet_gun: int = Field(
        default=0, ge=0, description="Exemption days"
    )
    gecen_gun: int = Field(
        default=0, ge=0, description="Previously billed days (for continuation)"
    )


class KademeDetail(BaseModel):
    """Detail of a tariff tier (1st tier, 2nd tier, etc.)."""
    ad: str
    gun: float
    birim: float
    tutar: float


class PeriodBreakdown(BaseModel):
    """A tariff period within the calculation."""
    yil: int
    bas: str
    bit: str
    gun: int
    tutar_usd: float
    kademeler: list[KademeDetail]


class ContainerStorageResponse(BaseModel):
    """Response for container storage calculation."""
    kont_tip: str
    durum: str
    kont_sinif: str
    giris_tarihi: str
    cikis_tarihi: str
    adet: int
    toplam_gun: int
    muafiyet_gun: int
    ucretli_gun: int
    tutar_usd: float
    donemler: list[PeriodBreakdown]


# -------------------------------------------------------------------
# Endpoints
# -------------------------------------------------------------------

@router.get("/years", response_model=list[TariffYear])
def list_tariff_years():
    """
    Lists all loaded yearly tariffs.
    
    Quayt auto-discovers tariff files from app/tariff/yearly/rates_YYYY.py
    """
    return tarife_bilgisi_listesi()


@router.post("/calculate/container-storage", response_model=ContainerStorageResponse)
def calculate_container_storage(req: ContainerStorageRequest):
    """
    Calculate container storage (ardiye) fee.
    
    Handles:
    - Multiple tariff year periods automatically
    - Reefer/OOG surcharges
    - Exemption days
    - Continuation from previous calculations
    
    Example:
        20' full container, 20 days storage, GP class, standard import:
        - Days 1-15: $6/day * 15 = $90
        - Days 16-20: $10/day * 5 = $50
        - Total: $140
    """
    giris = req.giris_tarihi
    cikis = req.cikis_tarihi
    
    if cikis < giris:
        raise HTTPException(
            status_code=400,
            detail="Cikis tarihi giris tarihinden once olamaz"
        )
    
    # Total days (inclusive of both entry and exit)
    toplam_gun = (cikis - giris).days + 1
    ucretli_gun = max(0, toplam_gun - req.muafiyet_gun)
    
    if ucretli_gun == 0:
        # All days are exempt
        return ContainerStorageResponse(
            kont_tip=req.kont_tip,
            durum=req.durum,
            kont_sinif=req.kont_sinif,
            giris_tarihi=giris.isoformat(),
            cikis_tarihi=cikis.isoformat(),
            adet=req.adet,
            toplam_gun=toplam_gun,
            muafiyet_gun=req.muafiyet_gun,
            ucretli_gun=0,
            tutar_usd=0.0,
            donemler=[],
        )
    
    # Split date range across tariff years
    donemler = donem_bol(giris.isoformat(), cikis.isoformat())
    
    if not donemler:
        raise HTTPException(
            status_code=500,
            detail="Tarife donemi hesaplanamadi"
        )
    
    # Calculate each period separately
    result_periods = []
    total_tutar = 0.0
    kalan_muafiyet = req.muafiyet_gun
    gecen_gun = req.gecen_gun
    
    for d in donemler:
        t = d['tarife']
        donem_gun = d['gun']
        
        # Apply exemption to this period
        donem_muafiyet = min(kalan_muafiyet, donem_gun)
        kalan_muafiyet -= donem_muafiyet
        donem_ucretli_gun = donem_gun - donem_muafiyet
        
        if donem_ucretli_gun <= 0:
            gecen_gun += donem_gun
            continue
        
        tutar, kademeler = _kont_ardiye_tek_donem(
            t,
            req.kont_tip,
            req.durum,
            donem_ucretli_gun,
            req.adet,
            req.kont_sinif,
            gecen_gun,
        )
        
        result_periods.append(PeriodBreakdown(
            yil=d['yil'],
            bas=d['bas'].isoformat(),
            bit=d['bit'].isoformat(),
            gun=donem_gun,
            tutar_usd=round(tutar, 2),
            kademeler=[
                KademeDetail(**k) for k in kademeler
            ]
        ))
        
        total_tutar += tutar
        gecen_gun += donem_ucretli_gun
    
    return ContainerStorageResponse(
        kont_tip=req.kont_tip,
        durum=req.durum,
        kont_sinif=req.kont_sinif,
        giris_tarihi=giris.isoformat(),
        cikis_tarihi=cikis.isoformat(),
        adet=req.adet,
        toplam_gun=toplam_gun,
        muafiyet_gun=req.muafiyet_gun,
        ucretli_gun=ucretli_gun,
        tutar_usd=round(total_tutar, 2),
        donemler=result_periods,
    )


@router.get("/{year}/rates")
def get_yearly_rates(year: int):
    """
    Get all rate details for a specific year.
    
    Useful for displaying full tariff tables in the UI.
    """
    try:
        y, t = tarife_bul(f"{year}-06-01")
    except Exception as e:
        raise HTTPException(
            status_code=404,
            detail=f"Tarife bulunamadi: {year}"
        )
    
    # Convert tariff module attributes to a dict
    result = {
        "yil": year,
        "loaded_year": y,
        "tanim": getattr(t, "TANIM", {}),
        "konteyner_yb": getattr(t, "KONTEYNER_YB", {}),
        "konteyner_ardiye": getattr(t, "KONTEYNER_ARDIYE", {}),
        "konteyner_ardiye_muafiyet": getattr(t, "KONTEYNER_ARDIYE_MUAFIYET", {}),
        "terminal": getattr(t, "TERMINAL", {}),
        "shifting": getattr(t, "SHIFTING", {}),
        "elleclememe": getattr(t, "ELLECLEME", {}),
        "reefer_elektrik": getattr(t, "REEFER_ELEKTRIK", None),
        "oog_ek_oran": getattr(t, "OOG_EK_ORAN", None),
    }
    
    return result
# -------------------------------------------------------------------
# Container Handling (Loading/Unloading/Tekrar Sevk)
# -------------------------------------------------------------------

class ContainerHandlingRequest(BaseModel):
    """Container loading/unloading calculation request."""
    islem: str = Field(
        ...,
        description="Operation: 'bosalt', 'yukle', 'tekrar', 'bos_yb'",
        pattern="^(bosalt|yukle|tekrar|bos_yb)$",
    )
    kont_tip: str = Field(..., pattern="^(20|40|45)$")
    kont_sinif: str = Field(
        default="gp",
        description="Container class: gp, hc, rf, rh, ot, fr, tk, oog",
    )
    adet: int = Field(default=1, ge=1, le=1000)
    islem_tarihi: date_type = Field(
        default=None,
        description="Operation date (determines which year's tariff applies)",
    )


class ContainerHandlingResponse(BaseModel):
    islem: str
    kont_tip: str
    kont_sinif: str
    adet: int
    tarife_yili: int
    hizmet_adi: str
    birim_fiyat: float
    tutar_usd: float
    ek_bilgi: Optional[str] = None


@router.post(
    "/calculate/container-handling",
    response_model=ContainerHandlingResponse,
)
def calculate_container_handling(req: ContainerHandlingRequest):
    """
    Calculate container loading/unloading fee.
    
    Operations:
    - bosalt: Discharging (ship -> port)
    - yukle: Loading (port -> ship)
    - tekrar: Transshipment
    - bos_yb: Empty container loading/unloading
    
    Automatically applies:
    - Reefer/OOG surcharges
    - 45' containers priced at 40' rates
    """
    from app.tariff.engine import kont_yb_hesapla
    
    # Determine applicable tariff year
    islem_tarihi = req.islem_tarihi or date_type.today()
    y, t = tarife_bul(islem_tarihi.isoformat())
    
    try:
        tutar, birim, adi, ek = kont_yb_hesapla(
            t,
            req.islem,
            req.kont_tip,
            req.kont_sinif,
            req.adet,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    return ContainerHandlingResponse(
        islem=req.islem,
        kont_tip=req.kont_tip,
        kont_sinif=req.kont_sinif,
        adet=req.adet,
        tarife_yili=y,
        hizmet_adi=adi,
        birim_fiyat=birim,
        tutar_usd=tutar,
        ek_bilgi=ek if ek else None,
    )


# -------------------------------------------------------------------
# Terminal Services (Muayene, iç dolum, istif, TIR, X-Ray...)
# -------------------------------------------------------------------

class TerminalServiceRequest(BaseModel):
    """Terminal service calculation request."""
    hizmet_kodu: str = Field(
        ...,
        description="Service code: muayene, ic_dolum, ic_bosalt, istif, tir, xray, yikama_dolu, bos_bekleme, emniyet, izleme ...",
    )
    kont_tip: Optional[str] = Field(
        default=None,
        description="'20' or '40' (required for stuffing/stripping)",
    )
    adet: int = Field(default=1, ge=1, le=1000)
    islem_tarihi: date_type = Field(default=None)


class TerminalServiceResponse(BaseModel):
    hizmet_kodu: str
    hizmet_adi: str
    kont_tip: Optional[str] = None
    adet: int
    tarife_yili: int
    birim_fiyat: float
    tutar_usd: float


@router.post(
    "/calculate/terminal-service",
    response_model=TerminalServiceResponse,
)
def calculate_terminal_service(req: TerminalServiceRequest):
    """
    Calculate terminal service fee.
    
    Common services:
    - muayene: Container inspection ($8)
    - arac_muayene: Vehicle inspection ($4)
    - xray: X-Ray ($15)
    - istif: Stuffing/unstuffing ($5.5)
    - emniyet: Safety lock ($5.5)
    - tir: TIR gate in/out ($25)
    - izleme: Container monitoring ($20)
    - yikama_dolu: Full container wash ($50)
    - yikama_bos: Empty container wash ($20)
    - saglamlastirma: Reinforcement ($20)
    - bos_bekleme: Empty waiting ($30)
    - ic_dolum: Stuffing (20': $70, 40': $140)
    - ic_bosalt: Stripping (20': $100, 40': $170)
    - reefer_ic: Reefer stuffing/stripping (20': $140, 40': $210)
    """
    from app.tariff.engine import terminal_hizmet_hesapla
    
    islem_tarihi = req.islem_tarihi or date_type.today()
    y, t = tarife_bul(islem_tarihi.isoformat())
    
    try:
        tutar, birim, adi = terminal_hizmet_hesapla(
            t,
            req.hizmet_kodu,
            req.kont_tip,
            req.adet,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    return TerminalServiceResponse(
        hizmet_kodu=req.hizmet_kodu,
        hizmet_adi=adi,
        kont_tip=req.kont_tip,
        adet=req.adet,
        tarife_yili=y,
        birim_fiyat=birim,
        tutar_usd=tutar,
    )