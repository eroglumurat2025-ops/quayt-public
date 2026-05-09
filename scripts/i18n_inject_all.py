"""
Quayt i18n MASS injection — tum template'lerdeki TR metinlere data-i18n ekle.

Strateji:
1. Her TR metin icin otomatik key uret: auto.<file_basename>.<idx>
2. Template'e data-i18n attribute ekle (mevcut attribute'leri koru)
3. tr.json'a key:metin olarak ekle (auto.* namespace'inde)
4. en.json'a ayni key ile boş veya TR fallback (sonra elle / AI ile cevrilir)

Patterns:
  <h1>X</h1>          → <h1 data-i18n="auto.foo.h1_0">X</h1>
  <button>X</button>  → <button data-i18n="auto.foo.btn_0">X</button>
  <label>X</label>    → <label data-i18n="auto.foo.lbl_0">X</label>
  <th>X</th>          → <th data-i18n="auto.foo.th_0">X</th>
  placeholder="X"     → placeholder="X" data-i18n-attr="placeholder:auto.foo.ph_0"
  title="X"           → title="X" data-i18n-attr="title:auto.foo.ttl_0"

Atla:
- Zaten data-i18n iceriyorsa
- Hicbir TR icermez ise (numerik, alfasayisal flag vs.)
- {% if %} / {{ }} ile dolu (Jinja)
- Cok kisa (1-2 char) veya cok uzun (>200 char)

Calistir:
  python scripts/i18n_inject_all.py --dry-run   # preview
  python scripts/i18n_inject_all.py --apply     # gerçek degisiklik
"""
import json
import re
import sys
import unicodedata
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TPL_DIR = ROOT / "app" / "templates"
TR_JSON = ROOT / "app" / "static" / "i18n" / "tr.json"
EN_JSON = ROOT / "app" / "static" / "i18n" / "en.json"

TR_CHARS = "çğıöşüÇĞİÖŞÜ"
TR_WORDS = (
    "Hesap", "Müşteri", "Sefer", "Gemi", "Yanaş", "Tahliye", "Yükleme",
    "Vinç", "Tartım", "Vezne", "Manifest", "Sorgu", "Talep", "Kapı",
    "Çıkış", "Giriş", "Düzen", "Sil", "Ekle", "Kaydet", "İptal", "Tamam",
    "Konteyner", "Acente", "Yard", "Slot", "Block", "Pozisyon",
    "Uyarı", "Hata", "Başarılı", "Yükleniyor", "Bekleyen", "Aktif",
    "Yeni", "Toplam", "Süre", "Tarih", "Saat", "Bugün", "Hafta", "Onay",
    "Red", "Ardiye", "Demuraj", "Posta", "Vardiya", "Kullanıcı",
    "Yetki", "Rol", "Parola", "Güncel", "Kayıt", "Atanan", "Atama",
    "Tahsilat", "Fatura", "Tahakkuk", "Hizmet", "Ödeme", "Adres",
    "Telefon", "E-posta", "Mesaj", "Açıklama", "Birim", "Miktar",
    "Filtrele", "Kapat", "Yenile", "Tümü", "Arama", "Ara",
    "Liste", "Plaka", "Sürücü",
)


def has_turkish(text):
    if not text or not text.strip():
        return False
    s = text.strip()
    if len(s) < 2 or len(s) > 200:
        return False
    if not any(c.isalpha() for c in s):
        return False
    if all(c.isalnum() or c in "._-/?&%=" for c in s):
        return False
    # Jinja syntax skip
    if "{{" in s or "{%" in s:
        return False
    if any(c in TR_CHARS for c in s):
        return True
    if any(w in s for w in TR_WORDS):
        return True
    return False


def slugify(text, max_len=40):
    """TR text → ASCII slug (key icin)."""
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_text = nfkd.encode("ascii", "ignore").decode("ascii")
    ascii_text = re.sub(r"[^a-zA-Z0-9]+", "_", ascii_text).strip("_").lower()
    return ascii_text[:max_len] or "x"


def process_file(fp, tr_dict, dry_run=False):
    content = fp.read_text(encoding="utf-8")
    original = content
    file_key = fp.stem.lower()
    counter = {"total": 0}

    # Mevcut key'leri tespit et — collision onlemek icin
    used_keys = set(tr_dict.keys())

    def make_key(text, kind):
        slug = slugify(text)
        base = f"auto.{file_key}.{kind}.{slug}"
        if base not in used_keys:
            return base
        # Collision — sayac ekle
        i = 1
        while f"{base}_{i}" in used_keys:
            i += 1
        return f"{base}_{i}"

    def add_translation(key, text):
        """tr.json'a ekle (zaten varsa atla)."""
        if key not in tr_dict:
            tr_dict[key] = text
            used_keys.add(key)

    # === 1. Tag pattern: <TAG ... >TEXT</TAG> ===
    # h1, h2, h3, button, label, th
    tag_kinds = {
        "h1": "h1",
        "h2": "h2",
        "h3": "h3",
        "button": "btn",
        "label": "lbl",
        "th": "th",
    }

    for tag, kind in tag_kinds.items():
        # <tag attr1="..." attr2="...">TEXT</tag>
        # Sadece TEXT'in dogrudan TR oldugu durumlarda data-i18n ekle
        # Iceride <span> vs varsa atla (kompleks)
        pat = re.compile(
            rf'(<{tag}\b[^>]*?)(>)([^<]+)(</{tag}>)',
            re.IGNORECASE,
        )

        def repl(m):
            attrs = m.group(1)
            close_brace = m.group(2)
            text = m.group(3)
            tag_close = m.group(4)
            # Zaten data-i18n var mi?
            if 'data-i18n' in attrs:
                return m.group(0)
            stripped = text.strip()
            if not has_turkish(stripped):
                return m.group(0)
            key = make_key(stripped, kind)
            add_translation(key, stripped)
            counter["total"] += 1
            return f'{attrs} data-i18n="{key}"{close_brace}{text}{tag_close}'

        content = pat.sub(repl, content)

    # === 2. placeholder="X" ===
    # data-i18n-attr="placeholder:key" eklenir (mevcut data-i18n-attr varsa atla)
    pat_placeholder = re.compile(
        r'(<(?:input|textarea)\b[^>]*?)(\s+placeholder=["\']([^"\']+)["\'])',
        re.IGNORECASE,
    )

    def repl_placeholder(m):
        elem_start = m.group(1)
        attr_full = m.group(2)
        text = m.group(3)
        if 'data-i18n-attr' in elem_start or 'data-i18n-attr' in attr_full:
            return m.group(0)
        if not has_turkish(text):
            return m.group(0)
        key = make_key(text, "ph")
        add_translation(key, text)
        counter["total"] += 1
        return f'{elem_start}{attr_full} data-i18n-attr="placeholder:{key}"'

    content = pat_placeholder.sub(repl_placeholder, content)

    if dry_run or content == original:
        return counter["total"], False
    fp.write_text(content, encoding="utf-8")
    return counter["total"], True


def main():
    apply = "--apply" in sys.argv

    # tr.json yukle
    tr_dict = json.loads(TR_JSON.read_text(encoding="utf-8"))

    grand_total = 0
    files_changed = 0
    file_results = []

    for fp in sorted(TPL_DIR.rglob("*.html")):
        # Standalone sayfalar zaten elle islem gordu — atla
        skip_files = {
            "login.html", "pricing.html", "landing.html", "track.html",
            "demo_request.html", "public_request.html",
        }
        if fp.name in skip_files:
            continue

        n, changed = process_file(fp, tr_dict, dry_run=not apply)
        if n > 0:
            grand_total += n
            if changed:
                files_changed += 1
            file_results.append((fp.relative_to(TPL_DIR), n))

    print(f"{'(DRY-RUN)' if not apply else '(APPLY)'} {grand_total} TR metin tespit, {files_changed} dosya guncellenecek/guncellendi")
    print()
    for rel, n in sorted(file_results, key=lambda x: -x[1])[:20]:
        print(f"  {n:4}  {rel}")

    if apply:
        # tr.json kaydet (sirali, alfabetik)
        TR_JSON.write_text(
            json.dumps(tr_dict, ensure_ascii=False, indent=4, sort_keys=True),
            encoding="utf-8",
        )
        print(f"\ntr.json guncellendi: {len(tr_dict)} key")
        print(f"\nSimdi en.json'i da ayni keylerle doldurmak gerek (placeholder veya AI).")
    else:
        print(f"\nKuru tarama. Uygulamak icin: python {Path(__file__).name} --apply")


if __name__ == "__main__":
    main()
