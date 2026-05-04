"""
Quayt — Konteyner Hareket Timeline (Sprint 16 Faz IV)

User feedback: "konteyner sorgulama arşivden veya mevcut kayıtlardan.
Konteyner tüm hareketler satır satır görünmeli — örn gemiden tahliye,
iç boşaltma, kapıdan çıkış, kapıdan giriş, vs. Bu kayıtlar tahakkuk
bilgisi olmayacak, sadece hareketler."

Konteynerin yaşam döngüsü olaylarını tek bir kronolojik timeline'a
birleştirir. Tahakkuk/fatura bilgisi YOKTUR — sadece operasyonel.

Event kaynakları (10 tablo):
  1. ContainerEvent     — Genel fiziksel hareket (DISCHARGE/LOAD/SHIFTING vb.)
  2. GateEvent          — Kapı giriş/çıkış (resmi audit)
  3. ContainerInterchange (EIR) — gate'e bağlı durum tespiti
  4. ContainerSlotAssignment — Yard slot atama/çıkış
  5. CfsRequest         — Eski tek-konteyner CFS talebi
  6. CfsContainer       — Sprint 16: multi-konteyner CFS satırı
  7. TallyRecord        — Puantör tespit
  8. ServiceRequest     — Müşteri/acente operasyon talebi
  9. WeighingTicket     — VGM tartım
  10. PostaBekleme      — Operasyonel bekleme kayıtları

Multi-tenant: tenant_id'ye göre filtrelenir.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any

from sqlalchemy.orm import Session

from app.models import (
    Container, ContainerEvent, GateEvent, ContainerInterchange,
    ContainerSlotAssignment, CfsRequest, CfsContainer, TallyRecord,
    ServiceRequest, WeighingTicket, YardSlot, PostaBekleme,
)


# Event kategori -> görsel ikon/renk mapping (frontend için)
KATEGORI_ICON = {
    "kapi": "🚪",
    "gemi": "🚢",
    "yard": "📦",
    "cfs": "📥",
    "tartim": "⚖",
    "tally": "🔍",
    "talep": "📋",
    "bekleme": "⏸",
    "muhur_kontrol": "🔒",
    "diger": "·",
}


def _norm(
    zaman: datetime,
    kategori: str,
    tip: str,
    aciklama: str,
    *,
    lokasyon: Optional[str] = None,
    kullanici: Optional[str] = None,
    vessel_info: Optional[str] = None,
    ek_bilgi: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Tüm event'leri ortak format'a normalize et."""
    return {
        "zaman": zaman.isoformat() if zaman else None,
        "kategori": kategori,
        "icon": KATEGORI_ICON.get(kategori, "·"),
        "tip": tip,
        "aciklama": aciklama,
        "lokasyon": lokasyon,
        "kullanici": kullanici,
        "vessel": vessel_info,
        "ek": ek_bilgi or {},
    }


def build_container_timeline(
    db: Session,
    konteyner_no: str,
    *,
    tenant_id: Optional[int] = None,
    customer_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Konteyner için kronolojik hareket timeline'ı oluştur.

    Args:
        konteyner_no: Sorgulanacak konteyner (UPPER-CASE).
        tenant_id: Multi-tenant filter (None = filtreleme yok).
        customer_id: Müşteri ownership check için (acente/3.şahıs).
                     None ise tüm event'ler döner. Verilirse sadece bu
                     müşterinin CfsRequest/ServiceRequest event'leri döner;
                     ownership yoksa events boş döner.

    Returns:
        {
          "konteyner_no": str,
          "container": {...} | None,    # Container kaydı varsa özet
          "events": [...],              # Kronolojik (yeniden eskiye)
          "ozet": {...},                # Sayılar
        }
    """
    konteyner_no = (konteyner_no or "").strip().upper()
    if not konteyner_no:
        return {"konteyner_no": "", "container": None, "events": [], "ozet": {}}

    # Container kaydı (varsa)
    cont_q = db.query(Container).filter(Container.konteyner_no == konteyner_no)
    if tenant_id:
        cont_q = cont_q.filter(Container.tenant_id == tenant_id)
    cont = cont_q.first()
    container_id = cont.id if cont else None

    # Müşteri ownership: bu konteyner ile ilgili herhangi bir CFS/SR
    # current customer ile mi? Değilse boş döner (403'ü route layer'da fırlat)
    if customer_id is not None:
        owns = False
        if (
            db.query(CfsRequest)
            .filter(CfsRequest.konteyner_no == konteyner_no)
            .filter(CfsRequest.customer_id == customer_id)
            .first()
        ):
            owns = True
        if not owns and container_id:
            if (
                db.query(ServiceRequest)
                .filter(ServiceRequest.container_id == container_id)
                .filter(ServiceRequest.customer_id == customer_id)
                .first()
            ):
                owns = True
        if not owns and (
            db.query(CfsContainer)
            .filter(CfsContainer.konteyner_no == konteyner_no)
            .join(CfsRequest, CfsRequest.id == CfsContainer.cfs_request_id)
            .filter(CfsRequest.customer_id == customer_id)
            .first()
        ):
            owns = True
        if not owns:
            return {
                "konteyner_no": konteyner_no,
                "container": _container_summary(cont) if cont else None,
                "events": [],
                "ozet": {"toplam": 0, "yetki": False},
                "error": "Bu konteyner sizin kayıtlarınızda yok.",
            }

    events: List[Dict[str, Any]] = []

    # 1) GateEvent (kapı giriş/çıkış)
    if container_id:
        rows = (
            db.query(GateEvent)
            .filter(GateEvent.container_id == container_id)
            .all()
        )
        for r in rows:
            tip_label = {
                "gate_in": "Kapıdan Giriş",
                "gate_out": "Kapıdan Çıkış",
                "iptal": "Kapı Kayıt İPTAL",
            }.get(r.tip, r.tip)
            ek = {}
            if r.tir_plaka: ek["tir_plaka"] = r.tir_plaka
            if r.surucu_ad: ek["surucu"] = r.surucu_ad
            if r.nakliye_firmasi: ek["nakliye"] = r.nakliye_firmasi
            if r.acente: ek["acente"] = r.acente
            events.append(_norm(
                r.zaman, "kapi", r.tip, tip_label,
                lokasyon=f"Kapı #{r.kapi_no}" if r.kapi_no else None,
                kullanici=r.gate_kullanici,
                ek_bilgi=ek,
            ))

    # 2) ContainerEvent (genel fiziksel hareket)
    if container_id:
        rows = (
            db.query(ContainerEvent)
            .filter(ContainerEvent.container_id == container_id)
            .all()
        )
        for r in rows:
            tip_label_map = {
                "GATE_IN": "Kapı Giriş", "GATE_OUT": "Kapı Çıkış",
                "DISCHARGE": "Gemiden Tahliye", "LOAD": "Gemiye Yükleme",
                "SHIFTING": "Gemi İçi Shifting",
                "INSPECTION": "Muayene",
                "STUFFING": "İç Dolum (Stuffing)",
                "STRIPPING": "İç Boşaltma (Stripping)",
                "REEFER_PLUG": "Reefer Bağlandı",
                "REEFER_UNPLUG": "Reefer Çıkarıldı",
                "WASH": "Yıkama", "SEAL_CHECK": "Mühür Kontrolü",
                "WEIGHING": "Tartım",
                "CUSTOMS_HOLD": "Gümrük Tutuldu",
                "CUSTOMS_RELEASE": "Gümrük Serbest",
            }
            tip_label = tip_label_map.get(r.tip, r.tip)
            kategori = "kapi" if r.tip in ("GATE_IN", "GATE_OUT") else \
                       "gemi" if r.tip in ("DISCHARGE", "LOAD", "SHIFTING") else \
                       "cfs" if r.tip in ("STUFFING", "STRIPPING") else \
                       "tartim" if r.tip == "WEIGHING" else \
                       "muhur_kontrol" if r.tip == "SEAL_CHECK" else \
                       "diger"
            ek = {}
            if r.tir_plaka: ek["tir_plaka"] = r.tir_plaka
            if r.sirket: ek["sirket"] = r.sirket
            if r.aciklama: ek["aciklama"] = r.aciklama
            events.append(_norm(
                r.zaman, kategori, r.tip, tip_label,
                lokasyon=r.konum, kullanici=r.operator,
                ek_bilgi=ek,
            ))

    # 3) ContainerInterchange (EIR) — gate'e bağlı tespit
    if container_id:
        rows = (
            db.query(ContainerInterchange)
            .join(GateEvent, GateEvent.id == ContainerInterchange.gate_event_id)
            .filter(GateEvent.container_id == container_id)
            .all()
        )
        for r in rows:
            zaman = r.created_at
            tip = "eir"
            label = (
                f"EIR Tespit — Mühür: {r.muhur_durumu or '?'}, "
                f"Genel: {r.genel_durum or '?'}"
            )
            events.append(_norm(
                zaman, "muhur_kontrol", tip, label,
                ek_bilgi={"muhur_durumu": r.muhur_durumu, "genel_durum": r.genel_durum},
            ))

    # 4) ContainerSlotAssignment (yard yerleşim/çıkış)
    if container_id:
        rows = (
            db.query(ContainerSlotAssignment, YardSlot)
            .join(YardSlot, YardSlot.id == ContainerSlotAssignment.slot_id)
            .filter(ContainerSlotAssignment.container_id == container_id)
            .all()
        )
        for assign, slot in rows:
            slot_kod = slot.kod if slot else None
            if assign.gate_in_tarihi:
                events.append(_norm(
                    assign.gate_in_tarihi, "yard", "yard_yerlestir",
                    f"Yard'a yerleşti: {slot_kod}",
                    lokasyon=slot_kod, kullanici=assign.yerlestirme_kullanici,
                ))
            if assign.gate_out_tarihi:
                events.append(_norm(
                    assign.gate_out_tarihi, "yard", "yard_cikis",
                    f"Yard'dan çıkış: {slot_kod}",
                    lokasyon=slot_kod, kullanici=assign.cikis_kullanici,
                ))

    # 5) CfsRequest (eski tek-konteyner CFS) — talep/operasyon/tamamlanma
    cfs_q = db.query(CfsRequest).filter(CfsRequest.konteyner_no == konteyner_no)
    if customer_id is not None:
        cfs_q = cfs_q.filter(CfsRequest.customer_id == customer_id)
    for r in cfs_q.all():
        tip_label = {
            "stuffing": "Stuffing (İç Dolum)",
            "stripping": "Stripping (İç Boşaltma)",
            "transit": "Transit",
        }.get(r.tip, r.tip)
        events.append(_norm(
            r.talep_tarihi, "cfs", f"cfs_{r.tip}_talep",
            f"CFS {tip_label} talebi açıldı: {r.talep_no}",
            kullanici=r.olusturan_kullanici,
            ek_bilgi={"durum": r.durum},
        ))
        if r.operasyon_tarihi:
            events.append(_norm(
                r.operasyon_tarihi, "cfs", f"cfs_{r.tip}_basla",
                f"CFS {tip_label} başladı: {r.talep_no}",
            ))
        if r.tamamlanma_tarihi:
            events.append(_norm(
                r.tamamlanma_tarihi, "cfs", f"cfs_{r.tip}_tamam",
                f"CFS {tip_label} tamamlandı: {r.talep_no}",
            ))

    # 6) CfsContainer (multi-konteyner CFS satırı)
    cc_q = (
        db.query(CfsContainer, CfsRequest)
        .join(CfsRequest, CfsRequest.id == CfsContainer.cfs_request_id)
        .filter(CfsContainer.konteyner_no == konteyner_no)
    )
    if customer_id is not None:
        cc_q = cc_q.filter(CfsRequest.customer_id == customer_id)
    for cc, parent in cc_q.all():
        if cc.baslangic_at:
            events.append(_norm(
                cc.baslangic_at, "cfs", f"cfs_kont_basla",
                f"CFS {parent.tip} kont #{cc.sira_no} başladı (CFS {parent.talep_no})",
                ek_bilgi={"durum": cc.durum, "sira_no": cc.sira_no},
            ))
        if cc.bitis_at:
            ek = {
                "muhur_acente": cc.muhur_no_acente,
                "muhur_liman": cc.muhur_no_liman,
                "brut_kg": cc.brut_kg,
                "paket_sayisi": cc.paket_sayisi,
            }
            events.append(_norm(
                cc.bitis_at, "cfs", f"cfs_kont_tamam",
                f"CFS {parent.tip} kont #{cc.sira_no} tamamlandı (CFS {parent.talep_no})",
                ek_bilgi=ek,
            ))

    # 7) TallyRecord (puantör tespit)
    tally_q = db.query(TallyRecord).filter(TallyRecord.konteyner_no == konteyner_no)
    # NOT: TallyRecord'da customer_id yok -> ownership zaten CFS üzerinden filtrelendi.
    # Müşteri sadece kendi CFS'siyle ilgili tally'leri görmek istiyorsa,
    # bu da customer_id check'i ile filtrelenebilir; basitleştirme adına şimdi
    # konteyner_no eşleşen tüm tally'ler döner.
    if customer_id is not None:
        # Müşteri tally görmesin (operasyonel detay) — opsiyonel filter
        # şu an tüm tally döner; ihtiyaca göre kısıtlanır
        pass
    for r in tally_q.all():
        nokta_label = {
            "kapi": "Kapı", "cfs": "CFS", "yard": "Yard",
            "gemi": "Gemi", "tank": "Tank",
        }.get(r.nokta, r.nokta)
        durum = r.durum_tespit or ""
        hasar = " — HASARLI" if r.hasar_var else ""
        muhur = f" — Mühür: {r.muhur_durumu}" if r.muhur_durumu else ""
        label = f"Puantör tespit ({nokta_label}): {durum}{hasar}{muhur}"
        events.append(_norm(
            r.zaman, "tally", f"tally_{r.nokta}", label,
            kullanici=r.puantor,
            ek_bilgi={
                "sayim_adet": r.sayim_adet,
                "brut_kg": r.brut_kg,
                "hasar_var": r.hasar_var,
                "muhur_durumu": r.muhur_durumu,
                "foto_count": len(r.foto_urls or []),
            },
        ))

    # 8) ServiceRequest (talep yaşam döngüsü)
    if container_id:
        sr_q = (
            db.query(ServiceRequest)
            .filter(ServiceRequest.container_id == container_id)
        )
        if customer_id is not None:
            sr_q = sr_q.filter(ServiceRequest.customer_id == customer_id)
        for r in sr_q.all():
            label = f"Talep ({r.kategori}): {r.baslik or '-'}"
            events.append(_norm(
                r.talep_tarihi, "talep", f"sr_{r.kategori}_talep", label,
                kullanici=r.olusturan_kullanici,
                ek_bilgi={"durum": r.durum, "talep_no": r.talep_no, "bl_no": r.bl_no},
            ))
            if r.tamamlanma_tarihi:
                events.append(_norm(
                    r.tamamlanma_tarihi, "talep", f"sr_{r.kategori}_tamam",
                    f"Talep tamamlandı: {r.talep_no}",
                ))

    # 9) WeighingTicket (VGM tartım)
    if container_id:
        rows = (
            db.query(WeighingTicket)
            .filter(WeighingTicket.container_id == container_id)
            .all()
        )
        for r in rows:
            zaman = r.tartim_tarihi or r.created_at
            label = (
                f"VGM Tartım: {r.dogrulanmis_brut_kg or '?'} kg "
                f"({r.durum or '-'})"
            )
            events.append(_norm(
                zaman, "tartim", "vgm_tartim", label,
                kullanici=r.operator_ad,
                lokasyon=r.lokasyon,
                ek_bilgi={
                    "brut_kg": r.dogrulanmis_brut_kg,
                    "dara_kg": r.dara_kg,
                    "durum": r.durum,
                    "arac_plaka": r.arac_plaka,
                },
            ))

    # 10) PostaBekleme (operasyonel bekleme — CFS bağlı)
    pb_q = (
        db.query(PostaBekleme, CfsRequest)
        .join(CfsRequest, CfsRequest.id == PostaBekleme.cfs_request_id)
        .filter(CfsRequest.konteyner_no == konteyner_no)
    )
    # Multi-konteyner CFS'lerde de kontrol et
    pb_q2 = (
        db.query(PostaBekleme, CfsRequest)
        .join(CfsContainer, CfsContainer.id == PostaBekleme.cfs_container_id)
        .join(CfsRequest, CfsRequest.id == PostaBekleme.cfs_request_id)
        .filter(CfsContainer.konteyner_no == konteyner_no)
    )
    if customer_id is not None:
        pb_q = pb_q.filter(CfsRequest.customer_id == customer_id)
        pb_q2 = pb_q2.filter(CfsRequest.customer_id == customer_id)

    seen_pb_ids = set()
    for pb, parent_cfs in list(pb_q.all()) + list(pb_q2.all()):
        if pb.id in seen_pb_ids:
            continue
        seen_pb_ids.add(pb.id)
        events.append(_norm(
            pb.baslangic_at, "bekleme", "posta_bekleme_basla",
            f"Posta bekleme BAŞLA: {pb.sebep[:60]}",
            ek_bilgi={"sebep": pb.sebep, "durum": pb.durum},
        ))
        if pb.bitis_at:
            events.append(_norm(
                pb.bitis_at, "bekleme", "posta_bekleme_bitir",
                f"Posta bekleme BİTTİ: {pb.dakika or 0} dk",
                ek_bilgi={"dakika": pb.dakika, "sebep": pb.sebep},
            ))

    # Sırala (yeniden eskiye)
    events.sort(key=lambda e: e["zaman"] or "", reverse=True)

    # Özet
    ozet = {
        "toplam": len(events),
        "kategoriler": {},
        "ilk_zaman": events[-1]["zaman"] if events else None,
        "son_zaman": events[0]["zaman"] if events else None,
        "yetki": True,
    }
    for e in events:
        k = e["kategori"]
        ozet["kategoriler"][k] = ozet["kategoriler"].get(k, 0) + 1

    return {
        "konteyner_no": konteyner_no,
        "container": _container_summary(cont) if cont else None,
        "events": events,
        "ozet": ozet,
    }


def _container_summary(cont: Container) -> Dict[str, Any]:
    """Container model özet bilgisi."""
    return {
        "id": cont.id,
        "konteyner_no": cont.konteyner_no,
        "iso_kod": cont.iso_kod,
        "tip": cont.tip,
        "sinif": cont.sinif,
        "durum": cont.durum,  # dolu/bos
        "rejim": cont.rejim,
        "muhur_no": cont.muhur_no,
        "cargo_description": cont.cargo_description,
    }
