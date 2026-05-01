"""
Quayt - Public Konteyner / BL Sorgu + Public Talep Girisi

Login gerektirmeyen public endpoint'ler:
1. Konteyner / BL sorgu (statu, gemi, ardiye, hizmetler)
2. Hizmet talebi gonderme (3. sahis musteri girisi yapmadan)
   - musteri unvani zorunlu
   - 3. sahis kurali otomatik uygulanir (planlanan_tarih +1 gun, 17:00 sonrasi +2)
   - odeme_durumu='beklemede' baslar; operator onaylayinca programa girer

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
from sqlalchemy import or_, cast
from sqlalchemy.dialects.postgresql import JSONB

from app.database import get_db
from app.models import (
    Container, BL, Manifesto, ContainerSlotAssignment,
    YardSlot, YardBlock, CalculationItem, Calculation,
    ServiceRequest,
)
from pydantic import BaseModel, Field
from sqlalchemy import func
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
                # Konteyner ozel olarak secilmis — JSON column'da contains icin
                # JSONB cast gerekir (PostgreSQL JSON type'inda @> operatoru yok)
                cast(CalculationItem.secili_konteynerler, JSONB).contains([container.id]),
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
            "ad": manifesto.gemi_adi,
            # Manifesto modelinde imo_no field'i henuz yok — Vessel sicilinden cekilebilir
            # ileride: Vessel join'i eklenip gemi_adi ile eslesirse gercek IMO doner
            "imo_no": None,
            "sefer_no": manifesto.sefer_no,
            "gelis_tarihi": manifesto.gemi_gelis.isoformat() if manifesto.gemi_gelis else None,
            "cikis_tarihi": manifesto.gemi_gidis.isoformat() if manifesto.gemi_gidis else None,
        } if manifesto else None,
        "yard": yard_info,
        "ardiye_gun": ardiye_gun,
        "verilen_hizmetler": hizmetler,
    }


SERVICE_KATEGORI = (
    "ic_bosaltma|ic_dolum|dolu_cikis|muayene|tam_tespit|"
    "aktarma_kapali_depo|ilaclama|yikama|tamir|numune_alma"
)


class PublicTalepCreate(BaseModel):
    # Musteri bilgisi (login yok — unvan zorunlu)
    musteri_unvani: str = Field(..., min_length=2, max_length=200)
    iletisim_adi: str = Field(..., min_length=2, max_length=100)
    iletisim_telefon: str = Field(..., min_length=7, max_length=50)
    iletisim_eposta: Optional[str] = Field(None, max_length=200)
    vergi_no: Optional[str] = Field(None, max_length=20)

    # Talep
    kategori: str = Field(..., pattern=f"^({SERVICE_KATEGORI})$")
    baslik: str = Field(..., min_length=3, max_length=200)
    aciklama: Optional[str] = Field(None, max_length=2000)

    # Konteyner/BL referansi (en az biri zorunlu — 3.sahis kurali)
    konteyner_no: Optional[str] = Field(None, max_length=20)
    bl_no: Optional[str] = Field(None, max_length=50)

    planlanan_tarih: Optional[str] = None  # YYYY-MM-DD


@router.post("/request", status_code=201)
def public_create_request(
    payload: PublicTalepCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Login GEREKTIRMEYEN talep girisi — 3. sahis musteri formu.

    Kurallar:
        - Musteri unvani zorunlu (login yok, bunu hangi sirket yaptigini
          tespit etmek icin)
        - konteyner_no VEYA bl_no zorunlu (referans icin)
        - 3. sahis tarih kurali: planlanan_tarih bugun+1 (>=17:00 ise +2)
        - odeme_durumu='beklemede' baslar — operator onayi sonrasi
          programa girer
        - customer_id NULL (sistemde kayitli musteri yok)
    """
    from datetime import datetime, timedelta, time
    from app.utils.dt import now_utc

    # Konteyner_no veya bl_no zorunlu
    if not (payload.konteyner_no and payload.konteyner_no.strip()) \
       and not (payload.bl_no and payload.bl_no.strip()):
        raise HTTPException(400, "Konteyner numarasi VEYA BL numarasi zorunlu")

    # 3. sahis tarih kurali (her zaman uygulanir — public form 3.sahis sayilir)
    now = now_utc()
    bugun = now.date()
    min_tarih = bugun + timedelta(days=1 if now.hour < 17 else 2)
    planlanan = None
    if payload.planlanan_tarih:
        try:
            if "T" in payload.planlanan_tarih:
                planlanan = datetime.fromisoformat(payload.planlanan_tarih)
            else:
                planlanan = datetime.fromisoformat(payload.planlanan_tarih + "T00:00:00")
        except ValueError:
            raise HTTPException(400, "Tarih formati YYYY-MM-DD olmali")
        if planlanan.date() < min_tarih:
            raise HTTPException(
                400,
                f"En erken kabul edilebilir tarih: {min_tarih.isoformat()} "
                f"(saat {now.hour}:00 -> {'2 gun' if now.hour >= 17 else '1 gun'} sonra)",
            )
    else:
        planlanan = datetime.combine(min_tarih, time())

    # Talep no: TLP-YYYYMMDD-XXX (gunluk sayac)
    sayac = (
        db.query(ServiceRequest)
        .filter(func.date(ServiceRequest.talep_tarihi) == now.date())
        .count()
    ) + 1
    talep_no = f"TLP-{now.strftime('%Y%m%d')}-{sayac:03d}"

    # Konteyner/BL aciklama text'e ekle (customer_id yok, sistemde dogrulanmadi)
    aciklama_extra = []
    if payload.konteyner_no:
        aciklama_extra.append(f"Konteyner: {payload.konteyner_no.strip().upper()}")
    if payload.bl_no:
        aciklama_extra.append(f"BL: {payload.bl_no.strip().upper()}")
    if payload.vergi_no:
        aciklama_extra.append(f"VKN: {payload.vergi_no.strip()}")

    final_aciklama = (payload.aciklama or "").strip()
    if aciklama_extra:
        prefix = " · ".join(aciklama_extra)
        final_aciklama = f"[{prefix}]\n{final_aciklama}".strip()

    sr = ServiceRequest(
        talep_no=talep_no,
        kategori=payload.kategori,
        baslik=payload.baslik,
        aciklama=final_aciklama or None,
        oncelik="normal",
        durum="yeni",
        customer_id=None,  # public — kayitli musteri yok
        bl_no=payload.bl_no.strip() if payload.bl_no else None,
        planlanan_tarih=planlanan,
        odeme_durumu="beklemede",  # 3.sahis -> operator onayina kadar
        iletisim_adi=payload.musteri_unvani.strip(),  # firma unvani
        iletisim_telefon=payload.iletisim_telefon.strip(),
        iletisim_eposta=(payload.iletisim_eposta or "").strip() or None,
        olusturan_kullanici=f"public:{payload.musteri_unvani.strip()[:30]}",
    )
    db.add(sr)
    db.commit()
    db.refresh(sr)

    return {
        "id": sr.id,
        "talep_no": sr.talep_no,
        "durum": sr.durum,
        "odeme_durumu": sr.odeme_durumu,
        "planlanan_tarih": sr.planlanan_tarih.isoformat() if sr.planlanan_tarih else None,
        "uyari": (
            f"Talep {sr.talep_no} alindi. Operasyon ekibi inceleyip onay "
            "verince programa girecek. Bir gun oncesinin sonuna kadar "
            "odeme yapilmazsa talep iptal edilir."
        ),
    }


# Rate limit (RATE_LIMIT_ENABLED ise aktif)
if RATE_LIMIT_ENABLED:
    track_container_or_bl = limiter.limit("20/minute")(track_container_or_bl)
    public_create_request = limiter.limit("10/minute")(public_create_request)
