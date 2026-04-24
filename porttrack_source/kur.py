"""
TCMB döviz kuru çekme modülü
Günde bir kez (ilk istekte) TCMB'den günlük kuru çeker ve cache'ler
"""
import os
import json
from datetime import date, datetime
import xml.etree.ElementTree as ET
import urllib.request
import urllib.error


KUR_CACHE_DOSYA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kur_cache.json')
TCMB_URL = 'https://www.tcmb.gov.tr/kurlar/today.xml'


def kur_cache_oku():
    """Cache'den kurları oku"""
    if not os.path.exists(KUR_CACHE_DOSYA):
        return None
    try:
        with open(KUR_CACHE_DOSYA, 'r', encoding='utf-8') as f:
            d = json.load(f)
        # Aynı gün içinde mi?
        if d.get('tarih') == date.today().isoformat():
            return d
        return None
    except Exception:
        return None


def kur_cache_yaz(usd_tl, eur_tl, eur_usd, kaynak='TCMB'):
    """Kurları cache'e yaz"""
    d = {
        'tarih': date.today().isoformat(),
        'zaman': datetime.now().isoformat(),
        'usd_tl': round(usd_tl, 4),
        'eur_tl': round(eur_tl, 4),
        'eur_usd': round(eur_usd, 4),
        'kaynak': kaynak,
    }
    try:
        with open(KUR_CACHE_DOSYA, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def kur_tcmb_cek(zaman_asimi=5):
    """
    TCMB'den günlük kuru çek.
    Başarılı ise {usd_tl, eur_tl, eur_usd} döner, yoksa None.
    """
    try:
        req = urllib.request.Request(TCMB_URL, headers={'User-Agent': 'PortTrack/1.0'})
        with urllib.request.urlopen(req, timeout=zaman_asimi) as resp:
            data = resp.read()
        root = ET.fromstring(data)

        usd_tl = None
        eur_tl = None
        for currency in root.findall('Currency'):
            kod = currency.get('CurrencyCode')
            forex_selling = currency.find('ForexSelling')
            if forex_selling is not None and forex_selling.text:
                try:
                    val = float(forex_selling.text)
                    if kod == 'USD':
                        usd_tl = val
                    elif kod == 'EUR':
                        eur_tl = val
                except ValueError:
                    pass

        if usd_tl and eur_tl:
            eur_usd = eur_tl / usd_tl
            return {
                'usd_tl': usd_tl,
                'eur_tl': eur_tl,
                'eur_usd': eur_usd,
            }
    except (urllib.error.URLError, urllib.error.HTTPError, ET.ParseError, Exception) as e:
        print(f"  ⚠ TCMB kur çekme hatası: {e}")
    return None


def guncel_kur(varsayilan_usd_tl=38.5, varsayilan_eur_usd=1.08):
    """
    Güncel kuru getir — önce cache, yoksa TCMB, o da yoksa varsayılan.
    Her durumda dict döner: {usd_tl, eur_usd, eur_tl, kaynak, tarih}
    """
    # 1. Cache kontrol
    cache = kur_cache_oku()
    if cache:
        return cache

    # 2. TCMB'den çek
    tcmb = kur_tcmb_cek()
    if tcmb:
        kur_cache_yaz(tcmb['usd_tl'], tcmb['eur_tl'], tcmb['eur_usd'], 'TCMB')
        return {
            'tarih': date.today().isoformat(),
            'usd_tl': round(tcmb['usd_tl'], 4),
            'eur_tl': round(tcmb['eur_tl'], 4),
            'eur_usd': round(tcmb['eur_usd'], 4),
            'kaynak': 'TCMB',
        }

    # 3. En son cache (eski de olsa)
    if os.path.exists(KUR_CACHE_DOSYA):
        try:
            with open(KUR_CACHE_DOSYA, 'r', encoding='utf-8') as f:
                eski = json.load(f)
            eski['kaynak'] = eski.get('kaynak', 'TCMB') + ' (eski)'
            return eski
        except Exception:
            pass

    # 4. Varsayılan
    return {
        'tarih': date.today().isoformat(),
        'usd_tl': varsayilan_usd_tl,
        'eur_tl': round(varsayilan_usd_tl * varsayilan_eur_usd, 4),
        'eur_usd': varsayilan_eur_usd,
        'kaynak': 'Varsayılan',
    }
