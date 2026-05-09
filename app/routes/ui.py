"""
Quayt - Web UI Routes
"""

from pathlib import Path
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.models import Customer, Calculation


BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

router = APIRouter(tags=["ui"])


# ============================================================
# LOGIN / LOGOUT
# ============================================================

@router.get("/landing", response_class=HTMLResponse)
def landing_page(request: Request):
    """Public marketing/landing — auth gerektirmez."""
    return templates.TemplateResponse(
        request=request, name="landing.html", context={},
    )


@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request):
    """Public about/marka — auth gerektirmez."""
    return templates.TemplateResponse(
        request=request, name="about.html", context={},
    )


@router.get("/demo", response_class=HTMLResponse)
def demo_request_page(request: Request):
    """Public demo isteme formu — auth gerektirmez."""
    return templates.TemplateResponse(
        request=request, name="demo_request.html", context={},
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    """Login formu — JS ile POST /api/auth/login'e gönderilir."""
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={},
    )


@router.get("/logout")
def logout_page(request: Request, db: Session = Depends(get_db)):
    """
    Cookie'yi sil + User.token_version'i artir (gercek revocation),
    /login'e yonlendir.
    """
    from fastapi.responses import RedirectResponse
    from app.auth import decode_token, COOKIE_NAME
    from app.models import User

    # token_version'i artir → tum eski tokenlar gecersiz olur
    token = request.cookies.get(COOKIE_NAME)
    if token:
        payload = decode_token(token)
        if payload:
            user = db.query(User).filter(User.id == payload["user_id"]).first()
            if user:
                user.token_version += 1
                db.commit()

    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
    )
    return response


# ============================================================
# DASHBOARD
# ============================================================

def _hub_stats(db: Session) -> dict:
    """Modul kartlarinda gosterilen kompakt sayaclari topla."""
    from app.models import (
        Service, Manifesto, Container, Payment, Invoice,
        YardBlock, ContainerSlotAssignment, GateEvent,
    )
    from sqlalchemy import func

    return {
        "customer_count": db.query(Customer).filter(Customer.aktif == True).count(),
        "calc_count": db.query(Calculation).count(),
        "draft_count": db.query(Calculation).filter(Calculation.durum == "taslak").count(),
        "finalized_count": db.query(Calculation).filter(Calculation.durum == "kesinlesmis").count(),
        "invoice_count": db.query(Invoice).count(),
        "invoice_pending_erp": db.query(Invoice).filter(Invoice.erp_durum == "beklemede").count(),
        "payment_today": db.query(Payment).filter(
            func.date(Payment.tahsilat_tarihi) == func.current_date(),
            Payment.durum == "tahsil_edildi",
        ).count(),
        "block_count": db.query(YardBlock).filter(YardBlock.aktif == True).count(),
        "yard_active_count": db.query(ContainerSlotAssignment).filter(
            ContainerSlotAssignment.gate_out_tarihi.is_(None),
        ).count(),
        "gate_today": db.query(GateEvent).filter(
            func.date(GateEvent.zaman) == func.current_date(),
        ).count(),
        "service_count": db.query(Service).filter(Service.aktif == True).count(),
        "manifest_count": db.query(Manifesto).count(),
        "container_count": db.query(Container).count(),
    }


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    """Ana sayfa — yetki bazli landing redirect.

    Login yapilmamis ziyaretci -> landing.html (public)
    Login yapilmis kullanici  -> rolu/yetkisi/puantor_tipi'ne gore yonlendirilir:
      - musteri          -> /portal
      - puantor (gemi/saha/her_ikisi) -> /el-terminali
      - menu_yetkileri liste -> listenin ilk sayfasi
      - admin/operator/muhasebe -> /dashboard
      - veznedar -> /vezne
      - default fallback -> /dashboard

    Hub (modul listesi) gorulmek istenirse: /hub
    """
    from app.auth import decode_token, COOKIE_NAME
    from app.models import User as UserModel
    from app.database import SessionLocal

    token = request.cookies.get(COOKIE_NAME)
    payload = decode_token(token) if token else None

    if not payload:
        # Ziyaretci -> landing
        return templates.TemplateResponse(
            request=request, name="landing.html", context={},
        )

    rol = payload.get("rol")

    # MASTER BYPASS (gecici): admin direkt dashboard'a (DB lookup'a takilmasin)
    _DISABLE_HOME_DB_LOOKUP = True
    if _DISABLE_HOME_DB_LOOKUP and rol == "admin":
        return RedirectResponse(url="/dashboard", status_code=302)

    # 1. Musteri direkt portal'a
    if rol == "musteri":
        return RedirectResponse(url="/portal", status_code=302)

    # 2. Puantor (puantor_tipi set) -> el terminali
    # 3. Menu yetkileri varsa -> ilk yetkili sayfa
    # User'i DB'den cek (puantor_tipi + menu_yetkileri icin)
    from app.tenant_context import current_tenant_id
    tok = current_tenant_id.set(payload["tenant_id"])
    try:
        with SessionLocal() as _db:
            user = _db.query(UserModel).filter(UserModel.id == payload["user_id"]).first()

        if user:
            # Puantor varsa el terminaline
            if user.puantor_tipi in ("gemi", "saha", "her_ikisi"):
                return RedirectResponse(url="/el-terminali", status_code=302)

            # Menu yetkileri varsa ilk yetkili sayfaya
            if user.menu_yetkileri and isinstance(user.menu_yetkileri, list) and user.menu_yetkileri:
                first = user.menu_yetkileri[0]
                if isinstance(first, str) and first.startswith("/"):
                    return RedirectResponse(url=first, status_code=302)

        # 4. Rol bazli default
        if rol == "veznedar":
            return RedirectResponse(url="/vezne", status_code=302)
        # admin/operator/muhasebe ve diger her sey -> dashboard
        return RedirectResponse(url="/dashboard", status_code=302)
    finally:
        current_tenant_id.reset(tok)


@router.get("/hub", response_class=HTMLResponse)
def hub_page(request: Request, db: Session = Depends(get_db)):
    """Modul menusu (eski / davranisi).

    Kullanici tum modulleri gormek isterse /hub ile erisir. Default landing
    artik rolune ozel sayfaya yonlendiriliyor (Sprint 16 — yetki bazli).
    """
    from app.auth import decode_token, COOKIE_NAME
    from app.tenant_context import current_tenant_id

    token = request.cookies.get(COOKIE_NAME)
    payload = decode_token(token) if token else None
    if not payload:
        return RedirectResponse(url="/login", status_code=302)
    if payload.get("rol") == "musteri":
        return RedirectResponse(url="/portal", status_code=302)

    tok = current_tenant_id.set(payload["tenant_id"])
    try:
        return templates.TemplateResponse(
            request=request,
            name="hub.html",
            context={"stats": _hub_stats(db)},
        )
    finally:
        current_tenant_id.reset(tok)


@router.get("/bi", response_class=HTMLResponse)
def bi_page(request: Request):
    """BI Dashboard — Chart.js zaman serileri + heatmap + pie."""
    return templates.TemplateResponse(
        request=request, name="bi.html", context={},
    )


@router.get("/wallboard", response_class=HTMLResponse)
def wallboard(request: Request):
    """Wallboard — buyuk monitor / tam ekran operasyon panosu."""
    return templates.TemplateResponse(
        request=request, name="wallboard.html", context={},
    )


@router.get("/guvenlik", response_class=HTMLResponse)
def guvenlik_page(request: Request):
    """Kullanici guvenlik sayfasi — 2FA setup, parola degistir vs."""
    return templates.TemplateResponse(
        request=request, name="guvenlik.html", context={},
    )


@router.get("/el-terminali", response_class=HTMLResponse)
def el_terminali_page(request: Request):
    """Birlestirilmis puantor el terminali (Faz 15a).

    Login olan kullanicinin puantor_tipi'ne gore:
      - 'gemi'      -> rihtim WO listesi
      - 'saha'      -> CFS listesi
      - 'her_ikisi' -> sekmeli (Gemi / Saha)
    """
    return templates.TemplateResponse(
        request=request, name="el_terminali.html", context={},
    )


@router.get("/saha", response_class=HTMLResponse)
def saha_redirect(request: Request):
    """Faz 15a — eski /saha URL'i /el-terminali'ye yonlendirir."""
    return RedirectResponse(url="/el-terminali", status_code=301)


@router.get("/puantor-saha", response_class=HTMLResponse)
def puantor_saha_redirect(request: Request):
    """Faz 15a — eski /puantor-saha URL'i /el-terminali'ye yonlendirir."""
    return RedirectResponse(url="/el-terminali", status_code=301)


@router.get("/work-orders", response_class=HTMLResponse)
def work_orders_page(request: Request):
    """Is emirleri merkezi listesi (vardiya amiri / operasyon)."""
    return templates.TemplateResponse(
        request=request, name="work_orders.html", context={},
    )


@router.get("/ai", response_class=HTMLResponse)
def ai_hub(request: Request):
    """AI hub — adapter durumu + AIS + Predictive + OCR test."""
    return templates.TemplateResponse(
        request=request, name="ai_hub.html", context={},
    )


@router.get("/ai/copilot", response_class=HTMLResponse)
def ai_copilot_page(request: Request):
    """LLM Co-Pilot chat sayfası."""
    return templates.TemplateResponse(
        request=request, name="ai_copilot.html", context={},
    )


@router.get("/integrations", response_class=HTMLResponse)
def integrations_page(request: Request):
    """Entegrasyonlar hub — Baplie EDI, gümrük, vinç, demo veri."""
    return templates.TemplateResponse(
        request=request, name="integrations.html", context={},
    )


@router.get("/reports", response_class=HTMLResponse)
def reports_hub(request: Request):
    """Raporlar hub — kategorize rapor listesi."""
    return templates.TemplateResponse(
        request=request, name="reports_hub.html", context={},
    )


@router.get("/admin/kullanicilar", response_class=HTMLResponse)
def admin_users_page(request: Request):
    """Admin Kullanici Yonetimi — kullanici listesi + ekle/duzenle/sil."""
    return templates.TemplateResponse(
        request=request, name="admin_users.html", context={},
    )


@router.get("/sorgu", response_class=HTMLResponse)
def public_track_page(request: Request):
    """Public konteyner / BL sorgu sayfasi (login gerekmez)."""
    return templates.TemplateResponse(
        request=request, name="track.html", context={},
    )


@router.get("/talep", response_class=HTMLResponse)
def public_request_page(request: Request):
    """Public hizmet talebi sayfasi (login gerekmez, 3.sahis musteri formu)."""
    return templates.TemplateResponse(
        request=request, name="public_request.html", context={},
    )


@router.get("/admin/demir-alanlari", response_class=HTMLResponse)
def admin_anchor_zones_page(request: Request):
    """Admin: demir alani polygon yonetimi (AIS tracker bunlari kullanir)."""
    return templates.TemplateResponse(
        request=request, name="admin_anchor_zones.html", context={},
    )


@router.get("/cari", response_class=HTMLResponse)
def cari_page(request: Request):
    """Cari hesaplar — acente onaylanmis ama tahsil edilmemis tahakkuklar.
    Finans/Vezne ekibi takip eder."""
    return templates.TemplateResponse(
        request=request, name="cari.html", context={},
    )


@router.get("/reports/{report_key}", response_class=HTMLResponse)
def report_view(report_key: str, request: Request):
    """Tek rapor sayfasi — filter + dinamik tablo + Excel/CSV export."""
    return templates.TemplateResponse(
        request=request, name="report_view.html",
        context={"report_key": report_key},
    )


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    """
    Dashboard — istatistikler + recent activity.
    Sonra detayli widget'larla zenginlestirilecek.
    """
    customer_count = db.query(Customer).filter(Customer.aktif == True).count()
    calc_count = db.query(Calculation).count()
    draft_count = db.query(Calculation).filter(Calculation.durum == "taslak").count()
    finalized = db.query(Calculation).filter(Calculation.durum == "kesinlesmis").all()
    total_revenue_usd = sum(c.genel_toplam_usd for c in finalized)

    recent = db.query(Calculation).order_by(desc(Calculation.created_at)).limit(10).all()
    recent_calcs = []
    for c in recent:
        recent_calcs.append({
            "id": c.id,
            "ref_no": c.ref_no,
            "customer_unvan": c.customer.unvan if c.customer else None,
            "gemi_adi": c.gemi_adi,
            "durum": c.durum,
            "genel_toplam_usd": c.genel_toplam_usd,
            "created_at": c.created_at,
        })

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "stats": {
                "customer_count": customer_count,
                "calc_count": calc_count,
                "draft_count": draft_count,
                "total_revenue": total_revenue_usd,
            },
            "recent_calcs": recent_calcs,
        }
    )


# ============================================================
# CUSTOMERS
# ============================================================

@router.get("/customers", response_class=HTMLResponse)
def customers_list(request: Request, db: Session = Depends(get_db)):
    customers = db.query(Customer).order_by(Customer.unvan).all()
    return templates.TemplateResponse(
        request=request,
        name="customers.html",
        context={"customers": customers}
    )


@router.get("/customers/{customer_id}", response_class=HTMLResponse)
def customer_detail(customer_id: int, request: Request, db: Session = Depends(get_db)):
    from app.models import CustomerTariff, Service

    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        return HTMLResponse("<h1>Musteri bulunamadi</h1>", status_code=404)

    # Active and cancelled tariffs separately
    active_tariffs = db.query(CustomerTariff).filter(
        CustomerTariff.customer_id == customer_id,
        CustomerTariff.iptal_tarihi.is_(None),
    ).order_by(CustomerTariff.created_at.desc()).all()

    cancelled_tariffs = db.query(CustomerTariff).filter(
        CustomerTariff.customer_id == customer_id,
        CustomerTariff.iptal_tarihi.isnot(None),
    ).order_by(CustomerTariff.iptal_tarihi.desc()).all()

    # All services for the dropdown when adding a new tariff.
    # Kategoriye gore gruplanir, kategori icinde hizmet adina gore siralanir.
    services = (
        db.query(Service)
        .filter(Service.aktif == True)
        .order_by(Service.category_id, Service.hizmet_adi)
        .all()
    )
    services_data = [
        {
            "hizmet_kodu": s.hizmet_kodu,
            "hizmet_adi": s.hizmet_adi,
            "kategori_kod": s.category.kod if s.category else "DIGER",
            "kategori_ad": s.category.ad if s.category else "Diğer",
        }
        for s in services
    ]

    return templates.TemplateResponse(
        request=request,
        name="customer_detail.html",
        context={
            "customer": customer,
            "active_tariffs": active_tariffs,
            "cancelled_tariffs": cancelled_tariffs,
            "services": services_data,
        }
    )


# ============================================================
# CALCULATIONS
# ============================================================

@router.get("/calculations", response_class=HTMLResponse)
def calculations_list(request: Request, db: Session = Depends(get_db)):
    calcs = db.query(Calculation).order_by(desc(Calculation.created_at)).all()
    
    calc_list = []
    for c in calcs:
        calc_list.append({
            "id": c.id,
            "ref_no": c.ref_no,
            "customer_unvan": c.customer.unvan if c.customer else None,
            "gemi_adi": c.gemi_adi,
            "durum": c.durum,
            "genel_toplam_usd": c.genel_toplam_usd,
            "created_at": c.created_at,
        })
    
    return templates.TemplateResponse(
        request=request,
        name="calculations.html",
        context={"calculations": calc_list}
    )


# IMPORTANT: /new MUST come BEFORE /{calc_id} otherwise FastAPI matches "new" as an int
@router.get("/calculations/new", response_class=HTMLResponse)
def calculation_new_form(request: Request, db: Session = Depends(get_db)):
    customers = db.query(Customer).filter(Customer.aktif == True).order_by(Customer.unvan).all()
    return templates.TemplateResponse(
        request=request,
        name="calculation_new.html",
        context={"customers": customers}
    )


@router.get("/calculations/{calc_id}", response_class=HTMLResponse)
def calculation_detail(calc_id: int, request: Request, db: Session = Depends(get_db)):
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        return HTMLResponse("<h1>Hesap bulunamadi</h1>", status_code=404)
    
    calc_view = {
        "id": calc.id,
        "ref_no": calc.ref_no,
        "customer_id": calc.customer_id,
        "customer_unvan": calc.customer.unvan if calc.customer else None,
        "gemi_adi": calc.gemi_adi,
        "sefer_no": calc.sefer_no,
        "durum": calc.durum,
        "kdv_pct": calc.kdv_pct,
        "kur_usd_tl": calc.kur_usd_tl,
        "toplam_usd": calc.toplam_usd,
        "kdv_usd": calc.kdv_usd,
        "genel_toplam_usd": calc.genel_toplam_usd,
        "genel_toplam_tl": calc.genel_toplam_tl,
        "aciklama": calc.aciklama,
        "kalemler": calc.items,
    }
    
    return templates.TemplateResponse(
        request=request,
        name="calculation_detail.html",
        context={"calc": calc_view}
    )


# ============================================================
# TARIFF
# ============================================================

@router.get("/tariff", response_class=HTMLResponse)
def tariff_page(request: Request):
    """
    Legacy tariff sayfasi kaldirildi (Sprint korelaayonu).
    Modern sistemde hizmet katalogunda yil bazli tarifeler /services'te.
    """
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/services", status_code=302)


# ============================================================
# VESSEL CALLS (Sefer / Port Call)
# ============================================================

@router.get("/vessel-calls", response_class=HTMLResponse)
def vessel_calls_page(request: Request, db: Session = Depends(get_db)):
    """Sefer (vessel call) liste + Gantt sayfasi — admin/operator goruntusu."""
    return templates.TemplateResponse(
        request=request, name="vessel_calls.html", context={},
    )


@router.get("/vessel-calls/{call_id}", response_class=HTMLResponse)
def vessel_call_detail_page(call_id: int, request: Request, db: Session = Depends(get_db)):
    """Tek bir sefer detayi — sekmeli (genel, manifest, NOR/SOF, events, yanasmalar)."""
    from app.models import VesselCall
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        return HTMLResponse("<h1>Sefer bulunamadi</h1>", status_code=404)
    return templates.TemplateResponse(
        request=request, name="vessel_call_detail.html",
        context={"call_id": call_id},
    )


@router.get("/vessel-calls/{call_id}/discharge", response_class=HTMLResponse)
def saha_discharge_page(call_id: int, request: Request, db: Session = Depends(get_db)):
    """Saha tahliye ekrani — mobil/el terminali."""
    from app.models import VesselCall, Vessel
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        return HTMLResponse("<h1>Sefer bulunamadi</h1>", status_code=404)
    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    return templates.TemplateResponse(
        request=request, name="saha_discharge.html",
        context={
            "call": {
                "id": call.id,
                "sefer_no": call.sefer_no,
                "vessel_name": vessel.name if vessel else None,
                "vessel_imo": vessel.imo if vessel else None,
            }
        },
    )


@router.get("/vessel-calls/{call_id}/load", response_class=HTMLResponse)
def saha_load_page(call_id: int, request: Request, db: Session = Depends(get_db)):
    """Saha yukleme ekrani — mobil/el terminali."""
    from app.models import VesselCall, Vessel
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        return HTMLResponse("<h1>Sefer bulunamadi</h1>", status_code=404)
    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    return templates.TemplateResponse(
        request=request, name="saha_load.html",
        context={
            "call": {
                "id": call.id,
                "sefer_no": call.sefer_no,
                "vessel_name": vessel.name if vessel else None,
                "vessel_imo": vessel.imo if vessel else None,
            }
        },
    )


# ============================================================
# VESSELS
# ============================================================

@router.get("/vessels", response_class=HTMLResponse)
def vessels_page(request: Request, db: Session = Depends(get_db)):
    """Gemiler sayfasi — sadece aktif subscription'i olan vessel'leri gosterir.

    Acente bildirimi olmayan vessel master kayitlari (ornegin AIS akisindan
    tesadufen gelen veya silinmis subscription'larin sahibi) listede yer almaz.
    Bu sayede liste suresiz buyumez.
    """
    from app.models import Vessel, VesselSubscription, VesselPosition
    from app.services.region import coarse_region
    from sqlalchemy import func

    # Aktif subscription'i olan vessel id'leri
    active_vessel_ids_subq = (
        db.query(VesselSubscription.vessel_id)
        .filter(VesselSubscription.is_active.is_(True))
        .distinct()
        .subquery()
    )

    vessels = (
        db.query(Vessel)
        .filter(Vessel.id.in_(db.query(active_vessel_ids_subq.c.vessel_id)))
        .order_by(Vessel.name)
        .all()
    )

    # Her vessel icin: son pozisyon + subscriber count
    enriched = []
    for v in vessels:
        last_pos = (
            db.query(VesselPosition)
            .filter(VesselPosition.vessel_id == v.id)
            .order_by(VesselPosition.timestamp.desc())
            .first()
        )
        sub_count = (
            db.query(func.count(VesselSubscription.id))
            .filter(
                VesselSubscription.vessel_id == v.id,
                VesselSubscription.is_active.is_(True),
            )
            .scalar()
        ) or 0

        if last_pos:
            region = coarse_region(last_pos.latitude, last_pos.longitude)
            distance_nm = last_pos.distance_to_port_nm
            zone = last_pos.zone or ""
            last_seen = last_pos.timestamp
        else:
            region = "—"
            distance_nm = None
            zone = ""
            last_seen = None

        enriched.append({
            "id": v.id,
            "imo": v.imo,
            "mmsi": v.mmsi,
            "name": v.name,
            "region": region,
            "distance_nm": distance_nm,
            "zone": zone,
            "last_seen": last_seen,
            "subscriber_count": sub_count,
        })

    return templates.TemplateResponse(
        request=request,
        name="vessels.html",
        context={"vessels": enriched}
    )
# ============================================================
# MANIFESTS
# ============================================================

@router.get("/manifests", response_class=HTMLResponse)
def manifests_list(request: Request, db: Session = Depends(get_db)):
    from app.models import Manifesto
    
    manifests = db.query(Manifesto).order_by(desc(Manifesto.created_at)).all()
    
    total_bls = sum(m.toplam_bl for m in manifests)
    total_containers = sum(m.toplam_konteyner for m in manifests)
    success_count = sum(1 for m in manifests if m.parse_status == 'success')
    
    return templates.TemplateResponse(
        request=request,
        name="manifests.html",
        context={
            "manifests": manifests,
            "total_bls": total_bls,
            "total_containers": total_containers,
            "success_count": success_count,
        }
    )


@router.get("/manifests/upload", response_class=HTMLResponse)
def manifest_upload_form(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="manifest_upload.html",
        context={}
    )
@router.get("/manifests/{manifest_id}", response_class=HTMLResponse)
def manifest_detail(manifest_id: int, request: Request, db: Session = Depends(get_db)):
    from app.models import Manifesto
    
    m = db.query(Manifesto).filter(Manifesto.id == manifest_id).first()
    if not m:
        return HTMLResponse("<h1>Manifesto bulunamadi</h1>", status_code=404)
    
    # BL'leri konteyner sayisiyla getir
    bls_data = []
    for bl in m.bls:
        bls_data.append({
            "id": bl.id,
            "bl_no": bl.bl_no,
            "shipper": bl.shipper,
            "consignee": bl.consignee,
            "pol": bl.pol,
            "pod": bl.pod,
            "konteyner_sayisi": len(bl.containers),
        })
    
    # Tum konteynerleri getir (bl_no ile)
    containers_data = []
    for c in m.containers:
        bl_no = None
        if c.bl_id:
            for bl in m.bls:
                if bl.id == c.bl_id:
                    bl_no = bl.bl_no
                    break
        containers_data.append({
            "id": c.id,
            "konteyner_no": c.konteyner_no,
            "tip": c.tip,
            "sinif": c.sinif,
            "durum": c.durum,
            "bl_no": bl_no,
            "net_agirlik_kg": c.net_agirlik_kg,
            "muhur_no": c.muhur_no,
            "cargo_description": c.cargo_description,
        })
    
    return templates.TemplateResponse(
        request=request,
        name="manifest_detail.html",
        context={
            "m": m,
            "bls": bls_data,
            "containers": containers_data,
        }
    )
@router.get("/containers", response_class=HTMLResponse)
def containers_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="containers.html",
        context={}
    )
@router.get("/containers/{container_id}", response_class=HTMLResponse)
def container_detail(container_id: int, request: Request, db: Session = Depends(get_db)):
    from app.models import Container
    
    c = db.query(Container).filter(Container.id == container_id).first()
    if not c:
        return HTMLResponse("<h1>Konteyner bulunamadi</h1>", status_code=404)
    
    c_view = {
        "id": c.id,
        "konteyner_no": c.konteyner_no,
        "iso_kod": c.iso_kod,
        "tip": c.tip,
        "sinif": c.sinif,
        "durum": c.durum,
        "rejim": c.rejim,
        "net_agirlik_kg": c.net_agirlik_kg,
        "darak_agirlik_kg": c.darak_agirlik_kg,
        "mhlo_kg": c.mhlo_kg,
        "muhur_no": c.muhur_no,
        "muhur2_no": c.muhur2_no,
        "cargo_description": c.cargo_description,
        "imco_class": c.imco_class,
        "un_no": c.un_no,
        "pol": c.pol,
        "pod": c.pod,
        "aciklama": c.aciklama,
        "events_count": len(c.events) if c.events else 0,
        "bl": {
            "id": c.bl.id,
            "bl_no": c.bl.bl_no,
            "shipper": c.bl.shipper,
            "consignee": c.bl.consignee,
            "notify_party": c.bl.notify_party,
            "pol": c.bl.pol,
            "pod": c.bl.pod,
            "acente": c.bl.acente,
        } if c.bl else None,
        "manifesto": {
            "id": c.manifesto.id,
            "manifesto_no": c.manifesto.manifesto_no,
            "gemi_adi": c.manifesto.gemi_adi,
            "sefer_no": c.manifesto.sefer_no,
            "acente": c.manifesto.acente,
            "dosya_adi": c.manifesto.dosya_adi,
        } if c.manifesto else None,
    }
    
    return templates.TemplateResponse(
        request=request,
        name="container_detail.html",
        context={"c": c_view}
    )
@router.get("/services", response_class=HTMLResponse)
def services_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="services.html",
        context={}
    )


# ============================================================
# YARD (Saha Yonetimi - Faz 2B.1)
# ============================================================

@router.get("/yard", response_class=HTMLResponse)
def yard_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="yard.html",
        context={}
    )


@router.get("/yard/raporlar", response_class=HTMLResponse)
def yard_reports_page(request: Request):
    """Eski yard raporlari sayfasi — yeni rapor merkezine yonlendirir."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/reports/yard-doluluk", status_code=302)


# ============================================================
# GATE (Kapi Operasyonu - Faz 2B.2)
# ============================================================

@router.get("/gate", response_class=HTMLResponse)
def gate_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="gate.html",
        context={}
    )


# ============================================================
# BERTH (Iskele/Rihtim - Faz 2B.3)
# ============================================================

@router.get("/berth", response_class=HTMLResponse)
def berth_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="berth.html",
        context={}
    )


# ============================================================
# EQUIPMENT + TARTIM (Faz 2B.4)
# ============================================================

@router.get("/equipment", response_class=HTMLResponse)
def equipment_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="equipment.html",
        context={}
    )


@router.get("/tartim", response_class=HTMLResponse)
def tartim_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="tartim.html",
        context={}
    )


# ============================================================
# CUSTOMER PORTAL (Faz 2B.5)
# ============================================================

# ============================================================
# Faz 2C — Operasyon Genisleme UI'lari (kompakt liste sayfalari)
# ============================================================

@router.get("/arrival", response_class=HTMLResponse)
def arrival_page(request: Request):
    return templates.TemplateResponse(request=request, name="arrival.html", context={})


@router.get("/cfs", response_class=HTMLResponse)
def cfs_page(request: Request):
    return templates.TemplateResponse(request=request, name="cfs.html", context={})


@router.get("/liquid", response_class=HTMLResponse)
def liquid_page(request: Request):
    return templates.TemplateResponse(request=request, name="liquid.html", context={})


@router.get("/talepler", response_class=HTMLResponse)
def talepler_page(request: Request):
    return templates.TemplateResponse(request=request, name="talepler.html", context={})


@router.get("/puantor", response_class=HTMLResponse)
def puantor_page_legacy(request: Request):
    """Legacy URL — Sprint 16 Faz V'de /vardiya-yonetimi'ne tasindi."""
    return RedirectResponse(url="/vardiya-yonetimi", status_code=301)


@router.get("/vardiya-yonetimi", response_class=HTMLResponse)
def vardiya_yonetimi_page(request: Request):
    """Vardiya Yonetimi (eski Puantor sayfasi).

    Sprint 16 Faz V — atama/yonetim merkezi:
      - Puantor atamalari (CFS + WO)
      - Makine atamalari
      - El terminali atamalari
      - Tespit kayitlari
    """
    return templates.TemplateResponse(request=request, name="puantor.html", context={})


# Faz 19 — PWA service worker (root scope icin /sw.js'ten serve)
@router.get("/sw.js")
def service_worker():
    """Service worker — root scope icin / yolundan serve edilir."""
    from fastapi.responses import FileResponse
    import os
    sw_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "static", "sw.js",
    )
    return FileResponse(
        sw_path,
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-cache, must-revalidate",
            "Service-Worker-Allowed": "/",
        },
    )


@router.get("/offline", response_class=HTMLResponse)
def offline_page(request: Request):
    """PWA offline fallback sayfasi."""
    return templates.TemplateResponse(request=request, name="offline.html", context={})


# Faz 16 — Kontrollu Deploy
@router.get("/admin/system-update", response_class=HTMLResponse)
def admin_system_update_page(request: Request):
    """Admin: bekleyen sistem guncellemesi + apply UI."""
    return templates.TemplateResponse(
        request=request, name="admin_system_update.html", context={},
    )


@router.get("/raporlar/sektor", response_class=HTMLResponse)
def sector_reports_page(request: Request):
    """Faz 22 — Sektor raporlari UI."""
    return templates.TemplateResponse(
        request=request, name="sector_reports.html", context={},
    )


@router.get("/admin/saas", response_class=HTMLResponse)
def admin_saas_page(request: Request):
    """Faz 21 — SaaS plan + onboarding + white-label UI."""
    return templates.TemplateResponse(
        request=request, name="saas_admin.html", context={},
    )


@router.get("/admin/outbox", response_class=HTMLResponse)
def admin_outbox_page(request: Request):
    """Faz 18 — EDI/ERP Outbox liste UI."""
    return templates.TemplateResponse(
        request=request, name="admin_outbox.html", context={},
    )


@router.get("/admin/compliance", response_class=HTMLResponse)
def admin_compliance_page(request: Request):
    """Faz 17 — KVKK + ISO 27001 + ISPS admin UI."""
    return templates.TemplateResponse(
        request=request, name="admin_compliance.html", context={},
    )


@router.get("/ai-dashboard", response_class=HTMLResponse)
def ai_dashboard_page(request: Request):
    """Faz 20 — AI Operasyon Panosu (ETA/yard/crane/anomaly/churn)."""
    return templates.TemplateResponse(
        request=request, name="ai_dashboard.html", context={},
    )


@router.get("/depolar", response_class=HTMLResponse)
def warehouses_page(request: Request):
    """Kapali depo yonetim sayfasi."""
    return templates.TemplateResponse(
        request=request, name="warehouses.html", context={},
    )


@router.get("/el-terminali-v2", response_class=HTMLResponse)
def el_terminali_v2_page(request: Request):
    """Faz 23 prep — PWA + barkod + offline el terminali prototipi."""
    return templates.TemplateResponse(
        request=request, name="el_terminali_v2.html", context={},
    )


@router.get("/yardim", response_class=HTMLResponse)
def yardim_page(request: Request):
    """Kullanici yardim ve kilavuz sayfasi (in-app dokumantasyon)."""
    return templates.TemplateResponse(
        request=request, name="yardim.html", context={},
    )


@router.get("/pricing", response_class=HTMLResponse)
def pricing_page(request: Request):
    """Public — Plan & fiyatlandirma sayfasi."""
    return templates.TemplateResponse(
        request=request, name="pricing.html", context={},
    )


@router.get("/maintenance", response_class=HTMLResponse)
def maintenance_page(request: Request):
    """Bakim modu sayfasi — kullanici bunu gorur (otomatik redirect ile)."""
    from app.services.maintenance import get_maintenance_info
    info = get_maintenance_info() or {}
    return templates.TemplateResponse(
        request=request, name="maintenance.html",
        context={
            "reason": info.get("reason", "Sistem guncellemesi yapiliyor"),
            "eta_seconds": int(info.get("remaining_seconds", info.get("eta_seconds", 30))),
        },
    )


# Sprint 16 Faz IV — Konteyner sorgu + raporlar
@router.get("/konteyner-sorgu", response_class=HTMLResponse)
def konteyner_sorgu_page(request: Request):
    return templates.TemplateResponse(request=request, name="konteyner_sorgu.html", context={})


@router.get("/raporlar", response_class=HTMLResponse)
def raporlar_page(request: Request):
    return templates.TemplateResponse(request=request, name="raporlar.html", context={})


# Sprint 16 Faz V — Tarife > Acente Faturalandırma (sefer detayından taşındı)
@router.get("/tarife/acente-fatura", response_class=HTMLResponse)
def acente_fatura_page(request: Request):
    return templates.TemplateResponse(request=request, name="acente_fatura.html", context={})


@router.get("/2fa-setup", response_class=HTMLResponse)
def two_fa_setup_page(request: Request, db: Session = Depends(get_db)):
    """2FA zorunlu kurulum wizard sayfasi.

    Kullanici totp_enabled=False ise auth middleware bu sayfaya redirect eder.
    Kurulum tamamlanana kadar baska sayfaya erisemez.
    """
    from app.auth import get_current_user_optional
    user = get_current_user_optional(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    if user.totp_enabled:
        # Zaten kurulu — ana sayfaya yonlendir
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="2fa_setup_required.html",
        context={"kullanici": user.kullanici_adi, "rol": user.rol},
    )


@router.get("/admin/anonim-aktivite", response_class=HTMLResponse)
def anonim_aktivite_page(request: Request, db: Session = Depends(get_db)):
    """Admin — Anonim ziyaret detaylarini incele (guvenlik denetimi)."""
    from app.auth import get_current_user_optional
    user = get_current_user_optional(request, db)
    if not user or user.rol != "admin":
        return HTMLResponse(
            "<h1>Yetki yok</h1><p>Sadece admin gorebilir.</p>",
            status_code=403,
        )
    return templates.TemplateResponse(
        request=request,
        name="admin_anonim_aktivite.html",
        context={},
    )


@router.get("/demir-yolu", response_class=HTMLResponse)
def rail_gate_page(request: Request, db: Session = Depends(get_db)):
    """Demir Yolu Giris/Cikis — vagon odakli gate operasyonu."""
    from app.auth import get_current_user_optional
    user = get_current_user_optional(request, db)
    if not user or user.rol not in ("admin", "operator", "musteri"):
        return HTMLResponse(
            "<h1>Yetki yok</h1><p>Demir yolu sayfasi sadece operator/admin icin.</p>",
            status_code=403,
        )
    return templates.TemplateResponse(
        request=request,
        name="rail_gate.html",
        context={},
    )


@router.get("/portal", response_class=HTMLResponse)
def portal_page(request: Request, db: Session = Depends(get_db)):
    from app.auth import get_current_user_optional
    user = get_current_user_optional(request, db)
    if not user or user.rol not in ("musteri", "admin"):
        return HTMLResponse(
            "<h1>Yetki yok</h1><p>Bu portal sadece musteri kullanicilarinindir.</p>"
            "<p><a href='/'>Ana Menü</a></p>",
            status_code=403,
        )

    # Admin icin: musteri secimi yapilmamissa secim sayfasi goster.
    # Onceden 'rastgele ilk musteri' goruluyordu, bu guvenlik riskiydi.
    is_admin = user.rol == "admin"
    selected_cid = request.query_params.get("customer_id")
    if is_admin and not selected_cid and not user.customer_id:
        # Secim sayfasi
        return templates.TemplateResponse(
            request=request,
            name="portal_admin_select.html",
            context={},
        )

    return templates.TemplateResponse(
        request=request,
        name="portal.html",
        context={
            "is_admin_view": is_admin,
            "selected_customer_id": selected_cid,
        },
    )


# ============================================================
# VEZNE
# ============================================================

@router.get("/vezne", response_class=HTMLResponse)
def vezne_page(request: Request, db: Session = Depends(get_db)):
    from app.auth import get_current_user_optional

    user = get_current_user_optional(request, db)
    if not user or user.rol not in ("admin", "veznedar"):
        return HTMLResponse(
            "<h1>Yetki yok</h1><p>Bu sayfa sadece veznedar veya admin icin.</p>"
            "<p><a href='/'>Ana sayfaya don</a></p>",
            status_code=403,
        )

    return templates.TemplateResponse(
        request=request,
        name="vezne.html",
        context={}
    )
@router.get("/services/{service_id}", response_class=HTMLResponse)
def service_detail(service_id: int, request: Request, db: Session = Depends(get_db)):
    from app.models import Service, ServiceRate
    
    s = db.query(Service).filter(Service.id == service_id).first()
    if not s:
        return HTMLResponse("<h1>Hizmet bulunamadi</h1>", status_code=404)
    
    rates = db.query(ServiceRate).filter(
        ServiceRate.service_id == s.id
    ).order_by(ServiceRate.gecerlilik_basla.desc()).all()
    
    aktif_rates = [r for r in rates if not r.gecerlilik_bitti]
    
    s_view = {
        "id": s.id,
        "hizmet_kodu": s.hizmet_kodu,
        "hizmet_adi": s.hizmet_adi,
        "aciklama": s.aciklama,
        "ax_kodu": s.ax_kodu,
        "ax_hesap_kodu": s.ax_hesap_kodu,
        "category_ad": s.category.ad if s.category else "",
        "category_kod": s.category.kod if s.category else "",
        "olcum_birimi": s.olcum_birimi,
        "kapsam": s.kapsam,
        "formul_tipi": s.formul_tipi,
        "kdv_orani": s.kdv_orani,
        "sadece_dolu": s.sadece_dolu,
        "sadece_bos": s.sadece_bos,
        "sadece_rf": s.sadece_rf,
        "sadece_oog": s.sadece_oog,
        "sadece_imo": s.sadece_imo,
        "aktif": s.aktif,
        "rates": rates,
    }
    
    return templates.TemplateResponse(
        request=request,
        name="service_detail.html",
        context={
            "s": s_view,
            "aktif_rates": aktif_rates,
        }
    )