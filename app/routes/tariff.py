"""
Tariff management API - reads/writes from SQLite + calculation endpoints.
"""

from typing import Optional, Dict, Any
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.models import TariffYear, TariffRate, TariffChangeLog
from app.tariff import engine as tariff_engine


router = APIRouter(prefix="/api/tariff", tags=["tariff"])


class RateUpdate(BaseModel):
    deger: Dict[str, Any]
    sebep: Optional[str] = None
    degistiren: Optional[str] = None


class RateCreate(BaseModel):
    yil: int
    kategori: str
    kod: str
    ad: Optional[str] = None
    deger: Dict[str, Any]
    sira: Optional[int] = 0
    aciklama: Optional[str] = None


class YearCreate(BaseModel):
    yil: int
    genelge: Optional[str] = None
    baslangic: Optional[date] = None
    bitis: Optional[date] = None
    liman: Optional[str] = None
    copy_from_yil: Optional[int] = None


@router.get("/years")
def list_years(db: Session = Depends(get_db)):
    years = db.query(TariffYear).order_by(desc(TariffYear.yil)).all()
    return [
        {
            "id": y.id,
            "yil": y.yil,
            "genelge": y.genelge,
            "baslangic": y.baslangic.isoformat() if y.baslangic else None,
            "bitis": y.bitis.isoformat() if y.bitis else None,
            "liman": y.liman,
            "aktif": bool(y.aktif),
        }
        for y in years
    ]


@router.post("/years", status_code=201)
def create_year(payload: YearCreate, db: Session = Depends(get_db)):
    existing = db.query(TariffYear).filter(TariffYear.yil == payload.yil).first()
    if existing:
        raise HTTPException(400, f"Yil {payload.yil} zaten mevcut")
    ty = TariffYear(
        yil=payload.yil,
        genelge=payload.genelge,
        baslangic=payload.baslangic,
        bitis=payload.bitis,
        liman=payload.liman,
        aktif=1,
    )
    db.add(ty)
    db.flush()
    copied = 0
    if payload.copy_from_yil:
        source_rates = db.query(TariffRate).filter(
            TariffRate.yil == payload.copy_from_yil
        ).all()
        for r in source_rates:
            new_r = TariffRate(
                yil=payload.yil,
                kategori=r.kategori,
                kod=r.kod,
                ad=r.ad,
                deger=dict(r.deger) if isinstance(r.deger, dict) else r.deger,
                sira=r.sira,
                aciklama=r.aciklama,
            )
            db.add(new_r)
            copied += 1
    db.commit()
    return {"id": ty.id, "yil": ty.yil, "copied_rates": copied}


@router.get("/{yil}/kategori/{kategori}")
def get_category_rates(yil: int, kategori: str, db: Session = Depends(get_db)):
    rates = db.query(TariffRate).filter(
        TariffRate.yil == yil,
        TariffRate.kategori == kategori,
    ).order_by(TariffRate.sira).all()
    return [
        {
            "id": r.id,
            "kod": r.kod,
            "ad": r.ad,
            "deger": r.deger,
            "sira": r.sira,
            "aciklama": r.aciklama,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rates
    ]


@router.get("/{yil}")
def get_year_rates(yil: int, db: Session = Depends(get_db)):
    year = db.query(TariffYear).filter(TariffYear.yil == yil).first()
    if not year:
        raise HTTPException(404, f"Yil {yil} bulunamadi")
    rates = db.query(TariffRate).filter(
        TariffRate.yil == yil
    ).order_by(TariffRate.kategori, TariffRate.sira).all()
    grouped: Dict[str, list] = {}
    for r in rates:
        grouped.setdefault(r.kategori, []).append({
            "id": r.id,
            "kod": r.kod,
            "ad": r.ad,
            "deger": r.deger,
            "sira": r.sira,
            "aciklama": r.aciklama,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        })
    return {
        "yil": yil,
        "genelge": year.genelge,
        "baslangic": year.baslangic.isoformat() if year.baslangic else None,
        "bitis": year.bitis.isoformat() if year.bitis else None,
        "kategoriler": grouped,
    }


@router.put("/rates/{rate_id}")
def update_rate(rate_id: int, payload: RateUpdate, db: Session = Depends(get_db)):
    rate = db.query(TariffRate).filter(TariffRate.id == rate_id).first()
    if not rate:
        raise HTTPException(404, "Tarife kaydi bulunamadi")
    eski_deger = dict(rate.deger) if isinstance(rate.deger, dict) else rate.deger
    log = TariffChangeLog(
        tariff_rate_id=rate.id,
        yil=rate.yil,
        kategori=rate.kategori,
        kod=rate.kod,
        eski_deger=eski_deger,
        yeni_deger=payload.deger,
        degistiren=payload.degistiren or "admin",
        sebep=payload.sebep,
    )
    db.add(log)
    rate.deger = payload.deger
    rate.updated_by = payload.degistiren or "admin"
    db.commit()
    db.refresh(rate)
    return {
        "id": rate.id,
        "yil": rate.yil,
        "kategori": rate.kategori,
        "kod": rate.kod,
        "deger": rate.deger,
        "updated_at": rate.updated_at.isoformat() if rate.updated_at else None,
    }


@router.post("/rates", status_code=201)
def create_rate(payload: RateCreate, db: Session = Depends(get_db)):
    year_exists = db.query(TariffYear).filter(TariffYear.yil == payload.yil).first()
    if not year_exists:
        raise HTTPException(400, f"Yil {payload.yil} tanimli degil")
    existing = db.query(TariffRate).filter(
        TariffRate.yil == payload.yil,
        TariffRate.kategori == payload.kategori,
        TariffRate.kod == payload.kod,
    ).first()
    if existing:
        raise HTTPException(400, "Bu kod zaten mevcut")
    rate = TariffRate(
        yil=payload.yil,
        kategori=payload.kategori,
        kod=payload.kod,
        ad=payload.ad or payload.kod,
        deger=payload.deger,
        sira=payload.sira or 0,
        aciklama=payload.aciklama,
    )
    db.add(rate)
    db.commit()
    db.refresh(rate)
    return {"id": rate.id, "yil": rate.yil, "kategori": rate.kategori, "kod": rate.kod}


@router.delete("/rates/{rate_id}")
def delete_rate(rate_id: int, db: Session = Depends(get_db)):
    rate = db.query(TariffRate).filter(TariffRate.id == rate_id).first()
    if not rate:
        raise HTTPException(404, "Tarife kaydi bulunamadi")
    db.delete(rate)
    db.commit()
    return {"ok": True}


@router.get("/rates/{rate_id}/history")
def get_rate_history(rate_id: int, db: Session = Depends(get_db)):
    logs = db.query(TariffChangeLog).filter(
        TariffChangeLog.tariff_rate_id == rate_id
    ).order_by(desc(TariffChangeLog.created_at)).all()
    return [
        {
            "id": log.id,
            "eski_deger": log.eski_deger,
            "yeni_deger": log.yeni_deger,
            "degistiren": log.degistiren,
            "sebep": log.sebep,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in logs
    ]


@router.get("/changelog/recent")
def recent_changes(limit: int = 50, db: Session = Depends(get_db)):
    logs = db.query(TariffChangeLog).order_by(
        desc(TariffChangeLog.created_at)
    ).limit(limit).all()
    return [
        {
            "id": log.id,
            "yil": log.yil,
            "kategori": log.kategori,
            "kod": log.kod,
            "eski_deger": log.eski_deger,
            "yeni_deger": log.yeni_deger,
            "degistiren": log.degistiren,
            "sebep": log.sebep,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in logs
    ]


class ContainerStoragePayload(BaseModel):
    kont_tip: str
    durum: str
    kont_sinif: Optional[str] = "gp"
    rejim: str
    giris_tarihi: str
    cikis_tarihi: str
    adet: int = 1
    gecen_gun: int = 0


class ContainerHandlingPayload(BaseModel):
    islem: str
    kont_tip: str
    kont_sinif: Optional[str] = "gp"
    adet: int = 1
    islem_tarihi: Optional[str] = None


class TerminalServicePayload(BaseModel):
    hizmet_kodu: str
    kont_tip: Optional[str] = None
    adet: int = 1
    islem_tarihi: Optional[str] = None


@router.post("/calculate/container-storage")
def calc_container_storage(payload: ContainerStoragePayload):
    try:
        sonuc = tariff_engine.kont_ardiye_hesapla(
            kont_tip=payload.kont_tip,
            durum=payload.durum,
            kont_sinif=payload.kont_sinif or "gp",
            rejim=payload.rejim,
            giris_tarihi=payload.giris_tarihi,
            cikis_tarihi=payload.cikis_tarihi,
            adet=payload.adet,
            gecen_gun=payload.gecen_gun,
        )
        return sonuc
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/calculate/container-handling")
def calc_container_handling(payload: ContainerHandlingPayload):
    try:
        sonuc = tariff_engine.kont_yb_hesapla(
            islem=payload.islem,
            kont_tip=payload.kont_tip,
            kont_sinif=payload.kont_sinif or "gp",
            adet=payload.adet,
            islem_tarihi=payload.islem_tarihi,
        )
        return sonuc
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/calculate/terminal-service")
def calc_terminal_service(payload: TerminalServicePayload):
    try:
        sonuc = tariff_engine.terminal_hizmet_hesapla(
            hizmet_kodu=payload.hizmet_kodu,
            kont_tip=payload.kont_tip,
            adet=payload.adet,
            islem_tarihi=payload.islem_tarihi,
        )
        return sonuc
    except Exception as e:
        raise HTTPException(400, str(e))