"""
Quayt — Online Odeme (Sanal POS) API Routes — Faz 14b

Endpoints:
  POST /api/payments/initiate                3.sahis musteri portal'dan baslatir
  POST /api/payments/callback                Provider webhook (PUBLIC — auth yok)
  GET  /api/payments/{session_id}/status     Durum sorgu
  POST /api/payments/{id}/refund             Iade (admin)

Akis:
  1. Musteri talep aciyor (3.sahis, odeme_durumu='beklemede')
  2. Portal'da "Online Ode" -> POST /initiate
     -> redirect_url doner, kullanici 3D Secure'a gider
  3. Banka onaylar/redder, provider /callback'e POST atar
  4. Callback success -> ServiceRequest.odeme_durumu='onaylandi'
                         payment_status='success' + transaction_id
                         CFS otomatik acilir (Faz 11a hook)
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import require_admin, require_musteri
from app.models import ServiceRequest, Customer, User
from app.services.payment import get_provider, PaymentStatus
from app.services.cfs_auto import auto_create_cfs_for_request
from app.events import record_event
from app.utils.dt import now_utc


router = APIRouter(tags=["online-payment"])


# ---- Schemas ----

class PaymentInitiateRequest(BaseModel):
    service_request_id: int = Field(..., description="ServiceRequest.id")


class PaymentInitiateResponse(BaseModel):
    success: bool
    session_id: Optional[str] = None
    redirect_url: Optional[str] = None
    expires_at: Optional[str] = None
    error_message: Optional[str] = None


class MockCallbackRequest(BaseModel):
    """Mock provider 3D Secure simulation icin."""
    session: str
    outcome: str = Field(..., pattern="^(success|fail|cancelled)$")
    amount: float
    reference: Optional[str] = None
    masked_card: Optional[str] = "411111****1111"
    bank: Optional[str] = "MOCK_BANK"


# ---- Endpoints ----

@router.post("/api/payments/initiate", response_model=PaymentInitiateResponse)
def initiate_payment(
    payload: PaymentInitiateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """3.sahis musteri talebi icin sanal POS oturumu baslat.

    Returns:
        redirect_url — kullanici 3D Secure sayfasina gidecek
    """
    # ServiceRequest'i bul ve musteri sahipligi dogrula
    sr = db.query(ServiceRequest).filter(ServiceRequest.id == payload.service_request_id).first()
    if not sr:
        raise HTTPException(404, "Talep bulunamadi")

    # Sadece kendi talebim
    if current_user.customer_id and sr.customer_id != current_user.customer_id:
        raise HTTPException(403, "Bu talep size ait degil")

    if sr.odeme_durumu == "onaylandi":
        raise HTTPException(400, "Talep zaten odenmis")
    if sr.durum == "iptal":
        raise HTTPException(400, "Iptal edilmis talep odenemez")

    # Tutar — fiyat tahmininden veya manual hesap. Simdilik dummy tutar 100 TL
    # TODO: gercek tutari fiyat tahmin servisinden cek
    amount = sr.payment_amount or 100.0

    # Customer + iletisim
    customer = db.query(Customer).filter(Customer.id == sr.customer_id).first() \
        if sr.customer_id else None

    provider = get_provider()
    base_url = str(request.base_url).rstrip("/")
    callback_url = f"{base_url}/api/payments/callback"

    result = provider.initiate(
        amount=amount,
        currency="TRY",
        reference=sr.talep_no,
        customer_email=current_user.eposta,
        customer_phone=sr.iletisim_telefon,
        customer_name=customer.unvan if customer else current_user.kullanici_adi,
        callback_url=callback_url,
        description=f"Talep {sr.talep_no} - {sr.baslik}",
    )

    # ServiceRequest'e kaydet
    sr.payment_provider = result.provider
    sr.payment_session_id = result.provider_session_id
    sr.payment_status = "pending"
    sr.payment_amount = amount
    sr.payment_raw_response = result.raw_response
    db.commit()

    record_event(
        db, tip="payment.initiated",
        mesaj=(
            f"Talep {sr.talep_no} sanal POS baslatti — "
            f"{amount:.2f} TRY, provider={result.provider}"
        ),
        entity_tipi="service_request", entity_id=sr.id,
        kullanici=current_user.kullanici_adi,
        seviye="info" if result.success else "warning",
    )
    db.commit()

    if not result.success:
        return PaymentInitiateResponse(
            success=False,
            error_message=result.error_message or "Sanal POS baslatilamadi",
        )

    return PaymentInitiateResponse(
        success=True,
        session_id=result.provider_session_id,
        redirect_url=result.redirect_url,
        expires_at=result.expires_at.isoformat() if result.expires_at else None,
    )


@router.post("/api/payments/callback")
async def payment_callback(
    request: Request,
    db: Session = Depends(get_db),
):
    """Provider callback — banka odeme sonucunu bildirir.

    PUBLIC endpoint (auth yok). Production'da provider IP whitelist + imza
    dogrulamasi yapilmali (her provider'in kendi mekanizmasi).
    """
    # Body ve query/form parse
    payload = {}
    ctype = request.headers.get("content-type", "")
    try:
        if "application/json" in ctype:
            import json
            body = await request.body()
            if body:
                payload = json.loads(body)
        elif "application/x-www-form-urlencoded" in ctype or "multipart/form-data" in ctype:
            form = await request.form()
            payload = dict(form)
    except Exception:
        payload = {}

    # Query params merge
    for k, v in request.query_params.items():
        payload.setdefault(k, v)

    if not payload:
        raise HTTPException(400, "Bos callback")

    signature = request.headers.get("X-Provider-Signature")
    provider = get_provider()
    result = provider.handle_callback(payload, signature)

    # Session'a gore ServiceRequest'i bul
    if not result.provider_session_id:
        return {"received": True, "matched": False, "error": "no_session"}

    sr = (
        db.query(ServiceRequest)
        .filter(ServiceRequest.payment_session_id == result.provider_session_id)
        .first()
    )
    if not sr:
        return {"received": True, "matched": False, "session": result.provider_session_id}

    # Update
    sr.payment_status = result.status.value if result.status else "failed"
    sr.payment_transaction_id = result.transaction_id
    sr.payment_paid_at = result.paid_at
    sr.payment_card_masked = result.masked_card
    sr.payment_raw_response = result.raw_response

    auto_cfs = None

    if result.success and result.status == PaymentStatus.SUCCESS:
        # Talebin odeme_durumu'nu onayla -> CFS otomatik
        sr.odeme_durumu = "onaylandi"
        record_event(
            db, tip="payment.success",
            mesaj=(
                f"Talep {sr.talep_no} online odeme alindi — "
                f"{result.amount or sr.payment_amount} TRY, "
                f"TXN: {result.transaction_id or '—'}"
            ),
            entity_tipi="service_request", entity_id=sr.id,
            kullanici="system",
            seviye="success",
            detaylar={
                "amount": result.amount,
                "card": result.masked_card,
                "bank": result.bank,
                "txn": result.transaction_id,
            },
        )
        # CFS otomatik
        try:
            auto_cfs = auto_create_cfs_for_request(db, sr, created_by_user=None)
            if auto_cfs:
                record_event(
                    db, tip="cfs.auto_created",
                    mesaj=f"Talep {sr.talep_no} -> CFS {auto_cfs.talep_no} otomatik (online odeme)",
                    entity_tipi="cfs_request", entity_id=auto_cfs.id,
                    kullanici="system", seviye="info",
                )
        except Exception as e:
            record_event(
                db, tip="cfs.auto_failed",
                mesaj=f"Talep {sr.talep_no} CFS olusumu basarisiz: {e}",
                entity_tipi="service_request", entity_id=sr.id,
                kullanici="system", seviye="warning",
            )

        # Faz 14c — Notification: odeme basarili
        try:
            from app.services.notification import notify
            from app.models import Customer
            cust = db.query(Customer).filter(Customer.id == sr.customer_id).first() \
                if sr.customer_id else None
            notify(
                db=db,
                template="payment.success",
                context={
                    "musteri_unvan": cust.unvan if cust else "Musteri",
                    "talep_no": sr.talep_no,
                    "amount": result.amount or sr.payment_amount or 0,
                    "masked_card": result.masked_card or "—",
                    "transaction_id": result.transaction_id or "—",
                    "cfs_no": auto_cfs.talep_no if auto_cfs else "—",
                },
                email=sr.iletisim_eposta,
                phone=sr.iletisim_telefon,
            )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Odeme notification: {e}")
    else:
        record_event(
            db, tip="payment.failed",
            mesaj=(
                f"Talep {sr.talep_no} odeme basarisiz: "
                f"{result.error_message or result.status}"
            ),
            entity_tipi="service_request", entity_id=sr.id,
            kullanici="system",
            seviye="warning",
        )
        # Faz 14c — Notification: odeme basarisiz
        try:
            from app.services.notification import notify
            from app.models import Customer
            cust = db.query(Customer).filter(Customer.id == sr.customer_id).first() \
                if sr.customer_id else None
            notify(
                db=db,
                template="payment.failed",
                context={
                    "musteri_unvan": cust.unvan if cust else "Musteri",
                    "talep_no": sr.talep_no,
                    "error_message": result.error_message or "Banka reddetti",
                },
                email=sr.iletisim_eposta,
                phone=sr.iletisim_telefon,
            )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Odeme fail notification: {e}")

    db.commit()

    response = {
        "received": True,
        "matched": True,
        "talep_no": sr.talep_no,
        "payment_status": sr.payment_status,
        "odeme_durumu": sr.odeme_durumu,
    }
    if auto_cfs:
        response["cfs_talep_no"] = auto_cfs.talep_no
    return response


@router.get("/api/payments/{session_id}/status")
def payment_status(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Kullanicinin kendi odeme durumu sorgusu."""
    sr = (
        db.query(ServiceRequest)
        .filter(ServiceRequest.payment_session_id == session_id)
        .first()
    )
    if not sr:
        raise HTTPException(404, "Odeme oturumu bulunamadi")
    if current_user.customer_id and sr.customer_id != current_user.customer_id:
        raise HTTPException(403, "Bu oturum size ait degil")

    return {
        "talep_no": sr.talep_no,
        "session_id": sr.payment_session_id,
        "payment_status": sr.payment_status,
        "odeme_durumu": sr.odeme_durumu,
        "amount": sr.payment_amount,
        "paid_at": sr.payment_paid_at.isoformat() if sr.payment_paid_at else None,
        "transaction_id": sr.payment_transaction_id,
        "card": sr.payment_card_masked,
    }


# ============ Mock 3D Secure simulation page ============
# Sadece dev/staging — gercek production'da Iyzico/PayTR kendi sayfasini yukler


@router.get("/payment-3d-mock", response_class=HTMLResponse)
def payment_3d_mock(session: str, amount: float, ref: str = "", callback: str = ""):
    """Mock 3D Secure sayfasi — kullaniciya sahte kart girisi formu gosterir."""
    return f"""
<!DOCTYPE html>
<html lang="tr"><head>
    <meta charset="UTF-8">
    <title>Mock 3D Secure - Quayt</title>
    <style>
        body {{ font-family: sans-serif; background:#0A2540; color:white; padding:2rem; max-width:480px; margin:auto; }}
        .card {{ background:white; color:#0A2540; padding:1.5rem; border-radius:10px; }}
        h2 {{ margin-top:0; }}
        .info {{ background:#FEF3C7; color:#92400E; padding:0.7rem; border-radius:6px; margin:1rem 0; font-size:0.9rem; }}
        button {{ width:100%; padding:0.75rem; margin-top:0.5rem; border:none; border-radius:6px; font-size:1rem; cursor:pointer; }}
        .btn-success {{ background:#10B981; color:white; }}
        .btn-fail {{ background:#EF4444; color:white; }}
        .btn-cancel {{ background:#94A3B8; color:white; }}
    </style></head>
<body>
    <div class="card">
        <h2>🟡 Mock 3D Secure</h2>
        <p class="info">Bu sayfa <b>development/staging mock</b>. Gercek ortamda Iyzico/PayTR sayfasi gelir.</p>
        <p><b>Tutar:</b> {amount:.2f} TRY</p>
        <p><b>Referans:</b> {ref}</p>
        <p><b>Session:</b> <code style="font-size:0.78rem;">{session}</code></p>
        <p>Kart: 4111 1111 1111 1111 (mock)</p>
        <button class="btn-success" onclick="submitOutcome('success')">✓ Basarili Ode</button>
        <button class="btn-fail" onclick="submitOutcome('fail')">✗ Banka Reddet (test)</button>
        <button class="btn-cancel" onclick="submitOutcome('cancelled')">⊘ Vazgec</button>
    </div>
    <script>
        const session = "{session}";
        const amount = {amount};
        const ref = "{ref}";
        const callback = "{callback}";

        async function submitOutcome(outcome) {{
            const r = await fetch(callback || '/api/payments/callback', {{
                method: 'POST',
                headers: {{'Content-Type': 'application/json'}},
                body: JSON.stringify({{
                    session: session,
                    mock_outcome: outcome,
                    amount: amount,
                    reference: ref,
                    masked_card: '411111****1111',
                    bank: 'MOCK_BANK',
                }}),
            }});
            const data = await r.json();
            const msg = outcome === 'success'
                ? '✓ Odeme alindi. ' + (data.cfs_talep_no ? 'CFS: ' + data.cfs_talep_no : '')
                : (outcome === 'fail' ? '✗ Banka reddetti' : '⊘ Iptal edildi');
            alert(msg);
            // Portal'a geri yonlendir
            window.location.href = '/portal';
        }}
    </script>
</body></html>
    """
