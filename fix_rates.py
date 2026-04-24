"""Fix missing prices in service_rates."""
import sqlite3
import json
from app.database import SessionLocal
from app.models import Service, ServiceRate


def fix_rates():
    db = SessionLocal()
    conn = sqlite3.connect('quayt.db')
    cur = conn.cursor()
    
    print("FIXING MISSING PRICES")
    print("=" * 60)
    
    zero_rates = db.query(ServiceRate).filter(ServiceRate.birim_fiyat_usd == 0).all()
    print(f"Found {len(zero_rates)} rates with fiyat=0")
    
    fixed = 0
    new_rates = 0
    
    for rate in zero_rates:
        svc = db.query(Service).filter(Service.id == rate.service_id).first()
        if not svc:
            continue
        
        kod = svc.hizmet_kodu
        for prefix in ("ard_", "ter_", "plm_", "gmh_", "atk_", "kat_", "ack_", "gka_", "dka_", "pka_"):
            if kod.startswith(prefix):
                kod = kod[len(prefix):]
                break
        
        cur.execute("SELECT deger FROM tariff_rates WHERE kod=? AND yil=2024 LIMIT 1", (kod,))
        row = cur.fetchone()
        if not row:
            continue
        
        deger = json.loads(row[0])
        
        if "sabit" in deger:
            rate.birim_fiyat_usd = float(deger["sabit"])
            fixed += 1
            print(f"  SABIT   {svc.ax_kodu}: ${deger['sabit']}")
        elif "20" in deger or "40" in deger:
            db.delete(rate)
            for tip in ("20", "40"):
                if tip in deger:
                    new_r = ServiceRate(
                        service_id=svc.id,
                        yil=2024,
                        kont_tip=tip,
                        birim_fiyat_usd=float(deger[tip]),
                        gecerlilik_basla=rate.gecerlilik_basla,
                        aktif=True,
                    )
                    db.add(new_r)
                    new_rates += 1
            print(f"  TIPBAZ  {svc.ax_kodu}: 20={deger.get('20')}, 40={deger.get('40')}")
        elif "d1" in deger and "d2" in deger and "esik" in deger:
            d1 = float(deger["d1"])
            d2 = float(deger["d2"])
            esik = int(deger["esik"])
            rate.kademeli_json = [
                {"den": 1, "ke": esik, "fiyat": d1},
                {"den": esik + 1, "ke": None, "fiyat": d2},
            ]
            rate.birim_fiyat_usd = d1
            fixed += 1
            print(f"  KADEME  {svc.ax_kodu}: 1-{esik}g=${d1}, {esik+1}+g=${d2}")
    
    db.commit()
    conn.close()
    
    print()
    print("DONE")
    print(f"Fixed: {fixed} rates")
    print(f"New rates: {new_rates}")
    
    remaining = db.query(ServiceRate).filter(ServiceRate.birim_fiyat_usd == 0).count()
    total = db.query(ServiceRate).count()
    print(f"Remaining zero: {remaining}")
    print(f"Total rates: {total}")
    
    db.close()


if __name__ == "__main__":
    fix_rates()