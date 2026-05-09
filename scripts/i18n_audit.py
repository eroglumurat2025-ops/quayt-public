"""
Quayt i18n audit — tum template'lerdeki Turkce metinleri tara, raporla.

Cikti:
  scripts/i18n_audit_report.txt — eksik yerler, oneri data-i18n key'leri

Pattern'ler:
  <h1>...<h1>      → page.* veya hero.*
  <h2>...<h2>      → section
  <h3>...<h3>      → subsection
  <button>...      → action
  <label>...       → form label
  <th>...          → table header
  placeholder=...  → form input placeholder
  title=...        → tooltip

Calistir:
  python scripts/i18n_audit.py
"""
import re
from pathlib import Path
from collections import defaultdict


TPL_DIR = Path(__file__).resolve().parent.parent / "app" / "templates"

# Turkce karakter iceren metinler veya "Türkçe" kelimeler — tespit pattern
TR_CHARS = "çğıöşüÇĞİÖŞÜ"
TR_WORDS = (
    "Hesap", "Müşteri", "Sefer", "Gemi", "Yanaş", "Tahliye", "Yükleme",
    "Vinç", "Tartım", "Vezne", "Manifest", "Sorgu", "Talep", "Kapı",
    "Çıkış", "Giriş", "Düzen", "Sil", "Ekle", "Kaydet", "İptal", "Tamam",
    "Konteyner", "Acente", "Yard", "Saha", "Slot", "Block", "Pozisyon",
    "Uyarı", "Hata", "Başarılı", "Yükleniyor", "Bekleyen", "Aktif",
    "Yeni", "Toplam", "Süre", "Tarih", "Saat", "Bugün", "Hafta", "Ay",
    "Onay", "Red", "Ardiye", "Demuraj", "Detention", "Posta", "Vardiya",
    "Kullanıcı", "Yetki", "Rol", "Parola", "Güncel", "Kayıt",
)


def has_turkish(text):
    """Metin Turkce icerigi mi?"""
    if not text or not text.strip():
        return False
    s = text.strip()
    # Cok kisa metinler (0-1 char) atla
    if len(s) < 2:
        return False
    # Sadece sayi/punct ise atla
    if not any(c.isalpha() for c in s):
        return False
    # data-i18n / id / class gibi attribute degeri olabilir mi?
    if all(c.isalnum() or c in "._-/" for c in s):
        return False
    # TR karakter veya TR kelime icerir mi?
    if any(c in TR_CHARS for c in s):
        return True
    if any(w in s for w in TR_WORDS):
        return True
    return False


# Patterns
PATTERNS = [
    (re.compile(r'<h1[^>]*>([^<]+)</h1>', re.IGNORECASE), 'h1'),
    (re.compile(r'<h2[^>]*>([^<]+)</h2>', re.IGNORECASE), 'h2'),
    (re.compile(r'<h3[^>]*>([^<]+)</h3>', re.IGNORECASE), 'h3'),
    (re.compile(r'<button[^>]*>([^<]+)</button>', re.IGNORECASE), 'button'),
    (re.compile(r'<label[^>]*>([^<]+)</label>', re.IGNORECASE), 'label'),
    (re.compile(r'<th[^>]*>([^<]+)</th>', re.IGNORECASE), 'th'),
    (re.compile(r'placeholder=["\']([^"\']+)["\']', re.IGNORECASE), 'placeholder'),
    (re.compile(r'title=["\']([^"\']+)["\']', re.IGNORECASE), 'title'),
]


def audit_file(fp):
    """Bir template dosyasini denetle."""
    try:
        content = fp.read_text(encoding="utf-8")
    except Exception:
        return []

    findings = []
    for pat, kind in PATTERNS:
        for m in pat.finditer(content):
            text = m.group(1).strip()
            # data-i18n attr ile elementlerin icindeki tag varsa atla
            ctx_start = max(0, m.start() - 200)
            ctx = content[ctx_start:m.start()]
            if 'data-i18n' in ctx[-100:]:
                continue
            if has_turkish(text):
                findings.append((kind, text))
    return findings


def main():
    report = []
    total = 0
    by_kind = defaultdict(int)
    by_file = defaultdict(int)
    unique_texts = set()

    for fp in sorted(TPL_DIR.rglob("*.html")):
        findings = audit_file(fp)
        if not findings:
            continue
        rel = fp.relative_to(TPL_DIR)
        report.append(f"\n=== {rel} ({len(findings)} TR metin) ===")
        for kind, text in findings:
            short = text[:80] + ("..." if len(text) > 80 else "")
            report.append(f"  [{kind:11}] {short}")
            by_kind[kind] += 1
            by_file[str(rel)] += 1
            unique_texts.add(text)
            total += 1

    summary = [
        "=" * 60,
        "QUAYT i18n AUDIT — ozet",
        "=" * 60,
        f"Toplam TR metin tespit: {total}",
        f"Benzersiz metin: {len(unique_texts)}",
        f"Etkilenen dosya: {len(by_file)}",
        "",
        "Tipe gore dagilim:",
    ]
    for k, v in sorted(by_kind.items(), key=lambda x: -x[1]):
        summary.append(f"  {k:12} {v:5}")
    summary.append("")
    summary.append("En cok TR icerikli dosyalar (top 15):")
    for f, n in sorted(by_file.items(), key=lambda x: -x[1])[:15]:
        summary.append(f"  {n:4}  {f}")
    summary.append("")

    out_fp = Path(__file__).resolve().parent / "i18n_audit_report.txt"
    out_fp.write_text("\n".join(summary + report), encoding="utf-8")
    print("\n".join(summary))
    print(f"\nDetay: {out_fp}")


if __name__ == "__main__":
    main()
