"""
Quayt — Konteyner Sorgulama + Raporlar (Sprint 16 Faz IV)

User feedback: "Kayıt arşivleme, arşivden kayıt çağırma görüntüleme
raporlama. Acenteler için arşiv çağırma görüntüleme rapor alma.
Rapor çeşitleri: toplam, gemi bazlı, dolu boş konteyner ve en
önemlisi konteyner sorgulama. Konteyner tüm hareketler satır satır
görünmeli — gemiden tahliye, iç boşaltma, kapıdan çıkış, kapıdan
giriş, vs. Bu kayıtlar tahakkuk bilgisi olmayacak, sadece hareketler."

Endpoint'ler:
  GET /api/konteyner-sorgu/{konteyner_no}
      -> Tum yasam dongusu olaylari (10 tablodan timeline)
      -> Tahakkuk bilgisi YOK, sadece operasyonel
      -> Acente/3.sahis: kendi konteynerleriyle sinirli (ownership check)

  GET /api/raporlar/ozet
      -> Toplam ozet rapor (donemsel sayilar)
      -> Acente/3.sahis: kendi kayitlarina sinirli
"""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from app.database import get_db
from app.auth import get_current_user
from app.models import (
    User, Container, ContainerEvent, GateEvent,
    CfsRequest, ServiceRequest, WorkOrder, Calculation,
)
from app.services.container_timeline import build_container_timeline


router = APIRouter(tags=["konteyner-sorgu"])


@router.get("/api/konteyner-sorgu/{konteyner_no}")
def konteyner_hareket_timeline(
    konteyner_no: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Konteynerin tum yasam dongusu olaylari (kronolojik).

    Kategoriler: kapi, gemi, yard, cfs, tartim, tally, talep, bekleme,
                 muhur_kontrol, diger.

    Tahakkuk/fatura bilgisi DAHIL DEGIL — sadece operasyonel hareket.

    Erisim:
      - Admin/operator: tum konteynerleri sorgular
      - Musteri (acente/3.sahis): sadece kendi konteynerleri
        (ownership: konteyner ile bagli CFS veya ServiceRequest customer_id'si
         current_user.customer_id ile eslesmek zorunda)
    """
    # Multi-tenant
    tenant_id = current_user.tenant_id

    # Musteri ownership filter
    customer_id = None
    if current_user.rol == "musteri":
        if not current_user.customer_id:
            raise HTTPException(403, "Musteri kullanici customer_id'siz")
        customer_id = current_user.customer_id

    result = build_container_timeline(
        db, konteyner_no,
        tenant_id=tenant_id,
        customer_id=customer_id,
    )

    # Musteri: ownership yoksa 404 (yetki yok yerine 'bulunamadi' mesaji)
    if customer_id is not None and not result.get("ozet", {}).get("yetki", True):
        raise HTTPException(
            404,
            f"Konteyner '{konteyner_no.upper()}' kayitlariniz arasinda bulunamadi"
        )

    return result


@router.get("/api/raporlar/ozet")
def rapor_ozet(
    baslangic: Optional[str] = Query(None, description="YYYY-MM-DD"),
    bitis: Optional[str] = Query(None, description="YYYY-MM-DD"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Donemsel toplam ozet rapor (tahakkuk haric).

    Sayilar:
      - Konteyner adedi (toplam, dolu, bos)
      - Gate giris/cikis sayisi
      - CFS talep sayisi (tip ve durum bazli)
      - Service request sayisi (kategori bazli)
      - Is emri sayisi

    Acente/3.sahis kullanicilar icin sadece kendi kayitlari.
    """
    # Donem
    bas_dt = None
    bit_dt = None
    if baslangic:
        try:
            bas_dt = datetime.fromisoformat(baslangic)
        except ValueError:
            raise HTTPException(400, "Gecersiz baslangic formati (YYYY-MM-DD)")
    if bitis:
        try:
            bit_dt = datetime.fromisoformat(bitis) + timedelta(days=1)
        except ValueError:
            raise HTTPException(400, "Gecersiz bitis formati (YYYY-MM-DD)")

    tenant_id = current_user.tenant_id
    is_musteri = current_user.rol == "musteri"
    cust_id = current_user.customer_id if is_musteri else None

    def _apply_period(q, col):
        if bas_dt:
            q = q.filter(col >= bas_dt)
        if bit_dt:
            q = q.filter(col < bit_dt)
        return q

    # 1) Konteynerler (Container) — dolu/bos sayisi
    cont_q = db.query(Container).filter(Container.tenant_id == tenant_id)
    # Musteri Container'a customer_id ile dogrudan baglanmadigi icin
    # tum konteyneri gostermez; sadece kendi CFS/SR'lerine ait konteynerler
    if is_musteri:
        # CFS ve SR'lerden ulasabilecegi konteyner_id'leri
        cfs_cont_ids = (
            db.query(CfsRequest.container_id)
            .filter(CfsRequest.customer_id == cust_id)
            .filter(CfsRequest.container_id.isnot(None))
            .distinct()
        )
        sr_cont_ids = (
            db.query(ServiceRequest.container_id)
            .filter(ServiceRequest.customer_id == cust_id)
            .filter(ServiceRequest.container_id.isnot(None))
            .distinct()
        )
        ids = set(c[0] for c in cfs_cont_ids.all() if c[0]) | \
              set(c[0] for c in sr_cont_ids.all() if c[0])
        cont_q = cont_q.filter(Container.id.in_(ids or [-1]))

    cont_dolu = cont_q.filter(Container.durum == "dolu").count()
    cont_bos = cont_q.filter(Container.durum == "bos").count()
    cont_toplam = cont_dolu + cont_bos

    # 2) Gate event'leri (donem)
    gate_q = db.query(GateEvent).filter(GateEvent.tenant_id == tenant_id)
    gate_q = _apply_period(gate_q, GateEvent.zaman)
    if is_musteri:
        # Musterinin kendi konteynerleri
        gate_q = gate_q.filter(GateEvent.container_id.in_(
            db.query(CfsRequest.container_id)
            .filter(CfsRequest.customer_id == cust_id)
            .filter(CfsRequest.container_id.isnot(None))
            .union(
                db.query(ServiceRequest.container_id)
                .filter(ServiceRequest.customer_id == cust_id)
                .filter(ServiceRequest.container_id.isnot(None))
            )
        ))
    gate_in = gate_q.filter(GateEvent.tip == "gate_in").count()
    gate_out = gate_q.filter(GateEvent.tip == "gate_out").count()

    # 3) CFS sayilari (donem)
    cfs_q = db.query(CfsRequest).filter(CfsRequest.tenant_id == tenant_id)
    cfs_q = _apply_period(cfs_q, CfsRequest.talep_tarihi)
    if is_musteri:
        cfs_q = cfs_q.filter(CfsRequest.customer_id == cust_id)
    cfs_toplam = cfs_q.count()
    cfs_aktif = cfs_q.filter(
        CfsRequest.durum.in_(("acik", "onaylandi", "operasyonda", "duraklatildi"))
    ).count()
    cfs_kapali = cfs_q.filter(
        CfsRequest.durum.in_(("tamamlandi", "iptal", "reddedildi"))
    ).count()

    cfs_tipler = {}
    for tip in ("stuffing", "stripping", "transit"):
        cfs_tipler[tip] = cfs_q.filter(CfsRequest.tip == tip).count()

    # 4) Service Request (donem)
    sr_q = db.query(ServiceRequest).filter(ServiceRequest.tenant_id == tenant_id)
    sr_q = _apply_period(sr_q, ServiceRequest.talep_tarihi)
    if is_musteri:
        sr_q = sr_q.filter(ServiceRequest.customer_id == cust_id)
    sr_toplam = sr_q.count()

    sr_kategoriler = (
        sr_q.with_entities(ServiceRequest.kategori, func.count(ServiceRequest.id))
        .group_by(ServiceRequest.kategori)
        .all()
    )
    sr_kategori_dict = {k: v for k, v in sr_kategoriler}

    # 5) Work order (donem)
    wo_q = db.query(WorkOrder).filter(WorkOrder.tenant_id == tenant_id)
    wo_q = _apply_period(wo_q, WorkOrder.created_at)
    # WO'ya customer link yok dogrudan — atla musteri filteri
    wo_toplam = wo_q.count() if not is_musteri else 0

    return {
        "donem": {
            "baslangic": baslangic,
            "bitis": bitis,
        },
        "is_musteri": is_musteri,
        "konteyner": {
            "toplam": cont_toplam,
            "dolu": cont_dolu,
            "bos": cont_bos,
        },
        "kapi_event": {
            "gate_in": gate_in,
            "gate_out": gate_out,
            "toplam": gate_in + gate_out,
        },
        "cfs": {
            "toplam": cfs_toplam,
            "aktif": cfs_aktif,
            "kapali": cfs_kapali,
            "tip_bazli": cfs_tipler,
        },
        "service_request": {
            "toplam": sr_toplam,
            "kategori_bazli": sr_kategori_dict,
        },
        "work_order": {
            "toplam": wo_toplam,
        },
    }
