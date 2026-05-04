"""
Quayt — Work Order (Saha Is Emri) API — Faz 10b/c

State machine:
  acildi -> atandi -> basladi <-> duraklatildi -> tamamlandi -> onaylandi -> faturali
                                                              -> iptal

Endpoints:
  GET    /api/work-orders                    liste (filtre: durum, vessel_call_id, atanan)
  POST   /api/work-orders                    yeni WO ac
  GET    /api/work-orders/{id}               detay
  PATCH  /api/work-orders/{id}               temel duzenleme (taslak/atandi durumda)
  DELETE /api/work-orders/{id}               iptal et (sebep gerekli)

  POST   /api/work-orders/{id}/assign        atama (ekipman + personel + planlanan)
  POST   /api/work-orders/{id}/start         basla (saha)
  POST   /api/work-orders/{id}/pause         duraklat (sebep)
  POST   /api/work-orders/{id}/resume        devam et
  POST   /api/work-orders/{id}/complete      tamamla (gercek miktar/tutar/foto)
  POST   /api/work-orders/{id}/approve       acente/operasyon onay -> VesselService olustur
  POST   /api/work-orders/{id}/reject        onayda red (geri tamamlandi'ya cevir)

  GET    /api/vessel-calls/{id}/work-orders  sefere bagli WO'lar
  POST   /api/service-requests/{id}/promote  ServiceRequest -> WorkOrder otomatik
"""

from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_, func

from app.database import get_db
from app.auth import require_admin, get_current_user
from app.models import (
    WorkOrder, ServiceRequest, VesselCall, VesselService, User,
    Customer, Equipment, Container,
)
from app.utils.dt import now_utc


router = APIRouter(tags=["work-orders"])


# ============ Schemas ============

class WoCreate(BaseModel):
    hizmet_tipi: str = Field(..., max_length=30)
    baslik: str = Field(..., min_length=1, max_length=200)
    aciklama: Optional[str] = None
    oncelik: str = Field(default="normal", pattern="^(dusuk|normal|yuksek|acil)$")
    vessel_call_id: Optional[int] = None
    container_id: Optional[int] = None
    service_request_id: Optional[int] = None
    tedarikci_id: Optional[int] = None
    tedarikci_unvan: Optional[str] = None
    tahmini_sure_dk: Optional[int] = None
    planlanan_basla: Optional[datetime] = None
    notlar: Optional[str] = None


class WoUpdate(BaseModel):
    baslik: Optional[str] = None
    aciklama: Optional[str] = None
    oncelik: Optional[str] = Field(None, pattern="^(dusuk|normal|yuksek|acil)$")
    tahmini_sure_dk: Optional[int] = None
    planlanan_basla: Optional[datetime] = None
    notlar: Optional[str] = None


class WoAssign(BaseModel):
    tedarikci_id: Optional[int] = None
    tedarikci_unvan: Optional[str] = None
    equipment_id: Optional[int] = None
    atanan_user_id: Optional[int] = None
    saha_ekibi: Optional[List[dict]] = None
    tahmini_sure_dk: Optional[int] = None
    planlanan_basla: Optional[datetime] = None


class WoPause(BaseModel):
    sebep: str = Field(..., min_length=1, max_length=200)


class WoComplete(BaseModel):
    miktar: Optional[float] = None
    birim: Optional[str] = None
    birim_fiyat: Optional[float] = None
    tutar: Optional[float] = None
    para_birimi: Optional[str] = Field(None, pattern="^(TRY|USD|EUR|GBP)$")
    detay: Optional[dict] = None
    foto_urls: Optional[List[str]] = None
    saha_notlari: Optional[str] = None


class WoReject(BaseModel):
    sebep: str = Field(..., min_length=1)


# ============ Helpers ============

def _generate_is_emri_no(db: Session) -> str:
    """IE-2026-NNNN format, sira sifirdan."""
    yil = datetime.utcnow().year
    prefix = f"IE-{yil}-"
    last = (
        db.query(WorkOrder)
        .filter(WorkOrder.is_emri_no.like(f"{prefix}%"))
        .order_by(desc(WorkOrder.id))
        .first()
    )
    next_n = 1
    if last:
        try:
            n = int(last.is_emri_no.rsplit("-", 1)[1])
            next_n = n + 1
        except Exception:
            next_n = (last.id or 0) + 1
    return f"{prefix}{next_n:04d}"


def _serialize(w: WorkOrder) -> dict:
    return {
        "id": w.id,
        "is_emri_no": w.is_emri_no,
        "service_request_id": w.service_request_id,
        "vessel_call_id": w.vessel_call_id,
        "container_id": w.container_id,
        "hizmet_tipi": w.hizmet_tipi,
        "baslik": w.baslik,
        "aciklama": w.aciklama,
        "oncelik": w.oncelik,
        "durum": w.durum,
        "tedarikci_id": w.tedarikci_id,
        "tedarikci_unvan": w.tedarikci_unvan,
        "equipment_id": w.equipment_id,
        "atanan_user_id": w.atanan_user_id,
        "saha_ekibi": w.saha_ekibi,
        "tahmini_sure_dk": w.tahmini_sure_dk,
        "planlanan_basla": w.planlanan_basla.isoformat() if w.planlanan_basla else None,
        "atandi_at": w.atandi_at.isoformat() if w.atandi_at else None,
        "basladi_at": w.basladi_at.isoformat() if w.basladi_at else None,
        "duraklatildi_at": w.duraklatildi_at.isoformat() if w.duraklatildi_at else None,
        "duraklatma_sebebi": w.duraklatma_sebebi,
        "tamamlandi_at": w.tamamlandi_at.isoformat() if w.tamamlandi_at else None,
        "onaylandi_at": w.onaylandi_at.isoformat() if w.onaylandi_at else None,
        "onaylayan_user_id": w.onaylayan_user_id,
        "iptal_at": w.iptal_at.isoformat() if w.iptal_at else None,
        "iptal_sebebi": w.iptal_sebebi,
        "aktif_sure_saniye": w.aktif_sure_saniye,
        "duraklamalar": w.duraklamalar,
        "miktar": w.miktar,
        "birim": w.birim,
        "birim_fiyat": w.birim_fiyat,
        "tutar": w.tutar,
        "para_birimi": w.para_birimi,
        "detay": w.detay,
        "foto_urls": w.foto_urls,
        "saha_notlari": w.saha_notlari,
        "vessel_service_id": w.vessel_service_id,
        "notlar": w.notlar,
        "created_at": w.created_at.isoformat() if w.created_at else None,
        "updated_at": w.updated_at.isoformat() if w.updated_at else None,
    }


def _require_durum(w: WorkOrder, allowed: tuple[str, ...]):
    if w.durum not in allowed:
        raise HTTPException(
            400, f"Bu islem '{w.durum}' durumunda yapilamaz "
                 f"(izin verilen: {', '.join(allowed)})"
        )


# ============ CRUD ============

@router.get("/api/work-orders")
def list_work_orders(
    durum: Optional[str] = Query(None),
    vessel_call_id: Optional[int] = None,
    atanan_user_id: Optional[int] = None,
    hizmet_tipi: Optional[str] = None,
    limit: int = Query(100, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(WorkOrder).filter(WorkOrder.tenant_id == current_user.tenant_id)
    if durum:
        # Sanal filtreler:
        #   'acik'     -> aktif is emirleri (acildi/atandi/basladi/duraklatildi/tamamlandi)
        #   'kapanmis' -> kapali (onaylandi/faturali/iptal)
        #   'onay_bekleyen' -> sadece tamamlandi
        if durum == "acik":
            q = q.filter(WorkOrder.durum.in_(
                ("acildi", "atandi", "basladi", "duraklatildi", "tamamlandi")
            ))
        elif durum == "kapanmis":
            q = q.filter(WorkOrder.durum.in_(
                ("onaylandi", "faturali", "iptal")
            ))
        elif durum == "onay_bekleyen":
            q = q.filter(WorkOrder.durum == "tamamlandi")
        else:
            q = q.filter(WorkOrder.durum == durum)
    if vessel_call_id:
        q = q.filter(WorkOrder.vessel_call_id == vessel_call_id)
    if atanan_user_id:
        q = q.filter(WorkOrder.atanan_user_id == atanan_user_id)
    if hizmet_tipi:
        q = q.filter(WorkOrder.hizmet_tipi == hizmet_tipi)

    total = q.with_entities(func.count(WorkOrder.id)).scalar() or 0
    rows = q.order_by(desc(WorkOrder.created_at)).offset(offset).limit(limit).all()
    return {
        "total": total,
        "items": [_serialize(w) for w in rows],
    }


@router.get("/api/vessel-calls/{call_id}/work-orders")
def list_call_work_orders(call_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(WorkOrder)
        .filter(WorkOrder.vessel_call_id == call_id)
        .order_by(desc(WorkOrder.created_at))
        .all()
    )
    return [_serialize(w) for w in rows]


@router.post("/api/work-orders", status_code=201)
def create_work_order(
    payload: WoCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if payload.vessel_call_id:
        if not db.query(VesselCall).filter(VesselCall.id == payload.vessel_call_id).first():
            raise HTTPException(404, "Vessel call bulunamadi")

    # Tedarikci snapshot
    snapshot_unvan = payload.tedarikci_unvan
    if payload.tedarikci_id and not snapshot_unvan:
        c = db.query(Customer).filter(Customer.id == payload.tedarikci_id).first()
        if c:
            snapshot_unvan = c.unvan

    is_emri_no = _generate_is_emri_no(db)

    w = WorkOrder(
        tenant_id=current_user.tenant_id,
        is_emri_no=is_emri_no,
        service_request_id=payload.service_request_id,
        vessel_call_id=payload.vessel_call_id,
        container_id=payload.container_id,
        hizmet_tipi=payload.hizmet_tipi,
        baslik=payload.baslik,
        aciklama=payload.aciklama,
        oncelik=payload.oncelik,
        tedarikci_id=payload.tedarikci_id,
        tedarikci_unvan=snapshot_unvan,
        tahmini_sure_dk=payload.tahmini_sure_dk,
        planlanan_basla=payload.planlanan_basla,
        notlar=payload.notlar,
        durum="acildi",
        created_by_user_id=current_user.id,
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.get("/api/work-orders/{wo_id}")
def get_work_order(wo_id: int, db: Session = Depends(get_db)):
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    return _serialize(w)


@router.patch("/api/work-orders/{wo_id}")
def update_work_order(
    wo_id: int,
    payload: WoUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("acildi", "atandi"))
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(w, k, v)
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.delete("/api/work-orders/{wo_id}", status_code=200)
def cancel_work_order(
    wo_id: int,
    sebep: str = Query(..., min_length=1, description="Iptal sebebi"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Is emrini iptal et (silmez, durumu iptal olur)."""
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    if w.durum in ("faturali", "iptal"):
        raise HTTPException(400, f"{w.durum} durumdaki is emri iptal edilemez")
    w.durum = "iptal"
    w.iptal_at = now_utc()
    w.iptal_sebebi = sebep
    db.commit()
    return {"detail": "Is emri iptal edildi", "id": wo_id}


# ============ State Machine ============

@router.post("/api/work-orders/{wo_id}/assign")
def assign_work_order(
    wo_id: int,
    payload: WoAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("acildi", "atandi"))

    data = payload.model_dump(exclude_unset=True)
    if "tedarikci_id" in data and data["tedarikci_id"] and "tedarikci_unvan" not in data:
        c = db.query(Customer).filter(Customer.id == data["tedarikci_id"]).first()
        if c:
            data["tedarikci_unvan"] = c.unvan

    # Sprint 16 — atanan_user_id sadece gemi/her_ikisi puantörü olabilir
    if "atanan_user_id" in data and data["atanan_user_id"]:
        u = db.query(User).filter(User.id == data["atanan_user_id"]).first()
        if not u:
            raise HTTPException(404, "Kullanici bulunamadi")
        if u.puantor_tipi not in ("gemi", "her_ikisi"):
            raise HTTPException(
                400,
                "Rihtim WO atamasi sadece 'gemi' veya 'her_ikisi' tipindeki "
                "puantöre yapilabilir.",
            )

    for k, v in data.items():
        setattr(w, k, v)

    if w.durum == "acildi":
        w.durum = "atandi"
        w.atandi_at = now_utc()
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.post("/api/work-orders/{wo_id}/start")
def start_work_order(
    wo_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("atandi", "duraklatildi"))

    # Resume'da duraklatma kaydini kapat
    if w.durum == "duraklatildi":
        if w.duraklatildi_at:
            paused_sec = int((now_utc() - w.duraklatildi_at).total_seconds())
            durakla = list(w.duraklamalar or [])
            if durakla and durakla[-1].get("bitis") is None:
                durakla[-1]["bitis"] = now_utc().isoformat()
                durakla[-1]["sure_saniye"] = paused_sec
            w.duraklamalar = durakla
        w.duraklatildi_at = None
        w.duraklatma_sebebi = None

    if w.durum == "atandi":
        # Ilk basla — basladi_at zamani set et
        w.basladi_at = now_utc()
    w.durum = "basladi"
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.post("/api/work-orders/{wo_id}/pause")
def pause_work_order(
    wo_id: int,
    payload: WoPause,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("basladi",))

    # Aktif sure ekle
    if w.basladi_at:
        # Son baslangictan duraklamaya kadar
        # (her yeni basla'da en son duraklamadan sonraki suresi sayilir)
        last_resume = w.basladi_at
        if w.duraklamalar:
            for d in w.duraklamalar:
                if d.get("bitis"):
                    try:
                        bitis = datetime.fromisoformat(d["bitis"])
                        if bitis > last_resume:
                            last_resume = bitis
                    except Exception:
                        pass
        delta = int((now_utc() - last_resume).total_seconds())
        if delta > 0:
            w.aktif_sure_saniye = (w.aktif_sure_saniye or 0) + delta

    w.durum = "duraklatildi"
    w.duraklatildi_at = now_utc()
    w.duraklatma_sebebi = payload.sebep
    durakla = list(w.duraklamalar or [])
    durakla.append({
        "basla": now_utc().isoformat(),
        "sebep": payload.sebep,
        "bitis": None,
    })
    w.duraklamalar = durakla
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.post("/api/work-orders/{wo_id}/resume")
def resume_work_order(
    wo_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Resume = start yapar (duraklatildi -> basladi)."""
    return start_work_order(wo_id, db, current_user)


@router.post("/api/work-orders/{wo_id}/complete")
def complete_work_order(
    wo_id: int,
    payload: WoComplete,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("basladi", "duraklatildi", "atandi"))

    # Aktif sure final hesap
    if w.durum == "basladi" and w.basladi_at:
        last_resume = w.basladi_at
        if w.duraklamalar:
            for d in w.duraklamalar:
                if d.get("bitis"):
                    try:
                        bitis = datetime.fromisoformat(d["bitis"])
                        if bitis > last_resume:
                            last_resume = bitis
                    except Exception:
                        pass
        delta = int((now_utc() - last_resume).total_seconds())
        if delta > 0:
            w.aktif_sure_saniye = (w.aktif_sure_saniye or 0) + delta

    data = payload.model_dump(exclude_unset=True)
    # Tutar hesap (manuel girilmediyse)
    if "tutar" not in data:
        miktar = data.get("miktar", w.miktar)
        bf = data.get("birim_fiyat", w.birim_fiyat)
        if miktar and bf:
            data["tutar"] = round(miktar * bf, 2)

    for k, v in data.items():
        setattr(w, k, v)

    w.durum = "tamamlandi"
    w.tamamlandi_at = now_utc()
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.post("/api/work-orders/{wo_id}/approve")
def approve_work_order(
    wo_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Onayla — VesselService kaydi otomatik olusur (Faz 10c entegrasyonu)."""
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("tamamlandi",))

    # VesselService kaydi olustur (varsa zaten link, atla)
    if not w.vessel_service_id and w.vessel_call_id:
        vs = VesselService(
            tenant_id=current_user.tenant_id,
            vessel_call_id=w.vessel_call_id,
            hizmet_tipi=w.hizmet_tipi,
            tedarikci_id=w.tedarikci_id,
            tedarikci_unvan=w.tedarikci_unvan,
            basla=w.basladi_at,
            bitis=w.tamamlandi_at,
            miktar=w.miktar,
            birim=w.birim,
            birim_fiyat=w.birim_fiyat,
            tutar=w.tutar,
            para_birimi=w.para_birimi or "TRY",
            detay=w.detay,
            durum="verildi",  # VesselService durumu
            notlar=(
                f"Is Emri {w.is_emri_no} ile olusturuldu — {w.baslik}\n"
                f"{w.saha_notlari or ''}"
            ).strip(),
            created_by_user_id=current_user.id,
        )
        db.add(vs)
        db.flush()
        w.vessel_service_id = vs.id

    w.durum = "onaylandi"
    w.onaylandi_at = now_utc()
    w.onaylayan_user_id = current_user.id
    db.commit()
    db.refresh(w)
    return _serialize(w)


@router.post("/api/work-orders/{wo_id}/reject")
def reject_work_order(
    wo_id: int,
    payload: WoReject,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Onay reddi — durum 'tamamlandi'ya geri doner, sebep notlara eklenir."""
    w = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not w:
        raise HTTPException(404, "Is emri bulunamadi")
    _require_durum(w, ("tamamlandi",))

    # Sebep eklemek icin notlara append
    note = f"[RED {now_utc().strftime('%Y-%m-%d %H:%M')} {current_user.kullanici_adi}]: {payload.sebep}"
    w.notlar = (w.notlar or "") + "\n" + note if w.notlar else note
    # Geri 'basladi' yerine 'duraklatildi' tutalim — kullanici tekrar tamamlasin
    w.durum = "duraklatildi"
    w.duraklatildi_at = now_utc()
    w.duraklatma_sebebi = f"Onay red: {payload.sebep}"
    w.tamamlandi_at = None
    db.commit()
    db.refresh(w)
    return _serialize(w)


# ============ ServiceRequest -> WorkOrder ============

@router.post("/api/service-requests/{sr_id}/promote", status_code=201)
def promote_service_request(
    sr_id: int,
    vessel_call_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """ServiceRequest'i WorkOrder'a donustur."""
    sr = db.query(ServiceRequest).filter(ServiceRequest.id == sr_id).first()
    if not sr:
        raise HTTPException(404, "Talep bulunamadi")

    # Idempotency — zaten promote edilmis mi?
    existing = (
        db.query(WorkOrder)
        .filter(WorkOrder.service_request_id == sr_id)
        .first()
    )
    if existing:
        raise HTTPException(
            400, f"Bu talep icin zaten is emri var: {existing.is_emri_no}"
        )

    # Kategori -> hizmet_tipi mapping (ServiceRequest -> VesselService)
    HIZMET_MAP = {
        "ic_bosaltma": "other",
        "ic_dolum": "other",
        "dolu_cikis": "other",
        "muayene": "other",
        "tam_tespit": "other",
        "ilaclama": "other",
        "yikama": "other",
        "tamir": "other",
        "stuffing": "lashing",
        "stripping": "lashing",
        "ekipman": "other",
        "izin": "other",
        "rapor": "other",
    }
    hizmet_tipi = HIZMET_MAP.get(sr.kategori, "other")

    is_emri_no = _generate_is_emri_no(db)
    w = WorkOrder(
        tenant_id=current_user.tenant_id,
        is_emri_no=is_emri_no,
        service_request_id=sr.id,
        vessel_call_id=vessel_call_id,
        container_id=sr.container_id,
        hizmet_tipi=hizmet_tipi,
        baslik=sr.baslik,
        aciklama=sr.aciklama,
        oncelik=sr.oncelik or "normal",
        tedarikci_id=sr.customer_id,
        planlanan_basla=sr.planlanan_tarih,
        notlar=f"Talep {sr.talep_no}'dan otomatik olusturuldu",
        durum="acildi",
        created_by_user_id=current_user.id,
    )
    db.add(w)

    # Talebi atandi durumuna geçir
    sr.durum = "atandi"
    sr.atanan_kullanici = current_user.kullanici_adi

    db.commit()
    db.refresh(w)
    return _serialize(w)
