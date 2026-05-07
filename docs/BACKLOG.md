# Quayt — Backlog (yapilacaklar)

> Yapilacak/duzeltilecek/eklenmesi gereken maddeler. Onceliğe gore siralidir.

---

## 🟢 SIRADAKI (User talebi — 2026-05-05/06)

**User notu:** "Yol haritamiz bu sekilde. Duzeltmeler bitince buradan devam edecegiz."

### Aktif duzeltmeler (oncelikli)

- [ ] **Drag-drop bug**: POD listesinden surukle bos slot'a birakma calismiyor.
      User raporu: "konteyner suruklenebiliyor ama slota birakmiyor".
      Inceleme: dropOn icinde dragType getter sorunu olabilir,
      bdm-cell empty drop target attribute'lari kontrol edilmeli.
- [ ] LoadList mimarisi end-to-end test (BAPLIE -> Bos Klonla -> COPRAR -> drag-drop -> teyit)
- [ ] Sefer Plan Reset butonu test
- [ ] CFS detay modal modul testi (multi-konteyner + posta bekleme)

### YOL HARITASI (User onayli, duzeltmeler bittikten sonra)

#### 🟦 Asama 1 — Production hardening (SIRADAKI)

**Faz 15 — Performance + DR**  ✅ TAMAMLANDI (2026-05-08)
- [x] 15.1: Yuk testi — k6 scripts (smoke/dashboard/stress) + bench.sh wrapper
- [x] 15.2: DB index audit + 33 yeni index (28 FK + 5 hot filter; 3 stale temizlendi)
- [x] 15.3: In-process cache layer (Redis-ready abstraction; dashboard 3 endpoint cache)
- [x] 15.4: Backup verification + haftalik restore drill + cron auto-install + /health/backup
- [x] 15.5: Staging environment + deploy workflow + .env.staging.example + seed_demo CLI

**Bonus** (2026-05-08):
- [x] Faz 7 tahakkuk pre-existing test failure fix (actual_arrival -> ata)

**Faz 16 — Kontrollu Deploy** ✅ TAMAMLANDI (2026-05-08)
> Eski Compliance icerigi Faz 17'ye tasindi. Kullanici geri bildirimi:
> "Guncelleme yapinca program duruyor. Onayli kontrollu deploy yapalim."

- [x] 16.1: Maintenance mode altyapisi (file-based + middleware)
       /var/lib/quayt/MAINTENANCE dosyasi, /maintenance HTML sayfasi,
       countdown UI, otomatik redirect-on-recovery
- [x] 16.2: Pending update mekanizmasi (UPDATE_PENDING.json)
       scripts/stage-update.sh — git fetch + commit metadata yazar
- [x] 16.3: Admin UI bildirim + apply sayfasi
       Header badge (sadece admin), /admin/system-update sayfasi
       commit detay + apply buton + status polling
- [x] 16.4: Apply mekanizmasi (kontrollu kisa bakim)
       scripts/apply-update.sh — maintenance ac, checkout, build,
       migration, health, maintenance kapa, status update
- [x] 16.5: Public maintenance polling endpoint
       /api/admin/system-update/maintenance-status — auth gerekmez
       /maintenance sayfasi sistem geri gelinecek polling yapar
- [x] 16.6: CI workflow degisikligi
       deploy step -> stage step (sadece stage-update.sh calistirir,
       fallback ile eski akisa donus var)
- [x] 16.7: 14 yeni test (test_faz_16_deployment.py)

**Faz 17 — Compliance** ✅ TAMAMLANDI (2026-05-08)
- [x] 17.1: KVKK — retention policy + cleanup + user export + anonymize
- [x] 17.2: ISO 27001 — secret rotation reminder
- [x] 17.3: ISPS Code — ziyaretci kayit log

#### 🟨 Asama 2 — Pazar genisleme (4-8 ay)

**Faz 18 — EDI + ERP** ✅ TAMAMLANDI (2026-05-08)
- [x] 18.1: Outbox pattern + dispatcher + handlers (gumruk_edi, erp_logo/sap/mikro, vts, webhook)
- [x] 18.2: Idempotency + exponential backoff + DLQ
- [x] 18.3: Admin endpoint'ler (list, dispatch, retry, cancel)

**Faz 19 — Mobile** ✅ TAMAMLANDI (2026-05-08)
- [x] 19.1: PWA manifest.json + Service worker (cache + offline)
- [x] 19.2: Web Push subscription + handler (sw.js)
- [x] 19.3: Offline fallback page

**Faz 20 — Akilli operasyon** ✅ TAMAMLANDI (2026-05-08)
- [x] 20.1: ETA prediction (haversine + weather factor)
- [x] 20.2: Yard slot optimization (POD/iso_tip/agirlik bazli skor)
- [x] 20.3: Crane suggestion (yuk dengelemesi)
- [x] 20.4: Operation anomaly detection (z-score)
- [x] 20.5: Customer churn (inactive 90+ gun)

#### 🟥 Asama 3 — SaaS scale (6-12 ay)

**Faz 21 — Multi-tenant business** ✅ TAMAMLANDI (2026-05-08)
- [x] 21.1: Tenant onboarding wizard (POST /api/saas/onboard)
- [x] 21.2: Plan tiers (free/pro/enterprise) + feature gating
- [x] 21.3: White-label (logo, renk) — sadece enterprise
- [x] 21.4: Multi-language i18n (TR/EN/AR/RU)

**Faz 22 — Sektor raporlari** ✅ TAMAMLANDI (2026-05-08)
- [x] 22.1: Gumruk konteyner hareket dokumu (CSV/JSON)
- [x] 22.2: Gumruk yuk/BL dokumu
- [x] 22.3: Aylik sektor istatistik
- [x] 22.4: Acente operasyon ozeti

#### 🔵 Asama 4 — Saha donanim entegrasyonu (donanim sipariş bekliyor)

**Faz 23 — Endustriyel El Terminali (mukemmel kurgu)**

> **DURUM:** ⏸ BEKLEMEDE — kullanici cihaz siparisi verince haber verecek,
> o zaman gelistirme baslar. Plan tum detayiyla hazir.
>
> **Kabul:** Liman politikasi gereği saha personeli kişisel telefon kullanamaz.
> Sirket dayanikli endustriyel cihaz dagitir (Zebra TC52x onerilen). Kiosk
> modu (sadece Quayt acilir) + MDM uzak yonetim. Tum saha aksiyonlari el
> cihazi uzerinden yapilir; ofis ekranlari sadece izleme.

- [ ] **23.0: Cihaz secimi (donanim — kullanici karari)**
      - Marka/model: oneri Zebra TC52x (~1500$/cihaz)
      - Adet: vardiya puantor sayisi × 1.3 (yedek payi)
      - Aksesuar: askı, dock sarj, kilif, ek pil
      - MDM: StageNow (giris) / SOTI / Intune (gelismis)
      - Teslimat: 2-4 hafta (yazilim paralel ilerler)

- [ ] **23.1: Telsiz altyapisi — anlik guncelleme (1-2 gun)**
      Tum sayfalar SSE/WebSocket ile santrale bagli olsun. Sefer detay
      disinda Vardiya Yonetimi, IE, CFS, dashboard, el cihazi da anlik
      guncellensin. Bir tarafta olay → ilgili tum ekranlar 2 sn icinde
      yenilensin.

- [ ] **23.2: 8 yeni saha ekrani el cihazina (3-5 gun)**
      1. Konteyner tartim (barkod + kg + foto)
      2. Muhur kontrolu (bagimsiz ekran)
      3. Yard'da konteyner tasima
      4. Yukleme — BAPLIE outbound (slot bazli)
      5. Posta / mektup teslim (imza + foto)
      6. Bunker / su / atik (miktar + sayac foto)
      7. Pilot / romorkor saatleri
      8. Vinc degisimi

- [ ] **23.3: Saha-dostu arayuz (2-3 gun)**
      - Buton min 60×60 px (eldiven dostu)
      - Yuksek kontrast (gunes okunabilir)
      - Tek parmak akis (Basla → Tamamla)
      - Renk kodu (kirmizi/sari/yesil = bekliyor/calisiyor/bitti)
      - PIN login (4 hane) — kullanici/parola yok

- [ ] **23.4: Hardware barkod tetigi (1-2 gun)**
      Cihazin fiziksel tetiginden gelen barcode key event input'a injekte
      olsun. Konteyner no, muhur, IMO, plaka — hepsi tetikle okunsun.
      Yedek: kamera tarama (cihaz tetigi bozulursa).

- [ ] **23.5: PWA — kurulu uygulama gibi (1-2 gun)**
      manifest.json + service worker. Cihaza ikon kurulur, tam ekran acilir,
      Chrome cubugu gizli. Kiosk modunun on sarti.

- [ ] **23.6: Offline calisma (2-3 gun)**
      IndexedDB kuyruk: sinyal yokken aksiyonlar cihazda birikir, sinyal
      gelince otomatik senkron. Ekranda baglanti durumu rozeti
      (yesil/sari/kirmizi).

- [ ] **23.7: Push bildirim — telefon cingirak (1-2 gun)**
      Web Push API + service worker. Cihaz kilitli olsa bile yeni atama,
      acil is, vinc beklemesi, hasar tespit, mola/vardiya bildirimi
      ses+titresim+ekran uyandirir.

- [ ] **23.8: Kiosk + MDM teslim (1 gun + IT)**
      Quayt kiosk uyumlu (back tusu, exit kontrolu, otomatik logout).
      IT ekibi MDM ile cihazi tek-uygulama kilitler, uzak yonetir.
      Yeni gelistirme cikinca tum cihazlara otomatik push.

- [ ] **23.9: Cogul sunucu (sonra — Faz 15.3 ile birlikte)**
      In-memory event_manager → Redis pub/sub. Multi-worker scale icin.
      Tek liman + 30 puantore kadar gerek yok.

**Toplam tahmini sure:** 13-20 is gunu (3-4 hafta), donanim teslimati ile
paralel ilerletilebilir.

**Onerilen sira:** 23.1 → 23.2 → 23.3 → 23.4 → 23.5 → 23.6 → 23.7 → 23.8.
Sira degisken — kullanici cihaz teslim alindiginda baslangic adimini secer.

**Hatirlatma — bu session bitti dakika:**
- Son commit: f8ecd97 (CI ubuntu-24.04 + concurrency)
- CI sorunu: GitHub hosted runner havuzu — 'job not acquired' hatasi
- Yarin ilk kontrol: github.com/.../actions sayfasi yesil mi
- Yesilse production'a deploy edilmis sayilir, test et:
  Stowage tab > Bay'a tikla > 3-sutunlu modal acilmali (sol bay listesi,
  orta grid, sag POD listesi). Drag-drop modal icinde calismali.

---

## 🔴 P1 — Kritik (yarin yapilacak)

### 1. Acente ve 3. sahis talep girisleri — duzeltme + ekleme

**Tarih:** 2026-05-03 not alindi
**Durum:** detay yarin user'dan alinacak

**Mevcut akis (portal.html `submitTalep()`):**
- Form: kategori, oncelik, baslik, aciklama, bl_no, planlanan_tarih, iletisim_telefon
- Endpoint: `POST /api/portal/request`
- Musteri tipi (acente / 1_sahis / 3_sahis) `customer.tip` ile belirleniyor

**Bilinen sorunlu/yetersiz alanlar (tahmin — yarin user dogrulayacak):**
- Acente icin BL/manifesto secimi yetersiz olabilir
- 3.sahis konteyner_no/bl_no zorunlu mu net degil
- Fiyat tahmini (`/api/portal/talep-fiyat-tahmin`) entegre ama formda otomatik tetiklenmiyor
- Acente birden fazla konteyner secmek isteyebilir (toplu talep)
- 3.sahis siparisi icin alici/yukleyici detayi eksik olabilir
- Online odeme tutari fiyat tahminden gelmiyor — manuel default 100 TL

**Yarin yapilacak (user detay verince):**
- [ ] User'dan tam liste al (eksik/duzeltilecek alanlar)
- [ ] Migration gerekli mi degerlendir (ServiceRequest yeni alanlar)
- [ ] Form UI guncelle (portal.html)
- [ ] Backend validasyon kurallari guncelle
- [ ] Test ekle

---

## 🟡 P2 — Onemli (1-2 hafta icinde)

### 2. Test coverage iyileştirme

- Mevcut: line %54.4, branch %23.7
- Hedef: line %65+, branch %35+
- Eksik kritik modul testleri: `services/cfs_calculation.py`, `routes/acente_billing.py`,
  `services/efatura/`, `services/payment/` (kritik finansal akislar)

### 3. Production env audit (provider switching)

- E_FATURA_PROVIDER, QUAYT_PAYMENT_PROVIDER, EMAIL_PROVIDER, SMS_PROVIDER
- Production'da gercek provider, staging'de mock olmali
- `/health/ready` endpoint'ine provider isimleri eklemek (monitoring icin)
- CI smoke test: production deploy'da provider !=mock dogrula

### 4. Sentry release tracking deploy script'inde

- Production deploy'da `SENTRY_RELEASE=$(git rev-parse HEAD)` set edilmeli
- ci.yml deploy step'i guncellenmeli (quote escape karmasik, dikkatli yazilmali)

---

## 🟢 P3 — Iyi olur (1 ay+)

### 5. Migration index naming convention

Iki kez yasandi (Faz 10 + 14b): SQLAlchemy `index=True` -> `ix_<table>_<column>`.
Bundan sonra:
- Migration yazilirken her zaman `ix_<table>_<column>` formatini kullan
- Custom kisaltma (orn `ix_sr_*`) YASAK — drift cikar

### 6. Operations.py refactor

900+ satir tek dosya — calculations, gate, cfs, liquid, tally hepsi karmasik.
Modullere bol:
- routes/cfs.py
- routes/liquid.py
- routes/tally.py
- routes/service_requests.py

### 7. Acente toplu fatura — auto trigger

Su an manuel "Toplu Fatura Kes" butonu. Vessel call durum=departed olunca
otomatik trigger edilmesi degerlendirilmeli (cron veya event hook).

### 8. EmailLog retention policy

Su an sinirsiz buyur — 6 ay sonra arsiv tablosuna tasi (KVKK + DB boyut).

---

## ✅ Tamamlanan (referans)

- Faz 1-13: tum cekirdek modul yazimi
- Faz 14a: e-Fatura (provider abstract + UBL-TR XML)
- Faz 14b: Sanal POS (Iyzico/PayTR ready)
- Faz 14c: Email/SMS notification (5 hook entegre)
- Faz 14d: Sentry full enhancement
- Faz 15a: Birlestirilmis el terminali (saha + puantor)

---

**Son guncelleme:** 2026-05-03
**Sonraki review:** 2026-05-04 (yarin)
