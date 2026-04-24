"""Test: Ardiye hesaplama - COK TARIFE DONEMI (gercek TOS mantigi)"""
from app.database import SessionLocal
from app.models import Service, ServiceRate
from datetime import date, timedelta


def hesapla_kademeli(kademeler, gun_sayisi, gecen_gun=0):
    """Calculate tier-based price for one period."""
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
            detay.append(f"  Kademe {etkin_basla}-{etkin_bitti}g x ${fiyat} = ${ara_tutar:.2f}")
    
    return toplam, detay


def tarife_donem_bol(rates, giris, cikis):
    """
    Split a (giris, cikis) period into sub-periods based on rate validity.
    Returns: [(basla, bitti, rate), ...]
    """
    donemler = []
    
    # Sort rates by start date
    rates_sorted = sorted(rates, key=lambda r: r.gecerlilik_basla or date(1900, 1, 1))
    
    for rate in rates_sorted:
        rate_basla = rate.gecerlilik_basla or date(1900, 1, 1)
        rate_bitti = rate.gecerlilik_bitti or date(2100, 12, 31)
        
        # Intersect with (giris, cikis)
        donem_basla = max(giris, rate_basla)
        donem_bitti = min(cikis, rate_bitti)
        
        if donem_basla <= donem_bitti:
            donemler.append((donem_basla, donem_bitti, rate))
    
    return donemler


def test():
    db = SessionLocal()
    
    print("=" * 70)
    print("ARDIYE HESAPLAMA - COK TARIFE DONEMI TESTI")
    print("=" * 70)
    
    # Get service and ALL rates
    svc = db.query(Service).filter(Service.hizmet_kodu == "ard_40_dolu").first()
    rates = db.query(ServiceRate).filter(
        ServiceRate.service_id == svc.id,
        ServiceRate.aktif == True,
    ).all()
    
    print(f"\nHizmet: {svc.hizmet_adi} ({svc.ax_kodu})")
    print(f"Mevcut tarife sayisi: {len(rates)}")
    for i, r in enumerate(rates, 1):
        bitti = r.gecerlilik_bitti or "devam"
        print(f"  {i}. {r.gecerlilik_basla} -> {bitti}, kademeler={r.kademeli_json}")
    
    # SCENARIO: 40' Dolu ardiye, iki tarife donemi uzerinde
    giris = date(2026, 3, 15)
    cikis = date(2026, 4, 25)
    muafiyet = 3
    toplam_gun = (cikis - giris).days + 1
    ucretli_gun = max(0, toplam_gun - muafiyet)
    
    print(f"\n--- TEST 2: Tarife Gecis Donemi ---")
    print(f"Giris: {giris}")
    print(f"Cikis: {cikis}")
    print(f"Toplam: {toplam_gun} gun, Muafiyet: {muafiyet} gun, Ucretli: {ucretli_gun} gun")
    
    # Apply muafiyet to beginning
    ucretli_basla = giris + timedelta(days=muafiyet)
    print(f"Ucretli baslangic: {ucretli_basla}")
    
    # Split into tariff periods
    donemler = tarife_donem_bol(rates, ucretli_basla, cikis)
    
    print(f"\nTarife donemleri:")
    for basla, bitti, rate in donemler:
        gun = (bitti - basla).days + 1
        print(f"  {basla} -> {bitti} ({gun} gun) - fiyat ${rate.birim_fiyat_usd}")
    
    # Calculate per period with cumulative days
    total = 0.0
    gecen_gun = 0
    
    print(f"\nHesaplama:")
    for basla, bitti, rate in donemler:
        gun = (bitti - basla).days + 1
        print(f"\n  DONEM: {basla} -> {bitti} ({gun} gun)")
        print(f"  Kademeler: {rate.kademeli_json}")
        print(f"  Gecen gun (kumulatif): {gecen_gun}")
        
        tutar, detay = hesapla_kademeli(rate.kademeli_json, gun, gecen_gun)
        total += tutar
        gecen_gun += gun
        
        for d in detay:
            print(d)
        print(f"  Ara toplam: ${tutar:.2f}")
    
    print(f"\n" + "=" * 70)
    print(f"*** GENEL TOPLAM: ${total:.2f} ***")
    print("=" * 70)
    
    # Expected calculation
    # Donem 1 (Mart 18-31, 14g, gecen_gun 0 -> 14):
    #   1-14g x $10 = $140
    # Donem 2 (Nisan 1-25, 25g, gecen_gun 14 -> 39):
    #   15g x $12 = $12   (kumulatif 15. gun = kademe 1 son)
    #   16-39g = 24g x $18 = $432
    #   Ara: $444
    # TOPLAM: $584
    expected = 140 + 12 + 432
    print(f"\nBeklenen: ${expected:.2f}")
    print(f"Sonuc: {'DOGRU' if abs(total - expected) < 0.01 else 'YANLIS (beklenen ile fark var)'}")
    
    db.close()


if __name__ == "__main__":
    test()