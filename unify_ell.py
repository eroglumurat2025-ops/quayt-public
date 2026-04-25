"""
ELL (18 hizmet) -> 1 birlesik hizmet.
islem: el_ind / el_yuk / el_akt
tip: 20 / 40
sinif: gp / rf / oog
"""
from app.database import SessionLocal
from app.models import Service, ServiceRate, ServiceCategory


def unify_ell():
    db = SessionLocal()
    
    print("=" * 60)
    print("ELL HIZMETLERINI BIRLESTIRME")
    print("=" * 60)
    
    # Map: hizmet_kodu -> (islem, kont_tip, kont_sinif, durum)
    mapping = {
        "ell_el_ind_20":     ("el_ind", "20", "gp",  "dolu"),
        "ell_el_ind_40":     ("el_ind", "40", "gp",  "dolu"),
        "ell_el_ind_20rf":   ("el_ind", "20", "rf",  "dolu"),
        "ell_el_ind_40rf":   ("el_ind", "40", "rf",  "dolu"),
        "ell_el_ind_20oog":  ("el_ind", "20", "oog", "dolu"),
        "ell_el_ind_40oog":  ("el_ind", "40", "oog", "dolu"),
        "ell_el_yuk_20":     ("el_yuk", "20", "gp",  "dolu"),
        "ell_el_yuk_40":     ("el_yuk", "40", "gp",  "dolu"),
        "ell_el_yuk_20rf":   ("el_yuk", "20", "rf",  "dolu"),
        "ell_el_yuk_40rf":   ("el_yuk", "40", "rf",  "dolu"),
        "ell_el_yuk_20oog":  ("el_yuk", "20", "oog", "dolu"),
        "ell_el_yuk_40oog":  ("el_yuk", "40", "oog", "dolu"),
        "ell_el_akt_20":     ("el_akt", "20", "gp",  "dolu"),
        "ell_el_akt_40":     ("el_akt", "40", "gp",  "dolu"),
        "ell_el_akt_20rf":   ("el_akt", "20", "rf",  "dolu"),
        "ell_el_akt_40rf":   ("el_akt", "40", "rf",  "dolu"),
        "ell_el_akt_20oog":  ("el_akt", "20", "oog", "dolu"),
        "ell_el_akt_40oog":  ("el_akt", "40", "oog", "dolu"),
    }
    
    cat = db.query(ServiceCategory).filter(ServiceCategory.kod == "ELL").first()
    if not cat:
        print("HATA: ELL kategorisi bulunamadi")
        return
    
    unified = db.query(Service).filter(Service.hizmet_kodu == "ellecleme").first()
    if unified:
        print(f"Birlesik servis zaten var: id={unified.id}")
    else:
        unified = Service(
            hizmet_kodu="ellecleme",
            hizmet_adi="Konteyner Ellecleme",
            aciklama="Indirme, Yukleme, Aktarma elleclemeleri",
            category_id=cat.id,
            olcum_birimi="adet",
            kapsam="her_ikisi",
            formul_tipi="adet_bazli",
            kdv_orani=18.0,
            ax_kodu="ELL",
            aktif=True,
        )
        db.add(unified)
        db.flush()
        print(f"Yeni birlesik servis: id={unified.id}, kod=ellecleme")
    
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
            old_svc.aciklama = (old_svc.aciklama or "") + " [DEPRECATED: ellecleme servisine birlesti]"
            continue
        
        for r in rates:
            r.service_id = unified.id
            r.islem = islem
            r.kont_tip = tip
            r.kont_sinif = sinif
            r.durum = durum
            moved += 1
        
        old_svc.aktif = False
        old_svc.aciklama = (old_svc.aciklama or "") + " [DEPRECATED: ellecleme servisine birlesti]"
        
        print(f"[OK]   {old_kod:25s} -> {islem:7s} {tip} {sinif:3s} {durum} ({len(rates)} tarife)")
    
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
    unify_ell()