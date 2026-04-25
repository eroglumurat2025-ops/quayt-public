"""
Birleştir: 8 ayrı ardiye hizmeti → 1 tek "Ardiye" hizmeti.
Tarifelere kont_tip/sinif/durum etiketleri ekle.
Eski hizmetleri pasifleştir (silme - geri dönüş için).
"""
from app.database import SessionLocal
from app.models import Service, ServiceRate, ServiceCategory


def unify():
    db = SessionLocal()
    
    print("=" * 60)
    print("ARDIYE HIZMETLERINI BIRLESTIRME")
    print("=" * 60)
    
    mapping = {
        "ard_20_dolu":    ("20", "gp", "dolu"),
        "ard_40_dolu":    ("40", "gp", "dolu"),
        "ard_20_bos":     ("20", "gp", "bos"),
        "ard_40_bos":     ("40", "gp", "bos"),
        "ard_20_dolu_rf": ("20", "rf", "dolu"),
        "ard_40_dolu_rf": ("40", "rf", "dolu"),
        "ard_20_bos_rf":  ("20", "rf", "bos"),
        "ard_40_bos_rf":  ("40", "rf", "bos"),
    }
    
    cat = db.query(ServiceCategory).filter(ServiceCategory.kod == "ARD").first()
    if not cat:
        print("HATA: ARD kategorisi bulunamadi")
        return
    
    unified = db.query(Service).filter(Service.hizmet_kodu == "ardiye").first()
    if unified:
        print(f"Birlesik servis zaten var: id={unified.id}")
    else:
        unified = Service(
            hizmet_kodu="ardiye",
            hizmet_adi="Konteyner Ardiye",
            aciklama="Tum konteyner tipleri icin ardiye/depolama hizmeti",
            category_id=cat.id,
            olcum_birimi="gun",
            kapsam="musteri_hesabi",
            formul_tipi="kademeli",
            kdv_orani=18.0,
            ax_kodu="ALP-ARD",
            aktif=True,
        )
        db.add(unified)
        db.flush()
        print(f"Yeni birlesik servis olusturuldu: id={unified.id}, kod=ardiye")
    
    print()
    
    moved = 0
    for old_kod, (tip, sinif, durum) in mapping.items():
        old_svc = db.query(Service).filter(Service.hizmet_kodu == old_kod).first()
        if not old_svc:
            print(f"[SKIP] {old_kod} bulunamadi")
            continue
        
        rates = db.query(ServiceRate).filter(ServiceRate.service_id == old_svc.id).all()
        if not rates:
            print(f"[SKIP] {old_kod}: tarife yok")
            continue
        
        for r in rates:
            r.service_id = unified.id
            r.kont_tip = tip
            r.kont_sinif = sinif
            r.durum = durum
            moved += 1
        
        old_svc.aktif = False
        old_svc.aciklama = (old_svc.aciklama or "") + " [DEPRECATED: ardiye servisine birlesti]"
        
        print(f"[OK]   {old_kod} -> {tip} {sinif} {durum} ({len(rates)} tarife)")
    
    db.commit()
    
    print()
    print("=" * 60)
    print(f"TOPLAM TASINAN TARIFE: {moved}")
    
    new_rates = db.query(ServiceRate).filter(ServiceRate.service_id == unified.id).count()
    print(f"Birlesik servis tarife sayisi: {new_rates}")
    
    deprecated = db.query(Service).filter(Service.hizmet_kodu.in_(mapping.keys())).all()
    print(f"Pasiflestirilen eski servis: {len(deprecated)}")
    print("=" * 60)
    
    db.close()


if __name__ == "__main__":
    unify()