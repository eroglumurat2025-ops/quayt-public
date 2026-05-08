"""
Quayt — Kantar Webhook Endpoints

Akis:
  Kantar yazilimi tartim sonucunu POST eder
   -> /api/scale/webhook?provider=X (PUBLIC, HMAC dogrulu)
   -> Provider parse eder -> ScaleReading
   -> WeighingRecord'a kaydedilir (otomatik tarti_no)
   -> 201 + tarti_no donulur

  Admin ekran:
   -> /api/admin/scale/providers (provider listesi)
   -> /api/admin/scale/recent (son tartimlar)
   -> /api/admin/scale/simulate-mock (test icin manuel mock tartim olustur)
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import User, WeighingRecord, Container
from app.services.scale import get_scale_provider
from app.services.scale.factory import list_providers
from app.services.scale.mock import MockScaleProvider


router = APIRouter(prefix="/api/scale", tags=["scale"])


# ============ Webhook (PUBLIC) ============


@router.post("/webhook")
async def scale_webhook(
    request: Request,
    provider: str = Query("mock", description="Provider key (mock, webhook, ...)"),
    db: Session = Depends(get_db),
):
    """Kantar yaziliminin POST edecegi endpoint.

    Akis:
      1. Provider sec (env veya query param)
      2. Imza dogrula (HMAC veya secret)
      3. Payload'i parse et -> ScaleReading
      4. WeighingRecord olustur
      5. Konteyner eslestir (varsa)
      6. 201 + tarti_no don
    """
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    # Headers (HMAC icin)
    headers = {k.lower(): v for k, v in request.headers.items()}

    # Provider sec
    p = get_scale_provider(provider)

    # Imza dogrulama
    if not p.verify_signature(payload, headers):
        raise HTTPException(status_code=401, detail="Invalid signature")

    # Parse
    try:
        reading = p.parse_webhook(payload, headers)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Parse hatasi: {e}")

    if not reading.brut_kg:
        raise HTTPException(status_code=400, detail="brut_kg zorunlu")
    if not reading.plaka:
        raise HTTPException(status_code=400, detail="plaka zorunlu")

    # Konteyner eslestir
    container = None
    if reading.konteyner_no:
        container = db.query(Container).filter(
            Container.konteyner_no == reading.konteyner_no
        ).first()

    # Tarti no uret
    yil = reading.tarih.year if reading.tarih else datetime.now(timezone.utc).year
    last = (
        db.query(WeighingRecord)
        .filter(WeighingRecord.tarti_no.like(f"TRT-{yil}-%"))
        .order_by(desc(WeighingRecord.id))
        .first()
    )
    seq = 1
    if last:
        try:
            seq = int(last.tarti_no.split("-")[-1]) + 1
        except Exception:
            pass
    tarti_no = f"TRT-{yil}-{seq:05d}"

    # Yon (default 'giris', plaka yoneye gore degisir — provider'a gore)
    yon = payload.get("yon", "giris")

    rec = WeighingRecord(
        tarti_no=tarti_no,
        container_id=container.id if container else None,
        konteyner_no=reading.konteyner_no,
        tir_plaka=reading.plaka,
        surucu_ad=payload.get("surucu_ad"),
        nakliye_firmasi=payload.get("nakliye_firmasi"),
        gross_kg=reading.brut_kg,
        dara_kg=reading.dara_kg or None,
        net_kg=reading.net_kg or (reading.brut_kg - (reading.dara_kg or 0)),
        yon=yon,
        yuk_tipi=payload.get("yuk_tipi"),
        kantar_no=reading.kantar_kod or "kantar1",
        aciklama=f"Webhook from {p.name}: operator={reading.operator or '-'}",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    return {
        "success": True,
        "weighing_id": rec.id,
        "tarti_no": rec.tarti_no,
        "provider": p.name,
        "container_matched": container is not None,
    }


# ============ Admin endpoint'leri ============


@router.get("/providers")
def get_providers(current_user: User = Depends(require_admin)):
    """Mevcut provider'lar (UI dropdown)."""
    import os
    return {
        "current": os.environ.get("SCALE_PROVIDER", "mock"),
        "available": list_providers(),
    }


@router.get("/recent")
def recent_weighings(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Son tartimlar (admin/operator goruntuleme)."""
    rows = (
        db.query(WeighingRecord)
        .order_by(desc(WeighingRecord.id))
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id, "tarti_no": r.tarti_no,
            "konteyner_no": r.konteyner_no, "tir_plaka": r.tir_plaka,
            "gross_kg": r.gross_kg, "dara_kg": r.dara_kg, "net_kg": r.net_kg,
            "yon": r.yon, "kantar_no": r.kantar_no,
            "tarih": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


class MockSimulate(BaseModel):
    plaka: Optional[str] = None
    konteyner_no: Optional[str] = None


@router.post("/simulate-mock")
def simulate_mock(
    payload: MockSimulate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Mock kantar — rastgele tartim olustur (dev/staging test)."""
    p = MockScaleProvider()
    reading = p.simulate_reading(plaka=payload.plaka, konteyner_no=payload.konteyner_no)

    # WeighingRecord'a kaydet
    yil = datetime.now(timezone.utc).year
    last = (
        db.query(WeighingRecord)
        .filter(WeighingRecord.tarti_no.like(f"TRT-{yil}-%"))
        .order_by(desc(WeighingRecord.id))
        .first()
    )
    seq = 1
    if last:
        try:
            seq = int(last.tarti_no.split("-")[-1]) + 1
        except Exception:
            pass

    container = None
    if reading.konteyner_no:
        container = db.query(Container).filter(
            Container.konteyner_no == reading.konteyner_no
        ).first()

    rec = WeighingRecord(
        tarti_no=f"TRT-{yil}-{seq:05d}",
        container_id=container.id if container else None,
        konteyner_no=reading.konteyner_no,
        tir_plaka=reading.plaka,
        gross_kg=reading.brut_kg,
        dara_kg=reading.dara_kg,
        net_kg=reading.net_kg,
        yon="giris",
        kantar_no=reading.kantar_kod or "MOCK",
        aciklama=f"Mock simulation by {current_user.kullanici_adi}",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    return {
        "simulated": True,
        "tarti_no": rec.tarti_no,
        "reading": {
            "plaka": reading.plaka, "konteyner_no": reading.konteyner_no,
            "brut_kg": reading.brut_kg, "dara_kg": reading.dara_kg, "net_kg": reading.net_kg,
        },
    }
