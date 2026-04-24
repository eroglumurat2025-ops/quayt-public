"""Test: Ardiye hesaplama - kademeli fiyat"""
from app.database import SessionLocal
from app.models import Service, ServiceRate
from datetime import date


def hesapla_kademeli(kademeler, gun_sayisi, gecen_gun=0):
    """
    Calculate tier-based price.
    kademeler: [{"den": 1, "ke": 15, "fiyat": 10}, ...]
    gun_sayisi: number of days in this period
    gecen_gun: cumulative days already passed (for multi-tariff support)
    """
    toplam = 0.0
    detay = []
    
    for kademe in kademeler:
        den = kademe["den"]
        ke = kademe.get("ke")
        fiyat = kademe["fiyat"]
        
        kademe_basla = max(den, gecen_gun + 1)
        kademe_bitti = (ke if ke else gecen_gun + gun_sayisi + 999)
        
        etkin_basla = max(kademe_basla, gecen_gun + 1)
        etkin_bitti = min(kademe_bitti, gecen_gun + gun_sayisi)
        
        if etkin_bitti >= etkin_basla:
            gun = etkin_bitti - etkin_basla + 1
            ara_tutar = gun * fiyat
            toplam += ara_tutar
            detay.append(f"{etkin_basla}-{etkin_bitti}g x ${fiyat} = ${ara_tutar}")
    
    return toplam, detay


def test():
    db = SessionLocal()
    
    print("=" * 70)
    print("ARDIYE HESAPLAMA TESTI")
    print("=" * 70)
    
    # Find service: Dolu 40' ardiye
    svc = db.query(Service).filter(Service.hizmet_kodu == "ard_40_dolu").first()
    if not svc:
        print("HATA: Dolu 40' ardiye bulunamadi")
        return
    
    rate = db.query(ServiceRate).filter(ServiceRate.service_id == svc.id).first()
    if not rate:
        print("HATA: Tarife bulunamadi")
        return
    
    print(f"\nHizmet: {svc.hizmet_adi} ({svc.ax_kodu})")
    print(f"Gecerlilik: {rate.gecerlilik_basla} -> {rate.gecerlilik_bitti or 'devam'}")
    print(f"Kademeler: {rate.kademeli_json}")
    
    # Test Case 1: 25 gun ardiye, 3 gun muafiyet
    giris = date(2026, 4, 1)
    cikis = date(2026, 4, 25)
    muafiyet = 3
    toplam_gun = (cikis - giris).days + 1
    ucretli_gun = max(0, toplam_gun - muafiyet)
    
    print(f"\n--- TEST 1: Tek Tarife Donemi ---")
    print(f"Giris: {giris}, Cikis: {cikis}")
    print(f"Toplam: {toplam_gun}g, Muafiyet: {muafiyet}g, Ucretli: {ucretli_gun}g")
    
    tutar, detay = hesapla_kademeli(rate.kademeli_json, ucretli_gun)
    
    print(f"\nDetay:")
    for d in detay:
        print(f"  {d}")
    print(f"\n*** TOPLAM: ${tutar:.2f} ***")
    
    # Expected
    expected_15 = 15 * 10  # $150
    expected_7 = 7 * 15    # $105
    expected = expected_15 + expected_7
    print(f"\nBeklenen: ${expected:.2f}")
    print(f"Durum:    {'DOGRU' if abs(tutar - expected) < 0.01 else 'YANLIS'}")
    
    db.close()


if __name__ == "__main__":
    test()