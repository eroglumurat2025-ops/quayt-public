"""
Quayt i18n EN translator V2 — kalan 269 fallback'i manuel cumle-bazli cevir.

Calistir:
  python scripts/i18n_translate_en2.py
"""
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TR_JSON = ROOT / "app" / "static" / "i18n" / "tr.json"
EN_JSON = ROOT / "app" / "static" / "i18n" / "en.json"


# Cumle-bazli ceviri sozlugu (TR full sentence -> EN full sentence)
SENTENCES = {
    # About
    "Tasarım İlkeleri": "Design Principles",
    "🤖 AI yerleşik": "🤖 AI built-in",
    "🌐 Web öncelikli": "🌐 Web-first",
    "Mobile-first responsive": "Mobile-first responsive",

    # Anchor zones
    "⚓ Demir Alanları (Anchor Zones)": "⚓ Anchor Zones",
    "Mombasa Dış Demir Alanı": "Mombasa Outer Anchor Zone",

    # Anonim aktivite
    "Son 30 günü temizle": "Clear last 30 days",
    "📋 Anonim Ziyaret Edilen Path'ler (son 30 gün)": "📋 Anonymous Visited Paths (last 30 days)",
    "ℹ️ Renk Kodları": "ℹ️ Color Codes",
    "Tüm anonim kayıtları sil": "Delete all anonymous records",

    # Compliance
    "🛑 Anonimleştir": "🛑 Anonymize",
    "🛡️ ISPS Code — Ziyaretçi Kaydı": "🛡️ ISPS Code — Visitor Registry",
    "Ziyaret Amacı *": "Visit Purpose *",
    "Bakım, kontrol, görüşme...": "Maintenance, inspection, meeting...",
    "Cutoff Tarihi": "Cutoff Date",
    "Silinecek (silmedi)": "To be deleted (not yet)",

    # Outbox
    "⚡ Manuel Çalıştır": "⚡ Run Manually",
    "📤 Dış Sistem Mesajları (Outbox)": "📤 External System Messages (Outbox)",

    # System update
    "✓ Şimdi uygula": "✓ Apply Now",
    "🔄 Sistem Güncellemesi": "🔄 System Update",
    "Güncelleme başarısız": "Update failed",
    "Güncelleme uygulanıyor...": "Update is being applied...",
    "Sistem güncel": "System is up to date",
    "Manuel Bakım Modu": "Manual Maintenance Mode",
    "Bağımlılık değişikliği": "Dependency change",
    "Değişen dosya": "Changed files",
    "Mevcut sürüm": "Current version",
    "Tahmini bakım süresi": "Estimated maintenance time",
    "Veritabanı değişikliği": "Database change",

    # Admin users
    "📲 Puantör Tipi (El Terminali için)": "📲 Tally Clerk Type (for Handheld Terminal)",

    # AI
    "Mesajını yaz... (Ctrl+Enter gönderir)": "Type your message... (Ctrl+Enter to send)",
    "Slot Öner": "Suggest Slot",
    "📦 Yard Slot Önerisi": "📦 Yard Slot Recommendation",
    "Eşik:": "Threshold:",
    "Ağırlık (kg)": "Weight (kg)",
    "POD (örn: HKHKG)": "POD (e.g. HKHKG)",
    "Kaç Gündür": "How many days",
    "Mevcut Hız": "Current Speed",
    "Tahmini Süre": "Estimated Duration",
    "🛰 AIS Pozisyon": "🛰 AIS Position",
    "📈 Yard Doluluk Projeksiyonu": "📈 Yard Occupancy Projection",
    "IMO numarası": "IMO number",

    # Arrival
    "Operasyonu Başlat": "Start Operation",

    # Berth
    "📺 Farklı Ekran": "📺 Different Screen",

    # BI
    "📋 İş Emri Özeti": "📋 Work Order Summary",
    "📦 Yard Giriş/Çıkış Trendi": "📦 Yard In/Out Trend",

    # Calculation detail
    "📤 Acente'ye Gönder": "📤 Send to Agent",
    "+ Multi-Service (BL/Konteyner)": "+ Multi-Service (B/L/Container)",
    "3. Manifest": "3rd Manifest",
    "Para Birimi": "Currency",
    "Manifestodan otomatik doldurmak icin yazip TAB tusuna basin": "Type and press TAB to autofill from manifest",
    "orn: e-Fatura ETTN veya seri-sira": "e.g. e-Invoice ETTN or serial-no",
    "Ardiye günü override": "Storage day override",
    "Ardiye günü hesapla": "Calculate storage days",
    "Vinç saati": "Crane hours",
    "Manifest Bilgileri": "Manifest Info",
    "Manuel kalem ekle": "Add manual item",
    "Konteyner Bilgileri": "Container Info",
    "Tip ve Sayı": "Type and Count",
    "Hesap kalemleri": "Calculation items",
    "Talep Açıklaması": "Request Description",

    # CFS
    "🔄 Yenile": "🔄 Refresh",
    "Atanan Personel": "Assigned Staff",
    "Atanan Vinç": "Assigned Crane",
    "Atanan Vardiya": "Assigned Shift",
    "Tip Filtresi": "Type Filter",
    "Yeni Talep": "New Request",
    "Talep Tipi": "Request Type",
    "BL No": "B/L No",
    "Onay Bekleyen": "Awaiting Approval",
    "Vardiya × Vinç": "Shift × Crane",

    # Containers
    "Konteyner ara...": "Search container...",
    "Manifesto Filtresi": "Manifest Filter",
    "Tüm Konteynerler": "All Containers",
    "Konteyner Listesi": "Container List",
    "Yeni Konteyner": "New Container",
    "Konteyner Detayı": "Container Detail",
    "ISO Kodu": "ISO Code",
    "Mühür No": "Seal No",
    "Net Ağırlık": "Net Weight",
    "Brüt Ağırlık": "Gross Weight",
    "Tara Ağırlık": "Tare Weight",

    # Customers
    "Müşteri ara...": "Search customer...",
    "Vergi No": "Tax ID",
    "Vergi Dairesi": "Tax Office",
    "Müşteri Detayı": "Customer Detail",
    "İmtiyazlı Tarife": "Preferential Tariff",
    "Cari Hesap": "Account",
    "Ünvan": "Title",

    # El terminali
    "Hızlı Tarama": "Quick Scan",
    "Konteyner Numarası": "Container Number",
    "Senkronize Et": "Synchronize",
    "Çevrimdışı Kuyruk": "Offline Queue",
    "📷 Barkod Tara": "📷 Scan Barcode",

    # Equipment
    "Ekipman Listesi": "Equipment List",
    "Aktif/Pasif": "Active/Passive",
    "Bakım": "Maintenance",
    "Çalışıyor": "Running",
    "Arızalı": "Broken",
    "Sefer Atama": "Voyage Assignment",
    "Atanan Sefer": "Assigned Voyage",

    # Gate
    "Tır plaka veya konteyner no": "Truck plate or container no",
    "↘ GATE-IN (Limana Giriş)": "↘ GATE-IN (Entry)",
    "↗ GATE-OUT (Limandan Çıkış)": "↗ GATE-OUT (Exit)",
    "Tır Plaka": "Truck Plate",
    "Sürücü Ad Soyad": "Driver Full Name",
    "Sürücü Kimlik (TC)": "Driver ID",
    "Nakliye Firması": "Transport Company",
    "Konteyner No (en az 4 karakter ile arayın)": "Container No (search with at least 4 chars)",
    "Şu an Limanda": "Currently in Port",
    "Geçmiş Hareketler": "Past Movements",
    "Plaka": "Plate",
    "Kapı No": "Gate No",
    "Yeni Hareket": "New Movement",
    "Konteyner detay": "Container detail",
    "Vagon No": "Wagon No",
    "Tren No": "Train No",
    "Taşıma Modu": "Transport Mode",
    "Tır plaka": "Truck plate",
    "Karayolu": "Road",
    "Demiryolu": "Rail",

    # Liquid
    "Tank Listesi": "Tank List",
    "Tank Kapasitesi": "Tank Capacity",
    "Doluluk": "Occupancy",
    "Sıvı Yük Operasyonu": "Liquid Bulk Operation",
    "Aktif Tanklar": "Active Tanks",
    "Yeni Tank": "New Tank",

    # Manifests
    "Manifesto Detayı": "Manifest Detail",
    "BL Listesi": "B/L List",
    "Konteyner Sayısı": "Container Count",
    "Yüklenen Dosya": "Uploaded File",
    "Manifest Yükle": "Upload Manifest",
    "BL Detayı": "B/L Detail",

    # Portal
    "🚢 Gemilerim": "🚢 My Vessels",
    "🛰 Gemi Takip (AIS)": "🛰 Vessel Tracking (AIS)",
    "🔔 Bildirim Geçmişi": "🔔 Notification History",
    "🔴 Canlı Operasyon": "🔴 Live Operations",
    "✅ Onay Bekleyen": "✅ Awaiting Approval",
    "📌 Taleplerim": "📌 My Requests",
    "📦 Konteynerler": "📦 Containers",
    "🔎 Konteyner Sorgu": "🔎 Container Track",
    "📋 Hesaplar": "📋 Calculations",
    "📃 Tahakkuklar": "📃 Accruals",
    "💳 Tahsilatlar": "💳 Payments",
    "Açık hesabınız": "Open account",
    "Bekleyen ödeme": "Pending payment",
    "Toplam Hesap": "Total Account",
    "Açık Hesap": "Open Account",
    "Bekleyen Bakiye": "Pending Balance",
    "Yeni gemi (sistemde sefer yok)": "New vessel (no voyage in system)",
    "Mevcut sefer": "Existing voyage",
    "🚢 Gemi Yanaşma Talebi": "🚢 Vessel Berthing Request",
    "Yanaşma Türü": "Berthing Type",
    "Yanaşma Hizmetleri": "Berthing Services",
    "⚓ Yanaşma Talebi": "⚓ Berthing Request",
    "🛏 Kalış Talebi": "🛏 Stay Request",
    "Pilot (giriş)": "Pilot (in)",
    "Pilot (çıkış)": "Pilot (out)",
    "Tug / Romorkör (giriş)": "Tug Boat (in)",
    "Tug / Romorkör (çıkış)": "Tug Boat (out)",
    "Tatlı Su": "Fresh Water",
    "MARPOL Atık": "MARPOL Waste",
    "Bunker / Yakıt": "Bunker (Fuel)",
    "👷 Posta Talebi (vardiya + vinç)": "👷 Shift Request (gang + crane)",
    "Operasyon Tipi *": "Operation Type *",
    "Sadece Tahliye": "Discharge only",
    "Sadece Yükleme": "Loading only",
    "Her İkisi (Tahliye + Yükleme)": "Both (Discharge + Loading)",
    "Tahliye Konteyner Adet": "Discharge Container Count",
    "Yükleme Konteyner Adet": "Loading Container Count",

    # Puantor / Vardiya
    "Vardiya Yönetimi": "Shift Management",
    "Atama Listesi": "Assignment List",
    "Aktif Vardiyalar": "Active Shifts",
    "Vardiya 1": "Shift 1",
    "Vardiya 2": "Shift 2",
    "Vardiya 3": "Shift 3",
    "Posta Bekleme": "Shift Waiting",
    "Tally Kayıt": "Tally Record",
    "Yeni Atama": "New Assignment",
    "Atanan Kullanıcı": "Assigned User",
    "Tarih Aralığı": "Date Range",

    # Reports
    "Tarih aralığı": "Date range",
    "Rapor Listesi": "Report List",
    "Rapor Türü": "Report Type",
    "Filtre Uygula": "Apply Filter",
    "Excel'e Aktar": "Export to Excel",
    "CSV'ye Aktar": "Export to CSV",

    # SaaS admin
    "Plan & Tenant Yönetimi": "Plan & Tenant Management",
    "Lisans Bilgileri": "License Info",
    "Tenant Listesi": "Tenant List",
    "Plan Sınırları": "Plan Limits",
    "Aktif Tenant": "Active Tenant",
    "Demo Talepleri": "Demo Requests",
    "Lead Listesi": "Leads List",

    # Sector reports
    "Yıl/Ay seçimi": "Year/Month selection",
    "Sektör Özeti": "Sector Summary",
    "Aylık İstatistik": "Monthly Statistics",
    "Acente Özet Raporu": "Agent Summary Report",
    "Gümrük Konteyner Hareket": "Customs Container Movement",

    # Services
    "Hizmet ara...": "Search service...",
    "Hizmet Listesi": "Service List",
    "Yeni Hizmet": "New Service",
    "Birim Fiyat": "Unit Price",
    "Hizmet Detayı": "Service Detail",
    "Kategori": "Category",

    # Tariff
    "Tarife Yılı": "Tariff Year",
    "Geçerli Tarife": "Active Tariff",
    "Tarife Detayı": "Tariff Detail",
    "Yeni Tarife": "New Tariff",

    # Tartim
    "Tartım Kayıtları": "Weighing Records",
    "Yeni Tartım": "New Weighing",
    "Net": "Net",
    "Brüt": "Gross",
    "Tara": "Tare",
    "Kantar Bağlantısı": "Scale Connection",
    "Webhook URL": "Webhook URL",

    # Vessel calls
    "Sefer Detayı": "Voyage Detail",
    "Yanaşma Bilgileri": "Berthing Info",
    "NOR Bilgileri": "NOR Info",
    "SOF Bilgileri": "SOF Info",
    "Manifest Bağlantısı": "Manifest Link",
    "Acente Bilgisi": "Agent Info",
    "Liman Sırası": "Port Order",

    # Vessels
    "Yeni Gemi": "New Vessel",
    "Gemi Detayı": "Vessel Detail",
    "AIS Takip": "AIS Tracking",
    "IMO Numarası": "IMO Number",
    "MMSI Numarası": "MMSI Number",
    "Gemi Adı": "Vessel Name",
    "Bayrak": "Flag",
    "Gemi Tipi": "Vessel Type",

    # Vezne
    "Tahsilat Yap": "Make Payment",
    "Yeni Tahsilat": "New Payment",
    "Bekleyen Hesap": "Pending Account",
    "Geçmiş Tahsilatlar": "Past Payments",
    "Nakit": "Cash",
    "Kredi Kartı": "Credit Card",
    "Banka Havalesi": "Bank Transfer",
    "Çek": "Check",

    # Warehouses
    "Depo Listesi": "Warehouse List",
    "Yeni Depo": "New Warehouse",
    "Depo Detayı": "Warehouse Detail",
    "FIFO Lot": "FIFO Lots",
    "Kapasite": "Capacity",
    "Boyut": "Dimension",
    "M² Alanı": "m² Area",
    "Hacim": "Volume",
    "Depolama Alanı": "Storage Area",
    "Kapalı Depo": "Closed Warehouse",
    "Açık Saha": "Open Yard",
    "Silo": "Silo",

    # Yard
    "Yard Yönetimi": "Yard Management",
    "Block Detayı": "Block Detail",
    "Slot Detayı": "Slot Detail",
    "Düzen Modu": "Edit Mode",
    "Büyüt": "Expand",
    "Küçült": "Collapse",
    "Yeni Block": "New Block",
    "Yeni Slot": "New Slot",
    "Blok Listesi": "Block List",
    "Yeniden Numarala": "Renumber",
    "Toplu Slot Oluştur": "Bulk Slot Create",
    "Saha doluluğu": "Yard occupancy",

    # Yardim
    "📖 İçindekiler": "📖 Table of Contents",
    "Sık Sorulan Sorular": "Frequently Asked Questions",
    "Modül Bazlı Yardım": "Module-based Help",
    "İletişim": "Contact",

    # Generic table headers
    "Adı": "Name",
    "Soyadı": "Surname",
    "Açıklama": "Description",
    "Tip": "Type",
    "Tipi": "Type",
    "Türü": "Type",
    "Durum": "Status",
    "Tarih": "Date",
    "İşlem": "Action",
    "Yapan": "Done by",
    "Atanan": "Assigned",
    "Süre": "Duration",
    "Sayı": "Count",
    "Adet": "Quantity",
    "Boyut": "Size",
    "Renk": "Color",
    "Notu": "Note",

    # Generic actions
    "Detayları Gör": "View Details",
    "Geçmişi Gör": "View History",
    "Talimat Ver": "Issue Order",
    "İptal Et": "Cancel",
    "Onayla ve Kaydet": "Confirm and Save",
    "Listeden Sil": "Remove from List",
    "Yorumları Göster": "Show Comments",
    "Düzenleme Aç": "Enable Edit",
    "Kayıt Bul": "Find Record",
    "Excel Çıktı": "Excel Output",
    "PDF Çıktı": "PDF Output",
    "Yeni Sayfa": "New Page",
}


def main():
    tr_dict = json.loads(TR_JSON.read_text(encoding="utf-8"))
    en_dict = json.loads(EN_JSON.read_text(encoding="utf-8"))

    fixed = 0
    still_tr = 0
    examples = []

    for key, tr_value in tr_dict.items():
        if not key.startswith("auto."):
            continue
        en_value = en_dict.get(key, "")
        # Hala TR ise (auto-translator kelime bazli cevirememis)
        if en_value == tr_value:
            # Sentence dict'e bak
            tr_clean = tr_value.strip()
            if tr_clean in SENTENCES:
                en_dict[key] = SENTENCES[tr_clean]
                fixed += 1
            else:
                still_tr += 1
                if len(examples) < 20:
                    examples.append((key, tr_clean))

    EN_JSON.write_text(
        json.dumps(en_dict, ensure_ascii=False, indent=4, sort_keys=True),
        encoding="utf-8",
    )

    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Cumle bazli fix: {fixed}")
    print(f"Hala TR kalan: {still_tr}")
    if examples:
        print("\nKalan ornekler (manuel duzeltme icin):")
        for k, v in examples[:15]:
            print(f"  {k}")
            print(f"    TR: {v}")


if __name__ == "__main__":
    main()
