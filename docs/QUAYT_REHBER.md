# Quayt — Sistem İşleyiş Rehberi

**Versiyon:** v1.0 · **Son güncelleme:** 30 Nisan 2026
**Hedef okur:** Liman operasyon ekibi, finans, IT yöneticisi, müşteri/acente

---

## İçindekiler

1. [Sistem Genel Bakış](#1-sistem-genel-bakış)
2. [Kullanıcı Rolleri ve Yetkiler](#2-kullanıcı-rolleri-ve-yetkiler)
3. [Modül Haritası](#3-modül-haritası)
4. [Ana İş Akışları (Flowchart)](#4-ana-iş-akışları)
5. [Ekran Kullanım Rehberi](#5-ekran-kullanım-rehberi)
6. [API Endpoint Referansı](#6-api-endpoint-referansı)
7. [Yapılandırma & Ortam Değişkenleri](#7-yapılandırma--ortam-değişkenleri)
8. [Sorun Giderme & SSS](#8-sorun-giderme--sss)

---

## 1. Sistem Genel Bakış

**Quayt**, modern bir Terminal Operating System (TOS) — konteyner liman operasyonlarını uçtan uca yönetir.

```
┌─────────────────────────────────────────────────────────────┐
│                     PUBLIC (Login Yok)                       │
│  Landing • Konteyner Sorgu (/sorgu) • Talep Girişi (/talep) │
└─────────────────────────────────────────────────────────────┘
                            ↓ Giriş
┌─────────────────────────────────────────────────────────────┐
│                       AUTHENTICATED                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │ ADMIN PANEL  │  │ OPERATOR     │  │ MUSTERI/     │      │
│  │ - Kullanıcı  │  │ - Hub menüsü │  │ ACENTE       │      │
│  │ - Yetkiler   │  │ - Tüm ops    │  │ - Portal     │      │
│  │ - AnchorZone │  │ - Tahakkuk   │  │ - Gemi takip │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                    BACKEND SERVISLER                         │
│  FastAPI · PostgreSQL · APScheduler · ReportLab · ReadyMQ   │
└─────────────────────────────────────────────────────────────┘
```

### Teknoloji Yığını
- **Backend:** Python 3.11 + FastAPI + SQLAlchemy 2.0 + Alembic
- **DB:** PostgreSQL 18 (Row-Level Security ile multi-tenant)
- **Frontend:** Server-rendered HTML + Vanilla JS (modern, framework yok)
- **Background:** APScheduler (AIS sync, bildirim, otomatik iptal)
- **PDF:** ReportLab (tahakkuk, VGM belgesi)
- **Real-time:** SSE (Server-Sent Events) bildirimler
- **Deploy:** Docker Compose + Caddy (HTTPS) + GitHub Actions CI/CD

---

## 2. Kullanıcı Rolleri ve Yetkiler

### 2.1 Roller (User.rol)

| Rol | Kısaltma | Tipik Kullanım |
|---|---|---|
| **admin** | A | Sistem yöneticisi, her şeye erişir |
| **ust_yonetici** | ÜY | Üst yönetim (dashboard/wallboard/BI görür) |
| **operator** | OP | Operasyon ekibi (saha + rıhtım + tahakkuk) |
| **muhasebe** | MH | Mali raporlar, tahakkuk inceleme |
| **veznedar** | VZ | Vezne (tahsilat, kasa raporu) |
| **musteri** | MS | Acente / 1.şahıs müşteri (portal kullanır) |

### 2.2 Customer.tip — Müşteri Sınıfı (talep akışını etkiler)

| Tip | Anlam | Talep Kuralı |
|---|---|---|
| **acente** | Gemi acentesi (Maersk Türkiye, MSC, vs.) | Stuffing/Stripping için BL no zorunlu |
| **1_sahis** | İhracatçı / ithalatçı (kendi adına) | Standart, ödeme koşulu yok |
| **3_sahis** | Lojistik firması, alıcı | Ertesi gün için talep, gün sonuna ödeme |

### 2.3 Per-User Menü Yetkileri

Admin, her kullanıcı için **hangi menüleri görebileceğini ayrı ayrı seçer** (User.menu_yetkileri JSON). Sidebar/nav otomatik filtrelenir; URL elle yazılsa bile backend route guard 403 döner.

```
Admin → /admin/kullanicilar → Yeni Kullanıcı
  → Menü Erişimleri checkbox grid:
    □ Saha Operasyon (CFS, Talepler, Puantor, Kapı, Tartım, Yard, Konteynerler)
    □ Rıhtım Operasyon (Manifestolar, GYT, Berth, Ekipman, Sıvı Yük, Gemiler)
    □ Tarife (Hizmetler, Müşteriler, Vezne, Hesaplar, Cari)
    □ Raporlar / Entegrasyonlar / AI Asistan
    □ Yönetim (Dashboard, Wallboard, BI, Kullanıcılar, Demir Alanları)
```

---

## 3. Modül Haritası

### 3.1 Ana Modüller

```
SAHA OPERASYON                   RIHTIM OPERASYON
├── CFS (stuffing/stripping)    ├── Manifestolar (gemi+BL+konteyner yükleme)
├── Talepler (hizmet)            ├── GYT (gemi yanaşma talebi)
├── Puantor (kontrol noktası)    ├── Berth (rıhtım Gantt)
├── Kapı / Gate (in/out + EIR)   ├── Ekipman (RTG, RMG, vinç)
├── Tartım / Kantar (VGM)        ├── Sıvı Yük (tank + tahliye)
├── Yard / Saha (blok+slot)      └── Gemiler (sicil)
└── Konteynerler (sicil)

TARİFE & FİNANS                  YÖNETİM
├── Hizmetler (kod+yıllık tarife)├── Dashboard (KPI canlı)
├── Müşteriler (cari hesap)      ├── Wallboard (TV ekranı)
├── Vezne (tahsilat)             ├── BI Dashboard (Chart.js)
├── Hesaplar (multi-service)     ├── Kullanıcı Yönetimi
└── Cari (acente onaylı, açık)   └── Demir Alanları (anchor polygon)

DİĞER
├── Raporlar (16+ rapor, Excel)
├── Entegrasyonlar (EDI, gümrük, demo)
├── AI Asistan (Claude + AIS + OCR)
└── Müşteri Portalı (acente/3.şahıs)
```

### 3.2 Public Modüller (login YOK)

```
/                Landing — anasayfa, demo CTA
/landing         (alias)
/sorgu           Konteyner / BL sorgu
/talep           Hizmet talep girişi (3.şahıs)
/login           Giriş ekranı
/about           Hakkımızda
/demo            Demo iste
/api/public/track       — Konteyner sorgu API
/api/public/request     — Public talep API
```

---

## 4. Ana İş Akışları

### 4.1 Konteyner Hayat Döngüsü

```mermaid
graph LR
    A[Manifesto Yükle<br/>EDI/Excel] --> B[BL & Konteyner<br/>Otomatik Ayrıştır]
    B --> C{Konteyner<br/>Limanda?}
    C -->|Tahmini geliş| D[Yard'a Pre-Allocate]
    C -->|Geldi| E[Gate-In + EIR<br/>Hasar/Mühür Kontrol]
    E --> F[Yard Slot<br/>Yerleştir]
    F --> G{Hizmet<br/>Talebi?}
    G -->|İç boşaltma| H[CFS]
    G -->|Tartım| I[Kantar/VGM]
    G -->|Muayene| J[Hizmet Talebi]
    H --> K[Tahakkuk]
    I --> K
    J --> K
    K --> L[Acente Onay]
    L -->|Onay| M[Cari Açıldı]
    M --> N[Tahsilat]
    N --> O[Gate-Out + EIR<br/>Çıkış Kontrolü]
```

### 4.2 Acente Tahakkuk Onay Akışı (Yeni — Sprint 5)

```
┌─────────────┐      ┌──────────────┐      ┌─────────────┐
│ TARİFE BİRİMİ │ ──> │ ACENTE        │ ──> │ FİNANS      │
│ (operator)    │     │ (musteri rolu)│     │ (veznedar)  │
└─────────────┘      └──────────────┘      └─────────────┘
      │                     │                     │
      │ Hesap → Tahakkuk    │                     │
      │ Acente'ye Gönder    │                     │
      ├─────────────────>   │                     │
      │                     │ Portal'da görür      │
      │                     │ ✅ Onayla / ✕ Reddet│
      │                     │                     │
      │ ◄─── RED + sebep    │                     │
      │     (düzelt)        │                     │
      │                     │                     │
      │ ─── ONAY ──> CARİ ACILDI ──>              │
      │                     │      Cari listede   │
      │                     │      görünür         │
      │                     │                     │ Vezne: tahsilat
      │                     │                     │ Bakiye = 0
      │                     │                     │ Cari KAPALI
```

### 4.3 3. Şahıs Müşteri Talep Akışı (Public)

```
T+0 (bugün)                    T+1 (yarın)
─────────────────────────      ─────────────────────────
9:00  /talep formu          ─> Operatörün
      Konteyner: TCLU123       /talepler ekranında görür
      Hizmet: İlaçlama         "Ödeme: Beklemede" rozeti
      Tarih: T+1                     │
                                     ▼
                               9:30  Operatör müşteriyi
                                     arar, ödeme alır
                                     "Ödeme Onayla" butonu
                                     ─> odeme_durumu=onayli
                                     ─> Programa girer
                                     │
                                     ▼
                               Ertesi gün 17:00
                               Eğer hala ödeme yoksa
                               Scheduler otomatik:
                               "İptal — ödeme yapılmadı"

Eğer T+0 17:00 sonrası geldi:  Talep T+2'ye atılır
```

### 4.4 AIS Gemi Takip & Bildirim Akışı

```
Acente Portal → 🛰 Gemi Takip → IMO 9876543 ekle
       │
       ▼
APScheduler her 10 dk
       │
       ├─> aisstream.io / mock
       │   pozisyon çekilir
       │   VesselPosition kayıt
       │
       ▼
Zone Algoritması (haversine + polygon)
       │
       ├─> 50 NM dışı  → far
       ├─> 20 NM       → approaching ✓ Bildirim
       ├─> Anchor poly → anchor      ✓ Bildirim ⚠ Operasyon hazırlığı
       └─> 0.5 NM      → berthed     ✓ Bildirim ✓ Yanaştı
       │
       ▼
Notification Dispatcher (her 2 dk)
       │
       ├─> 📧 Email (zone-spesifik şablon TR)
       └─> 📡 In-app SSE event
       │
       ▼
Operasyon Dashboard
"🛰 Yaklaşan Gemiler" widget
+ "+ GYT Aç" butonu (anchor için)
```

### 4.5 Gate-In + EIR (Equipment Interchange Receipt) Akışı

```
1. /gate → "Gate-In Kaydet"
   - Konteyner ara
   - Tır plaka, sürücü, nakliye firması, acente
   - Kapı no
   ↓
2. Gate event kaydı oluştu
   ↓
3. EIR popup OTOMATİK açılır
   - 🔒 Mühür: var/yok, no, durum (sağlam/kırık)
   - 🔍 6 bölge checkbox (ön/arka/sol/sağ/üst/alt)
   - Hasar varsa açıklama textarea açılır
   - Genel sınıf: A/B/C/D
   ↓
4a. Kullanıcı "EIR Kaydı Yap"
   - container_interchanges tablosuna yazılır
   - Hasar varsa EventLog WARNING seviyesi
   - Canlı olaylarda bildirim
   ↓
4b. Kullanıcı "Atla (kontrol etmedim)"
   - Gate event kalır, EIR yok
   - Sonradan eklenebilir (audit warning)
```

---

## 5. Ekran Kullanım Rehberi

### 5.1 Public Ekranlar

#### A) Anasayfa (`/`, `/landing`)
**Kim:** Ziyaretçi (login yok), kullanıcı (login varsa hub'a otomatik)
**Yapı:**
- Üst nav: Logo + Sorgula + **Talep Gir** + Demo + Giriş
- Hero: Konteyner gemisi arka plan + tagline + iki CTA:
  - 🔎 Konteyner/BL Sorgula formu (gerçek zamanlı)
  - 📋 Talep Gir linki
- Stats: 25+ modül, 16 rapor, 300+ test, AI co-pilot
- Features grid: 12 özellik kartı
- Modules: 25+ modül listesi
- Footer: kontakt, sosyal, KVKK

#### B) Konteyner Sorgu (`/sorgu`)
**Kim:** 3. şahıs müşteri, lojistik firması, alıcı
**Akış:**
1. Tab seç: 📦 Konteyner No / 📋 BL No
2. Numarayı yaz (en az 3 karakter)
3. "Sorgula" tıkla
4. Sonuç kartı:
   - Stats banner: ardiye günü, hizmet sayısı, ağırlık
   - Konteyner detayı: tip, sınıf, durum, rejim
   - Gemi: ad, IMO, sefer, geliş tarihi
   - Yard pozisyonu (saha'daysa): blok/slot kodu
   - Verilen hizmetler tablosu (kesinleşmiş hesaplardan)

**Güvenlik:** Rate limit 20 istek/dk/IP, hassas alanlar (fiyat/müşteri/fatura no) gizli.

#### C) Talep Girişi (`/talep`)
**Kim:** 3. şahıs müşteri (login yok)
**Form alanları:**
- 🏢 **Müşteri Bilgileri** (zorunlu)
  - Firma ünvanı, ilgili kişi, telefon
  - Opsiyonel: e-posta, vergi no
- 📦 **Konteyner/BL** (en az biri zorunlu)
  - Konteyner no (TCLU1234567 formatında)
  - BL no
- 🔧 **Talep Detayı**
  - Hizmet tipi (10 seçenek): İç Boşaltma, İç Dolum, Konteyner Dolu Çıkış, Muayene, Tam Tespit, Aktarma Kapalı Depoya, İlaçlama, Yıkama, Tamir, Numune Alma
  - Planlanan tarih (default: T+1, eğer ≥17:00 ise T+2)
  - Başlık + açıklama

**Sonuç:** Talep numarası dönülür (TLP-YYYYMMDD-NNN), ödeme uyarısı gösterilir.

### 5.2 Authenticated Ekranlar

#### D) Hub (`/`, login sonrası)
**Yapı:**
- Sol sidebar: 7 kategori (Saha/Rıhtım/Tarife/Raporlar/Entegrasyonlar/AI/Portal) + Yönetim
- Üst nav: Geri / Ana Menü / Dashboard / Wallboard / BI / Kullanıcılar / Çıkış
- Ana içerik: 22 modül kartı (turkuaz tek tona)
- Her kart: ikon + başlık + açıklama + canlı stats

#### E) Yard / Saha (`/yard`)
**Kim:** Operatör (saha)
**Yapı:**
- Sol pane: Blok listesi (kod, kapasite, doluluk %)
- Sağ pane: Slot ızgarası (sıra×kolon)
- Üst butonlar: Raporlar / **⛶ Büyüt** / ✏ Düzen Modu / + Yeni Blok

**Slot tıklama akışı:**
1. Boş slota tıkla → "Konteyner Yerleştir" modal açılır
2. Konteyner ara (en az 4 karakter) → öneriler listesi
3. Konteyner seç → "Yerleştir" tıkla
4. Yard atama yapıldı

**Pre-select akışı (yeni):**
- Manifesto detail veya container detail sayfasında **"📦 Yard'a"** butonu → `/yard?container_no=XXX`
- Yard sayfasında turkuaz banner: *"🎯 TCLU1234567 yerleştirilmek üzere — bir slota tıklayın"*
- Slot tıklayınca modal'da konteyner ZATEN seçili

**Düzen Modu:**
- Boş hücreye tıkla → yeni slot ekle modal
- Mevcut slota hover → kırmızı × → tek tıkla sil
- "📐 Tüm bloğu kompakt yap" — boşlukları sıkıştır

**Büyüt Modu:**
- Sidebar gizli, navbar durur
- Slot'lar JS ile satıra eşit dağıtılır (min 48px max 120px)
- Yatay scroll yok, mutlaka tek ekrana sığar
- ESC veya "⤢ Küçült" ile çıkış

#### F) Gate (`/gate`)
**Kim:** Operatör (kapı)
**Yapı:** Tabbed ekran
- ↘ Gate-In sekmesi
  - Konteyner ara, tır plaka (zorunlu), sürücü, kimlik, nakliye, acente, kapı no
  - "Gate-In Kaydet" → otomatik **EIR popup** açılır

**EIR Popup (yeni):**
- 🔒 Mühür: durum dropdown (yok/sağlam/kırık), no input
- 🔍 6 bölge checkbox: ön/arka/sol/sağ/üst/alt
  - Bölge işaretlenince hasar açıklama textarea aşağıda açılır (sarı border)
- Genel sınıf dropdown: A_temiz / B_hafif / C_orta / D_agir
- Genel notlar
- Butonlar: "Atla", "İptal", "✓ EIR Kaydı Yap"

- ↗ Gate-Out sekmesi
  - Saha'daki konteynerler listesi
  - Konteyner seç → "Gate-Out Kaydet"
  - Yard atama otomatik kapanır (gate_out_tarihi = şimdi)

#### G) Tartım / Kantar (`/tartim`)
**Kim:** Operatör (kantar)
**Yapı:** İki büyük buton: **Kantar Firmaları** / **+ Yeni Tartım**
- Kantar Firmaları: master data — vergi no, ünvan, kantar no, DGM operatör no, lokasyon, yöntem
- Yeni Tartım modal:
  - Kantar firması seç (settings'den)
  - Konteyner no (otomatik DB ile eşleşme)
  - Pay load, dara, **doğrulanmış brüt kg** (VGM değeri — zorunlu)
  - Yükleneceği terminal, yükleten ünvan/VKN
  - Operatör TC + ad, araç plaka, araç boş kg
  - Notlar
- Kayıt sonrası **PDF otomatik açılır** (T.C. DGM resmi format — VGM belgesi)
- Tabloda her satırda 📄 PDF butonu (sonradan görüntüle)

#### H) Hizmet Talepleri (`/talepler`)
**Kim:** Operatör, admin (operasyon)
**Yapı:**
- Üst butonlar: + Yeni Talep / 📅 **Ertesi Gün Programı**
- Filtreler: durum, öncelik, kategori (10 operasyon + 6 genel)
- Tablo kolonları: Talep No, Kategori, Başlık, Müşteri (tip emoji 🏢👥👤), Konteyner/BL, Plan, Öncelik, Durum, Ödeme, Eylemler

**Eylem butonları her satırda:**
- 📋 Detay görüntüle
- ✎ Düzenle (tamamlanmamış için)
- ✕ İptal
- $ Onayla (3.şahıs ödeme bekleyen için)

**Ertesi Gün Programı modal:**
- Tarih seç (default: yarın)
- Detaylı liste:
  - Sadece **ödeme onaylı + iptal/tamamlanmamış** talepler
  - Kategori bazlı gruplu (örn "İç Boşaltma — 3 adet")
  - Müşteri tip emojisi, BL/konteyner ref, başlık+detay, öncelik
- 🖨 Yazdır butonu (print stylesheet)

**Public talep otomatik aktarımı:**
- `/talep` (login yok) sayfasından gelen talepler bu listede otomatik görünür
- iletisim_adi alanında firma ünvanı, customer_id NULL
- Operatör "Ödeme Onayla" tıklayınca programa girer

#### I) Müşteri / Acente Portalı (`/portal`)
**Kim:** musteri rolü
**9 sekme (sıralı):**

1. **🚢 Gemilerim** — müşterinin konteynerlerinin olduğu unique gemiler (kart görünümü)
2. **🛰 Gemi Takip (AIS)** — IMO ile takibe al, gerçek zamanlı pozisyon
3. **🔔 Bildirim Geçmişi** — zone değişiklikleri timeline (yaklaşma, demir, yanaşma)
4. **🔴 Canlı Operasyon** — aktif gemilerin ilerleme yüzdesi (30 sn auto-refresh)
5. **✅ Onay Bekleyen** (badge ile sayım) — tarife biriminden onaya gelen tahakkuklar
6. **📩 Taleplerim** — gönderilen talepler + + Yeni Talep butonu
7. **📦 Konteynerler** — kendi konteynerleri (sahadaki / çıkmış filter)
8. **📋 Hesaplar** — multi-service hesap motoru çıktıları
9. **🧾 Tahakkuklar** — tahakkuk listesi + PDF/Excel
10. **💳 Tahsilatlar** — ödeme geçmişi

#### J) Cari Hesaplar (`/cari`)
**Kim:** veznedar, operator, admin (finans)
**Yapı:**
- Stats kartları:
  - Açık Cari (adet)
  - Toplam Bakiye (USD)
  - Tahsil Edilen
  - Toplam Tahakkuk
- Tablo: Fatura No, Müşteri (tip emoji), Toplam, Tahsil, Bakiye, Durum (Kapalı/Kısmi/Açık), Onay tarihi, PDF link

**Kim ne yapar:**
- Tarife birimi: tahakkuk üretir
- Operatör: tahakkuğu Acente'ye gönderir
- Acente (musteri rolü): portal'da onaylar/reddeder
- Onay sonrası bu listede görünür
- Vezne: tahsilat alır, Payment kaydı olur
- Bakiye otomatik düşer; 0 olunca durum "Kapalı"

#### K) Admin Kullanıcı Yönetimi (`/admin/kullanicilar`)
**Kim:** admin
**Yapı:**
- Üst nav: + Yeni Kullanıcı
- Filtreler: arama, rol, aktif/pasif
- Tablo: kullanıcı adı, ad soyad, email, rol, müşteri, menü yetkisi sayısı, durum, son giriş, eylemler

**Yeni/Düzenle modal:**
- Temel: kullanıcı adı, email, ad soyad, şifre, rol
- Müşteri seç (sadece musteri rolü için)
- Aktif checkbox
- 📋 **Menü Erişimleri** — 8 kategori checkbox grid:
  - Her kategoride "Tümünü seç/bırak" tek tıkla
  - Boş bırakırsa rol-bazlı default

**Eylemler:**
- ✎ Düzenle
- 🔑 Şifre Sıfırla (yeni şifre belirle, eski oturumlar geçersizleşir)
- ✕ Sil (soft delete: aktif=false + token revoke)

#### L) Demir Alanları (`/admin/demir-alanlari`)
**Kim:** admin
**Amaç:** AIS tracker bu polygon'lara giren gemileri "demirde" işaretleyip aboneye bildirim gönderir
**Yapı:**
- Tablo: kod, ad, liman, tip, polygon nokta sayısı, durum
- + Yeni / ✎ Düzenle / ✕ Sil

**Yeni/Düzenle modal:**
- Kod (unique, örn `MOMBASA_OUTER`)
- Ad
- Liman kodu (PORT_COORDS dropdown)
- Polygon textarea — her satıra `lat,lon` (min 3 nokta)
- Anlık nokta sayacı + validation
- Tip: demir / beklemede / pilot

#### M) Dashboard (`/dashboard`)
**Kim:** üst yönetici, admin
**Yapı:**
- 8 KPI kartı: yard doluluk, bugün tahsilat, gate, aktif yanaşma, GYT, CFS, talep, sıvı tank
- 🛰 Yaklaşan Gemiler widget (yeni — AIS):
  - Aktif takipteki gemiler
  - Zone-renkli badge (yanaşan, demirde, planlı)
  - "+ GYT Aç" butonu (anchor/approaching için)
  - 30 sn auto-refresh
- Son hesaplar tablosu
- Modül kullanım barları (7 gün)
- Canlı olaylar (SSE stream)

---

## 6. API Endpoint Referansı

### 6.1 Auth
```
POST /api/auth/login          — kullanıcı adı + şifre
POST /api/auth/logout         — token revoke
GET  /api/auth/me             — aktif kullanıcı bilgisi
```

### 6.2 Public (login YOK)
```
GET  /api/public/track?konteyner_no=X            — konteyner sorgu (rate: 20/dk)
GET  /api/public/track?bl_no=Y                   — BL sorgu
POST /api/public/request                         — public talep girişi (rate: 10/dk)
```

### 6.3 Portal (musteri rolü)
```
GET  /api/portal/my-account              — özet
GET  /api/portal/my-customer-info        — müşteri tipi + ünvan
GET  /api/portal/my-vessels              — gemilerim
GET  /api/portal/my-tracked-vessels      — AIS takip listesi
POST /api/portal/track-vessel            — yeni takip
DELETE /api/portal/track-vessel/{id}     — takipten çıkar
GET  /api/portal/my-vessel-events        — bildirim geçmişi
GET  /api/portal/my-operations           — canlı operasyon
GET  /api/portal/my-requests             — taleplerim
POST /api/portal/request                 — yeni talep (login'li)
GET  /api/portal/my-containers           — konteynerlerim
GET  /api/portal/my-calculations         — hesaplarım
GET  /api/portal/my-invoices             — tahakkuklarım
GET  /api/portal/pending-approval-invoices  — onay bekleyenler (yeni)
POST /api/portal/invoices/{id}/approve   — onayla
POST /api/portal/invoices/{id}/reject    — reddet (sebep)
GET  /api/portal/my-payments             — ödemeler
```

### 6.4 Operasyon (operator+)
```
GET    /api/service-requests/                    — tüm talepler (filtreli)
POST   /api/service-requests/                    — yeni talep
PATCH  /api/service-requests/{id}                — düzenle
POST   /api/service-requests/{id}/cancel         — iptal
POST   /api/service-requests/{id}/odeme-onay     — ödeme onay/iptal
GET    /api/service-requests/program?tarih=...   — günlük program raporu
POST   /api/service-requests/{id}/assign         — kullanıcıya ata
POST   /api/service-requests/{id}/start          — başlat
POST   /api/service-requests/{id}/resolve        — çöz
```

### 6.5 Yard
```
GET  /api/yard/blocks                  — bloklar
POST /api/yard/blocks                  — yeni blok
GET  /api/yard/blocks/{id}/grid        — slot ızgarası
POST /api/yard/assignments             — slot ata
POST /api/yard/assignments/{id}/release — slot serbest bırak
GET  /api/yard/assignments?...         — atama listesi (filter)
```

### 6.6 Gate + EIR
```
GET  /api/gate/events                  — gate olayları
POST /api/gate/events/in               — gate-in
POST /api/gate/events/out              — gate-out
POST /api/interchange                  — EIR oluştur (gate event sonrası)
GET  /api/interchange/by-gate-event/{id} — EIR detay
```

### 6.7 Tahakkuk + Cari (yeni)
```
GET  /api/invoices                              — liste
GET  /api/invoices/{id}                         — detay
POST /api/calculations/{id}/invoices            — yeni tahakkuk
POST /api/invoices/{id}/mark-sent               — ERP'ye gönderildi
POST /api/invoices/{id}/acente-gonder           — acente onayına
POST /api/invoices/{id}/acente-onayla           — acente onay (yeni)
POST /api/invoices/{id}/acente-reddet           — acente red (yeni)
GET  /api/invoices/cari/list                    — açık cari (yeni)
GET  /api/invoices/{id}/pdf                     — PDF indir
```

### 6.8 AIS / Gemi Takip
```
GET  /api/vessels                       — gemiler
GET  /api/vessels/{imo}                 — gemi detay
POST /api/vessels                       — yeni gemi (manuel)
GET  /api/admin/anchor-zones            — demir alanları (admin)
POST /api/admin/anchor-zones            — yeni zone
PATCH /api/admin/anchor-zones/{id}      — düzenle
DELETE /api/admin/anchor-zones/{id}     — sil
GET  /api/dashboard/incoming-vessels    — yaklaşan gemiler widget (yeni)
```

### 6.9 Admin
```
GET  /api/admin/users                — kullanıcı listesi
POST /api/admin/users                — yeni kullanıcı
PATCH /api/admin/users/{id}          — düzenle
DELETE /api/admin/users/{id}         — soft delete
POST /api/admin/users/{id}/reset-pwd — şifre sıfırla
```

---

## 7. Yapılandırma & Ortam Değişkenleri

### 7.1 Production (.env dosyası)

```bash
# === DB ===
DATABASE_URL=postgresql://quayt_user:PAROLA@db:5432/quayt

# === Auth ===
SECRET_KEY=secret-string-buraya
COOKIE_SECURE=true
COOKIE_SAMESITE=lax

# === AIS (gerçek için) ===
AIS_PROVIDER=aisstream      # mock | aisstream | marinetraffic
AIS_API_KEY=...              # aisstream'den alınan
AIS_SCHEDULER_ENABLED=true   # background sync aktif mi
AIS_SYNC_INTERVAL_MIN=10     # her N dakika
NOTIF_INTERVAL_MIN=2         # bildirim dispatch sıklığı

# === Email (bildirim) ===
EMAIL_PROVIDER=smtp           # mock | smtp | sendgrid
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=...
SMTP_PASS=...
SMTP_FROM=quayt@quayt.io

# === LLM (AI Co-Pilot) ===
ANTHROPIC_API_KEY=sk-ant-...

# === OCR (konteyner/plaka) ===
OCR_PROVIDER=mock            # mock | tesseract | google_vision

# === Sentry (error tracking) ===
SENTRY_DSN=https://...
SENTRY_ENVIRONMENT=production

# === Rate Limit ===
RATE_LIMIT_ENABLED=true
```

### 7.2 AIS Mock'tan Gerçeğe Geçiş

**Şu an:** `AIS_PROVIDER=mock` → sahte rastgele Afrika koordinatları döner

**aisstream.io ücretsiz key:**
1. https://aisstream.io/ → Sign up
2. Dashboard → API Key kopyala
3. Production sunucuda:
   ```bash
   ssh root@206.81.27.66
   cd /opt/quayt
   nano .env
   # AIS_PROVIDER=aisstream
   # AIS_API_KEY=abc123...
   docker compose restart app
   ```
4. Doğrulama: `/ai` → Adapter Durumu → AIS satırı yeşil tikle

### 7.3 Background Job'lar (APScheduler)

| Job | Sıklık | Görev |
|---|---|---|
| `ais_sync` | 10 dk | Aktif takipler için pozisyon çek + zone transition |
| `notification_dispatcher` | 2 dk | Bekleyen VesselEvent'leri email + in-app gönder |
| `cancel_unpaid_3sahis` | Her gece 00:05 | 3.şahıs ödenmemiş yarınki taleplerini iptal et |

---

## 8. Sorun Giderme & SSS

### 8.1 Sık Sorulan

**S: Login olamıyorum.**
C: Admin (`/admin/kullanicilar`) → kullanıcının "aktif" mi? Şifre sıfırla. Pasif kullanıcı = giriş yok.

**S: Acenteler hangi rolle yaratılmalı?**
C: Rol = `musteri`, Müşteri = ilgili acente firması, Customer.tip = `acente`. Menü yetkisi: sadece Müşteri Portalı (otomatik eklenir).

**S: 3.şahıs müşteri ekrana giriyor mu?**
C: Hayır, login yapmaz. `/talep` adresinden direkt talep gönderir. Sistem sadece firma ünvanı + telefon ile takip eder. Operatör onaylar.

**S: "Mock" görüyorum, gerçek AIS gelmiyor.**
C: `AIS_PROVIDER=aisstream` + `AIS_API_KEY=...` env'de yok. Bkz. 7.2.

**S: Gemiler dashboard'da görünmüyor.**
C: Bir acente IMO girip takip eklemeli. APScheduler 10 dk içinde pozisyon çekmeye başlar.

**S: Tahakkuk PDF'i bozuk.**
C: ReportLab Türkçe karakter problemi. /api/invoices/{id}/pdf — server log'a bakın, font bulunamıyorsa `requirements.txt` reportlab güncellenmeli.

### 8.2 Test Akışları

**A. Tam End-to-End Test (operator perspective):**
1. `/admin/kullanicilar` → bir musteri kullanıcı yarat (acente firma ile)
2. `/manifests` → manifest yükle veya seed kullanılan
3. `/yard` → blok seç, slot tıkla, konteyner yerleştir
4. `/gate` → gate-in kaydet, EIR popup → mühür + hasar yok → kaydet
5. `/tartim` → VGM kaydı, PDF indir
6. `/calculations` → hesap oluştur, kalem ekle, kesinleştir
7. Tahakkuk oluştur → "Acente'ye Gönder"
8. (Acente kullanıcı) `/portal` → ✅ Onay Bekleyen → Onayla
9. `/cari` → açık cari listesinde görünmeli
10. `/vezne` → tahsilat al → bakiye düşer

**B. Public Akış:**
1. Tarayıcı incognito
2. https://tos.quayt.io/ → landing
3. "🔎 Konteyner Sorgula" → konteyner no yaz → sorgula
4. "📋 Talep Gir" → form doldur → gönder
5. Talep numarası dön, /talepler operasyon ekranında görüsün

**C. AIS Akış:**
1. Admin: `/admin/demir-alanlari` → polygon tanımla (Mombasa örnek)
2. Acente: `/portal` → 🛰 Gemi Takip → IMO 9876543 ekle
3. 10 dk bekle (veya manuel scheduler trigger)
4. `/portal` → 🔔 Bildirim Geçmişi → zone değişiklikleri görünür
5. `/dashboard` → "🛰 Yaklaşan Gemiler" widget → "+ GYT Aç" butonu

### 8.3 Production Bakım

**Log kontrol:**
```bash
ssh root@206.81.27.66
cd /opt/quayt
docker compose logs --tail=200 app
docker compose logs --tail=100 caddy
```

**Yedek:**
```bash
# Otomatik daily backup (scripts/backup.sh)
# /var/backups/quayt-YYYYMMDD.sql.gz
ls -la /var/backups/ | tail -10
```

**Migration manuel:**
```bash
docker compose exec -T app python -m app.cli alembic_upgrade
```

**Restart:**
```bash
docker compose restart app   # sadece backend
docker compose restart caddy # reverse proxy
docker compose down && docker compose up -d  # tam restart
```

---

## Ek: Hızlı Referans Kart

```
🌐 Public URL'ler                  🔐 Roller
  /                Anasayfa          admin           — sistem yöneticisi
  /sorgu           Konteyner sorgu   ust_yonetici    — KPI/dashboard
  /talep           Talep gir         operator        — saha+ofis ops
  /login           Giriş             muhasebe        — mali okur
                                     veznedar        — tahsilat
👤 Login sonrası                     musteri         — portal (acente)
  /                Hub modül menü
  /portal          Müşteri/acente    📂 Customer.tip
  /yard            Saha                acente          — gemi acentesi
  /gate            Kapı + EIR          1_sahis         — kendi adına
  /tartim          VGM/Kantar          3_sahis         — alıcı, lojistik
  /talepler        Hizmet talepleri
  /cari            Açık cari hesap   ⚓ AIS Zone'lar
  /admin/...       Yönetim             far          — 50 NM (perimeter)
                                       approaching  — 20 NM (yakın)
🤖 Background                          anchor       — polygon (demir)
  AIS sync   10 dk                     berthed      — < 0.5 NM (yanaştı)
  Notif      2 dk
  3.şahıs    00:05
```

---

**Versiyon notu:** Bu rehber commit `0e0315f` itibarıyla güncel. Yeni özellikler eklendikçe güncellenir. Sorularınız için: admin kullanıcı paneli üzerinden veya RUNBOOK.md (operasyonel) ve ARCHITECTURE.md (teknik) belgelerine bakın.
