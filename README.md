# Quayt — Intelligence that moves ports

Modern, web-tabanlı **Terminal Operating System (TOS)** for Türk limanları.
Vezne, yard, gate, gemi yanaşma, EDI ve AI destekli operasyon yönetimi tek platformda.

[![Python](https://img.shields.io/badge/Python-3.11-3776AB)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136-009688)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-336791)](https://www.postgresql.org/)
[![Tests](https://img.shields.io/badge/tests-200%2B-success)]()
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

🌐 **Production:** [tos.quayt.io](https://tos.quayt.io)
📖 **Hakkımızda:** [tos.quayt.io/about](https://tos.quayt.io/about)
🎬 **Demo:** [tos.quayt.io/demo](https://tos.quayt.io/demo)

---

## Özet

Quayt, 15 yıllık masaüstü TOS sistemleri (örn. GullsEye, Navis) yerine modern bir
SaaS alternatifi sunar. Türk gümrük (BİLGE/GÜMSİS), KDV/tahakkuk muhasebesi,
heterojen yard, real-time event akışı ve **Claude API tabanlı AI Co-Pilot**
yerleşik gelir.

### Mevcut Modüller (25+)

**Operasyon:** Hesaplar · Vezne · Tahakkuk · Manifestolar · Konteynerler ·
GYT (yanaşma talebi) · CFS (stuffing/stripping) · Sıvı yük · Talepler · Puantor

**Saha:** Yard (heterojen blok) · Gate (in/out) · Berth (Gantt) · Tartım · Ekipman

**Kayıtlar:** Müşteriler · Hizmetler · Tarifeler · Gemiler

**Yönetim:** Dashboard (KPI) · Wallboard (canlı) · Raporlar (16+) · Müşteri Portalı

**AI & Entegrasyon:** Claude Co-Pilot · AIS gemi takibi · Predictive ETA · OCR ·
Baplie EDI · Gümrük adapter · Vinç (CCS) bridge · Demo seeder

---

## Hızlı Başlangıç

### 1. Klonla ve bağımlılıkları kur

```bash
git clone https://github.com/eroglumurat2025-ops/quayt
cd quayt
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Environment ayarı

```bash
cp .env.example .env
# DATABASE_URL, JWT_SECRET, vb. doldur
```

### 3. PostgreSQL hazırla

```bash
# Docker compose ile (kolay yol)
docker compose up -d postgres

# Veya lokal PostgreSQL'inde
createdb quayt
```

### 4. Çalıştır

```bash
# Dev mode (auto-reload)
uvicorn app.main:app --reload

# Veya tüm stack
docker compose up -d
```

### 5. İlk kullanıcıyı oluştur

```bash
# Sign-up endpoint ile yeni tenant + admin
curl -X POST http://localhost:8000/api/saas/sign-up \
  -H 'Content-Type: application/json' \
  -d '{
    "tenant_ad":"Demo Liman",
    "slug":"demo-liman",
    "admin_kullanici_adi":"admin",
    "admin_eposta":"admin@demo.local",
    "admin_parola":"changeme123"
  }'
```

Sonra `http://localhost:8000/login` üzerinden giriş yap. `/integrations`
sayfasından **"+ Demo Verisi Yükle"** ile sentetik liman verisini yüklersen
tüm modüller dolu hale gelir.

---

## Mimari

```
┌──────────────────────────────────────────────────────────────┐
│  Browser (HTML + Vanilla JS)                                 │
│  /landing  /login  /  /dashboard  /yard  /vezne  /ai/copilot │
└─────────────────┬────────────────────────────────────────────┘
                  │ HTTPS (Caddy reverse proxy)
                  ▼
┌──────────────────────────────────────────────────────────────┐
│  FastAPI (Python 3.11)                                       │
│  ┌──────────────┬─────────────┬────────────┬──────────────┐  │
│  │ Auth + JWT   │ Routes      │ Templates  │ AI Adapter   │  │
│  │ middleware   │ (50+ files) │ (Jinja2)   │ (Claude+AIS) │  │
│  └──────────────┴─────────────┴────────────┴──────────────┘  │
│  SSE event bus  │  Pydantic schemas  │  SQLAlchemy ORM       │
└─────────────────┬────────────────────────────────────────────┘
                  │
        ┌─────────┴──────────┐
        ▼                    ▼
   PostgreSQL 18       Anthropic API (opsiyonel)
   (35+ tablo)         AIS provider (opsiyonel)
                       OCR engine (opsiyonel)
```

Detaylı dökümantasyon için [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Geliştirme

### Test çalıştır

```bash
pytest tests/                    # Tüm testler (200+)
pytest tests/test_faz_2c.py -v   # Tek dosya
pytest tests/ -k "yard"          # Filter
```

### Production deploy

```bash
ssh user@server "cd /opt/quayt && git pull && docker compose build app && docker compose up -d app"
```

### Yeni modül ekleme

1. `app/models/<modul>.py` — SQLAlchemy model
2. `app/routes/<modul>.py` — FastAPI router
3. `app/templates/<modul>.html` — Jinja2 template (extend `base.html`)
4. `app/main.py` — router'ı `include_router` ile bağla
5. `tests/test_<modul>.py` — pytest

### AI özelliklerini etkinleştir

```bash
# .env
ANTHROPIC_API_KEY=sk-ant-...    # Claude Co-Pilot real mode
AIS_PROVIDER=aisstream
AIS_API_KEY=...
OCR_PROVIDER=tesseract
```

---

## Faz Geçmişi

| Faz | İçerik | Test | Durum |
|---|---|---|---|
| 2A | Vezne + Tahakkuk + ERP placeholder | 17 | ✅ |
| 2B | Yard + Gate + Berth + Equipment + Portal + SSE | 77 | ✅ |
| 2C | Operasyon (GYT/CFS/Sıvı/Talep/Puantor) | 8 | ✅ |
| 2D | UX Hub (Sidebar + Wallboard + Dashboard) | 10 | ✅ |
| 2E | Reports — 16 rapor + Excel/CSV | 13 | ✅ |
| 2F | Entegrasyonlar (Baplie EDI + Customs + Crane + Demo) | 12 | ✅ |
| 3 | AI (Co-Pilot + AIS + Predictive + OCR) | 18 | ✅ |
| 4 | Marka + SaaS + Landing | — | ✅ |

---

## Lisans

MIT License — bkz. [LICENSE](LICENSE).

## İletişim

- **Web:** [tos.quayt.io](https://tos.quayt.io)
- **E-posta:** info@quayt.io
- **GitHub Issues:** [eroglumurat2025-ops/quayt/issues](https://github.com/eroglumurat2025-ops/quayt/issues)

---

🤖 _Co-built with [Claude Code](https://claude.com/claude-code) — multi-phase agentic development._
