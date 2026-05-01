"""
Koordinat -> insan-okunur bolge adi.

Buradaki bbox'lar kaba — operatorlerin "gemim nerelerde" sorusuna
hizli cevap vermek icin. Hassas konum icin koordinat veya port_code
kullanilir, bu helper sadece sayfa listesi/badge icin tasarlandi.

Sira onemli: dar bolgeler genis olanlardan once kontrol edilir
(Marmara, Akdeniz'in alt kumesi degildir ama Ege/Bogaz oncelikli).
"""

from typing import Optional


def coarse_region(lat: Optional[float], lon: Optional[float]) -> str:
    """Lat/lon -> Turkce bolge adi. Tanimli degilse koordinat dondurur."""
    if lat is None or lon is None:
        return "—"

    # Türk denizcilik bağlamı — daha dar bbox'lar önce
    if 40.9 <= lat <= 41.3 and 28.8 <= lon <= 29.3:
        return "İstanbul Boğazı"
    if 39.9 <= lat <= 40.5 and 25.9 <= lon <= 26.8:
        return "Çanakkale Boğazı"
    if 40.3 <= lat <= 41.2 and 26.5 <= lon <= 30.0:
        return "Marmara Denizi"
    if 35.0 <= lat <= 41.0 and 22.0 <= lon <= 28.0:
        return "Ege Denizi"
    if 41.0 <= lat <= 47.5 and 27.0 <= lon <= 42.0:
        return "Karadeniz"
    # Akdeniz (Cebelitarik'tan Kibris/Suriye'ye)
    if 30.0 <= lat <= 46.0 and -6.0 <= lon <= 37.0:
        return "Akdeniz"
    if 27.0 <= lat <= 32.0 and 32.0 <= lon <= 34.5:
        return "Süveyş Kanalı"
    if 12.0 <= lat <= 30.0 and 32.0 <= lon <= 44.0:
        return "Kızıldeniz"
    if 23.0 <= lat <= 30.0 and 48.0 <= lon <= 57.0:
        return "Basra Körfezi"
    # Atlantik — iki bbox: Akdeniz altinda genis (Afrika bati kiyisi),
    # Akdeniz enleminde dar (Iber yarim adasi batisi)
    if -60.0 <= lat <= 30.0 and -80.0 <= lon <= 20.0:
        return "Atlantik Okyanusu"
    if 30.0 <= lat <= 70.0 and -80.0 <= lon <= -10.0:
        return "Atlantik Okyanusu"
    if -60.0 <= lat <= 30.0 and 30.0 <= lon <= 110.0:
        return "Hint Okyanusu"
    if -60.0 <= lat <= 70.0 and (lon >= 110.0 or lon <= -80.0):
        return "Pasifik Okyanusu"

    # Tanimsiz: koordinat dondur
    return f"{lat:.2f}, {lon:.2f}"
