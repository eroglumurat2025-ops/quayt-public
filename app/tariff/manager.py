"""
Tarife Yöneticisi
=================
Yeni yıl tarifesi eklemek için SADECE şunu yapın:
  1. tarifeler/tarife_2026.py dosyasını oluşturun
  2. Uygulamayı yeniden başlatın — başka hiçbir şey gerekmez.

Sistem tarife_YYYY.py dosyalarını otomatik tarar ve kaydeder.
"""

import os
import re
import sys
import importlib
from datetime import date, timedelta
from typing import Optional

# ── Otomatik tarife tarama ───────────────────────────────────────────────────

def _tarifeleri_tara() -> dict:
    """
    tarifeler/ klasöründeki tarife_YYYY.py dosyalarını otomatik tarar.
    Döner: {2024: modül, 2025: modül, ...}
    """
    klasor = os.path.join(os.path.dirname(__file__), 'yearly')
    pattern = re.compile(r'^rates_(\d{4})\.py$')
    bulunanlar = {}

    for dosya in sorted(os.listdir(klasor)):
        m = pattern.match(dosya)
        if not m:
            continue
        yil = int(m.group(1))
        modul_adi = f'app.tariff.yearly.rates_{yil}'
        try:
            if modul_adi in sys.modules:
                # Modül zaten yüklü — dosya değişmiş olabilir, yeniden yükle
                modul = importlib.reload(sys.modules[modul_adi])
            else:
                modul = importlib.import_module(modul_adi)
            # TANIM bloğu olan geçerli tarife dosyası mı?
            if hasattr(modul, 'TANIM'):
                bulunanlar[yil] = modul
        except Exception as e:
            print(f"[UYARI] rates_{yil}.py yüklenemedi: {e}")

    return bulunanlar


# Uygulama başladığında bir kez tara — sonuç önbellekte tutulur
_TARIFELER: dict = {}


def _yukle():
    """Tarifeleri yükle (lazy, bir kez çalışır)"""
    global _TARIFELER
    if not _TARIFELER:
        _TARIFELER = _tarifeleri_tara()
        print(f"[Tarife] Yüklendi: {sorted(_TARIFELER.keys())}")
    return _TARIFELER


def yenile():
    """Tarifeleri yeniden tara (runtime'da yeni dosya eklendiyse)"""
    global _TARIFELER
    _TARIFELER = {}
    return _yukle()


# ── Yardımcı ─────────────────────────────────────────────────────────────────

def _str_to_date(s) -> Optional[date]:
    if not s:
        return None
    if isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _aralik(yil: int, modul) -> tuple:
    """Modülün TANIM bloğundan başlangıç/bitiş tarihlerini al"""
    bas = _str_to_date(modul.TANIM.get('baslangic', f'{yil}-01-01'))
    bit = _str_to_date(modul.TANIM.get('bitis',     f'{yil}-12-31'))
    return bas, bit


# ── Ana fonksiyonlar ─────────────────────────────────────────────────────────

def tarife_yukle(yil: int):
    """Belirtilen yılın tarife modülünü döndür"""
    tarifeler = _yukle()
    if yil in tarifeler:
        return tarifeler[yil]
    # Bilinmeyen yıl → en yakın geçmiş yılı kullan
    gecmis = [y for y in tarifeler if y <= yil]
    if gecmis:
        return tarifeler[max(gecmis)]
    raise ValueError(f"Hiç tarife bulunamadı (istenen yıl: {yil})")


def tarife_bul(islem_tarihi) -> tuple:
    """
    İşlem tarihine göre geçerli (yil, tarife_modülü) döndür.
    """
    tarifeler = _yukle()
    d = _str_to_date(islem_tarihi) or date.today()

    # Tarihe uyan dönemi bul
    for yil in sorted(tarifeler.keys(), reverse=True):
        bas, bit = _aralik(yil, tarifeler[yil])
        if bas <= d <= bit:
            return yil, tarifeler[yil]

    # Aralık dışı — en yakın yılı kullan
    yillar = sorted(tarifeler.keys())
    if d < _aralik(yillar[0], tarifeler[yillar[0]])[0]:
        y = yillar[0]
    else:
        y = yillar[-1]
    return y, tarifeler[y]


def donem_bol(giris_tarihi, cikis_tarihi) -> list:
    """
    Giriş–çıkış aralığını tarife dönemlerine böl.
    Tarife aralığı dışındaki günler için en yakın tarifeyi kullanır.
    Giriş ve çıkış günleri ücrete dahildir.
    """
    tarifeler = _yukle()
    giris = _str_to_date(giris_tarihi)
    cikis = _str_to_date(cikis_tarihi)
    if not giris or not cikis or cikis < giris:
        return []

    yillar = sorted(tarifeler.keys())
    if not yillar:
        return []

    donemler = []
    for yil in yillar:
        t = tarifeler[yil]
        t_bas, t_bit = _aralik(yil, t)
        donem_bas = max(giris, t_bas)
        donem_bit = min(cikis, t_bit)
        if donem_bas > donem_bit:
            continue
        gun = (donem_bit - donem_bas).days + 1
        donemler.append({
            'yil':    yil,
            'bas':    donem_bas,
            'bit':    donem_bit,
            'gun':    gun,
            'tarife': t,
        })

    # Tarife aralığı dışındaki günleri en yakın tarife ile doldur
    en_eski_yil = yillar[0]
    en_yeni_yil = yillar[-1]
    en_eski_bas, _ = _aralik(en_eski_yil, tarifeler[en_eski_yil])
    _, en_yeni_bit  = _aralik(en_yeni_yil, tarifeler[en_yeni_yil])

    # Baştan önceki günler — en eski tarifeyi kullan
    if giris < en_eski_bas:
        bit = min(cikis, en_eski_bas - timedelta(days=1))
        if bit >= giris:
            gun = (bit - giris).days + 1
            donemler.insert(0, {
                'yil':    en_eski_yil,
                'bas':    giris,
                'bit':    bit,
                'gun':    gun,
                'tarife': tarifeler[en_eski_yil],
            })

    # Sonu sonraki günler — en yeni tarifeyi kullan (2025 → 2026, 2027...)
    if cikis > en_yeni_bit:
        bas = max(giris, en_yeni_bit + timedelta(days=1))
        if bas <= cikis:
            gun = (cikis - bas).days + 1
            donemler.append({
                'yil':    en_yeni_yil,
                'bas':    bas,
                'bit':    cikis,
                'gun':    gun,
                'tarife': tarifeler[en_yeni_yil],
            })

    donemler.sort(key=lambda d: d['bas'])
    return donemler


def tarife_bilgisi_listesi() -> list:
    """Dashboard ve bilgi ekranı için tüm tarifelerin özeti"""
    tarifeler = _yukle()
    return [
        {
            'yil':       yil,
            'genelge':   t.TANIM['genelge'],
            'baslangic': t.TANIM['baslangic'],
            'bitis':     t.TANIM['bitis'],
        }
        for yil, t in sorted(tarifeler.items())
    ]
