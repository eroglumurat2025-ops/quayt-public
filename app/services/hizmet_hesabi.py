"""
Quayt — Hizmet Hesabi (Sprint 16)

3. sahis musteri talep formundan hizmet hesabi:
  - Secilen konteyner(ler) veya BL kapsamindaki konteynerler
  - Her hizmet icin tarife uygulanir (ServiceRate)
  - Ardiye: talep_tarihi'ne gore gun sayisi (Container ContainerEvent.GATE_IN dan)
  - Cift odeme: daha onceden odenmis hizmetler GOSTERILIR ama HESABA KATILMAZ

Kullanim:
    from app.services.hizmet_hesabi import hesapla_3sahis_hizmetler
    sonuc = hesapla_3sahis_hizmetler(
        db, customer_id, kategori, secili_container_ids, bl_id, talep_tarihi,
    )
    # sonuc: {
    #   "kalemler": [...],          # hesaba katilan kalemler
    #   "odenmis_kalemler": [...],  # gosterilir ama hesaba katilmaz (cift odeme)
    #   "ara_toplam_usd": ..,
    #   "kdv_usd": ..,
    #   "genel_toplam_usd": ..,
    # }
"""

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models import (
    Container, BL, Service, ServiceRate, Calculation, CalculationItem,
)


# Kategori -> hizmet kodu ipucu (cfs_calculation ile uyumlu, daha detayli)
KATEGORI_HIZMET_KODLARI = {
    "ic_bosaltma": ["IC_BOSALTMA", "STRIPPING", "BOSALTMA"],
    "ic_dolum": ["IC_DOLUM", "STUFFING", "DOLUM"],
    "stripping": ["STRIPPING", "IC_BOSALTMA"],
    "stuffing": ["STUFFING", "IC_DOLUM"],
    "dolu_cikis": ["DOLU_CIKIS", "GATE_OUT", "CIKIS"],
    "muayene": ["MUAYENE", "INSPECTION"],
    "tam_tespit": ["TAM_TESPIT", "INSPECTION"],
    "ilaclama": ["ILACLAMA", "FUMIGATION"],
    "yikama": ["YIKAMA", "WASH"],
    "tamir": ["TAMIR", "REPAIR"],
    "aktarma_kapali_depo": ["AKTARMA"],
    "ardiye": ["ARDIYE", "STORAGE"],
}


def _find_service_rate(
    db: Session, hizmet_kodlari: list[str],
    kont_tip: Optional[str], kont_sinif: Optional[str], durum: Optional[str],
    yil: int,
) -> Optional[tuple[Service, ServiceRate]]:
    """En spesifik ServiceRate bul. hizmet_kodlari onceligi sirasinda dener."""
    for kod_prefix in hizmet_kodlari:
        # Service ad/kod match
        srv = (
            db.query(Service)
            .filter(Service.aktif == True)  # noqa: E712
            .filter(Service.hizmet_kodu.like(f"%{kod_prefix}%"))
            .first()
        )
        if not srv:
            continue
        # Rate match (yil + opsiyonel kont_tip)
        rate_q = (
            db.query(ServiceRate)
            .filter(ServiceRate.service_id == srv.id)
            .filter(ServiceRate.yil == yil)
            .filter(ServiceRate.aktif == True)  # noqa: E712
        )
        if kont_tip:
            r = rate_q.filter(ServiceRate.kont_tip == kont_tip).first()
            if r:
                return srv, r
        # Genel rate
        r = rate_q.filter(ServiceRate.kont_tip.is_(None)).first()
        if r:
            return srv, r
    return None


def _gate_in_tarihi(db: Session, container: Container) -> Optional[datetime]:
    """Konteyner yard'a giris tarihi (GATE_IN event)."""
    from app.models import ContainerEvent
    ev = (
        db.query(ContainerEvent)
        .filter(ContainerEvent.container_id == container.id)
        .filter(ContainerEvent.tip == "GATE_IN")
        .order_by(ContainerEvent.zaman)
        .first()
    )
    return ev.zaman if ev else None


def _onceden_odenmis(
    db: Session, konteyner_no: str, hizmet_kodu: str
) -> Optional[CalculationItem]:
    """Konteyner+hizmet kombinasyonu kesinlesmis Calculation'da var mi?"""
    if not konteyner_no:
        return None
    return (
        db.query(CalculationItem)
        .join(Calculation, Calculation.id == CalculationItem.calculation_id)
        .filter(Calculation.durum.in_(("kesinlesmis", "tahsil")))
        .filter(CalculationItem.hizmet_kodu == hizmet_kodu)
        .filter(CalculationItem.kapsam_aciklamasi.ilike(f"%{konteyner_no}%"))
        .first()
    )


def _resolve_containers(
    db: Session, secili_container_ids: Optional[list[int]],
    bl_id: Optional[int], bl_no: Optional[str],
) -> list[Container]:
    """Secili konteynerler veya BL kapsamindaki tum konteynerler."""
    if secili_container_ids:
        return (
            db.query(Container)
            .filter(Container.id.in_(secili_container_ids))
            .all()
        )
    if bl_id:
        return db.query(Container).filter(Container.bl_id == bl_id).all()
    if bl_no:
        bl = db.query(BL).filter(BL.bl_no == bl_no).first()
        if bl:
            return db.query(Container).filter(Container.bl_id == bl.id).all()
    return []


def hesapla_3sahis_hizmetler(
    db: Session,
    customer_id: int,
    kategori: str,
    secili_container_ids: Optional[list[int]] = None,
    bl_id: Optional[int] = None,
    bl_no: Optional[str] = None,
    talep_tarihi: Optional[datetime] = None,
) -> dict:
    """3.sahis talebi icin hizmet hesabi.

    Returns:
      {
        "kalemler":         [hesaba katilanlar],
        "odenmis_kalemler": [daha once odenmis — gosterilir, hesaba KATILMAZ],
        "ara_toplam_usd": ...,
        "kdv_usd": ...,
        "genel_toplam_usd": ...,
        "container_sayisi": ...,
        "uyari": "..."
      }
    """
    if not talep_tarihi:
        talep_tarihi = datetime.utcnow()

    yil = talep_tarihi.year
    containers = _resolve_containers(db, secili_container_ids, bl_id, bl_no)

    if not containers:
        return {
            "kalemler": [],
            "odenmis_kalemler": [],
            "ara_toplam_usd": 0.0,
            "kdv_usd": 0.0,
            "genel_toplam_usd": 0.0,
            "container_sayisi": 0,
            "uyari": "Konteyner bulunamadi (BL veya secim bos).",
        }

    hizmet_kodlari = KATEGORI_HIZMET_KODLARI.get(kategori, ["OTHER"])

    kalemler = []
    odenmis_kalemler = []

    for cont in containers:
        # 1. Ana hizmet (kategori)
        match = _find_service_rate(
            db, hizmet_kodlari,
            kont_tip=cont.tip, kont_sinif=cont.sinif, durum=cont.durum,
            yil=yil,
        )
        if match:
            srv, rate = match
            birim_fiyat = rate.birim_fiyat_usd or 0.0
            tutar = round(birim_fiyat * 1.0, 2)

            paid = _onceden_odenmis(db, cont.konteyner_no, srv.hizmet_kodu)
            kalem = {
                "konteyner_no": cont.konteyner_no,
                "kont_tip": cont.tip,
                "hizmet_kodu": srv.hizmet_kodu,
                "hizmet_adi": srv.hizmet_adi,
                "miktar": 1,
                "miktar_birim": "adet",
                "birim_fiyat_usd": birim_fiyat,
                "tutar_usd": tutar,
                "kategori": kategori,
            }
            if paid:
                kalem["uyari"] = (
                    f"Bu hizmet daha once odenmis (CalcItem#{paid.id}). "
                    f"Hesaba katilmadi."
                )
                kalem["paid_calc_item_id"] = paid.id
                odenmis_kalemler.append(kalem)
            else:
                kalemler.append(kalem)
        else:
            # Eslesme yok — yine de gosterelim
            kalemler.append({
                "konteyner_no": cont.konteyner_no,
                "kont_tip": cont.tip,
                "hizmet_kodu": "MANUEL",
                "hizmet_adi": f"{kategori} (tarife eslesmedi)",
                "miktar": 1,
                "miktar_birim": "adet",
                "birim_fiyat_usd": 0.0,
                "tutar_usd": 0.0,
                "kategori": kategori,
                "uyari": "Tarife eslesmedi — manuel fiyat girilmesi gerekebilir.",
            })

        # 2. Ardiye — sadece "ardiye" kategorisi degilse, ek olarak hesaplanir
        # Ardiye = talep_tarihi - GATE_IN (gun sayisi) * gun fiyati
        if kategori not in ("ardiye",):
            gate_in = _gate_in_tarihi(db, cont)
            if gate_in:
                gun_sayisi = max((talep_tarihi - gate_in).days, 0)
                if gun_sayisi > 0:
                    ardiye_match = _find_service_rate(
                        db, ["ARDIYE", "STORAGE"],
                        kont_tip=cont.tip, kont_sinif=cont.sinif, durum=cont.durum,
                        yil=yil,
                    )
                    if ardiye_match:
                        a_srv, a_rate = ardiye_match
                        a_birim = a_rate.birim_fiyat_usd or 0.0
                        a_tutar = round(a_birim * gun_sayisi, 2)

                        a_paid = _onceden_odenmis(db, cont.konteyner_no, a_srv.hizmet_kodu)
                        a_kalem = {
                            "konteyner_no": cont.konteyner_no,
                            "kont_tip": cont.tip,
                            "hizmet_kodu": a_srv.hizmet_kodu,
                            "hizmet_adi": f"{a_srv.hizmet_adi} ({gun_sayisi} gun)",
                            "miktar": gun_sayisi,
                            "miktar_birim": "gun",
                            "birim_fiyat_usd": a_birim,
                            "tutar_usd": a_tutar,
                            "kategori": "ardiye",
                            "gate_in_tarihi": gate_in.isoformat(),
                        }
                        if a_paid:
                            a_kalem["uyari"] = f"Ardiye onceden odenmis (CalcItem#{a_paid.id})"
                            a_kalem["paid_calc_item_id"] = a_paid.id
                            odenmis_kalemler.append(a_kalem)
                        else:
                            kalemler.append(a_kalem)

    ara_toplam = round(sum(k["tutar_usd"] for k in kalemler), 2)
    kdv_orani = 20.0
    kdv = round(ara_toplam * kdv_orani / 100, 2)
    genel = round(ara_toplam + kdv, 2)

    return {
        "kalemler": kalemler,
        "odenmis_kalemler": odenmis_kalemler,
        "ara_toplam_usd": ara_toplam,
        "kdv_pct": kdv_orani,
        "kdv_usd": kdv,
        "genel_toplam_usd": genel,
        "container_sayisi": len(containers),
        "talep_tarihi": talep_tarihi.isoformat(),
        "uyari": (
            f"{len(odenmis_kalemler)} kalem daha once odendigi icin hesaba katilmadi"
            if odenmis_kalemler else None
        ),
    }
