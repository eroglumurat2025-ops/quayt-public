# Quayt — Backlog (yapilacaklar)

> Yapilacak/duzeltilecek/eklenmesi gereken maddeler. Onceliğe gore siralidir.

---

## 🟢 SIRADAKI (User talebi — 2026-05-05)

**User notu:** "Benim duzeltmelerim bitince Faz 15'ten devam edecegiz."

Sirayla:
1. **User test + duzeltmeler** (yeni LoadList mimarisi, 3 sutunlu Bay Detay
   modal, drag-drop, Sefer Plan Reset). Eksik/bug raporu yarin gelir.
2. **Faz 15 baslangic** — kapsam henuz net degil, user'a sorulacak.
   Memory'deki vessel_call_progress.md'ye gore: 'sirada Faz 3 (drag-drop +
   crane KPI)' — ama kullanicinin Faz 15 niyeti baska bir scope olabilir,
   netlik aranacak.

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
