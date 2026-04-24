"""
Otomatik yedekleme modülü — PortTrack
- Her Flask başladığında son yedek 24 saatten eski ise yeni yedek alır
- Son 30 günlük yedeği tutar, eskilerini siler
- Haftada bir dış lokasyona (Google Drive / USB) kopya hatırlatır
"""
import os
import shutil
import sqlite3
from datetime import datetime, timedelta


def yedek_klasor():
    """Yedek klasörü yolu"""
    klasor = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'yedek')
    os.makedirs(klasor, exist_ok=True)
    return klasor


def son_yedek_zamani():
    """En son yedek dosyasının zamanı (datetime) veya None"""
    klasor = yedek_klasor()
    dosyalar = [f for f in os.listdir(klasor) if f.startswith('porttrack_') and f.endswith('.db')]
    if not dosyalar:
        return None
    dosyalar.sort(reverse=True)
    en_son = os.path.join(klasor, dosyalar[0])
    return datetime.fromtimestamp(os.path.getmtime(en_son))


def yedek_al(zorla=False):
    """
    Veritabanı yedeği al.
    zorla=False: son yedek 24 saatten eski ise al
    zorla=True: her durumda yeni yedek al
    """
    db_yolu = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'porttrack.db')
    if not os.path.exists(db_yolu):
        return None

    # Son yedek 24 saatten yeni ise atla
    if not zorla:
        son = son_yedek_zamani()
        if son and (datetime.now() - son) < timedelta(hours=24):
            return None

    # Yeni yedek al — SQLite güvenli kopyalama (VACUUM INTO)
    zaman = datetime.now().strftime('%Y-%m-%d_%H%M%S')
    hedef = os.path.join(yedek_klasor(), f'porttrack_{zaman}.db')

    try:
        # SQLite'ın kendi backup API'sini kullan — hot backup
        kaynak_db = sqlite3.connect(db_yolu)
        hedef_db = sqlite3.connect(hedef)
        kaynak_db.backup(hedef_db)
        hedef_db.close()
        kaynak_db.close()
        print(f"  ✓ Yedek alındı: {os.path.basename(hedef)} ({os.path.getsize(hedef)//1024} KB)")
        eski_yedekleri_temizle()
        return hedef
    except Exception as e:
        print(f"  ✗ Yedek hatası: {e}")
        return None


def eski_yedekleri_temizle(max_gun=30):
    """30 günden eski yedekleri sil"""
    klasor = yedek_klasor()
    sinir = datetime.now() - timedelta(days=max_gun)
    silinen = 0
    for f in os.listdir(klasor):
        if f.startswith('porttrack_') and f.endswith('.db'):
            yol = os.path.join(klasor, f)
            if datetime.fromtimestamp(os.path.getmtime(yol)) < sinir:
                try:
                    os.remove(yol)
                    silinen += 1
                except Exception:
                    pass
    if silinen > 0:
        print(f"  ℹ {silinen} eski yedek temizlendi (>{max_gun} gün)")


def yedek_listesi():
    """Tüm yedeklerin listesi — yönetim ekranı için"""
    klasor = yedek_klasor()
    liste = []
    for f in sorted(os.listdir(klasor), reverse=True):
        if f.startswith('porttrack_') and f.endswith('.db'):
            yol = os.path.join(klasor, f)
            liste.append({
                'dosya': f,
                'boyut_kb': os.path.getsize(yol) // 1024,
                'tarih': datetime.fromtimestamp(os.path.getmtime(yol)).strftime('%Y-%m-%d %H:%M:%S'),
                'yol': yol,
            })
    return liste


def son_dis_yedek_gun():
    """Son dış yedek kaç gün önce alındı (işaret dosyasından oku)"""
    isaret = os.path.join(yedek_klasor(), '.dis_yedek_tarihi')
    if not os.path.exists(isaret):
        return None
    try:
        with open(isaret, 'r') as f:
            zaman = datetime.fromisoformat(f.read().strip())
        return (datetime.now() - zaman).days
    except Exception:
        return None


def dis_yedek_kaydet():
    """Dış yedek alındığını işaretle"""
    isaret = os.path.join(yedek_klasor(), '.dis_yedek_tarihi')
    with open(isaret, 'w') as f:
        f.write(datetime.now().isoformat())
