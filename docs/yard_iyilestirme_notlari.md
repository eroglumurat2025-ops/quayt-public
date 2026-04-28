# Yard Planı — Geliştirme Notları

**Durum:** Faz 2B.1 temel + esnek saha + raporlar canlıda. Aşağıdaki maddeler kullanıcı tarafından gündeme getirildi ve **ileride detayları netleşecek** — placeholder olarak burada bekleyecek.

> 28 Nisan 2026 — Kullanıcı: "yard planı için geliştirme yapılacak, not al."
> Detayları kullanıcı paylaşacak; bu doküman güncellenecek.

---

## Mevcut durum (yapılan)

- ✅ YardBlock + YardSlot + ContainerSlotAssignment modelleri
- ✅ 3D koordinat (sıra × kolon × kat)
- ✅ Esnek saha: irregular yard (heterojen yükseklik, geçit yolları, slot türü kısıtı)
- ✅ Manuel slot ekle/düzenle/sil + Düzen Modu UI
- ✅ Slot türleri (genel/reefer/imo/oog/bos) + slot_tipi vs konteyner uyumluluk validasyonu
- ✅ `genislik_birimi` (1 TEU / 2 TEU / 3 (45'/HC))
- ✅ Doluluk raporu sayfası (`/yard/raporlar`)
- ✅ Konteyner detayında yard widget'ı
- ✅ Gate ↔ Yard entegrasyonu (gate-in slot ataması, gate-out otomatik tahliye)
- ✅ DB partial unique index (1 slot 1 aktif konteyner garantisi)

---

## Bekleyen geliştirme alanları (kullanıcı detay verecek)

### 1. Görselleştirme

- [ ] **Drag-drop slot taşıma**: konteyneri bir slottan başka slota sürükleyerek taşı (HTML5 DnD), arka uçta `move_assignment` endpoint'i
- [ ] **3D istif görselleştirmesi**: sadece üst görünüm (top-down) değil, yan kesit göster — kat görünürlüğü kuvvetli olsun (Reefer hattındaki 4 katlı istif gerçek hali görünsün)
- [ ] **Wallboard modu**: liman kontrol odası duvar ekranı için read-only, otomatik 30 sn'de yenilenen sayfa (Faz 2D ile beraber)
- [ ] **Renk haritası varyantları**: doluluk yüzdesi heatmap, konteyner yaşı (gün) heatmap, ağırlık heatmap
- [ ] **Filtre kombinasyonları**: BL no'ya göre, müşteriye göre, konteyner tipine göre slot vurgu

### 2. Saha kuralları

- [ ] **Saha düzeni şablonları** (hızlı başlangıç): "Albayrak A bloğu", "10×6×3 reefer pad", "Genel L-blok" gibi kullanıcı şablonları kaydet/yükle
- [ ] **Komşuluk kuralları**: IMO konteynerleri arasında min mesafe; reefer için elektrik fişi yakınlığı zorunluluğu
- [ ] **Konteyner yaşı/sevk yönü**: önce gelen önce çıksın (FIFO) önerisi — slot atama önerirken sistem hint versin
- [ ] **Ağırlık dağılımı**: bir slota üst üste konacak konteynerlerin alt-üst ağırlığı (alt > üst güvenliği)
- [ ] **Kapatılmış slotlar**: bakım, hasar, vinç ayağı — `aktif=false` var, fakat sebep tipi (bakım, hasar, planlı kapama) eklenebilir + iş emri bağlantısı

### 3. Operasyonel

- [ ] **Yard hareketleri (move)**: shift, restow, dış-saha taşıma ayrı işlem (sadece slot değiştirme değil, audit trail)
- [ ] **Konteyner aramada bulunma**: konteyner_no araması yard sayfasında otomatik slot vurgu + kamera/zoom
- [ ] **Yığın stratejileri**: liman çıkışı yakın olanlar üstte → çıkış sırasında alttakini çıkarmak için ekstra hareket gerekmesin
- [ ] **İhracat / ithalat ayrımı**: rejimlere göre slot kuralları (ihrac → kapı yakınında istif önerisi)

### 4. Raporlama

- [ ] **Yard'da geçirilen süre raporu**: konteyner bazında ortalama bekleme süresi
- [ ] **Doluluk trendi**: saatlik/günlük/haftalık zaman serisi grafik
- [ ] **Bloк bazında verim raporu**: hangi blok hangi gün ne kadar dolduruldu/boşaltıldı
- [ ] **Demuraj / detention takibi**: muafiyet günü sonrası ardiye ücretine dönüşüm

### 5. Entegrasyon

- [ ] **Vinç sistemi**: RTG/RMG ile bağlantı (slot bilgisi vinç ekranına otomatik gitsin)
- [ ] **Gate plaka okuyucu**: kameradan tır plakası → otomatik gate-in formu doldurma
- [ ] **EDI**: COPRAR/COREOR mesajları (taşıma planı ↔ yard atama)

---

## Açık tartışma noktaları

- Üç boyutlu kat (Z) varsayılan basit kabulle başlandı; gerçekte kat içindeki "yan komşuluk" matemati farklı (40' iki tane 20' yerine geçer = TEU bazlı yer değişimi). Bunun ne kadar net işlemesi gerekiyor?
- Bir blokta hem 20' hem 40' slot olabilir mi (genislik_birimi alanı var ama UI'da seçici esnek değil)?
- Slot kapanması (aktif=false) için sebep kategorisi gerek mi? (bakım, hasar, planlı kapama, yer ayarı...)

---

**Bu dosya kullanıcı detay paylaşana kadar bekleme listesi olarak tutulur.**
**Detaylar netleştiğinde ilgili maddeler ayrı issue'a/feature'a parçalanacak.**
