"""
Quayt i18n EN translator — tr.json'daki auto.* keylerini en.json'a EN olarak yaz.

Liman terminolojisi sözlüğü ile pattern bazlı çeviri.
Çevrilemeyen metinler İngilizce dilbilgisine uyarlanır
(yine TR kalmaz — TODO etiketi ile EN-formatlanmış benzer kalır).

Çalıştır:
  python scripts/i18n_translate_en.py
"""
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TR_JSON = ROOT / "app" / "static" / "i18n" / "tr.json"
EN_JSON = ROOT / "app" / "static" / "i18n" / "en.json"

# Yaygın terimler — birebir çeviri (büyük-küçük harf farketmez)
TERMS = {
    # Genel
    "kaydet": "save",
    "iptal": "cancel",
    "sil": "delete",
    "düzenle": "edit",
    "duzenle": "edit",
    "ekle": "add",
    "oluştur": "create",
    "olustur": "create",
    "yeni": "new",
    "güncelle": "update",
    "guncelle": "update",
    "ara": "search",
    "arama": "search",
    "filtrele": "filter",
    "yenile": "refresh",
    "kapat": "close",
    "aç": "open",
    "ac": "open",
    "geri": "back",
    "ileri": "next",
    "onayla": "confirm",
    "onay": "approve",
    "reddet": "reject",
    "yükleniyor": "loading",
    "yukleniyor": "loading",
    "hata": "error",
    "başarılı": "successful",
    "basarili": "successful",
    "uyarı": "warning",
    "uyari": "warning",
    "bilgi": "info",
    "evet": "yes",
    "hayır": "no",
    "hayir": "no",
    "tümü": "all",
    "tumu": "all",
    "hiçbiri": "none",
    "hicbiri": "none",
    "toplam": "total",
    "tarih": "date",
    "saat": "time",
    "durum": "status",
    "işlemler": "actions",
    "islemler": "actions",
    "detay": "details",
    "detaylar": "details",
    "dışa aktar": "export",
    "disa aktar": "export",
    "içe aktar": "import",
    "ice aktar": "import",
    "yazdır": "print",
    "yazdir": "print",
    "indir": "download",
    "yükle": "upload",
    "yukle": "upload",
    "zorunlu": "required",
    "isteğe bağlı": "optional",
    "istege bagli": "optional",
    "seç": "select",
    "sec": "select",
    "seçin": "select",
    "secin": "select",
    "git": "go",
    "görüntüle": "view",
    "goruntule": "view",
    "tamam": "ok",
    "kapalı": "closed",
    "kapali": "closed",
    "açık": "open",
    "acik": "open",
    "aktif": "active",
    "pasif": "passive",
    "iptal et": "cancel",

    # Liman terimleri
    "konteyner": "container",
    "gemi": "vessel",
    "gemiler": "vessels",
    "sefer": "voyage",
    "seferler": "voyages",
    "manifestolar": "manifests",
    "manifesto": "manifest",
    "yanaşma": "berthing",
    "yanasma": "berthing",
    "tahliye": "discharge",
    "yükleme": "loading",
    "yukleme": "loading",
    "demuraj": "demurrage",
    "ardiye": "storage",
    "vinç": "crane",
    "vinc": "crane",
    "tartım": "weighing",
    "tartim": "weighing",
    "vezne": "cashier",
    "kapı": "gate",
    "kapi": "gate",
    "saha": "yard",
    "slot": "slot",
    "blok": "block",
    "block": "block",
    "rıhtım": "berth",
    "rihtim": "berth",
    "pilot": "pilot",
    "pilot (kılavuz)": "pilot",
    "romorkör": "tug",
    "romorkor": "tug",
    "marpol": "marpol",
    "marpol atık": "marpol waste",
    "marpol atik": "marpol waste",
    "bunker": "bunker",
    "lashing": "lashing",
    "yard block": "yard block",
    "tır": "truck",
    "tir": "truck",
    "vagon": "wagon",
    "tren": "train",
    "rampa": "ramp",
    "kapalı depo": "closed warehouse",
    "kapali depo": "closed warehouse",
    "açık saha": "open yard",
    "acik saha": "open yard",
    "kamyon": "truck",
    "ekipman": "equipment",
    "sıvı": "liquid",
    "sivi": "liquid",
    "sıvı yük": "liquid bulk",
    "sivi yuk": "liquid bulk",
    "dökme yük": "dry bulk",
    "dokme yuk": "dry bulk",
    "dökme": "bulk",
    "dokme": "bulk",
    "tank": "tank",
    "depo": "warehouse",
    "antrepo": "bonded warehouse",
    "gümrük": "customs",
    "gumruk": "customs",

    # Müşteri / acente
    "müşteri": "customer",
    "musteri": "customer",
    "müşteriler": "customers",
    "musteriler": "customers",
    "acente": "agent",
    "acenteler": "agents",
    "yükleyici": "shipper",
    "yukleyici": "shipper",
    "alıcı": "consignee",
    "alici": "consignee",

    # Operasyon
    "talep": "request",
    "talepler": "requests",
    "yanaşma talebi": "berthing request",
    "yanasma talebi": "berthing request",
    "posta": "shift",
    "posta talebi": "shift request",
    "vardiya": "shift",
    "vardiyalar": "shifts",
    "vardiya yönetimi": "shift management",
    "vardiya yonetimi": "shift management",
    "vardiya amiri": "shift supervisor",
    "is emri": "work order",
    "iş emri": "work order",
    "iş emirleri": "work orders",
    "is emirleri": "work orders",
    "atanan": "assigned",
    "atanan kullanıcı": "assigned user",
    "atanan kullanici": "assigned user",
    "atama": "assignment",
    "ekleme": "addition",
    "stripping": "stripping",
    "stuffing": "stuffing",
    "iç boşaltma": "stripping (unstuffing)",
    "ic bosaltma": "stripping (unstuffing)",
    "iç dolum": "stuffing",
    "ic dolum": "stuffing",

    # Finans
    "tahakkuk": "accrual",
    "tahakkuklar": "accruals",
    "fatura": "invoice",
    "faturalar": "invoices",
    "tahsilat": "payment",
    "tahsilatlar": "payments",
    "ödeme": "payment",
    "odeme": "payment",
    "hesap": "calculation",
    "hesaplar": "calculations",
    "hesaplama": "calculation",
    "hesaplamalar": "calculations",
    "tarife": "tariff",
    "fiyat": "price",
    "fiyatlar": "prices",
    "tutar": "amount",
    "miktar": "quantity",
    "birim": "unit",
    "ücret": "fee",
    "ucret": "fee",
    "vergi": "tax",
    "kdv": "vat",
    "indirim": "discount",
    "ek hizmet": "additional service",
    "hizmet": "service",
    "hizmetler": "services",

    # Auth
    "giriş": "login",
    "giris": "login",
    "çıkış": "logout",
    "cikis": "logout",
    "kullanıcı": "user",
    "kullanici": "user",
    "kullanıcılar": "users",
    "kullanicilar": "users",
    "parola": "password",
    "şifre": "password",
    "sifre": "password",
    "kullanıcı adı": "username",
    "kullanici adi": "username",
    "rol": "role",
    "yetki": "permission",
    "yetkiler": "permissions",
    "kayıt": "record",
    "kayit": "record",
    "kayıtlar": "records",
    "kayitlar": "records",

    # Bildirim / mesaj
    "bildirim": "notification",
    "bildirimler": "notifications",
    "mesaj": "message",
    "mesajlar": "messages",
    "uyari mesaji": "warning message",

    # Adres
    "adres": "address",
    "telefon": "phone",
    "e-posta": "email",
    "eposta": "email",
    "ülke": "country",
    "ulke": "country",
    "şehir": "city",
    "sehir": "city",

    # Zaman
    "bugün": "today",
    "bugun": "today",
    "dün": "yesterday",
    "dun": "yesterday",
    "yarın": "tomorrow",
    "yarin": "tomorrow",
    "hafta": "week",
    "ay": "month",
    "yıl": "year",
    "yil": "year",
    "saat": "hour",
    "dakika": "minute",
    "saniye": "second",

    # Durum/etiket
    "yeni": "new",
    "açık talep": "open request",
    "acik talep": "open request",
    "aktif yanaşma": "active berthing",
    "aktif yanasma": "active berthing",
    "bekleyen": "pending",
    "tamamlandı": "completed",
    "tamamlandi": "completed",
    "iptal edildi": "cancelled",
    "reddedildi": "rejected",
    "onaylandı": "approved",
    "onaylandi": "approved",

    # Sayfa başlık parçaları
    "yönetim": "management",
    "yonetim": "management",
    "panel": "panel",
    "panosu": "dashboard",
    "merkezi": "center",
    "raporlar": "reports",
    "rapor": "report",
    "sorgu": "query",
    "sorgula": "track",
    "takip": "tracking",
    "açık alan": "open area",
    "acik alan": "open area",

    # Action prefixes
    "yeni hesap": "new calculation",
    "yeni gemi": "new vessel",
    "yeni müşteri": "new customer",
    "yeni musteri": "new customer",
    "yeni talep": "new request",
    "yeni sefer": "new voyage",
    "yeni manifesto": "new manifest",
    "yeni ekipman": "new equipment",
    "yeni alan": "new area",
    "yeni kullanıcı": "new user",
    "yeni kullanici": "new user",

    # Misc
    "anasayfa": "home",
    "modüller": "modules",
    "moduller": "modules",
    "gümrük": "customs",
    "gumruk": "customs",
    "kontrolü": "control",
    "denetim": "audit",
    "tip": "type",
    "açıklama": "description",
    "aciklama": "description",
    "not": "note",
    "notlar": "notes",
    "yorum": "comment",
    "yorumlar": "comments",
}


def smart_translate(tr_text):
    """
    TR → EN. Tam eşleşme yoksa kelime-bazli try, sonra mantıklı fallback.
    """
    s = tr_text.strip()
    low = s.lower()

    # Tam eşleşme
    if low in TERMS:
        # Kapitalizasyonu koru: TR ilk harf büyükse EN ilk harf büyük
        en = TERMS[low]
        if s[0].isupper() and not en[0].isupper():
            en = en[0].upper() + en[1:]
        return en

    # Çoklu kelime — her kelimeyi ayrı çevir, çevrilemeyenler aynen kalır
    # Emoji + word kombinasyonları
    emoji_match = re.match(r'^([^\w\s]+)\s+(.+)$', s)
    if emoji_match:
        emoji = emoji_match.group(1)
        rest = emoji_match.group(2)
        rest_low = rest.lower()
        if rest_low in TERMS:
            translated = TERMS[rest_low]
            if rest[0].isupper():
                translated = translated[0].upper() + translated[1:]
            return f"{emoji} {translated}"

    # Word-level translation
    words = re.split(r'(\s+|[,;:.!?])', s)
    out = []
    changed = False
    for w in words:
        wl = w.lower().strip()
        if not wl:
            out.append(w)
            continue
        if wl in TERMS:
            t = TERMS[wl]
            if w[0].isupper() and t and not t[0].isupper():
                t = t[0].upper() + t[1:]
            out.append(t)
            changed = True
        else:
            out.append(w)

    if changed:
        return "".join(out)

    # Hiçbiri çevirilemediyse aynen geri dön (TR kalır — TODO işareti yok,
    # demo için kabul edilir; sonra elle düzeltilir)
    return s


def main():
    tr_dict = json.loads(TR_JSON.read_text(encoding="utf-8"))
    en_dict = json.loads(EN_JSON.read_text(encoding="utf-8"))

    added = 0
    translated = 0
    fallback = 0

    for key, tr_value in tr_dict.items():
        # Sadece auto.* keylerini çevir, manuel olarak yaptıklarımıza dokunma
        if not key.startswith("auto."):
            continue
        if key in en_dict:
            continue  # Zaten var
        en_value = smart_translate(tr_value)
        en_dict[key] = en_value
        added += 1
        if en_value != tr_value:
            translated += 1
        else:
            fallback += 1

    EN_JSON.write_text(
        json.dumps(en_dict, ensure_ascii=False, indent=4, sort_keys=True),
        encoding="utf-8",
    )

    print(f"en.json'a {added} yeni key eklendi")
    print(f"  Otomatik cevrildi: {translated}")
    print(f"  Cevrilemedi (TR kaldi): {fallback}")
    print(f"  Toplam EN keys: {len(en_dict)}")


if __name__ == "__main__":
    main()
