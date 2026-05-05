"""
Quayt — El Terminali API (Faz 15a)

Puantor mobil sayfasi icin role-based filtreli liste.

Login olan puantorun puantor_tipi'ne gore:
  - 'gemi'      -> WorkOrder (rihtim) listesi
  - 'saha'      -> CfsRequest listesi
  - 'her_ikisi' -> ikisi de

Endpoints:
  GET /api/el-terminali/me  — kullaniciya ozel veriler
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from app.database import get_db
from app.auth import get_current_user, require_operator
from app.models import User, WorkOrder, CfsRequest, Customer


router = APIRouter(tags=["el-terminali"])


# ============ Sprint 16 — Puantör listeleme (operator+admin) ============
# Vardiya amiri (operator) atama yaparken kullanir. /api/admin/users sadece
# admin'e acik oldugu icin operator'lara hassas alanlar disinda dedicated
# endpoint gerekli.

@router.get("/api/users/puantorler")
def list_puantorler(
    tip: Optional[str] = Query(
        None,
        pattern="^(gemi|saha|her_ikisi)$",
        description="Filtre: gemi/saha/her_ikisi. Bos -> hepsi (puantor_tipi set olanlar).",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Puantör (puantor_tipi set) kullanicilarin listesi.

    Vardiya amiri WO/CFS atama yaparken kullanir. /admin/users'a alternatif
    (sadece puantörlü user'lar, hassas alan yok).

    tip:
      - 'gemi'      -> WO atamasi icin (gemi puantörü)
      - 'saha'      -> CFS atamasi icin (saha puantörü)
      - 'her_ikisi' -> ikisi de yapabilen puantör
      - None        -> tum puantörler (puantor_tipi set olanlar)

    NOT: 'gemi' istenirse, 'gemi' VE 'her_ikisi' tipindekiler doner
         (her_ikisi gemi yapabildigi icin). 'saha' icin de ayni mantik.
    """
    q = (
        db.query(User)
        .filter(User.tenant_id == current_user.tenant_id)
        .filter(User.aktif == True)  # noqa: E712
        .filter(User.puantor_tipi.isnot(None))
    )
    if tip == "gemi":
        q = q.filter(User.puantor_tipi.in_(("gemi", "her_ikisi")))
    elif tip == "saha":
        q = q.filter(User.puantor_tipi.in_(("saha", "her_ikisi")))
    elif tip == "her_ikisi":
        q = q.filter(User.puantor_tipi == "her_ikisi")
    # tip None -> tum puantörler

    rows = q.order_by(User.kullanici_adi).all()
    return [
        {
            "id": u.id,
            "kullanici_adi": u.kullanici_adi,
            "ad_soyad": u.ad_soyad,
            "puantor_tipi": u.puantor_tipi,
        }
        for u in rows
    ]


@router.get("/api/el-terminali/me")
def my_el_terminali(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kullanicinin puantor_tipi'ne gore atanan isleri dondur.

    Returns:
        {
          "puantor_tipi": "gemi" | "saha" | "her_ikisi" | None,
          "rihtim_isleri": [...]   # WO listesi (puantor_tipi gemi/her_ikisi ise)
          "saha_isleri":   [...]   # CFS listesi (puantor_tipi saha/her_ikisi ise)
          "kullanici_adi": "...",
          "ad_soyad": "...",
        }
    """
    tipi = current_user.puantor_tipi

    rihtim = []
    saha = []

    # Rihtim WO — puantor_tipi gemi veya her_ikisi olan kullanici icin
    if tipi in ("gemi", "her_ikisi"):
        wos = (
            db.query(WorkOrder)
            .filter(WorkOrder.atanan_user_id == current_user.id)
            .filter(WorkOrder.durum.in_(
                ("acildi", "atandi", "basladi", "duraklatildi", "tamamlandi")
            ))
            .order_by(desc(WorkOrder.oncelik), desc(WorkOrder.created_at))
            .limit(100)
            .all()
        )
        rihtim = [_serialize_wo(w) for w in wos]

    # Saha CFS — puantor_tipi saha veya her_ikisi
    if tipi in ("saha", "her_ikisi"):
        cfs_rows = (
            db.query(CfsRequest, Customer)
            .outerjoin(Customer, Customer.id == CfsRequest.customer_id)
            .filter(CfsRequest.atanan_user_id == current_user.id)
            .filter(CfsRequest.durum.in_(
                ("acik", "onaylandi", "operasyonda")
            ))
            .order_by(desc(CfsRequest.talep_tarihi))
            .limit(100)
            .all()
        )
        saha = [_serialize_cfs(c, cust) for c, cust in cfs_rows]

    # Sprint 16 Faz V — gemi puantoru icin atanan vessel_call (sefer) listesi
    # WO'lardaki vessel_call_id distinct + aktif inbound/outbound plani olanlar
    aktif_seferler = []
    if tipi in ("gemi", "her_ikisi"):
        from app.models import VesselCall, StowagePlan
        vc_ids = set()
        for w in (rihtim or []):
            if w.get("vessel_call_id"):
                vc_ids.add(w["vessel_call_id"])
        # Ayrica admin/operator tum aktif seferleri gorebilir
        if current_user.rol in ("admin", "operator") and not vc_ids:
            recent_calls = (
                db.query(VesselCall)
                .filter(VesselCall.tenant_id == current_user.tenant_id)
                .order_by(desc(VesselCall.id))
                .limit(20).all()
            )
            for c in recent_calls:
                vc_ids.add(c.id)
        for vcid in vc_ids:
            call = db.query(VesselCall).filter(VesselCall.id == vcid).first()
            if not call:
                continue
            in_plan = (
                db.query(StowagePlan)
                .filter(StowagePlan.vessel_call_id == vcid)
                .filter(StowagePlan.yon == "inbound")
                .filter(StowagePlan.aktif.is_(True))
                .order_by(desc(StowagePlan.surum))
                .first()
            )
            out_plan = (
                db.query(StowagePlan)
                .filter(StowagePlan.vessel_call_id == vcid)
                .filter(StowagePlan.yon == "outbound")
                .filter(StowagePlan.aktif.is_(True))
                .order_by(desc(StowagePlan.surum))
                .first()
            )
            aktif_seferler.append({
                "vessel_call_id": vcid,
                "sefer_no": call.sefer_no,
                "vessel_id": call.vessel_id,
                "durum": call.durum,
                "inbound_plan_id": in_plan.id if in_plan else None,
                "inbound_teyit": in_plan.teyit_edildi if in_plan else False,
                "outbound_plan_id": out_plan.id if out_plan else None,
                "outbound_teyit": out_plan.teyit_edildi if out_plan else False,
            })

    return {
        "puantor_tipi": tipi,
        "kullanici_adi": current_user.kullanici_adi,
        "ad_soyad": current_user.ad_soyad,
        "rihtim_isleri": rihtim,
        "saha_isleri": saha,
        "aktif_seferler": aktif_seferler,
    }


def _serialize_wo(w: WorkOrder) -> dict:
    return {
        "id": w.id,
        "is_emri_no": w.is_emri_no,
        "hizmet_tipi": w.hizmet_tipi,
        "baslik": w.baslik,
        "aciklama": w.aciklama,
        "oncelik": w.oncelik,
        "durum": w.durum,
        "vessel_call_id": w.vessel_call_id,
        "tedarikci_unvan": w.tedarikci_unvan,
        "planlanan_basla": w.planlanan_basla.isoformat() if w.planlanan_basla else None,
        "basladi_at": w.basladi_at.isoformat() if w.basladi_at else None,
        "duraklatildi_at": w.duraklatildi_at.isoformat() if w.duraklatildi_at else None,
        "tamamlandi_at": w.tamamlandi_at.isoformat() if w.tamamlandi_at else None,
        "duraklatma_sebebi": w.duraklatma_sebebi,
        "aktif_sure_saniye": w.aktif_sure_saniye or 0,
        "duraklamalar": w.duraklamalar,
        "miktar": w.miktar,
        "birim": w.birim,
        "tutar": w.tutar,
        "para_birimi": w.para_birimi,
        "saha_notlari": w.saha_notlari,
    }


def _serialize_cfs(c: CfsRequest, cust: Optional[Customer]) -> dict:
    return {
        "id": c.id,
        "talep_no": c.talep_no,
        "tip": c.tip,
        "durum": c.durum,
        "konteyner_no": c.konteyner_no,
        "acente": c.acente or (cust.unvan if cust else None),
        "yuk_aciklama": c.yuk_aciklama,
        "paket_sayisi": c.paket_sayisi,
        "toplam_agirlik_kg": c.toplam_agirlik_kg,
        "operasyon_tarihi": c.operasyon_tarihi.isoformat() if c.operasyon_tarihi else None,
        "tamamlanma_tarihi": c.tamamlanma_tarihi.isoformat() if c.tamamlanma_tarihi else None,
        "aciklama": c.aciklama,
    }
