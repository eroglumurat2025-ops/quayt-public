"""
Quayt - Service Catalog API Routes
CRUD for ServiceCategory, Service, and ServiceRate.
"""

from typing import Optional
import io
from datetime import datetime, date as date_type
from fastapi.responses import StreamingResponse
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy import desc, asc, or_
from pydantic import BaseModel, ConfigDict

from app.database import get_db
from app.models import ServiceCategory, Service, ServiceRate, ServiceChangeLog
from app.services.ax_generator import generate_ax_kodu


router = APIRouter(prefix="/api/services", tags=["services"])


# ============================================================
# SCHEMAS
# ============================================================

class ServiceCategoryResponse(BaseModel):
    id: int
    kod: str
    ad: str
    aciklama: Optional[str] = None
    ikon: Optional[str] = None
    renk: Optional[str] = None
    sira: int
    aktif: bool
    service_count: int = 0
    
    model_config = ConfigDict(from_attributes=True)


class ServiceRateResponse(BaseModel):
    id: int
    yil: Optional[int] = None
    gecerlilik_basla: Optional[date_type] = None
    gecerlilik_bitti: Optional[date_type] = None
    kont_tip: Optional[str] = None
    kont_sinif: Optional[str] = None
    durum: Optional[str] = None
    birim_fiyat_usd: float
    minimum_ucret_usd: Optional[float] = None
    aktif: bool
    
        
    model_config = ConfigDict(from_attributes=True)


class ServiceResponse(BaseModel):
    id: int
    hizmet_kodu: str
    hizmet_adi: str
    aciklama: Optional[str] = None
    category_id: int
    category_ad: str
    category_kod: str
    olcum_birimi: str
    kapsam: str
    formul_tipi: str
    kdv_orani: float
    ax_kodu: str
    ax_hesap_kodu: Optional[str] = None
    sadece_dolu: bool
    sadece_bos: bool
    sadece_rf: bool
    sadece_oog: bool
    sadece_imo: bool
    aktif: bool
    olusturma_tarihi: datetime
    rates: list[ServiceRateResponse] = []


class ServiceCreate(BaseModel):
    hizmet_adi: str
    aciklama: Optional[str] = None
    category_id: int
    olcum_birimi: str = "adet"
    kapsam: str = "gemi_ve_musteri"
    formul_tipi: str = "carpim"
    kdv_orani: float = 18.0
    ax_hesap_kodu: Optional[str] = None
    ax_musteri_grubu: Optional[str] = None
    sadece_dolu: bool = False
    sadece_bos: bool = False
    sadece_rf: bool = False
    sadece_oog: bool = False
    sadece_imo: bool = False
    
    # Auto-generate hizmet_kodu if not given
    hizmet_kodu: Optional[str] = None


class ServiceUpdate(BaseModel):
    hizmet_adi: Optional[str] = None
    aciklama: Optional[str] = None
    category_id: Optional[int] = None
    olcum_birimi: Optional[str] = None
    kapsam: Optional[str] = None
    formul_tipi: Optional[str] = None
    kdv_orani: Optional[float] = None
    ax_hesap_kodu: Optional[str] = None
    sadece_dolu: Optional[bool] = None
    sadece_bos: Optional[bool] = None
    sadece_rf: Optional[bool] = None
    sadece_oog: Optional[bool] = None
    sadece_imo: Optional[bool] = None
    aktif: Optional[bool] = None


class ServiceRateCreate(BaseModel):
    yil: Optional[int] = None
    gecerlilik_basla: Optional[date_type] = None
    gecerlilik_bitti: Optional[date_type] = None
    kont_tip: Optional[str] = None
    kont_sinif: Optional[str] = None
    durum: Optional[str] = None
    islem: Optional[str] = None
    birim_fiyat_usd: float
    minimum_ucret_usd: Optional[float] = None
    maksimum_ucret_usd: Optional[float] = None
    kademeli_json: Optional[list] = None
    hacim_indirimi_json: Optional[list] = None


# ============================================================
# CATEGORIES
# ============================================================

@router.get("/categories", response_model=list[ServiceCategoryResponse])
def list_categories(
    aktif_only: bool = Query(False),
    db: Session = Depends(get_db),
):
    """List all service categories with service counts."""
    query = db.query(ServiceCategory)
    if aktif_only:
        query = query.filter(ServiceCategory.aktif == True)
    cats = query.order_by(asc(ServiceCategory.sira)).all()
    
    result = []
    for c in cats:
        count = db.query(Service).filter(
            Service.category_id == c.id,
            Service.aktif == True,
        ).count()
        result.append(ServiceCategoryResponse(
            id=c.id,
            kod=c.kod,
            ad=c.ad,
            aciklama=c.aciklama,
            ikon=c.ikon,
            renk=c.renk,
            sira=c.sira,
            aktif=c.aktif,
            service_count=count,
        ))
    return result


@router.get("/categories/{cat_id}", response_model=ServiceCategoryResponse)
def get_category(cat_id: int, db: Session = Depends(get_db)):
    cat = db.query(ServiceCategory).filter(ServiceCategory.id == cat_id).first()
    if not cat:
        raise HTTPException(404, "Kategori bulunamadi")
    
    count = db.query(Service).filter(
        Service.category_id == cat.id,
        Service.aktif == True,
    ).count()
    
    return ServiceCategoryResponse(
        id=cat.id, kod=cat.kod, ad=cat.ad, aciklama=cat.aciklama,
        ikon=cat.ikon, renk=cat.renk, sira=cat.sira, aktif=cat.aktif,
        service_count=count,
    )


# ============================================================
# SERVICES
# ============================================================

def _service_to_response(s: Service, db: Session) -> ServiceResponse:
    """Convert Service to response with category info and rates."""
    rates = db.query(ServiceRate).filter(
        ServiceRate.service_id == s.id,
        ServiceRate.aktif == True,
    ).order_by(desc(ServiceRate.yil)).all()
    
    return ServiceResponse(
        id=s.id,
        hizmet_kodu=s.hizmet_kodu,
        hizmet_adi=s.hizmet_adi,
        aciklama=s.aciklama,
        category_id=s.category_id,
        category_ad=s.category.ad if s.category else "",
        category_kod=s.category.kod if s.category else "",
        olcum_birimi=s.olcum_birimi,
        kapsam=s.kapsam,
        formul_tipi=s.formul_tipi,
        kdv_orani=s.kdv_orani,
        ax_kodu=s.ax_kodu,
        ax_hesap_kodu=s.ax_hesap_kodu,
        sadece_dolu=s.sadece_dolu,
        sadece_bos=s.sadece_bos,
        sadece_rf=s.sadece_rf,
        sadece_oog=s.sadece_oog,
        sadece_imo=s.sadece_imo,
        aktif=s.aktif,
        olusturma_tarihi=s.olusturma_tarihi,
        rates=[ServiceRateResponse.model_validate(r) for r in rates],
    )


@router.get("/", response_model=list[ServiceResponse])
def list_services(
    q: Optional[str] = Query(None),
    category_id: Optional[int] = None,
    aktif_only: bool = Query(False),
    skip: int = 0,
    limit: int = Query(500, le=1000),
    db: Session = Depends(get_db),
):
    """List services with optional filtering."""
    query = db.query(Service)
    
    if q:
        query = query.filter(
            or_(
                Service.hizmet_adi.ilike(f"%{q}%"),
                Service.hizmet_kodu.ilike(f"%{q}%"),
                Service.ax_kodu.ilike(f"%{q}%"),
            )
        )
    if category_id:
        query = query.filter(Service.category_id == category_id)
    if aktif_only:
        query = query.filter(Service.aktif == True)
    
    services = query.order_by(
        Service.category_id, Service.hizmet_adi,
    ).offset(skip).limit(limit).all()
    
    return [_service_to_response(s, db) for s in services]


@router.get("/export-excel")
def export_services_excel(db: Session = Depends(get_db)):
    """Export all services and their rates to Excel."""
    import openpyxl
    
    wb = openpyxl.Workbook()
    
    # Sheet 1: Services
    ws1 = wb.active
    ws1.title = "Hizmetler"
    ws1.append([
        "hizmet_kodu", "kategori_kod", "hizmet_adi", "ax_kodu",
        "olcum_birimi", "kapsam", "kdv_orani", "aktif", "aciklama"
    ])
    
    services = db.query(Service).order_by(Service.hizmet_kodu).all()
    for s in services:
        cat = db.query(ServiceCategory).filter(ServiceCategory.id == s.category_id).first()
        ws1.append([
            s.hizmet_kodu,
            cat.kod if cat else "",
            s.hizmet_adi,
            s.ax_kodu or "",
            s.olcum_birimi,
            s.kapsam,
            s.kdv_orani,
            1 if s.aktif else 0,
            s.aciklama or "",
        ])
    
    # Sheet 2: Rates
    ws2 = wb.create_sheet("Tarifeler")
    ws2.append([
        "hizmet_kodu", "islem", "kont_tip", "kont_sinif", "durum",
        "gecerlilik_basla", "gecerlilik_bitti",
        "birim_fiyat_usd", "kademeli_json",
        "minimum_ucret_usd", "maksimum_ucret_usd", "aktif"
    ])
    
    import json as json_mod
    rates = db.query(ServiceRate).join(Service).order_by(Service.hizmet_kodu, ServiceRate.gecerlilik_basla).all()
    for r in rates:
        svc = db.query(Service).filter(Service.id == r.service_id).first()
        ws2.append([
            svc.hizmet_kodu if svc else "",
            r.islem or "",
            r.kont_tip or "",
            r.kont_sinif or "",
            r.durum or "",
            r.gecerlilik_basla.isoformat() if r.gecerlilik_basla else "",
            r.gecerlilik_bitti.isoformat() if r.gecerlilik_bitti else "",
            r.birim_fiyat_usd,
            json_mod.dumps(r.kademeli_json) if r.kademeli_json else "",
            r.minimum_ucret_usd or "",
            r.maksimum_ucret_usd or "",
            1 if r.aktif else 0,
        ])
    
    # Format header rows (bold)
    for ws in [ws1, ws2]:
        for cell in ws[1]:
            cell.font = openpyxl.styles.Font(bold=True)
    
    # Save to bytes
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    
    filename = f"quayt_tarifeler_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.post("/import-excel")
async def import_services_excel(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Import services and rates from Excel."""
    import openpyxl
    import json as json_mod
    from datetime import date as date_t
    
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(400, "Sadece Excel dosyalari (.xlsx, .xls)")
    
    try:
        content = await file.read()
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    except Exception as e:
        raise HTTPException(400, f"Excel okuma hatasi: {str(e)}")
    
    services_added = 0
    services_updated = 0
    rates_added = 0
    rates_updated = 0
    errors = []
    
    # ----- Sheet 1: Services -----
    if "Hizmetler" in wb.sheetnames:
        ws = wb["Hizmetler"]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        for i, row in enumerate(rows, start=2):
            try:
                if not row[0]:  # boş satır
                    continue
                hizmet_kodu = str(row[0]).strip()
                kategori_kod = str(row[1]).strip() if row[1] else None
                hizmet_adi = str(row[2]).strip() if row[2] else ""
                ax_kodu = str(row[3]).strip() if row[3] else None
                olcum_birimi = str(row[4]).strip() if row[4] else "adet"
                kapsam = str(row[5]).strip() if row[5] else "her_ikisi"
                kdv_orani = float(row[6]) if row[6] is not None else 18.0
                aktif = bool(row[7]) if row[7] is not None else True
                aciklama = str(row[8]).strip() if row[8] else None
                
                cat = db.query(ServiceCategory).filter(ServiceCategory.kod == kategori_kod).first() if kategori_kod else None
                
                existing = db.query(Service).filter(Service.hizmet_kodu == hizmet_kodu).first()
                if existing:
                    existing.hizmet_adi = hizmet_adi
                    existing.ax_kodu = ax_kodu
                    existing.olcum_birimi = olcum_birimi
                    existing.kapsam = kapsam
                    existing.kdv_orani = kdv_orani
                    existing.aktif = aktif
                    existing.aciklama = aciklama
                    if cat:
                        existing.category_id = cat.id
                    services_updated += 1
                else:
                    if not cat:
                        errors.append(f"Hizmetler row {i}: kategori '{kategori_kod}' bulunamadi")
                        continue
                    new_svc = Service(
                        hizmet_kodu=hizmet_kodu,
                        hizmet_adi=hizmet_adi,
                        ax_kodu=ax_kodu,
                        category_id=cat.id,
                        olcum_birimi=olcum_birimi,
                        kapsam=kapsam,
                        kdv_orani=kdv_orani,
                        aktif=aktif,
                        aciklama=aciklama,
                        formul_tipi="adet_bazli",
                    )
                    db.add(new_svc)
                    services_added += 1
            except Exception as e:
                errors.append(f"Hizmetler row {i}: {str(e)}")
        db.commit()
    
    # ----- Sheet 2: Rates -----
    if "Tarifeler" in wb.sheetnames:
        ws = wb["Tarifeler"]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        for i, row in enumerate(rows, start=2):
            try:
                if not row[0]:
                    continue
                hizmet_kodu = str(row[0]).strip()
                svc = db.query(Service).filter(Service.hizmet_kodu == hizmet_kodu).first()
                if not svc:
                    errors.append(f"Tarifeler row {i}: hizmet '{hizmet_kodu}' yok")
                    continue
                
                islem = str(row[1]).strip() if row[1] else None
                kont_tip = str(row[2]).strip() if row[2] else None
                kont_sinif = str(row[3]).strip() if row[3] else None
                durum = str(row[4]).strip() if row[4] else None
                
                def _parse_date(v):
                    if not v:
                        return None
                    if isinstance(v, datetime):
                        return v.date()
                    if hasattr(v, 'year'):  # date
                        return v
                    s = str(v).strip()
                    if not s:
                        return None
                    return date_t.fromisoformat(s[:10])
                
                gecerlilik_basla = _parse_date(row[5])
                gecerlilik_bitti = _parse_date(row[6])
                birim_fiyat_usd = float(row[7]) if row[7] is not None else 0.0
                kademeli_json = json_mod.loads(row[8]) if row[8] and str(row[8]).strip().startswith('[') else None
                minimum_ucret_usd = float(row[9]) if row[9] not in (None, "") else None
                maksimum_ucret_usd = float(row[10]) if row[10] not in (None, "") else None
                aktif = bool(row[11]) if len(row) > 11 and row[11] is not None else True
                
                # Find existing rate (same combination)
                existing = db.query(ServiceRate).filter(
                    ServiceRate.service_id == svc.id,
                    ServiceRate.islem == islem,
                    ServiceRate.kont_tip == kont_tip,
                    ServiceRate.kont_sinif == kont_sinif,
                    ServiceRate.durum == durum,
                    ServiceRate.gecerlilik_basla == gecerlilik_basla,
                ).first()
                
                if existing:
                    existing.birim_fiyat_usd = birim_fiyat_usd
                    existing.kademeli_json = kademeli_json
                    existing.minimum_ucret_usd = minimum_ucret_usd
                    existing.maksimum_ucret_usd = maksimum_ucret_usd
                    existing.gecerlilik_bitti = gecerlilik_bitti
                    existing.aktif = aktif
                    rates_updated += 1
                else:
                    new_rate = ServiceRate(
                        service_id=svc.id,
                        yil=gecerlilik_basla.year if gecerlilik_basla else 2024,
                        islem=islem,
                        kont_tip=kont_tip,
                        kont_sinif=kont_sinif,
                        durum=durum,
                        gecerlilik_basla=gecerlilik_basla,
                        gecerlilik_bitti=gecerlilik_bitti,
                        birim_fiyat_usd=birim_fiyat_usd,
                        kademeli_json=kademeli_json,
                        minimum_ucret_usd=minimum_ucret_usd,
                        maksimum_ucret_usd=maksimum_ucret_usd,
                        aktif=aktif,
                    )
                    db.add(new_rate)
                    rates_added += 1
            except Exception as e:
                errors.append(f"Tarifeler row {i}: {str(e)}")
        db.commit()
    
    return {
        "services_added": services_added,
        "services_updated": services_updated,
        "rates_added": rates_added,
        "rates_updated": rates_updated,
        "errors": errors,
    }


@router.get("/{service_id}", response_model=ServiceResponse)
def get_service(service_id: int, db: Session = Depends(get_db)):
    s = db.query(Service).filter(Service.id == service_id).first()
    if not s:
        raise HTTPException(404, "Hizmet bulunamadi")
    return _service_to_response(s, db)


@router.post("/", response_model=ServiceResponse, status_code=201)
def create_service(data: ServiceCreate, db: Session = Depends(get_db)):
    """Create a new service with auto-generated AX code."""
    category = db.query(ServiceCategory).filter(
        ServiceCategory.id == data.category_id
    ).first()
    if not category:
        raise HTTPException(400, "Gecersiz kategori")
    
    # Generate hizmet_kodu if not provided
    hizmet_kodu = data.hizmet_kodu
    if not hizmet_kodu:
        # Create from category code + timestamp
        import time
        hizmet_kodu = f"{category.kod.lower()}_{int(time.time())}"
    
    # Uniqueness check
    existing = db.query(Service).filter(Service.hizmet_kodu == hizmet_kodu).first()
    if existing:
        raise HTTPException(400, f"Hizmet kodu '{hizmet_kodu}' zaten var")
    
    # Generate AX code
    ax_kodu = generate_ax_kodu(
        db, category.kod, data.hizmet_adi,
    )
    
    svc = Service(
        hizmet_kodu=hizmet_kodu,
        hizmet_adi=data.hizmet_adi,
        aciklama=data.aciklama,
        category_id=data.category_id,
        olcum_birimi=data.olcum_birimi,
        kapsam=data.kapsam,
        formul_tipi=data.formul_tipi,
        formul_ifadesi="miktar * birim_fiyat",
        kdv_orani=data.kdv_orani,
        kdv_haric=True,
        ax_kodu=ax_kodu,
        ax_hesap_kodu=data.ax_hesap_kodu,
        ax_musteri_grubu=data.ax_musteri_grubu,
        sadece_dolu=data.sadece_dolu,
        sadece_bos=data.sadece_bos,
        sadece_rf=data.sadece_rf,
        sadece_oog=data.sadece_oog,
        sadece_imo=data.sadece_imo,
        aktif=True,
        olusturan_kullanici="admin",
    )
    db.add(svc)
    db.flush()
    
    # Audit log
    log = ServiceChangeLog(
        service_id=svc.id,
        degisiklik_tipi="created",
        aciklama=f"Hizmet olusturuldu: {data.hizmet_adi}",
        yeni_deger={"ax_kodu": ax_kodu, "hizmet_adi": data.hizmet_adi},
        kullanici="admin",
    )
    db.add(log)
    db.commit()
    db.refresh(svc)
    
    return _service_to_response(svc, db)


@router.patch("/{service_id}", response_model=ServiceResponse)
def update_service(
    service_id: int,
    data: ServiceUpdate,
    db: Session = Depends(get_db),
):
    svc = db.query(Service).filter(Service.id == service_id).first()
    if not svc:
        raise HTTPException(404, "Hizmet bulunamadi")
    
    old_values = {
        "hizmet_adi": svc.hizmet_adi,
        "aktif": svc.aktif,
        "category_id": svc.category_id,
    }
    
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        setattr(svc, k, v)
    
    log = ServiceChangeLog(
        service_id=svc.id,
        degisiklik_tipi="updated",
        aciklama=f"Hizmet guncellendi: {svc.hizmet_adi}",
        eski_deger=old_values,
        yeni_deger=update_data,
        kullanici="admin",
    )
    db.add(log)
    db.commit()
    db.refresh(svc)
    
    return _service_to_response(svc, db)


@router.delete("/{service_id}", status_code=204)
def delete_service(service_id: int, db: Session = Depends(get_db)):
    """Soft delete - just mark inactive."""
    svc = db.query(Service).filter(Service.id == service_id).first()
    if not svc:
        raise HTTPException(404, "Hizmet bulunamadi")
    
    svc.aktif = False
    
    log = ServiceChangeLog(
        service_id=svc.id,
        degisiklik_tipi="deactivated",
        aciklama=f"Hizmet devre disi: {svc.hizmet_adi}",
        kullanici="admin",
    )
    db.add(log)
    db.commit()
    return None


# ============================================================
# RATES
# ============================================================

@router.post("/{service_id}/rates", response_model=ServiceRateResponse, status_code=201)
def add_service_rate(
    service_id: int,
    data: ServiceRateCreate,
    db: Session = Depends(get_db),
):
    from datetime import timedelta
    
    svc = db.query(Service).filter(Service.id == service_id).first()
    if not svc:
        raise HTTPException(404, "Hizmet bulunamadi")
    
    yeni_basla = data.gecerlilik_basla or date_type.today()
    
    eskiler = db.query(ServiceRate).filter(
        ServiceRate.service_id == service_id,
        ServiceRate.kont_tip == data.kont_tip,
        ServiceRate.kont_sinif == data.kont_sinif,
        ServiceRate.durum == data.durum,
        ServiceRate.gecerlilik_bitti.is_(None),
        ServiceRate.aktif == True,
    ).all()
    
    kapatilan = []
    inherit_kaynak = None  # the most recent closed rate to inherit non-pricing fields from
    for eski in eskiler:
        if not eski.gecerlilik_basla or eski.gecerlilik_basla < yeni_basla:
            eski.gecerlilik_bitti = yeni_basla - timedelta(days=1)
            kapatilan.append(eski.id)
            # Pick the latest-starting closed rate as the inheritance source
            if (inherit_kaynak is None
                    or (eski.gecerlilik_basla and inherit_kaynak.gecerlilik_basla
                        and eski.gecerlilik_basla > inherit_kaynak.gecerlilik_basla)):
                inherit_kaynak = eski

    # Auto-inherit non-pricing fields from the closed predecessor when the
    # payload didn't explicitly provide them. The user is creating a "new
    # period" rate (e.g. yearly tariff renewal); they typically want min/max,
    # tier discounts and kademeli structure to carry over unless they say
    # otherwise. Pricing fields (birim_fiyat_usd, kademeli_json) are still
    # taken from the payload because the whole point of a new rate is usually
    # a price change. Defensive: only inherit when the payload field is None.
    inherited_fields = []
    minimum_ucret_usd = data.minimum_ucret_usd
    maksimum_ucret_usd = data.maksimum_ucret_usd
    hacim_indirimi_json = data.hacim_indirimi_json
    kademeli_json = data.kademeli_json
    islem = data.islem

    if inherit_kaynak is not None:
        if minimum_ucret_usd is None and inherit_kaynak.minimum_ucret_usd is not None:
            minimum_ucret_usd = inherit_kaynak.minimum_ucret_usd
            inherited_fields.append("min")
        if maksimum_ucret_usd is None and inherit_kaynak.maksimum_ucret_usd is not None:
            maksimum_ucret_usd = inherit_kaynak.maksimum_ucret_usd
            inherited_fields.append("max")
        if hacim_indirimi_json is None and inherit_kaynak.hacim_indirimi_json:
            hacim_indirimi_json = inherit_kaynak.hacim_indirimi_json
            inherited_fields.append("hacim")
        if kademeli_json is None and inherit_kaynak.kademeli_json:
            kademeli_json = inherit_kaynak.kademeli_json
            inherited_fields.append("kademeli")
        if islem is None and inherit_kaynak.islem is not None:
            islem = inherit_kaynak.islem
            inherited_fields.append("islem")

    rate = ServiceRate(
        service_id=service_id,
        yil=yeni_basla.year,
        kont_tip=data.kont_tip,
        kont_sinif=data.kont_sinif,
        durum=data.durum,
        islem=islem,
        birim_fiyat_usd=data.birim_fiyat_usd,
        minimum_ucret_usd=minimum_ucret_usd,
        maksimum_ucret_usd=maksimum_ucret_usd,
        kademeli_json=kademeli_json,
        hacim_indirimi_json=hacim_indirimi_json,
        gecerlilik_basla=yeni_basla,
        gecerlilik_bitti=data.gecerlilik_bitti,
        aktif=True,
    )
    db.add(rate)
    
    log_aciklama = f"Yeni tarife eklendi (gecerli {yeni_basla}): ${data.birim_fiyat_usd}"
    if kapatilan:
        log_aciklama += f", {len(kapatilan)} eski tarife otomatik kapatildi"
    if inherited_fields:
        log_aciklama += f", devralinan alanlar: {', '.join(inherited_fields)}"

    log = ServiceChangeLog(
        service_id=service_id,
        degisiklik_tipi="rate_added",
        aciklama=log_aciklama,
        yeni_deger={
            "basla": str(yeni_basla),
            "fiyat": data.birim_fiyat_usd,
            "kapatilan_eskiler": kapatilan,
            "inherited_fields": inherited_fields,
        },
        kullanici="admin",
    )
    db.add(log)
    db.commit()
    db.refresh(rate)
    
    return ServiceRateResponse.model_validate(rate)





@router.patch("/{service_id}/rates/{rate_id}")
def update_rate(service_id: int, rate_id: int, payload: dict, db: Session = Depends(get_db)):
    rate = db.query(ServiceRate).filter(ServiceRate.id == rate_id, ServiceRate.service_id == service_id).first()
    if not rate:
        raise HTTPException(404, "Tarife bulunamadi")
    if "birim_fiyat_usd" in payload:
        rate.birim_fiyat_usd = float(payload["birim_fiyat_usd"])
    if "minimum_ucret_usd" in payload:
        rate.minimum_ucret_usd = float(payload["minimum_ucret_usd"]) if payload["minimum_ucret_usd"] else None
    if "maksimum_ucret_usd" in payload:
        rate.maksimum_ucret_usd = float(payload["maksimum_ucret_usd"]) if payload["maksimum_ucret_usd"] else None
    if "kademeli_json" in payload:
        rate.kademeli_json = payload["kademeli_json"]
    if "aktif" in payload:
        rate.aktif = bool(payload["aktif"])
    db.commit()
    db.refresh(rate)
    return {"id": rate.id, "birim_fiyat_usd": rate.birim_fiyat_usd, "aktif": rate.aktif}


@router.delete("/{service_id}/rates/{rate_id}")
def delete_rate(service_id: int, rate_id: int, db: Session = Depends(get_db)):
    rate = db.query(ServiceRate).filter(ServiceRate.id == rate_id, ServiceRate.service_id == service_id).first()
    if not rate:
        raise HTTPException(404, "Tarife bulunamadi")
    db.delete(rate)
    db.commit()
    return {"deleted": True, "id": rate_id}



# ============================================================
# EXCEL IMPORT / EXPORT
# ============================================================
