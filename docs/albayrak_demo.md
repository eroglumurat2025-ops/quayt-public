# Albayrak Liman — Quayt Demo Runbook

**Hedef:** Quayt'ın operasyonel tarife/hesap motoru tarafının (Faz 2A) %100 hazır olduğunu, Albayrak Limanı pilot adayı olarak kullanım senaryosunda göstermek.

**Süre:** 30-40 dakika sunum + 20 dakika Q&A
**Ortam:** https://tos.quayt.io (production)
**Tarayıcı:** Chrome / Edge / Firefox güncel
**Sunum modu:** ekran paylaşımı + canlı tıklama (slidedeck yerine sistemin kendisi)

---

## 0. Açılış (5 dk)

### Konumlama tek cümle

> "Quayt, Türk orta-ölçekli limanlar için Navis alternatifi: %100 Türkçe, gerçek liman pratiklerine göre kurulmuş, 1 günde devreye girer, ayda $12 sunucu maliyetiyle çalışır."

### Quayt vs Navis tablosu (sözlü)

| | Navis (rakip) | Quayt |
|---|---|---|
| Yatırım | $500K – $12M | $0 |
| Yıllık | $100K – $500K | $144 (DigitalOcean) |
| Kurulum | 6-18 ay | 1 gün |
| Türkçe | Eklenti | Native |
| Liman pratiği | Yabancı danışman | Türk gümrük + KYB/ARD/ELL native |
| Kaynak kodu | Kapalı | Faz 4'te açık |
| AI | Yok | Faz 3'te (AIS, LLM Co-Pilot, OCR) |

### Bugün ne göstereceğiz

1. **Operatör akışı** — manifest yükle, hesap kes, kalem ekle, kesinleştir
2. **Vezne akışı** — barkod okut, tahsilat al, iade et, kasa raporu
3. **Muhasebe akışı** — tahakkuk oluştur, PDF/Excel bas, ERP'ye gönder
4. **Yönetim** — hizmet kataloğu, müşteri tarifesi, dashboard

---

## 1. Operatör akışı — manifest → hesap → kesinleştir (10 dk)

> "Senaryo: ARKAS DENIZCILIK acentesi 'MS QUAYT EXPRESS' gemisini liman ücretleri için faturalamak istiyor. 12 konteyner boşaltma + 5 gün ardiye + reefer plug."

### Adımlar

1. **Login** → MURAT (admin)
2. **Manifestolar** sekmesi → mevcut manifesto açılır (önceden yüklenmiş Excel/PDF parse'ı; canlı yükleme isterlerse "+ Manifest Yükle" butonu da gösterilebilir)
3. **Hesaplar → + Yeni Hesap** → ARKAS DENIZCILIK seç → kaydet
4. **Hesap detay** sayfasında **5 buton görünür**:
   - **+ Service Ekle**: tek kalemler için (örn. "1 sefer sevk düzenleme")
   - **+ Multi-Service**: BL ya da konteyner bazlı (örn. "tüm BL'ye konteyner ardiyesi")
   - **★ Toplu Hizmet Ekle**: bir BL'de **birden fazla hizmet** tek seferde (örn. "12 konteynere boşaltma + ardiye + reefer plug, hepsi tek tıkla")
   - **Manifestodan Ekle**: konteynerleri filtreyle seç, klasik akış
   - **+ Manuel Hizmet**: katalogda olmayan, ad-hoc hizmet (acente komisyonu, özel paketleme — TL veya USD girilebilir, **kataloğa otomatik kaydedilir, AX kodu otomatik üretilir**)
5. **Toplu Hizmet Ekle** ile demo:
   - Manifest seç → BL seç → 12 konteyner seçili gelir
   - 3 hizmet işaretle: KYB Boşaltma, ELL Elleçleme, ARD Ardiye (5 gün)
   - **Hesapla ve Ekle** → 36 satır otomatik oluşur, KDV+kur uygulanır
6. **Düzenle** butonu — taslakta header bilgilerini düzenle (müşteri, gemi, sefer, tarihler, GRT/NRT, KDV%, kur)
7. **Sağ üstte barkod** — Code 128, hesap referansını taşır
8. **Kesinleştir** → hesap "kesinlesmis" durumuna geçer, kalemler kilitlenir

### Anahtar mesajlar

- "Bir hesabın kalemleri **multi-service**, **scope-based** (tüm BL / seçili konteyner / tüm konteynerler / manuel) ve hatta **manuel** ad-hoc olabilir"
- "Manuel girilen hizmet otomatik kataloğa kaydedilir — bir sonraki sefer aynı hizmet seçilebilir, fiyatı hatırlanır"
- "KDV ve kur değişirse tüm satırlar otomatik yeniden hesaplanır"
- "Hesabın barkodu yazdırıp veznede okutulabilir — fatura programına manuel kayıt yok"

---

## 2. Vezne akışı — barkod okut → tahsilat → iade (10 dk)

> "Senaryo: Müşteri kapalı zarfta hesap pusulasını veznedeki kasiyere getirdi. Üstündeki barkodu okuturuz, $3000 nakit + kalan TL havale alırız."

### Hazırlık

- Yeni bir tarayıcı sekmesinde KASIYER (rol: veznedar) ile login (alternatif demo: MURAT'la da olur, sayfa aynı çalışır)
- **Vezne** sekmesi açılır

### Adımlar

1. **Vezne sayfası** üstünde sayfa rehberi: "📊 Barkod okutmaya hazır — sayfanın herhangi bir yerinde okutabilirsiniz"
2. **Barkod okutma** simülasyonu:
   - USB barkod okuyucu varsa fiziksel okutun
   - Yoksa: hesap referansını input'a yaz + Enter (örn. `ADM-2026-0002`)
   - **Önemli**: Sayfanın herhangi bir yerinde de yazsanız (input odakta değilken bile) sistem yakalar — barkod hızlı geldiği için
3. Hesap kartı açılır: müşteri, gemi, kalem sayısı, **Genel Toplam** $3541.20, **Bakiye** $3541.20 (kırmızı)
4. Tahsilat formu sağda:
   - Para birimi: USD/TL/EUR
   - Ödeme tipi: Nakit / Havale / EFT / Çek / Kredi Kartı
   - **Çek seçilirse** çek no, banka, vade alanları açılır
   - **Havale/EFT seçilirse** referans no zorunlu
   - **Hızlı tutarlar**: "Bakiyeyi tam", "Yarısı", "Temizle"
5. **Kısmi tahsilat**: 2000 USD nakit → bakiye $1541.20'ye düşer, hesap durumu hala "kesinlesmis"
6. **Tam tahsilat**: kalan 1541.20 USD havale → bakiye $0, hesap "tahsil_edildi" (yeşil rozet)
7. Aşağıda **Son Tahsilatlar** tablosu — her satırda Hesap, Tip, USD, TL, Veznedar, Tarih, Durum
8. **İade** (admin yetkisi):
   - Tablonun "Aksiyon" sütununda **Iade Et** butonu (sadece admin görür)
   - Modal: tahsilat detayı + iade sebebi
   - Onay → durum "iade_edildi", **hesap durumu otomatik "kesinlesmis"e geri döner** (vezne yeniden tahsil edebilir)
9. **Kasa Raporu** butonu (sayfa header'ında):
   - Modal: tarih + veznedar filtresi
   - 4 özet kart: tahsilat adet, iade adet, toplam USD, toplam TL
   - Para birimi × ödeme tipi kırılımı
   - Tüm hareketler (iade'liler IADE rozeti + sebep)

### Anahtar mesajlar

- "Barkod okuyucu sayfanın herhangi bir yerinde okutabilir — kasiyer tıklayıp odaklanmak zorunda değil"
- "İade akışı **admin yetkisi** istiyor — kasiyer kendi başına iade yapamaz, denetim güvende"
- "Tam iade'de hesap otomatik 'kesinlesmis'e geri döner — veznede yeniden tahsil edilebilir hale gelir"
- "Kasa raporu günlük, veznedar bazında — 'gün sonu mizan' bir tıkla alınır"

---

## 3. Muhasebe akışı — tahakkuk → PDF/Excel → ERP gönder (8 dk)

> "Senaryo: Hesap kesinleşti veya tahsil edildi. Şimdi muhasebe için **tahakkuk** keseceğiz; bu kayıt fatura programına (Logo, Mikro, Netsis, e-Fatura entegratörü vs.) gidecek ki resmi fatura kesilsin."

### Adımlar

1. Hesap detay sayfasında (kesinleşmiş veya tahsil edilmiş) sağ üstte **Tahakkuk Olustur** butonu (mor)
2. Modal açılır:
   - **Tüm kalemler default seçili**
   - Üstte bilgi: "Kısmi seçim yaparsanız birden fazla tahakkuk oluşturabilirsiniz (örn. acente faturası vs konsinye faturası ayrı)"
   - 4 özet kart: Seçili kalem, ara toplam, KDV, genel toplam (USD + TL)
   - Açıklama (opsiyonel)
3. **Tahakkuk Oluştur** → sayfa kayıtlanır, otomatik PDF yeni sekmede açılır
4. Sayfa altında **Tahakkuklar** kartı — her tahakkuk için:
   - Tahakkuk No (FTR-2026-XXXX)
   - Tarih, müşteri, kalem sayısı, tutarlar
   - **Durum**: KESINLESMIS (yerel) — sayfa kapanır, snapshot
   - **ERP Durumu**: BEKLEMEDE (sarı)
   - PDF + Excel indirme
   - **ERP'ye Gönderildi** butonu (yeni)
5. **PDF demo**: yeni sekmede açılır
   - Başlık: **TAHAKKUK** (FATURA değil — Türk muhasebe pratiğinde fark)
   - Tahakkuk No, tarih, hesap referansı
   - Alıcı: ARKAS DENIZCILIK + vergi no + adres
   - Gemi/sefer
   - Kalemler tablosu
   - Ara toplam + KDV + Genel Toplam (USD + TL)
   - Footer: kim oluşturdu, ERP durumu, kur
6. **ERP'ye Gönderildi** akışı:
   - Modal: ERP fatura no (opsiyonel — ERP'den dönen ETTN/seri-sıra), referans (batch id), not
   - Onay → ERP Durumu **GONDERILDI** (mavi) olur
   - PDF tekrar basılırsa "Fatura No (ERP): GIB-2026-XXXX" satırı eklenir

### Anahtar mesajlar

- "**Snapshot mantığı**: tahakkuk oluştuktan sonra hesap düzenlense bile tahakkuk aynen kalır. Vergi/audit güvenliği"
- "Bir hesaptan **birden fazla tahakkuk** kesilebilir — kapalı kalemleri seçerek (acente kalemleri ayrı, konsinye kalemleri ayrı tahakkuk)"
- "**ERP entegrasyonu modüler**: şu an manuel 'gönderildi' işareti, ileride Logo/Mikro/Netsis/Foriba/Lukatos/Mali Ofis entegratörü hangisi olursa olsun adapter ile bağlanır. Quayt yan tarafta veri sahibi"
- "Otomatik AX kodu, otomatik muhasebe hesap kodu (Tek Düzen Hesap Planı uyumlu) — manuel hizmet bile kataloğa kaydedilir, AX kodu üretilir"

---

## 4. Yönetim — hizmet kataloğu + müşteri tarifesi (5 dk)

### Hizmet Kataloğu

1. **Hizmetler** sekmesi → 100+ hizmet, 15 kategori (KYB, ARD, ELL, TER, GUV, vs.)
2. Her hizmette: AX kodu, ölçüm birimi, kapsam, güncel fiyat, geçerlilik
3. **+ Yeni Hizmet** → modal: kategori seç, hizmet adı, KDV, ilk tarife (opsiyonel) → AX kodu otomatik
4. **Excel İndir** → tüm katalog xlsx olarak; **Excel Yükle** → toplu güncelleme

### Müşteri Tarifesi (imtiyaz)

1. **Müşteriler → ARKAS DENIZCILIK**
2. Aktif tarife listesi: hizmet kodu + indirim türü (sabit fiyat veya %X) + değer
3. Yeni tarife ekle → hesap motoru otomatik uygular: standart $20/konteyner ardiye'sini ARKAS için %15 indirimli yapar

### Anahtar mesajlar

- "Tarifeler **versiyonlu** — yıl bazında, geçerlilik tarihiyle. Yeni yıl tarifesi gelince eski hesaplar etkilenmez"
- "Müşteri-özel tarifeler **otomatik** uygulanır — operatör hesabı keserken hiçbir şey yapmaz, sistem ARKAS'a indirim koyar"
- "Konteyner uyumluluk filtreleri: bazı hizmetler sadece dolu/boş/RF/OOG/IMO konteynerlerine uygulanır, sistem otomatik filtreler"

---

## 5. Q&A için hazır cevaplar

**S: Verilerimiz güvende mi?**
> Quayt'ın bu kurulumunda veriler **sizin sunucunuzda** kalır (DigitalOcean/AWS/yerel sunucu fark etmez). Bizim sistemimiz Quayt kodunu çalıştırır, datanız bizim erişimimizde değil. Multi-tenant SaaS modu da var (Faz 4) ama isteğe bağlı.

**S: Var olan ERP'mize entegre olur mu?**
> Evet. Tahakkuk modülü açık adapter pattern. Logo, Mikro, Netsis, Foriba, Lukatos için adapter yazılır — birkaç gün iş. Manuel modu da var: kasiyer/muhasebeci tahakkuku ERP'ye girip "Gönderildi" işaretler.

**S: Eğitim ne kadar sürer?**
> Operatör için 1 saat, kasiyer için 30 dk, yönetim için 2 saat. Türkçe + arayüz Türk muhasebe pratiğine uygun (KDV, kur, yevmiye dipnotu standart).

**S: Sahaya ne kadar sürede girer?**
> Pilot olarak 1 hafta — manifest formatınızı, müşteri listenizi, tarife yapınızı yükleyip eğitim. Tam canlı geçiş 1 ay (paralel çalışma + güven inşası).

**S: Yard, gate, vinç gibi modüller var mı?**
> Faz 2B'de (Mayıs-Temmuz 2026): yard yönetimi, gate-in/out, berth atama, equipment. Pilotunuz başlarsa öncelik sıralamanızı sizinle yaparız.

**S: AI ne işime yarar?**
> Faz 3'te (Ağustos-Ekim 2026): AIS gemi takibi (gerçek zamanlı pozisyon + ETA tahmini), AI Co-Pilot ("bugün kaç ton ardiye var?" doğal dil sorgu), OCR (konteyner numarası fotoğraftan okuma, BL tarama).

**S: Açık kaynak mı? Lisans?**
> Faz 4'te (Kasım 2026) GitHub'da MIT/Apache lisans. Şu an erken dönem, kapalı.

**S: Fiyat?**
> Pilot için ücretsiz veya minimum (3 ay). Sonra konteyner trafiği × seyrek/yoğun bantlama. Detaylı fiyatlama görüşmesi ayrı oturumda.

---

## 6. Demo öncesi son kontrol listesi

- [ ] https://tos.quayt.io açılıyor mu, login çalışıyor mu?
- [ ] Demo için hazır taslak ya da kesinleşmiş hesap var mı (boş hesap demo'yu sıkar)?
- [ ] Manifesto var mı? (Toplu Hizmet Ekle modal'ı manifest seçimi ister)
- [ ] Müşteri tarifesi atanmış mı (indirim demosu için)?
- [ ] Veznedar kullanıcısı (KASIYER) hazır mı?
- [ ] Adminin parolası geçerli, oturum açılabilir mi?
- [ ] Cloudflare cache son deploy sonrası temiz mi?
- [ ] Tarayıcı console hatasız mı?
- [ ] Test tahsilat/iade/tahakkuk verisi temizlendi mi (canlı demo karışmasın)?

## 7. Demo sonrası takip

- [ ] Pilot ekibi için hangi formatın istendiği netleşmesi (manifest Excel'i, müşteri listesi, tarife dökümü)
- [ ] Eğitim takvimi (1 hafta yoğunluk + 3 ay paralel çalışma)
- [ ] Pilot süresi/kapsam/maliyet sözleşmesi (yazılı)
- [ ] Yard/gate/berth modülleri için öncelik sıralaması
