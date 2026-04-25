"""
KYB (21 hizmet) -> 1 birlesik hizmet.
islem alanini doldur: bosalt, yukle, yb, tekrar
kont_tip, kont_sinif, durum etiketlerini de doldur.
"""
from app.database import SessionLocal
from app.models import Service, ServiceRate, ServiceCategory


def unify_kyb():
    db = SessionLocal()
    
    print("=" * 60)
    print("KYB HIZMETLERINI BIRLESTIRME")
    print("=" * 60)
    
    # Map old hizmet_kodu -> (islem, kont_tip, kont_sinif, durum)
    mapping = {
        # Bosaltma
        "kyb_kont_bosalt":       ("bosalt", None, "gp",  "dolu"),
        "kyb_kont_bosalt_20":    ("bosalt", "20", "gp",  "dolu"),
        "kyb_kont_bosalt_40":    ("bosalt", "40", "gp",  "dolu"),
        "kyb_kont_bosalt_20rf":  ("bosalt", "20", "rf",  "dolu"),
        "kyb_kont_bosalt_40rf":  ("bosalt", "40", "rf",  "dolu"),
        "kyb_kont_bosalt_20oog": ("bosalt", "20", "oog", "dolu"),
        "kyb_kont_bosalt_40oog": ("bosalt", "40", "oog", "dolu"),
        # Yukleme
        "kyb_kont_yukle":        ("yukle",  None, "gp",  "dolu"),
        "kyb_kont_yukle_20":     ("yukle",  "20", "gp",  "dolu"),
        "kyb_kont_yukle_40":     ("yukle",  "40", "gp",  "dolu"),
        "kyb_kont_yukle_20rf":   ("yukle",  "20", "rf",  "dolu"),
        "kyb_kont_yukle_40rf":   ("yukle",  "40", "rf",  "dolu"),
        "kyb_kont_yukle_20oog":  ("yukle",  "20", "oog", "dolu"),
        "kyb_kont_yukle_40oog":  ("yukle",  "40", "oog", "dolu"),
        # Bos kont yukleme/bosaltma (YB)
        "kyb_kont_bos_yb":       ("yb",     None, "gp",  "bos"),
        "kyb_kont_bos_yb_20":    ("yb",     "20", "gp",  "bos"),
        "kyb_kont_bos_yb_40":    ("yb",     "40", "gp",  "bos"),
        "kyb_kont_bos_yb_rf":    ("yb",     None, "rf",  "bos"),
        # Tekrar sevk
        "kyb_kont_tekrar":       ("tekrar", None, "gp",  "dolu"),
        "kyb_kont_tekrar_20":    ("tekrar", "20", "gp",  "dolu"),
        "kyb_kont_tekrar_40":    ("tekrar", "40", "gp",  "dolu"),
    }
    
    cat = db.query(ServiceCategory).filter(ServiceCategory.kod == "KYB").first()
    if not cat:
        print("HATA: KYB kategorisi bulunamadi")
        return
    
    unified = db.query(Service).filter(Service.hizmet_kodu == "kyb").first()
    if unified:
        print(f"Birlesik servis zaten var: id={unified.id}")
    else:
        unified = Service(
            hizmet_kodu="kyb",
            hizmet_adi="Konteyner Yukleme/Bosaltma",
            aciklama="Tum konteyner yukleme, bosaltma, tekrar sevk islemleri",
            category_id=cat.id,
            olcum_birimi="adet",
            kapsam="her_ikisi",
            formul_tipi="adet_bazli",
            kdv_orani=18.0,
            ax_kodu="ALP-KYB",
            aktif=True,
        )
        db.add(unified)
        db.flush()
        print(f"Yeni birlesik servis: id={unified.id}, kod=kyb")
    
    print()
    
    moved = 0
    for old_kod, (islem, tip, sinif, durum) in mapping.items():
        old_svc = db.query(Service).filter(Service.hizmet_kodu == old_kod).first()
        if not old_svc:
            print(f"[SKIP] {old_kod} bulunamadi")
            continue
        
        rates = db.query(ServiceRate).filter(ServiceRate.service_id == old_svc.id).all()
        if not rates:
            print(f"[NORATE] {old_kod}: tarife yok")
            old_svc.aktif = False
            old_svc.aciklama = (old_svc.aciklama or "") + " [DEPRECATED: kyb servisine birlesti]"
            continue
        
        for r in rates:
            r.service_id = unified.id
            r.islem = islem
            r.kont_tip = tip
            r.kont_sinif = sinif
            r.durum = durum
            moved += 1
        
        old_svc.aktif = False
        old_svc.aciklama = (old_svc.aciklama or "") + " [DEPRECATED: kyb servisine birlesti]"
        
        print(f"[OK]   {old_kod:30s} -> {islem:8s} {tip or '-':3s} {sinif:3s} {durum} ({len(rates)} tarife)")
    
    db.commit()
    
    print()
    print("=" * 60)
    print(f"TASINAN TARIFE: {moved}")
    
    new_rates = db.query(ServiceRate).filter(ServiceRate.service_id == unified.id).count()
    print(f"Birlesik servis tarife sayisi: {new_rates}")
    
    deprecated = db.query(Service).filter(Service.hizmet_kodu.in_(mapping.keys())).all()
    print(f"Pasiflestirilen eski servis: {len(deprecated)}")
    print("=" * 60)
    
    db.close()


if __name__ == "__main__":
    unify_kyb()