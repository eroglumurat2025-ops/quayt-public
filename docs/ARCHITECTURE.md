# Quayt Architecture

> Modern, web-tabanlı Terminal Operating System mimarisi.

## Tech Stack

| Katman | Teknoloji | Sürüm |
|---|---|---|
| Backend | Python + FastAPI | 3.11 / 0.136 |
| ORM | SQLAlchemy | 2.0 (Mapped/mapped_column) |
| Database | PostgreSQL | 18 |
| Frontend | Jinja2 + Vanilla JS | — |
| Auth | JWT cookie + bcrypt | python-jose / bcrypt 5 |
| AI | Anthropic Claude SDK | 0.97 |
| Excel | openpyxl | 3.1 |
| PDF | ReportLab | 4.4 |
| Real-time | SSE (asyncio.Queue) | stdlib |
| Deploy | Docker Compose + Caddy | — |

## Klasör Yapısı

```
quayt/
├── app/
│   ├── main.py                   # FastAPI app + middleware + router'lar
│   ├── database.py               # SQLAlchemy engine/session
│   ├── auth.py                   # JWT + bcrypt + role helpers
│   ├── events.py                 # SSE pub/sub bus + record_event helper
│   ├── ai/                       # AI adapter'leri (Faz 3)
│   │   ├── config.py             # env tabanlı mode switching
│   │   ├── copilot.py            # Claude tool-calling LLM
│   │   ├── ais.py                # gemi pozisyon (mock + aisstream)
│   │   ├── predictive.py         # ETA + yard projeksiyon
│   │   └── ocr.py                # Konteyner/plaka/mühür OCR
│   ├── models/                   # SQLAlchemy ORM (35+ tablo)
│   │   ├── user.py, tenant.py
│   │   ├── customer.py, calculation.py, payment.py, invoice.py
│   │   ├── container.py, vessel.py
│   │   ├── yard.py, gate.py, berth.py, equipment.py
│   │   ├── arrival_request.py, cfs.py, liquid.py, service_request.py
│   │   ├── event_log.py, page_visit.py
│   │   └── ...
│   ├── routes/                   # FastAPI router'ları (per modül)
│   │   ├── auth.py, customers.py, calculations.py
│   │   ├── cashier.py, invoices.py, manifests.py
│   │   ├── yard.py, gate.py, berth.py, equipment.py, portal.py
│   │   ├── arrival.py, operations.py
│   │   ├── reports.py            # 16 rapor framework
│   │   ├── integrations.py       # Baplie EDI + Customs + Crane
│   │   ├── ai_router.py          # AI endpoint'leri
│   │   ├── saas.py               # Sign-up + lead capture
│   │   ├── demo_seeder.py        # Sentetik veri
│   │   └── ui.py                 # HTML sayfa route'ları
│   ├── templates/                # Jinja2 (50+ sayfa)
│   │   ├── base.html             # Sidebar + bell + ortak layout
│   │   ├── landing.html, about.html, demo_request.html
│   │   ├── login.html, hub.html, dashboard.html, wallboard.html
│   │   ├── yard.html, gate.html, berth.html, ...
│   │   ├── reports_hub.html, report_view.html
│   │   ├── ai_hub.html, ai_copilot.html
│   │   └── ...
│   └── static/                   # CSS + assets
├── tests/                        # pytest (200+)
├── docs/                         # Bu dosya, yard_iyilestirme_notlari, ...
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env.example
├── LICENSE (MIT)
└── README.md
```

## İstek Akışı

```
HTTPS Request
   │
   ▼
Caddy reverse proxy (TLS)
   │
   ▼
uvicorn (uvloop)
   │
   ▼
FastAPI middleware:
   ├─ require_auth_middleware  ← JWT cookie check (PUBLIC_PATHS hariç)
   ├─ CORS
   └─ Logging
   │
   ▼
Router (app/routes/*)
   ├─ Pydantic schema validation
   ├─ get_db() session dependency
   ├─ get_current_user() / require_admin / require_veznedar
   └─ Business logic
   │
   ▼
SQLAlchemy ORM ─────► PostgreSQL 18
   │
   ▼
record_event() ────► EventLog table + SSE broadcast
   │
   ▼
Pydantic response_model serialization
   │
   ▼
JSON / HTML response
```

## State Machines

Tüm operasyon modülleri durum makinası ile yönetilir:

**Calculation:** `taslak → kesinlesmis → iptal`

**Payment:** `tahsil_edildi → iade_edildi`

**Invoice (Tahakkuk):** `taslak → onaylandi → erp_durum: beklemede → gonderildi → onaylandi/hata`

**ArrivalRequest (GYT):** `acik → onaylandi → operasyonda → tamamlandi/iptal`

**CfsRequest:** `acik → onaylandi → operasyonda → tamamlandi`

**LiquidOperation:** `planli → operasyonda → tamamlandi`

**ServiceRequest:** `yeni → atandi → islemde → tamamlandi/reddedildi`

**BerthAllocation:** `planli → yanasti → tamamlandi/iptal`

## Multi-tenant Strategy

Tüm kullanıcı + iş verileri `tenant_id` ile izole edilir:

```python
class User(Base):
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))

class Tenant(Base):
    id, slug, ad, plan ('free'/'pro'/'enterprise'), trial_bitis, ...
```

Sign-up flow:
1. `POST /api/saas/sign-up` → yeni Tenant + ilk admin User
2. JWT token tenant_id taşır
3. Tüm sorgular middleware'da tenant_id ile filtrelenir (TODO Faz 4.1)

## Real-time Events (SSE)

`app/events.py` in-memory pub/sub bus:

```python
_subscribers: list[asyncio.Queue]

def record_event(db, tip, mesaj, ...):
    ev = EventLog(...)
    db.add(ev); db.flush()
    for q in _subscribers:
        q.put_nowait(serialize(ev))
```

`GET /api/events/stream` endpoint EventSource ile bağlanır.
Tüm modüller (yard, gate, vezne, vs) record_event çağırır → audit + UI canlı güncellenir.

Production scaling: Redis Pub/Sub'a taşınabilir.

## AI Adapter Pattern

Her AI özelliği aynı pattern'de:

```python
# app/ai/copilot.py
def chat_with_copilot(db, message, history):
    if not ANTHROPIC_API_KEY:
        return _mock_copilot(...)  # Kural tabanlı fallback
    client = Anthropic(api_key=ANTHROPIC_API_KEY)
    # Tool-calling loop
    return real_response
```

Mock + real mode env tabanlı switching → development sürtünmesiz, production hazır.

## EDI Baplie

UN/EDIFACT D:95B subset parser/generator. `app/routes/integrations.py`:

```python
# Parse: LOC + EQD + MEA segments
parse_baplie(content) → BaplieParseResult

# Generate: yard atamasından EDI üret
generate_baplie(containers) → str
```

## Test Stratejisi

`tests/conftest.py` her test için:
- Ayrı transaction (rollback ile temizlik)
- Override `get_db` dependency
- TestClient ile gerçek HTTP istekleri

```python
def test_workflow(client, db):
    user = User(...); db.add(user); db.flush()
    client.post("/api/auth/login", ...)
    r = client.post("/api/yard/blocks", ...)
    assert r.status_code == 201
```

200+ test var; her faz kendi `test_faz_*.py` dosyasında.

## Production Deployment

`docker-compose.yml`:
- `postgres:18` — DB volume mount
- `quayt-app:latest` — uvicorn + 2 worker
- `caddy` — reverse proxy + Let's Encrypt otomatik HTTPS

```bash
ssh user@server "cd /opt/quayt && git pull && docker compose build app && docker compose up -d app"
```

`init_db()` lifespan startup'ta `Base.metadata.create_all()` çağırır;
yeni tablolar otomatik oluşur. Bilinen sorun: 2 worker race condition (advisory lock TODO).

---

## Güncel Durum (Faz 7-13 sonrası, 2026-05)

### Yeni modüller

| Modül | Faz | Dosyalar |
|-------|-----|----------|
| **Vessel Call (sefer)** | 1 | `models/vessel_call.py`, `routes/vessel_calls.py` |
| **Stowage / BAPLIE** | 2 | `models/stowage.py`, `routes/stowage.py`, `services/baplie_*.py` |
| **NOR/SOF PDF** | 6g | `services/sof_nor_pdf.py`, `routes/sof_nor.py` |
| **Vessel Services** (pilot/tug/bunker) | 6f | `models/vessel_service.py`, `routes/vessel_services.py` |
| **Tahakkuk auto-suggestion** | 7 | `services/tahakkuk_suggestion.py`, `services/tahakkuk_pdf.py`, `routes/tahakkuk.py` |
| **Operasyonel KPI** | 8 | `services/operational_kpi.py`, `routes/operational_reports.py` |
| **2FA + Lockout** | 9 | `services/totp.py`, `routes/auth_2fa.py` |
| **Work Order (rıhtım)** | 10 | `models/work_order.py`, `routes/work_orders.py` |
| **CFS auto-bridge** | 11 | `services/cfs_auto.py` |
| **CFS → Calculation auto** | 12 | `services/cfs_calculation.py` |
| **Acente toplu fatura** | 12c | `routes/acente_billing.py` |

### Müşteri tipi → akış matrisi

| Müşteri tipi | Talep | Ödeme | CFS | Tahakkuk | Fatura |
|--------------|-------|-------|-----|----------|--------|
| **Acente** | Direkt onaylı | Sefer sonu | Otomatik açılır | Taslakta birikir | **Sefer kalkışında toplu** (12c) |
| **3. şahıs** | `odeme_durumu=beklemede` | Vezne onayı (peşin) | Onay sonrası açılır | Kesinleşir | **Anlık makbuz** (13a) |
| **1. şahıs** | Direkt onaylı | Peşin | Otomatik | Kesinleşir | Anlık |

### Çift ödeme önleme (Faz 12b)
`services/cfs_calculation.check_already_paid(konteyner_no, hizmet_kodu)` →
acente toplu fatura kesilirken 3.şahıs tarafından zaten ödenmiş kalemler **filtrelenir**.

### Faturalama state machine (güncel)
```
Calculation:
  taslak ─→ kesinlesmis ─→ tahsil
              │
              └─→ iptal

Invoice:
  kesinlesmis (auto for 3.sahis cfs)
  kesinlesmis (acente toplu — vessel_call.atd set sonrasi manuel tetik)

WorkOrder (rihtim):
  acildi ─→ atandi ─→ basladi <─→ duraklatildi ─→ tamamlandi ─→ onaylandi ─→ faturali
                                                                  ↘ iptal
  Approve sonrasi -> VesselService kaydi otomatik (ship side billing)

CfsRequest:
  acik ─→ onaylandi ─→ operasyonda ─→ tamamlandi
  Tamamlandi -> Calculation otomatik (cfs_calculation.py)
                3.sahis ise -> Invoice otomatik
```

### Yeni endpoint kategorileri (Faz 7+)
- `/api/vessel-calls/{id}/tahakkuk-onerisi` — Faz 7
- `/api/vessel-calls/{id}/kpi` — Faz 8
- `/api/vessel-calls/{id}/work-orders` — Faz 10
- `/api/vessel-calls/{id}/acente-tahakkuklar` + `/acente-toplu-fatura` — Faz 12
- `/api/portal/talep-fiyat-tahmin` — Faz 13c
- `/api/cashier/pending-3sahis` — Faz 13d
- `/api/auth/2fa/{setup,qr,verify,disable,status}` — Faz 9
- `/health/ready` — readiness probe

### Yeni UI sayfalar
- `/saha` — Saha ekibi mobil (rıhtım WO başla/duraklat/bitir)
- `/puantor-saha` — Puantör el terminali (CFS gerçekleştirme + tally)
- `/work-orders` — Vardiya amiri merkez
- `/guvenlik` — 2FA setup
- `/bi` — Patron BI dashboard (genişletildi)

### Otomatik bağlantılar
```
ServiceRequest (talep) ─[Faz 11a]─→ CfsRequest
                                       │
                              [Faz 12a]│
                                       ↓
                                Calculation
                                       │
                            [Faz 13a, sadece 3.sahis]
                                       ↓
                                  Invoice (peşin makbuz)

ServiceRequest ─[Faz 11a]─ X ─→ WorkOrder (kasıtlı bağlanmadı; rıhtım manuel)
WorkOrder ─[Faz 10c]─→ VesselService (approve sonrası)
VesselService + ContainerMove ─[Faz 7b]─→ Tahakkuk önerisi
```

