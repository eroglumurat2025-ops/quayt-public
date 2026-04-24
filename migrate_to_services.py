"""
Migration script: tariff_rates -> services + service_rates
FIXED: kod, ad, deger.ad, deger.birim
"""

from app.database import SessionLocal
from app.models import TariffRate, ServiceCategory, Service, ServiceRate
from app.services.ax_generator import generate_ax_kodu


CATEGORIES = {
    "KONTEYNER_YB": {"kod": "KYB", "ad": "Konteyner Yukleme/Bosaltma", "ikon": "ship", "sira": 1},
    "KONTEYNER_ARDIYE": {"kod": "ARD", "ad": "Konteyner Ardiye", "ikon": "box", "sira": 2},
    "ELLECLEME": {"kod": "ELL", "ad": "Ellecleme", "ikon": "building", "sira": 3},
    "TERMINAL": {"kod": "TER", "ad": "Terminal Hizmetleri", "ikon": "wrench", "sira": 4},
    "SHIFTING": {"kod": "SHF", "ad": "Shifting", "ikon": "arrows", "sira": 5},
    "BARINMA": {"kod": "BAR", "ad": "Barinma", "ikon": "anchor", "sira": 6},
    "PALAMAR": {"kod": "PLM", "ad": "Palamar", "ikon": "rope", "sira": 7},
    "GEMI": {"kod": "GMH", "ad": "Gemi Hizmetleri", "ikon": "boat", "sira": 8},
    "ATIK": {"kod": "ATK", "ad": "Atik Hizmetleri", "ikon": "trash", "sira": 9},
    "KONT_ATIK": {"kod": "KAT", "ad": "Konteyner Atik", "ikon": "recycle", "sira": 10},
    "ACENTE_CEKICI": {"kod": "ACK", "ad": "Acente Cekici", "ikon": "truck", "sira": 11},
    "GK_ARDIYE": {"kod": "GKA", "ad": "Genel Kargo Ardiye", "ikon": "clipboard", "sira": 12},
    "DK_ARDIYE": {"kod": "DKA", "ad": "Dokme Kargo Ardiye", "ikon": "wheat", "sira": 13},
    "PK_ARDIYE": {"kod": "PKA", "ad": "Proje Kargo Ardiye", "ikon": "factory", "sira": 14},
    "SCALAR": {"kod": "SCL", "ad": "Sabit Degerler", "ikon": "settings", "sira": 99},
}


def get_fiyat(deger):
    """Extract price from deger JSON. Returns 0 if not found."""
    if not deger or not isinstance(deger, dict):
        return 0.0
    # Try common keys
    for key in ("birim", "birim_fiyat", "fiyat", "deger", "value"):
        if key in deger:
            val = deger[key]
            if isinstance(val, (int, float)):
                return float(val)
    return 0.0


def get_ad(deger, fallback):
    """Extract display name from deger JSON."""
    if isinstance(deger, dict) and "ad" in deger:
        return deger["ad"]
    return fallback


def migrate():
    db = SessionLocal()
    print("=" * 60)
    print("QUAYT: TARIFE -> SERVICE MIGRATION")
    print("=" * 60)
    
    try:
        print("\n1. Cleaning existing service data...")
        db.query(ServiceRate).delete()
        db.query(Service).delete()
        db.query(ServiceCategory).delete()
        db.commit()
        print("   OK")
        
        print("\n2. Creating service categories...")
        cat_map = {}
        for name, info in CATEGORIES.items():
            cat = ServiceCategory(
                kod=info["kod"],
                ad=info["ad"],
                ikon=info.get("ikon", ""),
                sira=info["sira"],
                aktif=True,
            )
            db.add(cat)
            cat_map[name] = cat
        db.commit()
        print(f"   Created {len(cat_map)} categories")
        
        print("\n3. Migrating tariff rates...")
        all_rates = db.query(TariffRate).all()
        print(f"   Source: {len(all_rates)} tariff records")
        
        groups = {}
        for r in all_rates:
            key = (r.kategori, r.kod)
            if key not in groups:
                groups[key] = []
            groups[key].append(r)
        
        created_svc = 0
        created_rate = 0
        skipped = 0
        
        for (kat_name, kod_hiz), rlist in groups.items():
            if kat_name not in cat_map:
                skipped += len(rlist)
                continue
            
            cat = cat_map[kat_name]
            first = rlist[0]
            adi = get_ad(first.deger, first.ad or kod_hiz)
            
            tip = sinif = durum = islem = None
            for p in kod_hiz.split("_"):
                if p in ("20", "40", "45"): tip = p
                elif p in ("gp", "hc", "rf", "rh", "oog", "ot", "fr", "tk"): sinif = p
                elif p in ("dolu", "bos"): durum = p
                elif p in ("bosalt", "yukle", "tekrar", "ardiye"): islem = p
            
            olcum = "gun" if "ardiye" in kod_hiz.lower() else ("sabit" if kat_name == "SCALAR" else "adet")
            
            try:
                ax = generate_ax_kodu(db, cat.kod, adi, kont_tip=tip, kont_sinif=sinif, durum=durum, islem=islem)
            except Exception as e:
                ax = f"ALP-{cat.kod}-{kod_hiz[:8].upper()}"
            
            svc = Service(
                hizmet_kodu=f"{cat.kod.lower()}_{kod_hiz}",
                hizmet_adi=adi,
                aciklama=first.aciklama,
                category_id=cat.id,
                olcum_birimi=olcum,
                kapsam="gemi_ve_musteri",
                formul_tipi="carpim",
                formul_ifadesi="miktar * birim_fiyat",
                kdv_orani=18.0 if kat_name != "SCALAR" else 0.0,
                ax_kodu=ax,
                aktif=True,
                olusturan_kullanici="migration",
            )
            db.add(svc)
            db.flush()
            created_svc += 1
            
            for r in rlist:
                fiyat = get_fiyat(r.deger)
                sr = ServiceRate(
                    service_id=svc.id,
                    yil=r.yil,
                    kont_tip=tip,
                    kont_sinif=sinif,
                    durum=durum,
                    birim_fiyat_usd=fiyat,
                    aktif=True,
                )
                db.add(sr)
                created_rate += 1
        
        db.commit()
        
        print(f"\n   Created {created_svc} services")
        print(f"   Created {created_rate} service rates")
        if skipped:
            print(f"   Skipped {skipped} records")
        
        print("\n" + "=" * 60)
        print("MIGRATION COMPLETE")
        print("=" * 60)
        
        print(f"Categories: {db.query(ServiceCategory).count()}")
        print(f"Services:   {db.query(Service).count()}")
        print(f"Rates:      {db.query(ServiceRate).count()}")
        
        print("\nFirst 10 services:")
        for s in db.query(Service).limit(10).all():
            rate = db.query(ServiceRate).filter(ServiceRate.service_id == s.id).first()
            price = f"${rate.birim_fiyat_usd}" if rate else "-"
            adi_short = (s.hizmet_adi or "")[:40]
            print(f"   {s.ax_kodu:20s} {adi_short:40s} {price}")
        
        print("\nOK - Legacy tariff_* tables untouched.")
        
    except Exception as e:
        db.rollback()
        print(f"\nFAILED: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    migrate()