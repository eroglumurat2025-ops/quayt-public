"""
Quayt — Tahakkuk Onerisi (Faz 7b)

Bir vessel call'in operasyon raporundan otomatik tahakkuk kalemi onerisi uretir.

Girdi:
  - vessel_call_id

Cikti (JSON):
  - kalemler: [{ kategori, hizmet_kodu, hizmet_adi, miktar, birim,
                 birim_fiyat_usd, tutar_usd, kont_tip, kont_sinif, durum,
                 kapsam_aciklamasi, kaynak_tip, kaynak_id, kaynak_aciklama,
                 fiyat_kaynagi, ek_bilgi }]
  - ozet: { toplam_move, toplam_service, toplam_usd_tahmini }
  - uyarilar: [...] (eslesmeyen tarife / eksik konteyner bilgisi)

Kurallar:
  1. ContainerMove'leri (kont_tip, kont_sinif, durum, hareket) bazli grupla
     - hareket -> islem mapping:
         "discharge"   -> "bosalt"  (KYB indirme)
         "load"        -> "yukle"   (KYB yukleme)
         "restow_off"  -> "restow"  (gemiden indir)
         "restow_on"   -> "restow"  (gemiye yukle)
         "shifting"    -> "shifting"
     - Her grup icin ServiceRate match (yil = move tarihi yili,
       kont_tip + kont_sinif + durum + islem ortusen rate)
     - Eslesmeyen grup -> "eslesmeyen_tarife" uyarisi, fiyat 0

  2. VesselService'leri (pilot/tug/bunker/vs) tipte bag at:
     - Eslesik Service kaydi var mi? (hizmet_kodu prefix bazli, ornegin
       "PIL-..." pilot, "TUG-..." tug)
     - Yoksa "manuel" kalem olarak ekle (mevcut tutar/birim_fiyat ile)

  3. Idempotency:
     - Caller (route) tarafinda mevcut Calculation'in CalculationItem'lari
       arasinda kaynak_tip/kaynak_id eslesmesi varsa "var zaten" diye atla.
"""

from collections import defaultdict
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models import (
    VesselCall, ContainerMove, VesselService, Container,
    Service, ServiceRate, ServiceCategory,
)


# ---- Hareket -> Tarife islem kodu ----
HAREKET_ISLEM_MAP = {
    "discharge": "bosalt",
    "load": "yukle",
    "restow_off": "restow",
    "restow_on": "restow",
    "shifting": "shifting",
}

# ---- Hareket -> Insanca aciklama ----
HAREKET_TR = {
    "discharge": "indirme",
    "load": "yukleme",
    "restow_off": "restow (indirme)",
    "restow_on": "restow (yukleme)",
    "shifting": "shifting",
}

# ---- VesselService.hizmet_tipi -> Service.hizmet_kodu prefix ipucu ----
HIZMET_TIPI_PREFIX = {
    "pilot": "PIL",
    "tug": "TUG",
    "bunker": "BUN",
    "provision": "PRV",
    "water": "WTR",
    "waste_marpol": "WST",
    "lashing": "LSH",
    "pilotage_tax": "PLT",
    "other": "OTH",
}


def _container_lookup(db: Session, kont_nos: list[str]) -> dict[str, Container]:
    """Konteyner numaralari -> Container kaydi."""
    if not kont_nos:
        return {}
    rows = (
        db.query(Container)
        .filter(Container.konteyner_no.in_(kont_nos))
        .all()
    )
    return {c.konteyner_no: c for c in rows}


def _find_service_rate(
    db: Session,
    yil: int,
    kont_tip: Optional[str],
    kont_sinif: Optional[str],
    durum: Optional[str],
    islem: str,
) -> Optional[tuple[Service, ServiceRate]]:
    """En spesifik ServiceRate'i bul (yil + kont_tip + kont_sinif + durum + islem).

    Esleme onceligi (en spesifikten en genele):
      1. (kont_tip, kont_sinif, durum, islem) tam eslesir
      2. (kont_tip, durum, islem) — sinif null
      3. (kont_tip, islem) — durum null
      4. (islem) — herseyi null
    """
    base = (
        db.query(Service, ServiceRate)
        .join(ServiceRate, ServiceRate.service_id == Service.id)
        .filter(ServiceRate.yil == yil)
        .filter(ServiceRate.aktif == True)  # noqa: E712
        .filter(Service.aktif == True)  # noqa: E712
    )

    # En spesifik
    q = base.filter(ServiceRate.islem == islem)
    if kont_tip:
        q1 = q.filter(ServiceRate.kont_tip == kont_tip)
    else:
        q1 = q.filter(ServiceRate.kont_tip.is_(None))
    if kont_sinif:
        q1a = q1.filter(ServiceRate.kont_sinif == kont_sinif)
        if durum:
            q1a = q1a.filter(ServiceRate.durum == durum)
        match = q1a.first()
        if match:
            return match
    if durum:
        q1b = q1.filter(ServiceRate.kont_sinif.is_(None)).filter(ServiceRate.durum == durum)
        match = q1b.first()
        if match:
            return match
    # En gevsek
    q1c = q1.filter(ServiceRate.kont_sinif.is_(None)).filter(ServiceRate.durum.is_(None))
    match = q1c.first()
    if match:
        return match

    # islem null fallback (cok genel, son care)
    q2 = base.filter(ServiceRate.islem.is_(None))
    if kont_tip:
        q2 = q2.filter(ServiceRate.kont_tip == kont_tip)
    return q2.first()


def _find_service_by_prefix(db: Session, prefix: str) -> Optional[Service]:
    return (
        db.query(Service)
        .filter(Service.hizmet_kodu.like(f"{prefix}-%"))
        .filter(Service.aktif == True)  # noqa: E712
        .first()
    )


def suggest_for_vessel_call(db: Session, call_id: int) -> dict:
    """Vessel call'in operasyon raporundan tahakkuk kalemi onerisi.

    Returns:
      {
        "vessel_call_id": int,
        "kalemler": list[dict],
        "ozet": dict,
        "uyarilar": list[str],
      }
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        return {
            "vessel_call_id": call_id,
            "kalemler": [],
            "ozet": {"toplam_move": 0, "toplam_service": 0, "toplam_usd_tahmini": 0.0},
            "uyarilar": ["vessel_call bulunamadi"],
        }

    uyarilar: list[str] = []
    kalemler: list[dict] = []

    # ============ 1) ContainerMove -> Kalemler ============
    moves = (
        db.query(ContainerMove)
        .filter(ContainerMove.vessel_call_id == call_id)
        .all()
    )

    # Konteyner detaylarini topluca cek
    kont_nos = list({m.konteyner_no for m in moves if m.konteyner_no})
    cont_map = _container_lookup(db, kont_nos)

    # Grup anahtari: (kont_tip, kont_sinif, durum, hareket)
    move_groups: dict[tuple, list[ContainerMove]] = defaultdict(list)
    for m in moves:
        c = cont_map.get(m.konteyner_no)
        kont_tip = c.tip if c else None
        kont_sinif = c.sinif if c else None
        durum = c.durum if c else None
        key = (kont_tip, kont_sinif, durum, m.hareket)
        move_groups[key].append(m)

    # NOT: VesselCall'da actual_arrival yok — ata (Actual Time of Arrival)
    yil = (call.eta or call.ata or datetime.utcnow()).year

    for (kont_tip, kont_sinif, durum, hareket), grup in move_groups.items():
        adet = len(grup)
        islem = HAREKET_ISLEM_MAP.get(hareket, hareket)

        match = _find_service_rate(db, yil, kont_tip, kont_sinif, durum, islem)
        if match:
            srv, rate = match
            birim_fiyat = rate.birim_fiyat_usd or 0.0
            fiyat_kaynagi = f"ServiceRate#{rate.id} ({rate.yil}/{islem})"
            kategori_kod = "konteyner"
            hizmet_kodu = srv.hizmet_kodu
            hizmet_adi = srv.hizmet_adi
        else:
            birim_fiyat = 0.0
            fiyat_kaynagi = "MANUEL — tarife eslesmedi"
            kategori_kod = "konteyner"
            tip_lab = kont_tip or "?"
            sinif_lab = kont_sinif or "gp"
            durum_lab = durum or "?"
            hizmet_kodu = f"AUTO-{tip_lab}-{sinif_lab}-{durum_lab}-{hareket}"
            hizmet_adi = (
                f"{durum_lab.capitalize()} {tip_lab}' {sinif_lab.upper()} "
                f"{HAREKET_TR.get(hareket, hareket)}"
            )
            uyarilar.append(
                f"Tarife eslesmedi: {tip_lab}'/{sinif_lab}/{durum_lab}/{hareket} "
                f"({adet} hareket) — fiyat 0 birakildi, manuel girilmeli"
            )

        tutar = round(birim_fiyat * adet, 2)

        # Kapsam aciklamasi (ilk birkac kont no)
        ornek_konts = [m.konteyner_no for m in grup[:5] if m.konteyner_no]
        if len(grup) > 5:
            ornek_konts.append(f"... +{len(grup) - 5} adet")
        kapsam_acikla = f"{adet} hareket: {', '.join(ornek_konts)}" if ornek_konts else f"{adet} hareket"

        # Kaynak izleme — coklu move id'leri
        kaynak_ids = [m.id for m in grup]

        kalemler.append({
            "kategori": kategori_kod,
            "hizmet_kodu": hizmet_kodu,
            "hizmet_adi": hizmet_adi,
            "kont_tip": kont_tip,
            "kont_sinif": kont_sinif,
            "durum": durum,
            "rejim": None,
            "miktar": float(adet),
            "miktar_birim": "adet",
            "birim_fiyat": birim_fiyat,
            "tutar_usd": tutar,
            "tutar_tl": 0.0,  # caller'da kur ile cevrilecek
            "kapsam_tipi": "tum_konteynerler",
            "kapsam_aciklamasi": kapsam_acikla,
            "kaynak_tip": "move",
            "kaynak_id": kaynak_ids[0] if len(kaynak_ids) == 1 else None,
            "kaynak_aciklama": f"hareket={hareket}, adet={adet}",
            "fiyat_kaynagi": fiyat_kaynagi,
            "ek_bilgi": {
                "hareket": hareket,
                "kaynak_move_ids": kaynak_ids,
            },
        })

    # ============ 2) VesselService -> Kalemler ============
    services = (
        db.query(VesselService)
        .filter(VesselService.vessel_call_id == call_id)
        .filter(VesselService.durum != "iptal")
        .all()
    )

    for vs in services:
        prefix = HIZMET_TIPI_PREFIX.get(vs.hizmet_tipi, "OTH")
        srv = _find_service_by_prefix(db, prefix)

        if srv:
            hizmet_kodu = srv.hizmet_kodu
            hizmet_adi = srv.hizmet_adi
            fiyat_kaynagi = f"Service#{srv.id} ({prefix})"
        else:
            hizmet_kodu = f"AUTO-{vs.hizmet_tipi.upper()}"
            hizmet_adi = f"Yardimci hizmet — {vs.hizmet_tipi}"
            fiyat_kaynagi = "MANUEL — service kaydi yok"

        miktar = vs.miktar or 1.0
        birim_fiyat = vs.birim_fiyat or 0.0
        tutar = vs.tutar if vs.tutar is not None else round(miktar * birim_fiyat, 2)

        if not tutar and not vs.tutar:
            uyarilar.append(
                f"VesselService #{vs.id} ({vs.hizmet_tipi}) tutar 0 — manuel kontrol"
            )

        kapsam_acikla = (
            f"{vs.tedarikci_unvan or '—'} | "
            f"{miktar} {vs.birim or ''} × {birim_fiyat} {vs.para_birimi or 'TRY'}"
        )

        kalemler.append({
            "kategori": "gemi",
            "hizmet_kodu": hizmet_kodu,
            "hizmet_adi": hizmet_adi,
            "kont_tip": None,
            "kont_sinif": None,
            "durum": None,
            "rejim": None,
            "miktar": float(miktar),
            "miktar_birim": vs.birim or "adet",
            "birim_fiyat": float(birim_fiyat),
            "tutar_usd": float(tutar),  # NB: para birimi farkli olabilir, caller cevirir
            "tutar_tl": 0.0,
            "kapsam_tipi": "manuel",
            "kapsam_aciklamasi": kapsam_acikla,
            "kaynak_tip": "service",
            "kaynak_id": vs.id,
            "kaynak_aciklama": f"vessel_service#{vs.id} ({vs.hizmet_tipi})",
            "fiyat_kaynagi": fiyat_kaynagi,
            "ek_bilgi": {
                "hizmet_tipi": vs.hizmet_tipi,
                "para_birimi": vs.para_birimi,
                "tedarikci_id": vs.tedarikci_id,
                "tedarikci_unvan": vs.tedarikci_unvan,
            },
        })

    # ============ 3) Ozet ============
    toplam_usd = sum(k["tutar_usd"] or 0 for k in kalemler)

    return {
        "vessel_call_id": call_id,
        "kalemler": kalemler,
        "ozet": {
            "toplam_move": len(moves),
            "toplam_service": len(services),
            "kalem_sayisi": len(kalemler),
            "toplam_usd_tahmini": round(toplam_usd, 2),
        },
        "uyarilar": uyarilar,
    }
