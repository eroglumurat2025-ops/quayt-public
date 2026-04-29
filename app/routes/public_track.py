"""
Quayt - Public Konteyner / BL Sorgu

Login gerektirmeyen public endpoint. Ucuncu sahis (alici, gonderici, lojistik
firmasi) konteyner numarasi veya BL numarasi ile statu sorgular.

Donen bilgiler:
    - Konteyner detayi (no, tip, sinif, durum)
    - BL no, gemi, sefer, gelis tarihi
    - Yard durumu: saha'da mi? slot kodu, gate-in tarihi
    - Ardiye: gun sayisi
    - Verilen hizmetler (sadece hizmet ismi + tarih, fiyat yok)

Rate limit: 20/dakika/IP (kotuye kullanim engelle).
Hassas bilgiler GIZLI tutulur:
    - Birim fiyat / toplam tutar gosterilmez (musteri sirket sirri)
    - Musteri unvani gosterilmez (acente bilgisi sızdırma)
    - Fatura no / iç ref gosterilmez
"""

from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.database import get_db
from app.models import (
    Container, BL, Manifesto, ContainerSlotAssignment,
    YardSlot, YardBlock, CalculationItem, Calculation,
)
from app.utils.dt import now_utc

# Rate limiter — slowapi
from app.rate_limit import limiter, RATE_LIMIT_ENABLED


router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/track")
def track_container_or_bl(
    request: Request,
    konteyner_no: Optional[str] = Query(None, max_length=20),
    bl_no: Optional[str] = Query(None, max_length=50),
    db: Session = Depends(get_db),
):
    """
    Konteyner numarasi VEYA BL numarasi ile statu sorgu.
    Public — auth gerekmez. 20 istek/dakika/IP rate limit.

    Input (en az biri zorunlu):
        konteyner_no: TCLU1234567
        bl_no: R08883642

    Output:
        - search_type: 'container' veya 'bl'
        - results: liste (BL ile sorgu yapilirsa coklu konteyner)
    """
    konteyner_no = (konteyner_no or "").strip().upper()
    bl_no = (bl_no or "").strip().upper()

    if not konteyner_no and not bl_no:
        raise HTTPException(400, "Konteyner numarasi veya BL numarasi girin")

    # Konteyner bazli sorgu
    if konteyner_no:
        container = (
            db.query(Container)
            .filter(Container.konteyner_no.ilike(f"{konteyner_no}%"))
            .options()  # eager loading isterse buraya eklenir
            .first()
        )
        if not container:
            raise HTTPException(404, f"Konteyner bulunamadi: {konteyner_no}")
        return {
            "search_type": "container",
            "results": [_build_container_info(container, db)],
        }

    # BL bazli sorgu — tum konteynerleri don
    bl = db.query(BL).filter(BL.bl_no.ilike(f"%{bl_no}%")).first()
    if not bl:
        raise HTTPException(404, f"BL bulunamadi: {bl_no}")

    containers = (
        db.query(Container)
        .filter(Container.bl_id == bl.id)
        .order_by(Container.konteyner_no)
        .all()
    )
    return {
        "search_type": "bl",
        "bl_no": bl.bl_no,
        "konteyner_sayisi": len(containers),
        "results": [_build_container_info(c, db) for c in containers],
    }


def _build_container_info(container: Container, db: Session) -> dict:
    """Tek bir konteyner icin public-safe statu bilgisi."""
    bl = db.query(BL).filter(BL.id == container.bl_id).first() if container.bl_id else None
    manifesto = (
        db.query(Manifesto).filter(Manifesto.id == bl.manifesto_id).first()
        if bl and bl.manifesto_id else None
    )

    # Yard durumu (aktif atama)
    active_assignment = (
        db.query(ContainerSlotAssignment, YardSlot, YardBlock)
        .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
        .join(YardBlock, YardSlot.block_id == YardBlock.id)
        .filter(
            ContainerSlotAssignment.container_id == container.id,
            ContainerSlotAssignment.gate_out_tarihi.is_(None),
        )
        .first()
    )

    yard_info = None
    ardiye_gun = None
    if active_assignment:
        assign, slot, block = active_assignment
        yard_info = {
            "saha_da": True,
            "blok_kodu": block.kod,
            "slot_kodu": slot.kod,
            "gate_in_tarihi": assign.gate_in_tarihi.isoformat() if assign.gate_in_tarihi else None,
        }
        if assign.gate_in_tarihi:
            delta = now_utc() - assign.gate_in_tarihi
            ardiye_gun = max(0, delta.days)
    else:
        # Son atama (gate-out yapilmis)
        last_assignment = (
            db.query(ContainerSlotAssignment)
            .filter(ContainerSlotAssignment.container_id == container.id)
            .order_by(ContainerSlotAssignment.gate_in_tarihi.desc())
            .first()
        )
        if last_assignment:
            yard_info = {
                "saha_da": False,
                "gate_in_tarihi": last_assignment.gate_in_tarihi.isoformat() if last_assignment.gate_in_tarihi else None,
                "gate_out_tarihi": last_assignment.gate_out_tarihi.isoformat() if last_assignment.gate_out_tarihi else None,
            }
            if last_assignment.gate_in_tarihi and last_assignment.gate_out_tarihi:
                delta = last_assignment.gate_out_tarihi - last_assignment.gate_in_tarihi
                ardiye_gun = max(0, delta.days)

    # Verilen hizmetler — bu konteyneri secili_konteynerler listesinde olan
    # CalculationItem'lar veya kapsam_tipi='tum_konteynerler' olanlar.
    # Sadece kesinlesmis hesaplardan al (taslak gizli).
    hizmetler = []
    items = (
        db.query(CalculationItem)
        .join(Calculation, CalculationItem.calculation_id == Calculation.id)
        .filter(Calculation.durum == "kesinlesmis")
        .filter(
            or_(
                # Konteyner ozel olarak secilmis
                CalculationItem.secili_konteynerler.contains([container.id]),
                # Veya BL'in tumunu kapsiyor
                CalculationItem.kapsam_tipi.in_(["tum_bl", "tum_konteynerler"]),
            )
        )
        .all()
    )
    # tum_bl/tum_konteynerler icin: ayni manifesto/bl bagli mi kontrol gerek
    for item in items:
        # Hesabin BL'i bu konteynerin BL'i mi?
        calc = item.calculation
        if calc.bl_id and bl and calc.bl_id != bl.id:
            continue
        if calc.manifesto_id and manifesto and calc.manifesto_id != manifesto.id:
            continue
        hizmetler.append({
            "hizmet_kodu": item.hizmet_kodu,
            "hizmet_adi": item.hizmet_adi,
            "miktar": item.miktar,
            "birim": item.miktar_birim,
            "gun_sayisi": item.gun_sayisi,
            "tarih": item.created_at.isoformat() if hasattr(item, "created_at") and item.created_at else None,
        })

    # PUBLIC OUTPUT — hassas alanlar yok (fiyat, musteri, fatura)
    return {
        "konteyner_no": container.konteyner_no,
        "tip": container.tip,
        "sinif": container.sinif,
        "durum": container.durum,  # dolu/bos
        "rejim": container.rejim,
        "net_agirlik_kg": container.net_agirlik_kg,
        "bl_no": bl.bl_no if bl else None,
        "gemi": {
            "ad": manifesto.gemi_adi if manifesto else None,
            "imo_no": manifesto.imo_no if manifesto else None,
            "sefer_no": manifesto.sefer_no if manifesto else None,
            "gelis_tarihi": manifesto.gelis_tarihi.isoformat() if manifesto and manifesto.gelis_tarihi else None,
            "cikis_tarihi": manifesto.cikis_tarihi.isoformat() if manifesto and manifesto.cikis_tarihi else None,
        } if manifesto else None,
        "yard": yard_info,
        "ardiye_gun": ardiye_gun,
        "verilen_hizmetler": hizmetler,
    }


# Rate limit (RATE_LIMIT_ENABLED ise aktif)
if RATE_LIMIT_ENABLED:
    track_container_or_bl = limiter.limit("20/minute")(track_container_or_bl)
