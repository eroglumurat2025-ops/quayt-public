"""
TR leftover word'lerini EN'e çevir (post-processing).
"X Tarihi" → "X Date", "X Bilgileri" → "X Info" vs.

Calistir: python scripts/i18n_fix_leftovers.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EN_JSON = ROOT / "app" / "static" / "i18n" / "en.json"


# TR suffix → EN suffix (kelime sonunda)
SUFFIX_MAP = {
    "Tarihi": "Date",
    "Bilgileri": "Info",
    "Bilgisi": "Info",
    "Sayısı": "Count",
    "Detayı": "Detail",
    "Detayi": "Detail",
    "Listesi": "List",
    "Geçmişi": "History",
    "Modülü": "Module",
    "Operasyonu": "Operation",
    "Yardımı": "Help",
    "Talebi": "Request",
    "Yedeği": "Backup",
    "Adayı": "Candidate",
    "Plaka": "Plate",
    "Saatleri": "Hours",
    "Operasyon": "Operations",
    "Atamasi": "Assignment",
    "Atamasını": "Assignment",
    "Notları": "Notes",
    "Özeti": "Summary",
    "Sebebi": "Reason",
    "Süresi": "Duration",
    "Tipi": "Type",
    "Türü": "Type",
    "Numarası": "Number",
    "Numarasi": "Number",
    "Kodu": "Code",
    "Hareket": "Movement",
    "Hareketi": "Movement",
    "Performansı": "Performance",
    "Bakiyeleri": "Balances",
    "Sınırları": "Limits",
    "Hatırla": "Remember",
}

# Tek kelime overrides
WORD_MAP = {
    "Portalı": "Portal",
    "Hesabı": "Account",
    "Yapın": "do",
    "Olun": "be",
    "Gönder": "Send",
    "Add": "Add",
    "Yük": "Cargo",
    "Yüke": "Cargo",
    "Şimdi": "Now",
    "Yarın": "Tomorrow",
    "Bugün": "Today",
    "Atama": "Assignment",
    "Talimat": "Order",
    "Bilgi": "Info",
    "Belge": "Document",
    "Saat": "Hour",
    "Süre": "Duration",
    "Tarih": "Date",
    "Listesi": "List",
    "Geçmiş": "Past",
    "Listesi": "List",
    "Edilen": "selected",
    "Kişi": "Person",
    "Açıklama": "Description",
    "Detayı": "Detail",
    "Yetki": "Permission",
    "Edit": "Edit",
    "Open": "Open",
    "Close": "Close",
    "Bilgilerini": "Info",
    "Yedek": "Backup",
    "Veri": "Data",
}


def main():
    en = json.loads(EN_JSON.read_text(encoding="utf-8"))
    fixed = 0

    for key, val in list(en.items()):
        if not key.startswith("auto."):
            continue
        original = val

        # 1. Suffix replacement (whole-word match)
        for tr_suffix, en_suffix in SUFFIX_MAP.items():
            # Boundary: " Tarihi" → " Date" or "Tarihi$" → "Date"
            val = re.sub(rf"\b{re.escape(tr_suffix)}\b", en_suffix, val)

        # 2. Word replacement
        for tr_word, en_word in WORD_MAP.items():
            val = re.sub(rf"\b{re.escape(tr_word)}\b", en_word, val)

        if val != original:
            en[key] = val
            fixed += 1

    # Manuel override — auto-translate'in iyi yapamadığı önemli key'ler
    OVERRIDES = {
        "auto.portal.btn.hizmet_hesab_al": "💰 Get Service Quote",
        "auto.portal.btn.gemi_takip_ekle": "+ Add Vessel Tracking",
        "auto.portal.btn.talep_gonder": "Send Request",
        "auto.portal.h1.musteri_portal": "Customer Portal",
        "auto.portal.h2.gemi_takibe_al": "🛰 Track a Vessel",
        "auto.portal.btn.yeni_talep": "+ New Request",
        "auto.portal.lbl.talep_edilen_kisi_says": "Requested Number of People",
        "auto.calculation_detail.lbl.cikis_tarihi": "Departure Date",
        "auto.calculation_detail.lbl.giris_tarihi": "Arrival Date",
        "auto.calculation_detail.h2.hesap_bilgilerini_duzenle": "Edit Calculation Info",
        "auto.calculation_new.h3.gemi_bilgileri": "Vessel Info",
        "auto.container_detail.h2.konteyner_bilgileri": "Container Info",
        "auto.manifest_detail.h2.manifesto_bilgileri": "Manifest Info",
        "auto.warehouses.h2.depo_detay": "Warehouse Detail",
        "auto.liquid.h1.sv_yuk_operasyonu": "Liquid Bulk Operation",
        "auto.liquid.h2.yeni_sv_operasyon": "New Liquid Operation",
        "auto.liquid.btn.operasyon_ac": "Open Operation",
        "auto.admin_anchor_zones.h2.yeni_demir_alan": "New Anchor Zone",
        "auto.vessel_call_detail.h3.yeni_vinc_atamasi": "New Crane Assignment",
        "auto.tartim.th.tartm_tarihi": "Weighing Date",
        "auto.sector_reports.h3.acente_operasyon_ozeti": "Agent — Operations Summary",
        "auto.sector_reports.th.konteyner_hareket_says": "Container Movement Count",
        "auto.sector_reports.th.sefer_says": "Voyage Count",
        "auto.cari.th.onay_tarihi": "Approval Date",
        "auto.customer_detail.th.iptal_tarihi": "Cancellation Date",
        "auto.arrival.th.talep_tarihi": "Request Date",
        "auto.yardim.h3.rhtm_operasyon": "Berth Operations",
    }
    for k, v in OVERRIDES.items():
        if k in en:
            en[k] = v
            fixed += 1

    EN_JSON.write_text(
        json.dumps(en, ensure_ascii=False, indent=4, sort_keys=True),
        encoding="utf-8",
    )

    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Leftover fix: +{fixed} key güncellendi (suffix + override)")


if __name__ == "__main__":
    main()
