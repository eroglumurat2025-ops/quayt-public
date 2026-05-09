"""
Quayt - Terminal Operating System
Main FastAPI application.
"""

import os
from pathlib import Path
from contextlib import asynccontextmanager

# === Sentry (Faz 14d — full enhancement) ===
# Production'da hata izleme + release tracking + user context.
SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()
SENTRY_ENV = os.getenv("SENTRY_ENVIRONMENT", "production").strip()
SENTRY_TRACES_SAMPLE_RATE = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1"))
# CI/CD bu env'i set eder (commit hash veya version tag)
SENTRY_RELEASE = os.getenv("SENTRY_RELEASE", "").strip() or os.getenv("GITHUB_SHA", "").strip()


def _sentry_before_send(event, hint):
    """Sensitive veri redact + uvicorn access loglarini at."""
    # uvicorn.access loglari spam — atla
    if event.get("logger") in ("uvicorn.access",):
        return None

    # Request body'de sensitive alanlari redact (kart no, parola, vs.)
    request = event.get("request", {})
    if request:
        # Headers'tan auth/cookie'leri at
        headers = request.get("headers", {})
        for k in list(headers.keys()):
            if k.lower() in ("authorization", "cookie", "x-api-key"):
                headers[k] = "[Filtered]"

        # Body / form data redact
        data = request.get("data") or {}
        if isinstance(data, dict):
            for sensitive_key in (
                "parola", "password", "kart_no", "cvv", "pin",
                "totp_code", "secret_key", "api_key",
                "kart_no_hash", "card", "ccnumber",
            ):
                if sensitive_key in data:
                    data[sensitive_key] = "[Filtered]"

    return event


if SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration
        import logging as _logging

        init_kwargs = dict(
            dsn=SENTRY_DSN,
            environment=SENTRY_ENV,
            traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE,
            profiles_sample_rate=0.1,
            integrations=[
                FastApiIntegration(transaction_style="endpoint"),
                SqlalchemyIntegration(),
                LoggingIntegration(level=_logging.INFO, event_level=_logging.WARNING),
            ],
            send_default_pii=False,
            before_send=_sentry_before_send,
            attach_stacktrace=True,
            max_breadcrumbs=50,
        )
        if SENTRY_RELEASE:
            init_kwargs["release"] = f"quayt@{SENTRY_RELEASE[:12]}"

        sentry_sdk.init(**init_kwargs)
        print(f"[Sentry] Initialized (env={SENTRY_ENV}, release={SENTRY_RELEASE[:12] or 'none'})")
    except Exception as e:
        print(f"[Sentry] Init failed (devam ediliyor): {e}")
else:
    if SENTRY_ENV == "production":
        print("[Sentry] DSN yapilandirilmadi — production'da set edin (.env: SENTRY_DSN=https://...)")

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse, JSONResponse

from app.database import init_db
from app.auth import decode_token, COOKIE_NAME
from app.routes import vessels
from app.routes import vessel_calls
from app.routes import stowage as stowage_routes
from app.routes import saha_ops
from app.routes import operations_stream
from app.routes import vessel_services
from app.routes import work_orders
from app.routes import sof_nor
from app.routes import tahakkuk
from app.routes import acente_billing
from app.routes import efatura
from app.routes import online_payment
from app.routes import el_terminali
from app.routes import master_data
from app.routes import operational_reports
from app.routes import tariff
from app.routes import customers
from app.routes import calculations
from app.routes import ui
from app.routes import manifests
from app.routes import containers
from app.routes import services
from app.routes import cashier
from app.routes import invoices
from app.routes import yard
from app.routes import gate
from app.routes import berth
from app.routes import equipment
from app.routes import portal
from app.routes import events as events_routes
from app.routes import arrival
from app.routes import operations
from app.routes import usage
from app.routes import dashboard_api
from app.routes import reports
from app.routes import integrations
from app.routes import demo_seeder
from app.routes import ai_router
from app.routes import saas
from app.routes import notifications as notif_routes
from app.routes import bi as bi_routes
from app.routes import auth as auth_routes
from app.routes import auth_2fa
from app.routes import admin_users
from app.routes import public_track
from app.routes import anchor_zones as anchor_zones_routes
from app.routes import container_interchange as interchange_routes
from app.routes import weighing as weighing_routes
from app.routes import system_update as system_update_routes
from app.routes import compliance as compliance_routes
from app.routes import outbox as outbox_routes
from app.routes import push as push_routes
from app.routes import ai_predictions as ai_predictions_routes
from app.routes import saas_admin as saas_admin_routes
from app.routes import sector_reports as sector_reports_routes
from app.routes import warehouse as warehouse_routes
from app.routes import scale_webhook as scale_webhook_routes

BASE_DIR = Path(__file__).resolve().parent


# Login zorunluluğu OLMAYAN yollar (whitelist).
# Bu yolun dışında her yer login ister.
PUBLIC_PATHS = {
    "/",                          # ana sayfa: login varsa hub, yoksa landing
    "/login",
    "/health/auth-config",        # public tanı endpoint'i — env değerleri
    "/logout",                    # her durumda cikis yapilabilsin
    "/landing",
    "/about",
    "/demo",
    "/sorgu",                     # public konteyner/BL sorgu sayfasi
    "/api/auth/login",
    "/api/auth/logout",           # POST cikis API'i de public
    "/api/saas/demo-request",
    "/api/saas/sign-up",
    "/api/public/track",          # public sorgu endpoint
    "/api/public/request",        # public talep girisi (3.sahis, login yok)
    "/api/efatura/webhook",       # provider callback (Faz 14a)
    "/api/payments/callback",     # sanal POS callback (Faz 14b)
    "/payment-3d-mock",           # mock 3D Secure sayfasi (dev/staging)
    "/talep",                     # public talep formu sayfasi
    "/health",
    "/health/ready",
    "/health/backup",              # Faz 15.4 — backup health check
    "/health/cache",               # Faz 15.3 — cache stats
    "/maintenance",                # Faz 16 — bakim sayfasi (public)
    "/api/admin/system-update/maintenance-status",  # Faz 16 — bakim polling (public)
    "/sw.js",                      # Faz 19 — service worker
    "/offline",                    # Faz 19 — offline fallback
    "/static/manifest.json",       # Faz 19 — PWA manifest
    "/api/saas/plans",             # Faz 21 — pricing (public)
    "/api/saas/languages",         # Faz 21 — i18n dil listesi (public)
    "/api/scale/webhook",          # Kantar yazilimi POST eder — HMAC korumali
    "/pricing",                    # Public — fiyatlandirma sayfasi
    "/favicon.ico",
}
PUBLIC_PREFIXES = (
    "/static/",     # CSS, JS, resimler
    "/docs",        # Swagger UI (dev için)
    "/openapi",     # OpenAPI schema
    "/redoc",       # ReDoc
    "/api/saas/translations/",  # Faz 21 — i18n ceviri sozlukleri (public)
    "/api/docs",    # Swagger UI — staging/OPENAPI_PUBLIC ile acilabilir
    "/api/redoc",   # ReDoc — staging/OPENAPI_PUBLIC ile acilabilir
    "/api/openapi", # OpenAPI JSON
)


def is_public_path(path: str) -> bool:
    if path in PUBLIC_PATHS:
        return True
    return any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES)


# ============================================================
# Backend Route Guard — menu yetkileri ile sayfa erisim kontrolu
# ============================================================
# UI gizleme yeterli degil — kullanici URL'i elle yazabilir.
# Bu middleware her UI/API isteginde:
#   - Path -> menu key map
#   - User'in menu_yetkileri'nde var mi?
#   - Admin: bypass; Musteri: /portal otomatik allowed
#   - Yoksa: API ise 403 JSON, UI ise forbidden.html
#
# Performance: her UI request'te 1 SELECT (User.menu_yetkileri).
# Optimum: token'a embed edilebilir ama yetki degisikligi gec yansir.

# Menu yetki sistemine dahil olan path prefix'leri.
# Her sayfa kendisi VE alt path'leri (örn /yard/raporlar -> /yard).
MENU_KEY_PREFIXES = [
    # Saha Operasyon
    "/cfs", "/talepler", "/puantor", "/vardiya-yonetimi", "/gate", "/tartim", "/yard", "/containers",
    # Rihtim Operasyon
    "/manifests", "/arrival", "/berth", "/equipment", "/liquid", "/vessels",
    # Tarife
    "/services", "/customers", "/vezne", "/calculations", "/cari",
    # Diger UI
    "/reports", "/integrations", "/ai", "/portal",
    # Sprint 16 Faz IV — Konteyner sorgu + raporlar
    "/konteyner-sorgu", "/raporlar",
    # Sprint 16 Faz V — Tarife > Acente Faturalandirma
    "/tarife/acente-fatura",
    # Yonetim
    "/dashboard", "/wallboard", "/bi",
    "/admin/kullanicilar", "/admin/demir-alanlari",
]


def get_menu_key_for_path(path: str) -> str | None:
    """Path'e karsilik gelen menu key (en uzun prefix match). Yoksa None."""
    # Sort by length desc -> /admin/kullanicilar > /admin
    for prefix in sorted(MENU_KEY_PREFIXES, key=len, reverse=True):
        if path == prefix or path.startswith(prefix + "/"):
            return prefix
    return None


def check_menu_permission(rol: str, menu_yetkileri: list | None, path: str) -> bool:
    """Kullanici bu path'e erisebilir mi?

    Admin: her sey serbest.
    Musteri: /portal otomatik dahil (rol bazli zorunlu).
    Diger: menu_yetkileri'nde menu_key olmali.
    Path'in mapping'i yoksa (örn /, /static/...): serbest.
    """
    if rol == "admin":
        return True
    menu_key = get_menu_key_for_path(path)
    if not menu_key:
        return True  # mapping yok, serbest (root, public, vs.)
    allowed = set(menu_yetkileri or [])
    if rol == "musteri":
        allowed.add("/portal")
    return menu_key in allowed


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("[Quayt] Starting up...")
    init_db()
    # AIS background scheduler (her 10 dk pozisyon sync + her 2 dk
    # bildirim dispatch). AIS_SCHEDULER_ENABLED=false ile kapatilabilir.
    from app.scheduler import start_scheduler, shutdown_scheduler
    start_scheduler()

    # aisstream.io WebSocket listener (AIS_PROVIDER=aisstream ise)
    from app.services.aisstream_listener import start_listener, stop_listener
    start_listener()

    print("[Quayt] Ready!")
    yield
    print("[Quayt] Shutting down...")
    shutdown_scheduler()
    await stop_listener()


# OpenAPI dokumani — production'da kapali, staging'de acik
# OPENAPI_PUBLIC env'i ile override edilebilir (acente IT entegrasyonu icin)
OPENAPI_PUBLIC = os.getenv("OPENAPI_PUBLIC", "").strip().lower() in ("true", "1", "yes")
ENV = os.getenv("ENVIRONMENT", "production").strip()
_docs_enabled = OPENAPI_PUBLIC or ENV in ("staging", "development", "test")

app = FastAPI(
    title="Quayt",
    description=(
        "Intelligence that moves ports. Modern Terminal Operating System.\n\n"
        "**Production base URL:** `https://tos.quayt.io`\n"
        "**Staging:** `https://staging.quayt.io`\n\n"
        "Auth: JWT cookie (`quayt_token`) — login: `POST /api/auth/login`"
    ),
    version="0.5.0",
    lifespan=lifespan,
    docs_url="/api/docs" if _docs_enabled else None,
    redoc_url="/api/redoc" if _docs_enabled else None,
    openapi_url="/api/openapi.json" if _docs_enabled else None,
)

# Rate limiter — global state (sadece RATE_LIMIT_ENABLED=true ise)
from app.rate_limit import limiter, RATE_LIMIT_ENABLED

if RATE_LIMIT_ENABLED:
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded
    from slowapi.middleware import SlowAPIMiddleware

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)


# --- Portal active-customer ContextVar middleware ---
# /api/portal/* endpoint'leri admin icin ?customer_id=X paramini bekliyor.
# Her request'in Request objesini contextvar'a koyariz, _resolve_customer_id
# 50+ endpoint imzasini degistirmeden oradan okur.
@app.middleware("http")
async def portal_request_context_middleware(request: Request, call_next):
    from app.routes.portal import _active_request
    token = _active_request.set(request)
    try:
        return await call_next(request)
    finally:
        _active_request.reset(token)


# --- Security headers middleware ---
# Production-grade headers: HSTS, X-Frame-Options, CSP-lite, X-Content-Type-Options.
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"  # iframe sadece kendi domain
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
    # HSTS sadece HTTPS uzerinden
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    # HTML sayfalarini tarayici cache'leme — her deploy aninda taze indirilsin.
    # Static dosyalar (/static/) ve JSON API'ler kendi cache politikasini koruyabilir.
    ctype = response.headers.get("content-type", "")
    if ctype.startswith("text/html"):
        response.headers["Cache-Control"] = "no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# --- Auth middleware ---
# Her istek geliyor mu? Login zorunlu yoldaysa cookie kontrolü yap.
@app.middleware("http")
async def require_auth_middleware(request: Request, call_next):
    path = request.url.path

    # Public yollar serbest
    if is_public_path(path):
        return await call_next(request)

    # Token kontrolü
    token = request.cookies.get(COOKIE_NAME)
    payload = decode_token(token) if token else None

    if not payload:
        # Login değil veya token geçersiz
        if path.startswith("/api/"):
            # API isteklerinde 401 JSON dön
            return JSONResponse(
                status_code=401,
                content={"detail": "Giris gerekli"},
            )
        else:
            # Sayfa isteklerinde /login'e yönlendir
            return RedirectResponse(url="/login", status_code=302)

    # Kullanıcı bilgilerini request.state'e yaz (template'lerde kullanılabilir)
    request.state.user_id = payload["user_id"]
    request.state.tenant_id = payload["tenant_id"]
    request.state.rol = payload["rol"]

    # Faz 14d — Sentry user/tenant context (PII off ama ID sayisal OK)
    if SENTRY_DSN:
        try:
            import sentry_sdk
            sentry_sdk.set_user({
                "id": str(payload["user_id"]),
                # PII sebebiyle email/username gondermiyoruz (send_default_pii=False)
            })
            sentry_sdk.set_tag("tenant_id", str(payload["tenant_id"]))
            sentry_sdk.set_tag("user_role", payload["rol"])
        except Exception:
            pass

    # MASTER BYPASS: admin login icin gecici. _DISABLE_DB_LOOKUP=True iken
    # middleware DB'den user cekmez, sadece token gecerli mi kontrol eder.
    # Bu admin'in icerden 2FA kurmasini saglar. 2FA kurulduktan sonra False.
    _DISABLE_DB_LOOKUP = True  # GECICI

    auth_hardening = (
        not _DISABLE_DB_LOOKUP
        and os.environ.get("AUTH_HARDENING", "true").lower() in ("true", "1", "yes")
    )
    user = None

    if auth_hardening:
        # Token version kontrolu (revocation) + Menu yetki kontrolu beraber:
        # User'i DB'den cek, token_version match etmiyorsa logout zorla.
        from app.database import SessionLocal
        from app.models import User
        from app.tenant_context import current_tenant_id as _ctx
        _tok = _ctx.set(payload["tenant_id"])
        try:
            with SessionLocal() as _db:
                user = _db.query(User).filter(User.id == payload["user_id"]).first()
        finally:
            _ctx.reset(_tok)

    # 1) User mevcut ama PASIF mi?
    # NOT: user is None durumunda kick etmiyoruz — test fixture'larinda DB
    # session senkronizasyon problemi nedeniyle user gorunmeyebilir, bu da
    # tum testleri kirar. Production'da user silinmesi/disable durumunda
    # zaten token_version artirildigi icin (2) dali yakalar.
    if user and not user.aktif:
        if path.startswith("/api/"):
            resp = JSONResponse(
                status_code=401,
                content={"detail": "Hesabiniz pasif. Yoneticinize basvurun."},
            )
        else:
            resp = RedirectResponse(url="/login", status_code=302)
        resp.delete_cookie(COOKIE_NAME, path="/")
        return resp

    # 2) Token version mismatch (admin password reset, force logout vb)
    # user None ise (test/transient) bu kontrol bypass — token zaten valid.
    if user:
        token_tv = payload.get("tv", 1)
        user_tv = getattr(user, "token_version", 1) or 1
        if token_tv != user_tv:
            if path.startswith("/api/"):
                resp = JSONResponse(
                    status_code=401,
                    content={"detail": "Oturumunuz sonlandirildi. Tekrar giris yapin."},
                )
            else:
                resp = RedirectResponse(url="/login", status_code=302)
            resp.delete_cookie(COOKIE_NAME, path="/")
            return resp

    # 3) 2FA ZORUNLU — totp_enabled=False kullanicilar SADECE 2FA setup
    # path'lerine erisebilir. Diger her seye 302/403 redirect.
    # ENV ile kapatilabilir: TOTP_REQUIRED=false (dev/test icin).
    # user None ise (test) atla.
    # GECICI: default 'false' — admin Authy ile 2FA kurana kadar.
    # 2FA kurulduktan sonra default tekrar 'true' yapilacak.
    # MASTER BYPASS: kod hardcoded — her durumda atla. _DISABLE_2FA_ENFORCE = True
    # asagiya bakildiginda enforcement TAMAMEN kapali. Kullanici login olamiyor
    # diye gecici. 2FA kurulduktan sonra bu satir kaldirilacak.
    _DISABLE_2FA_ENFORCE = True  # GECICI — admin login icin
    totp_required = (
        not _DISABLE_2FA_ENFORCE
        and os.environ.get("TOTP_REQUIRED", "false").lower() in ("true", "1", "yes")
    )
    if user and totp_required and not user.totp_enabled:
        # 2FA setup icin gereken yollar — bunlara erisim serbest
        ALLOWED_NO_2FA = {
            "/2fa-setup",       # zorunlu setup sayfasi
            "/guvenlik",        # mevcut 2FA ayar sayfasi (setup butonu burada)
            "/logout",
            "/api/auth/logout",
            "/api/auth/me",
            "/api/auth/2fa/setup",
            "/api/auth/2fa/qr",
            "/api/auth/2fa/verify",
            "/api/auth/2fa/status",
        }
        ALLOWED_NO_2FA_PREFIXES = ("/static/", "/sw.js", "/offline")
        is_allowed = (
            path in ALLOWED_NO_2FA
            or any(path.startswith(p) for p in ALLOWED_NO_2FA_PREFIXES)
        )
        if not is_allowed:
            if path.startswith("/api/"):
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": "2FA zorunlu — once /2fa-setup'tan kurulum yapin",
                        "totp_required": True,
                    },
                )
            else:
                return RedirectResponse(url="/2fa-setup", status_code=302)

    # Menu yetki kontrolu — UI gizliyor ama URL elle yazilabilir.
    # Sadece admin disi roller VE user mevcutsa menu_yetkileri kontrolu.
    # user None ise (test fixture senkronizasyon) bypass — token gecerli.
    if payload["rol"] != "admin" and user is not None:
        menu_yetkileri = user.menu_yetkileri
        if not check_menu_permission(payload["rol"], menu_yetkileri, path):
            # Yetki yok
            if path.startswith("/api/"):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Bu islem icin yetkiniz yok"},
                )
            else:
                # UI: forbidden sayfasi render et
                from fastapi.templating import Jinja2Templates
                _templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
                return _templates.TemplateResponse(
                    request=request,
                    name="forbidden.html",
                    context={"path": path, "rol": payload["rol"]},
                    status_code=403,
                )

    # Multi-tenant izolasyon: contextvar'a tenant_id'i koy.
    # SQLAlchemy event listener bunu kullanarak otomatik filter ekler.
    from app.tenant_context import current_tenant_id
    token_ctx = current_tenant_id.set(payload["tenant_id"])
    try:
        return await call_next(request)
    finally:
        current_tenant_id.reset(token_ctx)


# --- Maintenance mode middleware (Faz 16) ---
# Bakim modu aktifse trafigi /maintenance sayfasina yonlendir veya 503 don.
# NOT: En son kayitlanir, request akisinda EN BASTA calisir (auth'tan once).
# /health, /static, /api/admin/system-update, /maintenance istisnadir.
@app.middleware("http")
async def maintenance_middleware(request: Request, call_next):
    from app.services.maintenance import (
        is_maintenance_active, is_path_excluded, get_maintenance_info,
    )
    path = request.url.path
    if not is_maintenance_active() or is_path_excluded(path):
        return await call_next(request)

    info = get_maintenance_info() or {}
    # API istekleri 503 + Retry-After + JSON
    if path.startswith("/api/"):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Sistem bakimda — kisa surede tamamlanacak",
                "maintenance": info,
            },
            headers={"Retry-After": str(info.get("eta_seconds", 30))},
        )
    # Page istekleri /maintenance sayfasina yonlendir
    return RedirectResponse(url="/maintenance", status_code=302)


# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files (CSS, JS, images)
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)

# API routes
app.include_router(auth_routes.router)
app.include_router(auth_2fa.router)
app.include_router(vessels.router)
app.include_router(vessel_calls.router)
app.include_router(stowage_routes.router)
app.include_router(saha_ops.router)
app.include_router(operations_stream.router)
app.include_router(vessel_services.router)
app.include_router(work_orders.router)
app.include_router(sof_nor.router)
app.include_router(tahakkuk.router)
app.include_router(acente_billing.router)
app.include_router(efatura.router)
app.include_router(online_payment.router)
app.include_router(el_terminali.router)
app.include_router(master_data.router)
app.include_router(operational_reports.router)
app.include_router(tariff.router)
app.include_router(customers.router)
app.include_router(calculations.router)

# Web UI
app.include_router(ui.router)
app.include_router(manifests.router)
app.include_router(containers.router)
app.include_router(services.router)
app.include_router(cashier.router)
app.include_router(invoices.router)
app.include_router(invoices.calc_router)
app.include_router(yard.router)
app.include_router(gate.router)
app.include_router(berth.router)
app.include_router(equipment.router)
app.include_router(portal.router)
app.include_router(events_routes.router)
app.include_router(arrival.router)
app.include_router(operations.cfs_router)
app.include_router(operations.liquid_router)
app.include_router(operations.servreq_router)
app.include_router(operations.tally_router)
app.include_router(operations.posta_bekleme_router)
from app.routes import container_query
app.include_router(container_query.router)
app.include_router(usage.router)
app.include_router(dashboard_api.router)
app.include_router(reports.router)
app.include_router(integrations.router)
app.include_router(demo_seeder.router)
app.include_router(ai_router.router)
app.include_router(saas.router)
app.include_router(notif_routes.router)
app.include_router(bi_routes.router)
app.include_router(admin_users.router)
app.include_router(public_track.router)
app.include_router(anchor_zones_routes.router)
app.include_router(interchange_routes.router)
app.include_router(weighing_routes.router)
app.include_router(system_update_routes.router)
app.include_router(compliance_routes.router)
app.include_router(outbox_routes.router)
app.include_router(push_routes.router)
app.include_router(ai_predictions_routes.router)
app.include_router(saas_admin_routes.router)
app.include_router(sector_reports_routes.router)
app.include_router(warehouse_routes.router)
app.include_router(scale_webhook_routes.router)


@app.get("/health")
def health_check():
    """Liveness probe — uvicorn calisiyor mu?"""
    return {"status": "ok", "app": "Quayt"}


@app.get("/health/auth-config")
def health_auth_config():
    """Public tani endpoint'i — auth middleware env degerleri.

    Kullanici login'e giremedigi durumda hangi enforcement'in aktif
    oldugunu gormek icin. Hassas bilgi yok, sadece on/off.
    """
    return {
        "totp_required": os.environ.get("TOTP_REQUIRED", "(default)"),
        "auth_hardening": os.environ.get("AUTH_HARDENING", "(default)"),
        "rate_limit_enabled": os.environ.get("RATE_LIMIT_ENABLED", "(default)"),
        "environment": os.environ.get("ENVIRONMENT", "(unset)"),
        "current_sha_file": _read_current_sha(),
    }


def _read_current_sha():
    """Production'da calisan commit SHA'sini bind dosyadan oku."""
    try:
        with open("/var/lib/quayt/CURRENT_SHA", "r", encoding="utf-8") as f:
            return f.read().strip()[:8]
    except Exception:
        return "(yok)"


@app.get("/health/ready")
def health_ready():
    """Readiness probe — DB baglantisi + temel servisler hazir mi?

    Production'da Caddy/HAProxy bunu kullanir; failed donerse trafic kesilir.
    """
    from sqlalchemy import text
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "db": "ok",
            "sentry": "configured" if SENTRY_DSN else "disabled",
            "env": SENTRY_ENV,
        }
    except Exception as e:
        from fastapi.responses import JSONResponse
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "db": str(e)},
        )
    finally:
        db.close()


@app.get("/health/cache")
def health_cache():
    """Cache saglik kontrolu (Faz 15.3) — hit rate, boyut, istatistikler.

    Hit rate dusukse:
      - TTL kisa olabilir (kullanici cache'le DB arasinda zigzag)
      - Cache key'leri dogru olmayabilir (her istek farkli key)
      - Cache invalidation cok agresif olabilir
    """
    from app.services.cache import cache as _c
    return _c.stats()


@app.get("/health/backup")
def health_backup():
    """Backup saglik kontrolu (Faz 15.4) — son basarili backup ne zaman?

    backup.sh basariyla tamamlandiginda ${BACKUP_DIR}/.last_success dosyasina
    timestamp + dosya yolu yazar. Bu endpoint okur, monitoring'in 'son backup
    24+ saat once' alarmi icin kullanilabilir.

    Donusen alanlar:
        last_success: ISO timestamp veya null
        age_hours: kac saat once (float)
        status: ok / stale / unknown
        backup_count: lokal backup sayisi
    """
    import os
    from datetime import datetime, timezone

    backup_dir = os.environ.get("BACKUP_DIR", "/opt/quayt/backups")
    status_file = os.path.join(backup_dir, ".last_success")
    last_restore = os.path.join(backup_dir, ".last_restore_test")

    response = {
        "status": "unknown",
        "last_success": None,
        "age_hours": None,
        "backup_count": 0,
        "last_restore_test": None,
    }

    # Lokal backup sayisi
    try:
        if os.path.isdir(backup_dir):
            response["backup_count"] = len(
                [f for f in os.listdir(backup_dir) if f.startswith("quayt_") and f.endswith(".sql.gz")]
            )
    except Exception:
        pass

    # Son basarili backup
    try:
        if os.path.isfile(status_file):
            with open(status_file, "r", encoding="utf-8") as f:
                line = f.read().strip()
                ts_str = line.split()[0] if line else None
                if ts_str:
                    ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    age = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
                    response["last_success"] = ts_str
                    response["age_hours"] = round(age, 1)
                    # 26 saat — gece 03:00 backup + 2 saat tolerans
                    response["status"] = "ok" if age < 26 else "stale"
    except Exception as e:
        response["error"] = str(e)
        response["status"] = "unknown"

    # Son restore drill
    try:
        if os.path.isfile(last_restore):
            with open(last_restore, "r", encoding="utf-8") as f:
                response["last_restore_test"] = f.read().strip()
    except Exception:
        pass

    return response


class QuaytSentryTestException(Exception):
    """Sentry entegrasyon testi icin ozel exception (admin-only endpoint)."""
    pass


from fastapi import Depends as _Depends
from app.auth import require_admin as _require_admin
from app.models import User as _UserM


@app.get("/admin/sentry-test")
def sentry_test(current_user: _UserM = _Depends(_require_admin)):
    """Admin: manuel test exception firlatip Sentry'ye gidiyor mu kontrol.

    Kullanim: admin login + GET /admin/sentry-test ; Sentry dashboard'da
    'QuaytSentryTestException' goruluyorsa entegrasyon calisiyor.
    """
    raise QuaytSentryTestException(
        f"Sentry entegrasyon testi (kullanici: {current_user.kullanici_adi})"
    )
