"""
Quayt — Stowage / BAPLIE API (Faz 2)

Endpoints:
  POST /api/baplie/upload?vessel_call_id={id}    BAPLIE/COARRI metni yukle (text/plain)
  GET  /api/baplie/{id}                          BAPLIE dosyasi metadata + parse log
  GET  /api/baplie/{id}/raw                      ham metin

  GET  /api/vessel-calls/{id}/stowage            aktif stowage plani + slot listesi (bay-row-tier)
  GET  /api/stowage-plans/{plan_id}/slots        slot detay listesi (filtre: bay, durum, yon)
  GET  /api/stowage-slots/{slot_id}              tek slot detay
  PATCH /api/stowage-slots/{slot_id}             durum/yon guncelle (operator)
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from fastapi.responses import PlainTextResponse, Response

from app.database import get_db
from app.auth import require_admin, get_current_user, require_operator
from app.models import (
    BaplieFile, StowagePlan, StowageSlot, ContainerMove,
    VesselCall, Vessel, User, LoadList,
    BAPLIE_FORMATLARI, BAPLIE_YONLERI,
    STOWAGE_SLOT_DURUMLARI, SLOT_YON_TIPLERI,
)
from app.services.baplie_parser import (
    parse_baplie, compute_hash, PARSER_VERSION,
)
from app.services.baplie_generator import (
    generate_outbound_baplie, generate_coarri,
)
from app.utils.dt import now_utc


router = APIRouter(prefix="/api", tags=["stowage"])


# =====================================================
# Schemas
# =====================================================

class BaplieUploadResponse(BaseModel):
    baplie_file_id: int
    parse_status: str
    konteyner_sayisi: int
    stowage_plan_id: Optional[int] = None
    uyarilar: List[str] = []
    hata: Optional[str] = None
    vessel_imo_baplie: Optional[int] = None
    vessel_name_baplie: Optional[str] = None
    segment_sayisi: Optional[int] = None
    segment_tag_counts: Optional[dict] = None  # debug — kac EQD/LOC/MEA bulundu
    delimiters: Optional[dict] = None
    format_baplie: Optional[str] = None


class SlotPatch(BaseModel):
    durum: Optional[str] = Field(None, pattern="^(empty|onboard_inbound|discharged|loaded|onboard_outbound|restow_planned)$")
    yon: Optional[str] = Field(None, pattern="^(discharge|load|restow|transit)$")
    konteyner_no: Optional[str] = Field(None, max_length=20)
    notlar: Optional[str] = None


class SlotSwapRequest(BaseModel):
    source_slot_id: int
    target_slot_id: int


class ContainerMoveCreate(BaseModel):
    konteyner_no: str = Field(..., max_length=20)
    hareket: str = Field(..., pattern="^(discharge|load|restow_off|restow_on|shifting)$")
    timestamp: Optional[datetime] = None
    slot_kodu: Optional[str] = Field(None, max_length=10)
    stowage_slot_id: Optional[int] = None
    crane_assignment_id: Optional[int] = None
    sure_saniye: Optional[int] = None
    notlar: Optional[str] = None


class CraneAssignmentCreate(BaseModel):
    equipment_id: int
    vardiya_postasi_id: Optional[int] = None
    basla: datetime
    bitis: Optional[datetime] = None
    notlar: Optional[str] = None


class VardiyaCreate(BaseModel):
    tarih: datetime
    posta: str = Field(..., pattern="^(00-08|08-16|16-24)$")
    vardiya_amiri_user_id: Optional[int] = None
    notlar: Optional[str] = None


# =====================================================
# Helper
# =====================================================

def _serialize_slot(s: StowageSlot) -> dict:
    return {
        "id": s.id,
        "stowage_plan_id": s.stowage_plan_id,
        "slot_kodu": s.slot_kodu,
        "bay": s.bay,
        "row": s.row,
        "tier": s.tier,
        "deck_ustu": s.deck_ustu,
        "konteyner_no": s.konteyner_no,
        "container_id": s.container_id,
        "iso_tip": s.iso_tip,
        "boy_ft": s.boy_ft,
        "operator_kod": s.operator_kod,
        "pol": s.pol,
        "pod": s.pod,
        "weight_kg": s.weight_kg,
        "is_full": s.is_full,
        "is_dg": s.is_dg,
        "is_reefer": s.is_reefer,
        "is_oog": s.is_oog,
        "imdg_class": s.imdg_class,
        "un_no": s.un_no,
        "durum": s.durum,
        "yon": s.yon,
        "discharged_at": s.discharged_at.isoformat() if s.discharged_at else None,
        "loaded_at": s.loaded_at.isoformat() if s.loaded_at else None,
        "ftx_notlar": s.ftx_notlar,
    }


# =====================================================
# Endpoints
# =====================================================

@router.post("/baplie/upload", response_model=BaplieUploadResponse)
async def upload_baplie(
    request: Request,
    vessel_call_id: int = Query(...),
    yon: str = Query("inbound", pattern="^(inbound|outbound|actual|coarri|movins)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """BAPLIE metnini yukle, parse et, StowagePlan + StowageSlot uret.

    Body: text/plain (BAPLIE EDIFACT metni — UNB...UNZ)
    Donen: dosya_id, parse_status, konteyner_sayisi.
    """
    # Body okuma — text/plain
    body = await request.body()
    text = body.decode("utf-8", errors="replace").strip()
    if not text:
        raise HTTPException(400, "Bos icerik")

    # VesselCall var mi?
    call = db.query(VesselCall).filter(VesselCall.id == vessel_call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    # Hash + duplicate kontrolu
    file_hash = compute_hash(text)
    dup = db.query(BaplieFile).filter(BaplieFile.dosya_hash == file_hash).first()
    if dup:
        return BaplieUploadResponse(
            baplie_file_id=dup.id,
            parse_status=dup.parse_status,
            konteyner_sayisi=dup.konteyner_sayisi or 0,
            stowage_plan_id=None,
            uyarilar=["Bu dosya daha once yuklenmis (ayni hash)"],
            hata=None,
        )

    # Parse
    parsed = parse_baplie(text)

    # Parse log: hata + uyarilar + segment istatistikleri (debug icin)
    import json as _json
    log_parts = []
    if parsed.hata:
        log_parts.append(f"HATA: {parsed.hata}")
    if parsed.uyarilar:
        log_parts.append("Uyarilar: " + "; ".join(parsed.uyarilar))
    log_parts.append(
        f"Segments: {parsed.segment_sayisi} · Konteyner: {len(parsed.konteynerler)} · "
        f"Delimiters: {parsed.delimiters} · "
        f"TagCounts: {_json.dumps(parsed.segment_tag_counts, ensure_ascii=False)}"
    )

    # BaplieFile kaydi
    bfile = BaplieFile(
        tenant_id=current_user.tenant_id,
        vessel_call_id=vessel_call_id,
        dosya_adi=request.headers.get("x-filename", "uploaded.edi"),
        dosya_format=parsed.format or "BAPLIE_2_2",
        yon=yon,
        dosya_hash=file_hash,
        dosya_boyut=len(text.encode("utf-8")),
        parse_status="success" if not parsed.hata else ("partial" if parsed.konteynerler else "failed"),
        parser_version=PARSER_VERSION,
        parsed_at=now_utc(),
        parse_log="\n".join(log_parts),
        konteyner_sayisi=len(parsed.konteynerler),
        ham_metin=text if len(text) < 1_000_000 else None,
        yukleyen_user_id=current_user.id,
    )
    db.add(bfile)
    db.flush()

    plan_id: Optional[int] = None

    # Sprint 16 Faz V — Slot bilgisi olan / olmayan ayrimi:
    # COPRAR Load List vb.: slot_kodu yok -> LoadList'e
    # Gercek BAPLIE: slot_kodu var -> StowagePlan + StowageSlot
    slot_var_konteynerler = [c for c in parsed.konteynerler if c.slot_kodu and c.bay is not None]
    slot_yok_konteynerler = [c for c in parsed.konteynerler if not c.slot_kodu or c.bay is None]

    # Eski kod akisi: parsed.konteynerler -> sadece slot_var olanlari kullan
    if slot_yok_konteynerler:
        # LoadList'e ekle (plan'a degil)
        for c in slot_yok_konteynerler:
            ll = LoadList(
                tenant_id=current_user.tenant_id,
                vessel_call_id=vessel_call_id,
                kaynak_baplie_id=bfile.id,
                konteyner_no=c.konteyner_no or None,
                iso_tip=c.iso_tip,
                boy_ft=c.boy_ft,
                operator_kod=c.operator_kod,
                booking_no=c.booking_no,
                pol=c.pol, pod=c.pod,
                place_of_delivery=c.place_of_delivery,
                weight_kg=c.weight_kg,
                is_full=c.is_full, is_dg=c.is_dg, is_reefer=c.is_reefer,
                is_oog=c.is_oog,
                imdg_class=c.imdg_class, un_no=c.un_no,
                ftx_notlar=c.ftx_notlar,
                durum="bekliyor",
            )
            db.add(ll)

    if slot_var_konteynerler:
        # Mevcut aktif plan varsa pasiflestir (yeni surum)
        prev = (
            db.query(StowagePlan)
            .filter(
                StowagePlan.vessel_call_id == vessel_call_id,
                StowagePlan.yon == yon,
                StowagePlan.aktif.is_(True),
            )
            .order_by(StowagePlan.surum.desc())
            .first()
        )
        next_surum = (prev.surum + 1) if prev else 1
        if prev:
            prev.aktif = False

        plan = StowagePlan(
            tenant_id=current_user.tenant_id,
            vessel_call_id=vessel_call_id,
            yon=yon,
            surum=next_surum,
            kaynak_baplie_id=bfile.id,
            aktif=True,
            notlar=f"BAPLIE upload: {bfile.dosya_adi} ({len(parsed.konteynerler)} konteyner)",
        )
        db.add(plan)
        db.flush()
        plan_id = plan.id

        # Sprint 16 Faz V: SADECE slot_kodu var olan konteynerler plan'a girer.
        # Slot_kodu olmayanlar (COPRAR Load List) ust kisma LoadList'e eklendi.
        for c in slot_var_konteynerler:
            slot = StowageSlot(
                tenant_id=current_user.tenant_id,
                stowage_plan_id=plan.id,
                slot_kodu=c.slot_kodu,
                bay=c.bay,
                row=c.row or 0,
                tier=c.tier or 0,
                deck_ustu=c.deck_ustu,
                konteyner_no=c.konteyner_no or None,
                iso_tip=c.iso_tip,
                boy_ft=c.boy_ft,
                operator_kod=c.operator_kod,
                pol=c.pol,
                pod=c.pod,
                weight_kg=c.weight_kg,
                is_full=c.is_full,
                is_dg=c.is_dg,
                is_reefer=c.is_reefer,
                is_oog=c.is_oog,
                imdg_class=c.imdg_class,
                un_no=c.un_no,
                durum="onboard_inbound" if yon == "inbound" else "onboard_outbound",
                yon="discharge" if yon == "inbound" else "load",
                ftx_notlar=c.ftx_notlar,
            )
            db.add(slot)

    db.commit()

    return BaplieUploadResponse(
        baplie_file_id=bfile.id,
        parse_status=bfile.parse_status,
        konteyner_sayisi=bfile.konteyner_sayisi or 0,
        stowage_plan_id=plan_id,
        uyarilar=parsed.uyarilar,
        hata=parsed.hata,
        vessel_imo_baplie=parsed.vessel_imo,
        vessel_name_baplie=parsed.vessel_name,
        segment_sayisi=parsed.segment_sayisi,
        segment_tag_counts=parsed.segment_tag_counts,
        delimiters=parsed.delimiters,
        format_baplie=parsed.format,
    )


@router.get("/vessel-calls/{call_id}/plan-diff")
def plan_diff(
    call_id: int,
    plan_a: str = Query("inbound", pattern="^(inbound|outbound|actual)$"),
    plan_b: str = Query("actual", pattern="^(inbound|outbound|actual)$"),
    db: Session = Depends(get_db),
):
    """Iki stowage plan'i slot_kodu bazinda karsilastirir.

    Tipik kullanim: plan_a=inbound (acente), plan_b=actual (gemiden alinan
    revize) — discharge oncesi aralarinda fark olan slot'lari gosterir.

    Sonuc her slot icin durum:
      eslesti       — iki planda da ayni konteyner
      farkli_kn     — slot ayni, konteyner_no farkli
      sadece_a      — sadece plan_a'da var (plan_b'de o slot bos veya yok)
      sadece_b      — sadece plan_b'de var
    """
    if plan_a == plan_b:
        raise HTTPException(400, "plan_a ve plan_b ayni olamaz")

    def _slot_map(yon: str) -> dict:
        plan = (
            db.query(StowagePlan)
            .filter(
                StowagePlan.vessel_call_id == call_id,
                StowagePlan.yon == yon,
                StowagePlan.aktif.is_(True),
            )
            .order_by(StowagePlan.surum.desc())
            .first()
        )
        if not plan:
            return {}
        slots = (
            db.query(StowageSlot)
            .filter(StowageSlot.stowage_plan_id == plan.id)
            .all()
        )
        return {s.slot_kodu: s for s in slots if s.konteyner_no}

    map_a = _slot_map(plan_a)
    map_b = _slot_map(plan_b)

    if not map_a and not map_b:
        return {
            "plan_a": plan_a, "plan_b": plan_b,
            "uyari": "Iki plan da bos veya yok",
            "ozet": {"eslesti": 0, "farkli_kn": 0, "sadece_a": 0, "sadece_b": 0},
            "kayitlar": [],
        }

    all_slots = set(map_a.keys()) | set(map_b.keys())
    eslesti = farkli = only_a = only_b = 0
    kayitlar = []
    for sk in sorted(all_slots):
        sa = map_a.get(sk)
        sb = map_b.get(sk)
        if sa and sb:
            cn_a = (sa.konteyner_no or "").upper()
            cn_b = (sb.konteyner_no or "").upper()
            if cn_a == cn_b:
                eslesti += 1
                durum = "eslesti"
            else:
                farkli += 1
                durum = "farkli_kn"
            kayitlar.append({
                "slot_kodu": sk, "durum": durum,
                "kn_a": sa.konteyner_no, "kn_b": sb.konteyner_no,
                "iso_a": sa.iso_tip, "iso_b": sb.iso_tip,
                "weight_a": sa.weight_kg, "weight_b": sb.weight_kg,
                "pod_a": sa.pod, "pod_b": sb.pod,
            })
        elif sa:
            only_a += 1
            kayitlar.append({
                "slot_kodu": sk, "durum": "sadece_a",
                "kn_a": sa.konteyner_no, "kn_b": None,
                "iso_a": sa.iso_tip, "iso_b": None,
                "weight_a": sa.weight_kg, "weight_b": None,
                "pod_a": sa.pod, "pod_b": None,
            })
        else:
            only_b += 1
            kayitlar.append({
                "slot_kodu": sk, "durum": "sadece_b",
                "kn_a": None, "kn_b": sb.konteyner_no,
                "iso_a": None, "iso_b": sb.iso_tip,
                "weight_a": None, "weight_b": sb.weight_kg,
                "pod_a": None, "pod_b": sb.pod,
            })

    return {
        "plan_a": plan_a, "plan_b": plan_b,
        "ozet": {
            "eslesti": eslesti,
            "farkli_kn": farkli,
            "sadece_a": only_a,
            "sadece_b": only_b,
            "toplam_slot": len(all_slots),
        },
        "kayitlar": kayitlar,
    }


@router.get("/vessel-calls/{call_id}/mismatches")
def list_mismatches(call_id: int, db: Session = Depends(get_db)):
    """Sefer boyunca tahliyede tespit edilen BAPLIE-gerceklik uyumsuzluklari.

    Operasyon sonrasi acente raporunda kullanilir — hangi konteyner BAPLIE'de
    farkli yaziyordu, hangi slot'a basildi, ne zaman tespit edildi.
    """
    rows = (
        db.query(ContainerMove)
        .filter(
            ContainerMove.vessel_call_id == call_id,
            ContainerMove.mismatch_baplie.is_(True),
        )
        .order_by(ContainerMove.timestamp.desc())
        .all()
    )

    # Slot detayi join (operator BAPLIE'deki slot'u biliyor olmali)
    return {
        "vessel_call_id": call_id,
        "mismatch_sayisi": len(rows),
        "kayitlar": [
            {
                "move_id": m.id,
                "slot_kodu": m.slot_kodu,
                "stowage_slot_id": m.stowage_slot_id,
                "expected_konteyner_no": m.expected_konteyner_no,
                "actual_konteyner_no": m.konteyner_no,
                "hareket": m.hareket,
                "timestamp": m.timestamp.isoformat() if m.timestamp else None,
                "operator_user_id": m.operator_user_id,
                "notlar": m.notlar,
            }
            for m in rows
        ],
    }


@router.get("/vessel-calls/{call_id}/baplie-files")
def list_baplie_files(call_id: int, db: Session = Depends(get_db)):
    """Bir sefer icin yuklenmis tum BAPLIE/COARRI/MOVINS dosyalari."""
    rows = (
        db.query(BaplieFile)
        .filter(BaplieFile.vessel_call_id == call_id)
        .order_by(BaplieFile.created_at.desc())
        .all()
    )
    return [
        {
            "id": b.id,
            "dosya_adi": b.dosya_adi,
            "dosya_format": b.dosya_format,
            "yon": b.yon,
            "dosya_boyut": b.dosya_boyut,
            "parse_status": b.parse_status,
            "konteyner_sayisi": b.konteyner_sayisi,
            "parsed_at": b.parsed_at.isoformat() if b.parsed_at else None,
            "created_at": b.created_at.isoformat() if b.created_at else None,
        } for b in rows
    ]


@router.get("/baplie/{file_id}")
def get_baplie_file(file_id: int, db: Session = Depends(get_db)):
    """BAPLIE dosyasi metadata + parse log."""
    bf = db.query(BaplieFile).filter(BaplieFile.id == file_id).first()
    if not bf:
        raise HTTPException(404, "BAPLIE dosyasi bulunamadi")
    return {
        "id": bf.id,
        "vessel_call_id": bf.vessel_call_id,
        "dosya_adi": bf.dosya_adi,
        "dosya_format": bf.dosya_format,
        "yon": bf.yon,
        "dosya_hash": bf.dosya_hash,
        "dosya_boyut": bf.dosya_boyut,
        "parse_status": bf.parse_status,
        "parser_version": bf.parser_version,
        "parsed_at": bf.parsed_at.isoformat() if bf.parsed_at else None,
        "parse_log": bf.parse_log,
        "konteyner_sayisi": bf.konteyner_sayisi,
        "created_at": bf.created_at.isoformat() if bf.created_at else None,
    }


@router.get("/baplie/{file_id}/raw")
def get_baplie_raw(file_id: int, db: Session = Depends(get_db)):
    """Ham BAPLIE metnini dondurur."""
    bf = db.query(BaplieFile).filter(BaplieFile.id == file_id).first()
    if not bf:
        raise HTTPException(404, "BAPLIE dosyasi bulunamadi")
    return {"id": bf.id, "ham_metin": bf.ham_metin or ""}


@router.delete("/baplie/{file_id}", status_code=204)
def delete_baplie_file(
    file_id: int,
    cascade: bool = Query(
        True,
        description="True (default): bu dosyadan üretilen StowagePlan + slotları da sil",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """BAPLIE/COPRAR dosyasini sil.

    cascade=True (default): Bu dosyadan uretilen StowagePlan ve tum
    StowageSlot'lar da silinir (Container_moves de). Test/yeniden
    yukleme icin gerekli.

    cascade=False: Sadece BaplieFile satiri silinir; plan/slot kalir
    (kaynak_baplie_id NULL'a duser).
    """
    import logging
    log = logging.getLogger("baplie_delete")

    bf = db.query(BaplieFile).filter(BaplieFile.id == file_id).first()
    if not bf:
        raise HTTPException(404, "BAPLIE dosyasi bulunamadi")

    silinen_plan = 0
    silinen_slot = 0
    silinen_loadlist = 0
    silinen_move = 0
    asama = "baslangic"

    try:
        if cascade:
            # Asama 1: LoadList satirlari
            asama = "loadlist_temizleme"
            ll_rows = db.query(LoadList).filter(LoadList.kaynak_baplie_id == file_id).all()
            for ll in ll_rows:
                if ll.durum == "atandi" and ll.atandigi_slot_id:
                    slot = db.query(StowageSlot).filter(StowageSlot.id == ll.atandigi_slot_id).first()
                    if slot:
                        slot.konteyner_no = None
                        slot.container_id = None
                        slot.iso_tip = None
                        slot.weight_kg = None
                        slot.pol = None
                        slot.pod = None
                        slot.operator_kod = None
                        slot.is_full = False
                        slot.is_dg = False
                        slot.is_reefer = False
                        slot.is_oog = False
                        slot.imdg_class = None
                        slot.un_no = None
                        slot.ftx_notlar = None
                        slot.durum = "empty"
                        slot.yon = None
                db.delete(ll)
                silinen_loadlist += 1
            db.flush()

            # Asama 2: Plan'lari bul
            asama = "plan_arama"
            plans = (
                db.query(StowagePlan)
                .filter(StowagePlan.kaynak_baplie_id == file_id)
                .all()
            )
            log.info(f"BAPLIE {file_id} cascade: {len(plans)} plan bulundu")

            for p in plans:
                asama = f"plan_{p.id}_slot_silme"
                slot_count = (
                    db.query(StowageSlot)
                    .filter(StowageSlot.stowage_plan_id == p.id)
                    .count()
                )
                silinen_slot += slot_count

                # ContainerMove (slot'a bagli)
                asama = f"plan_{p.id}_move_silme"
                slot_ids = [
                    r[0] for r in db.query(StowageSlot.id)
                    .filter(StowageSlot.stowage_plan_id == p.id).all()
                ]
                if slot_ids:
                    # Batch sil — ID listesi cok buyukse 1000'lik gruplar
                    BATCH = 1000
                    for i in range(0, len(slot_ids), BATCH):
                        chunk = slot_ids[i:i+BATCH]
                        m_count = (
                            db.query(ContainerMove)
                            .filter(ContainerMove.stowage_slot_id.in_(chunk))
                            .delete(synchronize_session=False)
                        )
                        silinen_move += (m_count or 0)
                    db.flush()

                # LoadList atandigi_slot referanslari (bu plan'in slot'larina baglilarda)
                asama = f"plan_{p.id}_loadlist_ref_temizle"
                if slot_ids:
                    BATCH = 1000
                    for i in range(0, len(slot_ids), BATCH):
                        chunk = slot_ids[i:i+BATCH]
                        db.query(LoadList).filter(
                            LoadList.atandigi_slot_id.in_(chunk)
                        ).update(
                            {"atandigi_slot_id": None, "durum": "bekliyor"},
                            synchronize_session=False,
                        )
                    db.flush()

                # Slot'lar
                asama = f"plan_{p.id}_slots_delete"
                db.query(StowageSlot).filter(
                    StowageSlot.stowage_plan_id == p.id
                ).delete(synchronize_session=False)
                db.flush()

                # Plan
                asama = f"plan_{p.id}_delete"
                db.delete(p)
                db.flush()
                silinen_plan += 1
        else:
            asama = "plan_kaynak_null"
            db.query(StowagePlan).filter(
                StowagePlan.kaynak_baplie_id == file_id
            ).update({"kaynak_baplie_id": None}, synchronize_session=False)

        # Asama: BAPLIE sil
        asama = "baplie_delete"
        dosya_adi = bf.dosya_adi
        db.delete(bf)
        db.commit()
    except Exception as e:
        db.rollback()
        log.exception(f"BAPLIE {file_id} silme hatasi @ {asama}: {e}")
        raise HTTPException(
            500,
            f"BAPLIE silinemedi (asama={asama}): {type(e).__name__}: {str(e)[:200]}"
        )

    # Event log
    try:
        from app.events import record_event
        record_event(
            db, tip="baplie.deleted",
            mesaj=(
                f"BAPLIE/COPRAR silindi: {dosya_adi} "
                f"(plan={silinen_plan}, slot={silinen_slot})"
            ),
            entity_tipi="baplie_file", entity_id=file_id,
            kullanici=current_user.kullanici_adi, seviye="warning",
        )
        db.commit()
    except Exception:
        pass

    return None


@router.get("/vessel-calls/{call_id}/stowage")
def get_vessel_call_stowage(
    call_id: int,
    yon: str = Query("inbound", pattern="^(inbound|outbound|actual|current)$"),
    db: Session = Depends(get_db),
):
    """Bir sefer icin aktif stowage plan + slot ozet (bay-row-tier).

    Cevap formati:
      {plan: {...}, bays: {<bay_no>: [slots]}, summary: {toplam, dolu, ...}}
    """
    plan = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == yon,
            StowagePlan.aktif.is_(True),
        )
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        return {"plan": None, "bays": {}, "summary": {"toplam": 0}}

    slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan.id)
        .order_by(StowageSlot.bay, StowageSlot.tier.desc(), StowageSlot.row)
        .all()
    )

    # Bay'a gore grupla. (Sprint 16 Faz V: bay >= 900 placeholder slot kavrami
    # kaldirildi — yuklenecek konteyner listesi LoadList tablosunda).
    bays: dict = {}
    summary = {
        "toplam": len(slots), "dolu": 0, "bos": 0,
        "dg": 0, "reefer": 0, "oog": 0,
        "discharge": 0, "load": 0,
    }
    for s in slots:
        sd = _serialize_slot(s)
        bay_key = str(s.bay).zfill(3)
        if bay_key not in bays:
            bays[bay_key] = []
        bays[bay_key].append(sd)
        if s.konteyner_no: summary["dolu"] += 1
        else: summary["bos"] += 1
        if s.is_dg: summary["dg"] += 1
        if s.is_reefer: summary["reefer"] += 1
        if s.is_oog: summary["oog"] += 1
        if s.yon == "discharge": summary["discharge"] += 1
        elif s.yon == "load": summary["load"] += 1

    return {
        "plan": {
            "id": plan.id,
            "vessel_call_id": plan.vessel_call_id,
            "yon": plan.yon,
            "surum": plan.surum,
            "kaynak_baplie_id": plan.kaynak_baplie_id,
            "aktif": plan.aktif,
            "created_at": plan.created_at.isoformat() if plan.created_at else None,
            "teyit_edildi": plan.teyit_edildi,
            "teyit_at": plan.teyit_at.isoformat() if plan.teyit_at else None,
            "teyit_kullanici": plan.teyit_kullanici,
        },
        "bays": bays,
        "summary": summary,
    }


# Sprint 16 Faz V — Load List endpoint'leri (yeni mimari)

def _ll_resp(ll: LoadList) -> dict:
    return {
        "id": ll.id,
        "kaynak_baplie_id": ll.kaynak_baplie_id,
        "konteyner_no": ll.konteyner_no,
        "iso_tip": ll.iso_tip,
        "boy_ft": ll.boy_ft,
        "operator_kod": ll.operator_kod,
        "booking_no": ll.booking_no,
        "pol": ll.pol,
        "pod": ll.pod,
        "place_of_delivery": ll.place_of_delivery,
        "weight_kg": ll.weight_kg,
        "is_full": ll.is_full,
        "is_dg": ll.is_dg,
        "is_reefer": ll.is_reefer,
        "is_oog": ll.is_oog,
        "imdg_class": ll.imdg_class,
        "un_no": ll.un_no,
        "ftx_notlar": ll.ftx_notlar,
        "durum": ll.durum,
        "atandigi_slot_id": ll.atandigi_slot_id,
    }


@router.get("/vessel-calls/{call_id}/load-list")
def get_vessel_call_load_list(
    call_id: int,
    durum: Optional[str] = Query(None, pattern="^(bekliyor|atandi|yuklendi|iptal)$"),
    db: Session = Depends(get_db),
):
    """Bu sefere ait LoadList satirlari (yuklenecek konteyner listesi).

    User feedback: Plan'dan bagimsiz yan panel listesi.
    Default: durum=bekliyor (henuz slot'a atanmamis).
    """
    q = db.query(LoadList).filter(LoadList.vessel_call_id == call_id)
    if durum:
        q = q.filter(LoadList.durum == durum)
    rows = q.order_by(LoadList.pod, LoadList.konteyner_no).all()

    items = [_ll_resp(r) for r in rows]
    pod_groups: dict = {}
    for it in items:
        pod_key = (it["pod"] or "BILINMIYOR").upper()
        pod_groups.setdefault(pod_key, []).append(it)

    return {
        "items": items,
        "pod_groups": pod_groups,
        "ozet": {
            "toplam": len(items),
            "bekliyor": sum(1 for r in rows if r.durum == "bekliyor"),
            "atandi": sum(1 for r in rows if r.durum == "atandi"),
            "yuklendi": sum(1 for r in rows if r.durum == "yuklendi"),
        },
    }


@router.get("/stowage-plans/{plan_id}/slots")
def list_slots(
    plan_id: int,
    bay: Optional[int] = Query(None),
    durum: Optional[str] = Query(None),
    yon: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=2000),
    db: Session = Depends(get_db),
):
    """Slot listesi — filtre + sayfalama."""
    q = db.query(StowageSlot).filter(StowageSlot.stowage_plan_id == plan_id)
    if bay is not None:
        q = q.filter(StowageSlot.bay == bay)
    if durum:
        q = q.filter(StowageSlot.durum == durum)
    if yon:
        q = q.filter(StowageSlot.yon == yon)
    rows = q.order_by(StowageSlot.bay, StowageSlot.tier.desc(), StowageSlot.row) \
        .offset(skip).limit(limit).all()
    return [_serialize_slot(s) for s in rows]


@router.get("/stowage-slots/{slot_id}")
def get_slot(slot_id: int, db: Session = Depends(get_db)):
    s = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not s:
        raise HTTPException(404, "Slot bulunamadi")
    return _serialize_slot(s)


# =====================================================
# CONTAINER MOVES
# =====================================================

@router.get("/vessel-calls/{call_id}/moves")
def list_moves(
    call_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=2000),
    hareket: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Bir sefer icin tum konteyner hareketleri (timestamp DESC)."""
    q = db.query(ContainerMove).filter(ContainerMove.vessel_call_id == call_id)
    if hareket:
        q = q.filter(ContainerMove.hareket == hareket)
    rows = q.order_by(ContainerMove.timestamp.desc()).offset(skip).limit(limit).all()
    return [
        {
            "id": m.id,
            "konteyner_no": m.konteyner_no,
            "hareket": m.hareket,
            "timestamp": m.timestamp.isoformat() if m.timestamp else None,
            "slot_kodu": m.slot_kodu,
            "stowage_slot_id": m.stowage_slot_id,
            "crane_assignment_id": m.crane_assignment_id,
            "operator_user_id": m.operator_user_id,
            "yard_slot_id": m.yard_slot_id,
            "sure_saniye": m.sure_saniye,
            "notlar": m.notlar,
        } for m in rows
    ]


@router.post("/vessel-calls/{call_id}/moves", status_code=201)
def create_move(
    call_id: int,
    payload: ContainerMoveCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Manuel/puantor konteyner hareketi kaydi."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    # Slot referansi varsa StowageSlot durumunu da guncelle
    slot = None
    if payload.stowage_slot_id:
        slot = db.query(StowageSlot).filter(StowageSlot.id == payload.stowage_slot_id).first()

    move = ContainerMove(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        konteyner_no=payload.konteyner_no.upper().strip(),
        hareket=payload.hareket,
        timestamp=payload.timestamp or now_utc(),
        slot_kodu=payload.slot_kodu or (slot.slot_kodu if slot else None),
        stowage_slot_id=payload.stowage_slot_id,
        crane_assignment_id=payload.crane_assignment_id,
        operator_user_id=current_user.id,
        sure_saniye=payload.sure_saniye,
        notlar=payload.notlar,
    )
    db.add(move)

    # Slot durum auto-update
    if slot:
        if payload.hareket == "discharge":
            slot.durum = "discharged"
            slot.discharged_at = move.timestamp
        elif payload.hareket == "load":
            slot.durum = "loaded"
            slot.loaded_at = move.timestamp

    # Crane assignment hareket sayisi guncelle
    if payload.crane_assignment_id:
        from app.models import CraneAssignment
        ca = db.query(CraneAssignment).filter(CraneAssignment.id == payload.crane_assignment_id).first()
        if ca:
            ca.hareket_sayisi = (ca.hareket_sayisi or 0) + 1

    db.commit()
    db.refresh(move)
    return {
        "id": move.id, "konteyner_no": move.konteyner_no,
        "hareket": move.hareket,
        "timestamp": move.timestamp.isoformat() if move.timestamp else None,
        "slot_kodu": move.slot_kodu,
    }


# =====================================================
# CRANE ASSIGNMENTS + VARDIYA
# =====================================================

@router.get("/vessel-calls/{call_id}/crane-assignments")
def list_crane_assignments(
    call_id: int,
    db: Session = Depends(get_db),
):
    """Bir sefer icin tum vinc atamalari + KPI."""
    from app.models import CraneAssignment, Equipment, VardiyaPostasi
    rows = (
        db.query(CraneAssignment, Equipment, VardiyaPostasi)
        .join(Equipment, CraneAssignment.equipment_id == Equipment.id)
        .outerjoin(VardiyaPostasi, CraneAssignment.vardiya_postasi_id == VardiyaPostasi.id)
        .filter(CraneAssignment.vessel_call_id == call_id)
        .order_by(CraneAssignment.basla.desc())
        .all()
    )
    out = []
    for ca, eq, vp in rows:
        # Suresi (saat)
        sure_saat = None
        if ca.basla and ca.bitis:
            sure_saat = (ca.bitis - ca.basla).total_seconds() / 3600.0
        moves_per_hour = None
        if sure_saat and sure_saat > 0:
            moves_per_hour = ca.hareket_sayisi / sure_saat
        out.append({
            "id": ca.id,
            "equipment_id": ca.equipment_id,
            "equipment_kodu": eq.kod if eq else None,
            "equipment_tipi": eq.tip if eq else None,
            "vardiya_postasi_id": ca.vardiya_postasi_id,
            "vardiya_posta": vp.posta if vp else None,
            "vardiya_tarih": vp.tarih.isoformat() if vp and vp.tarih else None,
            "basla": ca.basla.isoformat() if ca.basla else None,
            "bitis": ca.bitis.isoformat() if ca.bitis else None,
            "sure_saat": round(sure_saat, 2) if sure_saat else None,
            "hareket_sayisi": ca.hareket_sayisi or 0,
            "moves_per_hour": round(moves_per_hour, 1) if moves_per_hour else None,
            "notlar": ca.notlar,
        })
    return out


@router.post("/vessel-calls/{call_id}/crane-assignments", status_code=201)
def create_crane_assignment(
    call_id: int,
    payload: CraneAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Vinc atamasi yarat — vardiya_postasi opsiyonel."""
    from app.models import CraneAssignment, Equipment
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")
    eq = db.query(Equipment).filter(Equipment.id == payload.equipment_id).first()
    if not eq:
        raise HTTPException(404, "Equipment bulunamadi")

    ca = CraneAssignment(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        equipment_id=payload.equipment_id,
        vardiya_postasi_id=payload.vardiya_postasi_id,
        basla=payload.basla,
        bitis=payload.bitis,
        notlar=payload.notlar,
    )
    db.add(ca)
    db.commit()
    db.refresh(ca)
    return {"id": ca.id, "equipment_id": ca.equipment_id, "basla": ca.basla.isoformat()}


@router.get("/vardiya-postalari")
def list_vardiya(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    from app.models import VardiyaPostasi
    rows = (
        db.query(VardiyaPostasi)
        .order_by(VardiyaPostasi.tarih.desc())
        .offset(skip).limit(limit).all()
    )
    return [
        {
            "id": v.id, "tarih": v.tarih.isoformat() if v.tarih else None,
            "posta": v.posta,
            "vardiya_amiri_user_id": v.vardiya_amiri_user_id,
            "notlar": v.notlar,
        } for v in rows
    ]


@router.post("/vardiya-postalari", status_code=201)
def create_vardiya(
    payload: VardiyaCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.models import VardiyaPostasi
    # Idempotent — ayni tarih+posta varsa donder
    existing = (
        db.query(VardiyaPostasi)
        .filter(
            VardiyaPostasi.tarih == payload.tarih,
            VardiyaPostasi.posta == payload.posta,
        )
        .first()
    )
    if existing:
        return {"id": existing.id, "duplicate": True}

    v = VardiyaPostasi(
        tenant_id=current_user.tenant_id,
        tarih=payload.tarih,
        posta=payload.posta,
        vardiya_amiri_user_id=payload.vardiya_amiri_user_id,
        notlar=payload.notlar,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return {"id": v.id, "tarih": v.tarih.isoformat(), "posta": v.posta}


# =====================================================
# PRODUCTIVITY KPI
# =====================================================

@router.get("/vessel-calls/{call_id}/productivity")
def vessel_call_productivity(
    call_id: int,
    db: Session = Depends(get_db),
):
    """Operasyon KPI ozeti — toplam moves, ortalama moves/hour, vinc bazli."""
    from app.models import CraneAssignment, Equipment
    from sqlalchemy import func as sa_func

    moves = db.query(ContainerMove).filter(ContainerMove.vessel_call_id == call_id).all()
    cas = (
        db.query(CraneAssignment, Equipment)
        .join(Equipment, CraneAssignment.equipment_id == Equipment.id)
        .filter(CraneAssignment.vessel_call_id == call_id)
        .all()
    )

    discharge_count = sum(1 for m in moves if m.hareket == "discharge")
    load_count = sum(1 for m in moves if m.hareket == "load")
    restow_count = sum(1 for m in moves if m.hareket in ("restow_off", "restow_on"))

    # Per-crane KPI
    crane_stats = []
    for ca, eq in cas:
        sure_saat = None
        if ca.basla and ca.bitis:
            sure_saat = (ca.bitis - ca.basla).total_seconds() / 3600.0
        mph = None
        if sure_saat and sure_saat > 0:
            mph = round(ca.hareket_sayisi / sure_saat, 1)
        crane_stats.append({
            "assignment_id": ca.id,
            "equipment_kodu": eq.kod,
            "equipment_tipi": eq.tip,
            "moves": ca.hareket_sayisi or 0,
            "sure_saat": round(sure_saat, 2) if sure_saat else None,
            "moves_per_hour": mph,
        })

    # Genel ortalama (sefer)
    if moves and cas:
        total_hours = sum(
            (ca.bitis - ca.basla).total_seconds() / 3600.0
            for ca, _ in cas
            if ca.basla and ca.bitis
        )
        avg_mph = round(len(moves) / total_hours, 1) if total_hours > 0 else None
    else:
        avg_mph = None

    return {
        "vessel_call_id": call_id,
        "moves_total": len(moves),
        "discharge_count": discharge_count,
        "load_count": load_count,
        "restow_count": restow_count,
        "avg_moves_per_hour": avg_mph,
        "crane_stats": crane_stats,
    }


@router.get("/vessel-calls/{call_id}/baplie/export")
def export_outbound_baplie(
    call_id: int,
    yon: str = Query("outbound", pattern="^(inbound|outbound|current)$"),
    download: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Outbound BAPLIE 2.2 metni uret + indir.

    Plan yon='outbound' ise gemiye gonderilecek cikis BAPLIE'si.
    Plan yon='inbound' ise mevcut gelis planini geri export edilebilir
    (tipik degil ama destekleniyor).
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    plan = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == yon,
            StowagePlan.aktif.is_(True),
        )
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        raise HTTPException(404, f"Aktif {yon} stowage plan bulunamadi")

    slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan.id)
        .all()
    )

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    text = generate_outbound_baplie(
        call=call, vessel=vessel, plan=plan, slots=slots,
        sender="QUAYT",
        receiver="CARRIER",
    )

    # History: bu export'u baplie_files tablosuna kaydet (audit trail)
    # Hash dup kontrolu — ayni metin uretilirse tekrar kaydetme
    file_hash = compute_hash(text)
    dup = (
        db.query(BaplieFile)
        .filter(
            BaplieFile.dosya_hash == file_hash,
            BaplieFile.vessel_call_id == call_id,
        )
        .first()
    )
    if not dup:
        export_file = BaplieFile(
            tenant_id=current_user.tenant_id,
            vessel_call_id=call_id,
            dosya_adi=f"OUTBOUND_BAPLIE_{call.id}_v{plan.surum}_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.edi",
            dosya_format="BAPLIE_2_2",
            yon="outbound",
            dosya_hash=file_hash,
            dosya_boyut=len(text.encode("utf-8")),
            parse_status="success",
            parser_version="quayt-baplie-gen-1.0",
            parsed_at=now_utc(),
            parse_log=f"Generated from StowagePlan #{plan.id} v{plan.surum}",
            konteyner_sayisi=sum(1 for s in slots if s.konteyner_no),
            ham_metin=text if len(text) < 1_000_000 else None,
            yukleyen_user_id=current_user.id,
        )
        db.add(export_file)
        db.commit()

    headers = {}
    if download:
        filename = f"BAPLIE_{call.id}_{plan.yon}_v{plan.surum}.edi"
        headers["Content-Disposition"] = f"attachment; filename={filename}"
    return Response(content=text, media_type="text/plain", headers=headers)


@router.get("/vessel-calls/{call_id}/coarri/export")
def export_coarri(
    call_id: int,
    download: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """COARRI raporu (operasyon discharge/load kayitlari)."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    moves = (
        db.query(ContainerMove)
        .filter(ContainerMove.vessel_call_id == call_id)
        .order_by(ContainerMove.timestamp)
        .all()
    )

    discharge_rows = [
        (m.slot_kodu, m.konteyner_no, None, m.timestamp)
        for m in moves if m.hareket == "discharge"
    ]
    load_rows = [
        (m.slot_kodu, m.konteyner_no, None, m.timestamp)
        for m in moves if m.hareket == "load"
    ]

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    text = generate_coarri(
        call=call, vessel=vessel,
        discharge_moves=discharge_rows,
        load_moves=load_rows,
    )

    headers = {}
    if download:
        filename = f"COARRI_{call.id}.edi"
        headers["Content-Disposition"] = f"attachment; filename={filename}"
    return Response(content=text, media_type="text/plain", headers=headers)


@router.post("/vessel-calls/{call_id}/stowage/clone-outbound")
def clone_inbound_to_outbound(
    call_id: int,
    bos: bool = Query(
        False,
        description="True: sadece bay/row/tier grid yapisi kopyalanir, "
                    "konteyner_no=NULL (drag-drop ile doldurmak icin)",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Aktif inbound plan'i outbound olarak kopyala — drag-drop icin baslangic.

    bos=False (default): Tum konteynerleri ve metadata'yi kopyala (mevcut davranis)
    bos=True: Sadece grid yapisi (bay/row/tier/iso/boy/durum=empty),
              konteyner alanlari NULL — drag-drop ile yan listeden doldurulur
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    inbound = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == "inbound",
            StowagePlan.aktif.is_(True),
        )
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not inbound:
        raise HTTPException(404, "Aktif inbound stowage plan yok — once BAPLIE yukleyin")

    # Mevcut outbound varsa pasiflestir + yeni surum
    prev = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == "outbound",
            StowagePlan.aktif.is_(True),
        )
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    next_surum = (prev.surum + 1) if prev else 1
    if prev:
        prev.aktif = False

    notlar_suffix = " (BOS — drag-drop ile doldurulacak)" if bos else ""
    out_plan = StowagePlan(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        yon="outbound",
        surum=next_surum,
        kaynak_baplie_id=inbound.kaynak_baplie_id,
        aktif=True,
        notlar=(
            f"Inbound plan #{inbound.id} surum {inbound.surum}'den klonlandi"
            + notlar_suffix
        ),
    )
    db.add(out_plan)
    db.flush()

    # Slot'lari kopyala — bos=True ise grid yapi + ISO bilgisi kopyalanir,
    # konteyner alanlari NULL kalir
    src_slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == inbound.id)
        # Sentinel placeholder slotlari (bay>=900) klona dahil etme
        .filter((StowageSlot.bay.is_(None)) | (StowageSlot.bay < 900))
        .all()
    )
    for s in src_slots:
        if bos:
            # Bos klon — sadece grid yapisi + tasiyici bilgisi (iso/boy/operator)
            new_slot = StowageSlot(
                tenant_id=current_user.tenant_id,
                stowage_plan_id=out_plan.id,
                slot_kodu=s.slot_kodu,
                bay=s.bay, row=s.row, tier=s.tier, deck_ustu=s.deck_ustu,
                konteyner_no=None,
                container_id=None,
                iso_tip=s.iso_tip, boy_ft=s.boy_ft,
                operator_kod=None,
                pol=None, pod=None,
                weight_kg=None,
                is_full=False, is_dg=False, is_reefer=False, is_oog=False,
                imdg_class=None, un_no=None,
                durum="empty",
                yon=None,
                ftx_notlar=None,
            )
        else:
            # Tam klon (mevcut davranis)
            new_slot = StowageSlot(
                tenant_id=current_user.tenant_id,
                stowage_plan_id=out_plan.id,
                slot_kodu=s.slot_kodu,
                bay=s.bay, row=s.row, tier=s.tier, deck_ustu=s.deck_ustu,
                konteyner_no=s.konteyner_no,
                container_id=s.container_id,
                iso_tip=s.iso_tip, boy_ft=s.boy_ft, operator_kod=s.operator_kod,
                pol=s.pol, pod=s.pod,
                weight_kg=s.weight_kg,
                is_full=s.is_full, is_dg=s.is_dg, is_reefer=s.is_reefer,
                is_oog=s.is_oog, imdg_class=s.imdg_class, un_no=s.un_no,
                # Outbound plan'da konteyner default discharge isaretli — operator
                # yard'dan yeni yuk koyacaksa drag-drop ile load atar
                durum="onboard_inbound" if s.konteyner_no else "empty",
                yon="discharge" if s.konteyner_no else None,
                ftx_notlar=s.ftx_notlar,
            )
        db.add(new_slot)

    db.commit()
    db.refresh(out_plan)

    return {
        "outbound_plan_id": out_plan.id,
        "surum": out_plan.surum,
        "slot_sayisi": len(src_slots),
        "kaynak_inbound_plan_id": inbound.id,
        "bos": bos,
    }


@router.post("/stowage-plans/{plan_id}/bosalt")
def bosalt_stowage_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Stowage plan'i bosalt — slot grid yapisi korunur, tum konteyner
    bilgileri (konteyner_no, weight, pol/pod, dg/reefer/oog, etc.) NULL'a
    cekilir. Bay/row/tier/iso/boy korunur.

    User feedback: "stowage plani bosaltmak gerek istedigim zaman."
    """
    plan = db.query(StowagePlan).filter(StowagePlan.id == plan_id).first()
    if not plan:
        raise HTTPException(404, "Stowage plan bulunamadi")

    slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan_id)
        .all()
    )
    bosaltilan = 0
    for s in slots:
        if s.konteyner_no or s.is_dg or s.is_reefer or s.weight_kg:
            bosaltilan += 1
        s.konteyner_no = None
        s.container_id = None
        s.operator_kod = None
        s.pol = None
        s.pod = None
        s.weight_kg = None
        s.is_full = False
        s.is_dg = False
        s.is_reefer = False
        s.is_oog = False
        s.imdg_class = None
        s.un_no = None
        s.durum = "empty"
        s.yon = None
        s.ftx_notlar = None

    db.commit()

    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.plan_bosaltildi",
            mesaj=(
                f"Plan #{plan_id} bosaltildi — {bosaltilan} slot temizlendi "
                f"(grid yapisi korundu)"
            ),
            entity_tipi="stowage_plan", entity_id=plan_id,
            kullanici=current_user.kullanici_adi, seviye="warning",
        )
        db.commit()
    except Exception:
        pass

    return {
        "plan_id": plan_id,
        "toplam_slot": len(slots),
        "bosaltilan": bosaltilan,
    }


# ============================================================
# Sprint 16 Faz V — Vessel template + Plan teyit
# ============================================================


@router.get("/vessels/{vessel_id}/stowage-templates")
def list_vessel_templates(
    vessel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bu vessel'in gecmis seferlerindeki aktif inbound plan'lari listele.

    User feedback: 'Bir sonraki seferinde listeden cekecegim'.
    Vessel'a bagli onceki seferlerin (vessel_call) en yuksek surumlu
    aktif inbound StowagePlan'larini doner — kaynak template olarak
    yeni vessel_call'a clone edilebilir.
    """
    from app.models import VesselCall

    # Vessel'in tum vessel_call'lari
    calls = (
        db.query(VesselCall)
        .filter(VesselCall.vessel_id == vessel_id)
        .filter(VesselCall.tenant_id == current_user.tenant_id)
        .order_by(VesselCall.id.desc())
        .all()
    )

    templates = []
    for c in calls:
        plan = (
            db.query(StowagePlan)
            .filter(StowagePlan.vessel_call_id == c.id)
            .filter(StowagePlan.yon == "inbound")
            .filter(StowagePlan.aktif.is_(True))
            .order_by(StowagePlan.surum.desc())
            .first()
        )
        if plan:
            slot_count = (
                db.query(StowageSlot)
                .filter(StowageSlot.stowage_plan_id == plan.id)
                .filter(
                    (StowageSlot.bay.is_(None)) | (StowageSlot.bay < 900)
                )
                .count()
            )
            templates.append({
                "vessel_call_id": c.id,
                "sefer_no": c.sefer_no,
                "vessel_id": vessel_id,
                "stowage_plan_id": plan.id,
                "surum": plan.surum,
                "slot_sayisi": slot_count,
                "tarih": (
                    c.eta.isoformat() if hasattr(c, "eta") and c.eta
                    else (plan.created_at.isoformat() if plan.created_at else None)
                ),
                "teyit_edildi": plan.teyit_edildi,
            })
    return templates


@router.post("/vessel-calls/{call_id}/stowage/load-from-template")
def load_from_vessel_template(
    call_id: int,
    source_plan_id: int = Query(..., description="Kaynak StowagePlan id"),
    bos: bool = Query(True, description="True (default): grid yapisi kopyalanir, slotlar bos"),
    yon: str = Query("inbound", pattern="^(inbound|outbound)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Vessel'in gecmis seferinden stowage plan template'ini yeni vessel_call'a yukle.

    User feedback: 'Bir sonraki seferinde listeden cekecegim, sanal yukleme yapacagim'.

    bos=True (default): Sadece bay/row/tier/iso/boy kopyalanir.
                        Konteyner alanlari NULL.
    bos=False:          Tam klon (eski seferin yuku ile).
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    src = db.query(StowagePlan).filter(StowagePlan.id == source_plan_id).first()
    if not src:
        raise HTTPException(404, "Kaynak stowage plan bulunamadi")

    # Mevcut yon-plani pasiflestir
    prev = (
        db.query(StowagePlan)
        .filter(StowagePlan.vessel_call_id == call_id)
        .filter(StowagePlan.yon == yon)
        .filter(StowagePlan.aktif.is_(True))
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    next_surum = (prev.surum + 1) if prev else 1
    if prev:
        prev.aktif = False

    new_plan = StowagePlan(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        yon=yon,
        surum=next_surum,
        kaynak_baplie_id=src.kaynak_baplie_id,
        aktif=True,
        notlar=(
            f"Vessel template'inden yuklendi (kaynak plan #{src.id} "
            f"vessel_call={src.vessel_call_id})"
            + (" — BOS (drag-drop ile doldurulacak)" if bos else "")
        ),
    )
    db.add(new_plan)
    db.flush()

    # Slot'lari kopyala — sentinel placeholder slotlari (bay >= 900) hariç
    src_slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == source_plan_id)
        .filter((StowageSlot.bay.is_(None)) | (StowageSlot.bay < 900))
        .all()
    )
    for s in src_slots:
        if bos:
            new_slot = StowageSlot(
                tenant_id=current_user.tenant_id,
                stowage_plan_id=new_plan.id,
                slot_kodu=s.slot_kodu,
                bay=s.bay, row=s.row, tier=s.tier, deck_ustu=s.deck_ustu,
                konteyner_no=None, container_id=None,
                iso_tip=s.iso_tip, boy_ft=s.boy_ft,
                operator_kod=None, pol=None, pod=None, weight_kg=None,
                is_full=False, is_dg=False, is_reefer=False, is_oog=False,
                imdg_class=None, un_no=None,
                durum="empty", yon=None, ftx_notlar=None,
            )
        else:
            new_slot = StowageSlot(
                tenant_id=current_user.tenant_id,
                stowage_plan_id=new_plan.id,
                slot_kodu=s.slot_kodu,
                bay=s.bay, row=s.row, tier=s.tier, deck_ustu=s.deck_ustu,
                konteyner_no=s.konteyner_no, container_id=s.container_id,
                iso_tip=s.iso_tip, boy_ft=s.boy_ft, operator_kod=s.operator_kod,
                pol=s.pol, pod=s.pod, weight_kg=s.weight_kg,
                is_full=s.is_full, is_dg=s.is_dg, is_reefer=s.is_reefer,
                is_oog=s.is_oog, imdg_class=s.imdg_class, un_no=s.un_no,
                durum="onboard_inbound" if s.konteyner_no else "empty",
                yon="discharge" if s.konteyner_no else None,
                ftx_notlar=s.ftx_notlar,
            )
        db.add(new_slot)

    db.commit()
    db.refresh(new_plan)

    return {
        "plan_id": new_plan.id,
        "vessel_call_id": call_id,
        "surum": new_plan.surum,
        "slot_sayisi": len(src_slots),
        "kaynak_plan_id": source_plan_id,
        "bos": bos,
    }


@router.post("/stowage-plans/{plan_id}/teyit")
def teyit_stowage_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sanal yukleme planini teyit et.

    User feedback: 'Plan teyit sonrasi BAPLIE export gemiye gonderilir,
    operasyon teyit sonrasi yuklemeye baslanir'.

    Teyit edildikten sonra:
      - Plan kilitlenmis sayilir (uyari verir, drag-drop yine de yapilabilir)
      - BAPLIE export butonu ana akis
      - El terminali yukleme bu plani referans alir
    """
    plan = db.query(StowagePlan).filter(StowagePlan.id == plan_id).first()
    if not plan:
        raise HTTPException(404, "Stowage plan bulunamadi")
    if plan.teyit_edildi:
        raise HTTPException(400, "Plan zaten teyit edilmis")

    plan.teyit_edildi = True
    plan.teyit_at = now_utc()
    plan.teyit_kullanici = current_user.kullanici_adi
    db.commit()

    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.plan_teyit",
            mesaj=(
                f"Stowage plan #{plan_id} teyit edildi "
                f"(yon={plan.yon}, surum={plan.surum})"
            ),
            entity_tipi="stowage_plan", entity_id=plan_id,
            kullanici=current_user.kullanici_adi, seviye="success",
        )
        db.commit()
    except Exception:
        pass

    return {
        "plan_id": plan_id,
        "teyit_edildi": True,
        "teyit_at": plan.teyit_at.isoformat() if plan.teyit_at else None,
        "teyit_kullanici": plan.teyit_kullanici,
    }


# ============================================================
# Sprint 16 Faz V — El terminali yukleme/tahliye operasyonu
# ============================================================


class SlotYukleRequest(BaseModel):
    """Bos slot'a konteyner yerlestir (yukleme operasyonu)."""
    konteyner_no: Optional[str] = Field(default=None, max_length=20)
    kaynak_slot_id: Optional[int] = None  # eski: POD listesinden placeholder slot
    load_list_id: Optional[int] = None    # yeni: LoadList satiri
    muhur_no: Optional[str] = Field(default=None, max_length=50)
    notlar: Optional[str] = None


@router.post("/stowage-slots/{slot_id}/yukle")
def slot_yukle(
    slot_id: int,
    payload: SlotYukleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Bos slot'a konteyner yerlestir (yukleme).

    User feedback: 'Yukleme sirasinda el terminalinden orijinal stowage plan
    acilacak, konteyner no secilerek ve tiklama yontemiyle bay plana islenecek'.

    Akis:
      1. kaynak_slot_id verildiyse: O slot'tan tum bilgileri tasi (POD listesinden surukle)
         + kaynak placeholder slot silinir/bosalir.
      2. konteyner_no verildiyse: Sadece konteyner_no atanir, diger alanlar
         elle/sonradan doldurulur.
      3. ContainerMove(load) kaydi olusur, slot.durum='loaded'.
    """
    target = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not target:
        raise HTTPException(404, "Hedef slot bulunamadi")
    # Hedef slot bos olmali (bay >= 900 placeholder hariç)
    if target.bay is not None and target.bay >= 900:
        raise HTTPException(400, "Placeholder slot'a (bay>=900) yukleme yapilamaz")
    if target.konteyner_no:
        raise HTTPException(
            400,
            f"Hedef slot dolu — once mevcut konteyneri ({target.konteyner_no}) tasi"
        )

    plan = db.query(StowagePlan).filter(StowagePlan.id == target.stowage_plan_id).first()
    if not plan:
        raise HTTPException(400, "Slot'in plan'i yok")

    # Sprint 16 Faz V — ISO 9711 boyut + komsu cakisma kontrolu
    # Tek bay (001,003,005...) = 20'lik bay, cift (002,004,006...) = 40'lik bay
    incoming_boy = None
    if payload.load_list_id:
        _ll_pre = db.query(LoadList).filter(LoadList.id == payload.load_list_id).first()
        if _ll_pre:
            incoming_boy = _ll_pre.boy_ft
    elif payload.kaynak_slot_id:
        _src_pre = db.query(StowageSlot).filter(StowageSlot.id == payload.kaynak_slot_id).first()
        if _src_pre:
            incoming_boy = _src_pre.boy_ft

    if incoming_boy and target.bay is not None:
        is_cift_bay = (target.bay % 2 == 0)
        is_40 = incoming_boy in (40, 45)
        # 1) Bay parite uyumu
        if is_cift_bay and not is_40:
            raise HTTPException(
                400,
                f"Bay {target.bay} cift sayi (40'lik bay) — 20' konteyner buraya konulamaz. "
                f"Tek bay (001/003/005...) sec."
            )
        if not is_cift_bay and is_40:
            raise HTTPException(
                400,
                f"Bay {target.bay} tek sayi (20'lik bay) — 40' konteyner buraya konulamaz. "
                f"Cift bay (002/004/006...) sec."
            )
        # 2) Komsu cakisma — cift bay'e 40' koyarken yan 20' bay'lerde dolu var mi?
        if is_cift_bay and is_40:
            sol = target.bay - 1
            sag = target.bay + 1
            clash = (
                db.query(StowageSlot)
                .filter(StowageSlot.stowage_plan_id == plan.id)
                .filter(StowageSlot.bay.in_([sol, sag]))
                .filter(StowageSlot.tier == target.tier)
                .filter(StowageSlot.row == target.row)
                .filter(StowageSlot.konteyner_no.isnot(None))
                .first()
            )
            if clash:
                raise HTTPException(
                    400,
                    f"Cakisma — yan 20' bay {clash.bay} tier {target.tier} row {target.row} "
                    f"dolu ({clash.konteyner_no}). 40'lik bu noktaya yerlestirilemez."
                )
        # 3) Tek bay'e 20' koyarken komsu cift bay'de aynı tier+row 40' var mı?
        if not is_cift_bay and not is_40:
            cift1 = target.bay - 1
            cift2 = target.bay + 1
            clash = (
                db.query(StowageSlot)
                .filter(StowageSlot.stowage_plan_id == plan.id)
                .filter(StowageSlot.bay.in_([cift1, cift2]))
                .filter(StowageSlot.tier == target.tier)
                .filter(StowageSlot.row == target.row)
                .filter(StowageSlot.konteyner_no.isnot(None))
                .filter(StowageSlot.boy_ft.in_([40, 45]))
                .first()
            )
            if clash:
                raise HTTPException(
                    400,
                    f"Cakisma — komsu cift bay {clash.bay} tier {target.tier} row {target.row}'da "
                    f"40' konteyner var ({clash.konteyner_no}). Bu slota 20' koyulamaz."
                )

    konteyner_no = (payload.konteyner_no or "").strip().upper() or None
    load_list_record = None

    # Sprint 16 Faz V — load_list_id ile LoadList satirindan transfer
    if payload.load_list_id:
        ll = db.query(LoadList).filter(LoadList.id == payload.load_list_id).first()
        if not ll:
            raise HTTPException(404, "LoadList satiri bulunamadi")
        if ll.vessel_call_id != plan.vessel_call_id:
            raise HTTPException(400, "LoadList ayni sefer icin olmali")
        if ll.durum != "bekliyor":
            raise HTTPException(400, f"LoadList satiri zaten {ll.durum}")
        target.konteyner_no = ll.konteyner_no
        target.iso_tip = ll.iso_tip
        target.boy_ft = ll.boy_ft
        target.operator_kod = ll.operator_kod
        target.pol = ll.pol
        target.pod = ll.pod
        target.weight_kg = ll.weight_kg
        target.is_full = ll.is_full
        target.is_dg = ll.is_dg
        target.is_reefer = ll.is_reefer
        target.is_oog = ll.is_oog
        target.imdg_class = ll.imdg_class
        target.un_no = ll.un_no
        target.ftx_notlar = ll.ftx_notlar
        konteyner_no = ll.konteyner_no
        # LoadList satirini atandi olarak isaretle
        ll.durum = "atandi"
        ll.atandigi_slot_id = target.id
        load_list_record = ll
    # Kaynak slot'tan bilgi tasi (eski POD placeholder slot senaryosu — geri uyumluluk)
    elif payload.kaynak_slot_id:
        src = db.query(StowageSlot).filter(StowageSlot.id == payload.kaynak_slot_id).first()
        if not src:
            raise HTTPException(404, "Kaynak slot bulunamadi")
        if src.stowage_plan_id != target.stowage_plan_id:
            raise HTTPException(400, "Kaynak ve hedef ayni plan'a ait olmali")
        # Bilgileri kopyala
        target.konteyner_no = src.konteyner_no
        target.container_id = src.container_id
        target.iso_tip = src.iso_tip
        target.boy_ft = src.boy_ft
        target.operator_kod = src.operator_kod
        target.pol = src.pol
        target.pod = src.pod
        target.weight_kg = src.weight_kg
        target.is_full = src.is_full
        target.is_dg = src.is_dg
        target.is_reefer = src.is_reefer
        target.is_oog = src.is_oog
        target.imdg_class = src.imdg_class
        target.un_no = src.un_no
        target.ftx_notlar = src.ftx_notlar
        konteyner_no = src.konteyner_no
        # Kaynak placeholder ise sil; degilse bosalt
        if src.bay is not None and src.bay >= 900:
            db.delete(src)
        else:
            # Mevcut dolu slot'tan tasinma — kaynak slotu bosalt
            src.konteyner_no = None
            src.container_id = None
            src.weight_kg = None
            src.is_dg = False; src.is_reefer = False; src.is_oog = False
            src.imdg_class = None; src.un_no = None
            src.durum = "empty"
            src.yon = None
            src.ftx_notlar = None
    elif konteyner_no:
        target.konteyner_no = konteyner_no
        target.is_full = True
    else:
        raise HTTPException(400, "konteyner_no veya kaynak_slot_id verin")

    # Mühür no (puantor okudu)
    if payload.muhur_no:
        notlar_part = f"Muhur: {payload.muhur_no}"
        target.ftx_notlar = (
            (target.ftx_notlar + " · " + notlar_part) if target.ftx_notlar
            else notlar_part
        )

    # Slot durumu (outbound: load, inbound: onboard)
    target.durum = "loaded" if plan.yon == "outbound" else "onboard_inbound"
    target.yon = "load"
    db.flush()

    # Yard'dan otomatik cikis (container_id varsa ve aktif assignment varsa)
    yard_released = False
    if target.container_id:
        from app.models import ContainerSlotAssignment
        active = (
            db.query(ContainerSlotAssignment)
            .filter(ContainerSlotAssignment.container_id == target.container_id)
            .filter(ContainerSlotAssignment.gate_out_tarihi.is_(None))
            .first()
        )
        if active:
            active.gate_out_tarihi = now_utc()
            active.cikis_kullanici = current_user.kullanici_adi
            yard_released = True
            db.flush()

    # ContainerMove(load)
    move = ContainerMove(
        tenant_id=current_user.tenant_id,
        vessel_call_id=plan.vessel_call_id,
        konteyner_no=konteyner_no or "?",
        container_id=target.container_id,
        hareket="load",
        timestamp=now_utc(),
        slot_kodu=target.slot_kodu,
        stowage_slot_id=target.id,
        operator_user_id=current_user.id,
        notlar=payload.notlar,
    )
    db.add(move)
    db.commit()
    db.refresh(target)

    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.yuklendi",
            mesaj=(
                f"Slot {target.slot_kodu or '?'} -> {konteyner_no or '?'} "
                f"yuklendi (plan #{plan.id})"
            ),
            entity_tipi="stowage_slot", entity_id=target.id,
            kullanici=current_user.kullanici_adi, seviye="success",
        )
        db.commit()
    except Exception:
        pass

    return {
        "slot_id": target.id,
        "slot_kodu": target.slot_kodu,
        "konteyner_no": konteyner_no,
        "durum": target.durum,
        "move_id": move.id,
        "yard_released": yard_released,
    }


class SlotTahliyeRequest(BaseModel):
    """Slot'tan konteyner tahliye et."""
    muhur_no_okunan: Optional[str] = Field(default=None, max_length=50)
    konteyner_no_okunan: Optional[str] = Field(default=None, max_length=20)
    hasar_var: Optional[bool] = None
    hasar_aciklama: Optional[str] = None
    reefer_set_temp: Optional[float] = None
    reefer_real_temp: Optional[float] = None
    foto_urls: Optional[list] = None
    notlar: Optional[str] = None


@router.post("/stowage-slots/{slot_id}/tahliye")
def slot_tahliye(
    slot_id: int,
    payload: SlotTahliyeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Slot'tan konteyner tahliye et (el terminali).

    User feedback: 'Tahliye sirasinda el terminali konteyner ve muhur no okur,
    BAPLIE kayitlariyla kontrol eder, eslesiyorsa hasar kaydi ve reefer
    konteyner isi derecesi girilir, hizli tahliye seklinde bitirilir'.

    Akis:
      1. Slot dolu olmali (konteyner_no var)
      2. Eger konteyner_no_okunan farkli ise mismatch_baplie=True
      3. Eger muhur_no_okunan ve slot.muhur (ftx_notlar'dan parse) farkli -> log
      4. ContainerMove(discharge) kaydi
      5. Slot.durum = 'discharged'
      6. TallyRecord (nokta=gemi, hasar/reefer detay)
    """
    slot = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(404, "Slot bulunamadi")
    if not slot.konteyner_no:
        raise HTTPException(400, "Slot bos — tahliye yapilacak konteyner yok")
    if slot.durum == "discharged":
        raise HTTPException(400, "Bu slot zaten tahliye edildi")

    plan = db.query(StowagePlan).filter(StowagePlan.id == slot.stowage_plan_id).first()
    if not plan:
        raise HTTPException(400, "Slot'in plan'i yok")

    expected_kont = slot.konteyner_no
    okunan_kont = (payload.konteyner_no_okunan or "").strip().upper() or expected_kont
    mismatch = (okunan_kont != expected_kont)

    # ContainerMove(discharge)
    move = ContainerMove(
        tenant_id=current_user.tenant_id,
        vessel_call_id=plan.vessel_call_id,
        konteyner_no=okunan_kont,
        container_id=slot.container_id,
        hareket="discharge",
        timestamp=now_utc(),
        slot_kodu=slot.slot_kodu,
        stowage_slot_id=slot.id,
        operator_user_id=current_user.id,
        notlar=payload.notlar,
        mismatch_baplie=mismatch,
        expected_konteyner_no=expected_kont if mismatch else None,
    )
    db.add(move)

    # Slot durum
    slot.durum = "discharged"

    # TallyRecord (gemi noktasi)
    tally_detay = {}
    if payload.muhur_no_okunan:
        tally_detay["muhur_no_okunan"] = payload.muhur_no_okunan
    if payload.reefer_set_temp is not None:
        tally_detay["set_temp"] = payload.reefer_set_temp
    if payload.reefer_real_temp is not None:
        tally_detay["real_temp"] = payload.reefer_real_temp
    if mismatch:
        tally_detay["expected_konteyner_no"] = expected_kont
        tally_detay["okunan_konteyner_no"] = okunan_kont
    if payload.hasar_aciklama:
        tally_detay["hasar_aciklama"] = payload.hasar_aciklama

    durum_tespit = None
    if payload.hasar_var:
        durum_tespit = "hasarli"
    elif payload.hasar_var is False:
        durum_tespit = "saglam"

    tally = TallyRecord(
        tenant_id=current_user.tenant_id,
        nokta="gemi",
        konteyner_no=okunan_kont,
        container_id=slot.container_id,
        durum_tespit=durum_tespit,
        hasar_var=payload.hasar_var,
        reefer_durumu=("calisiyor" if (payload.reefer_real_temp is not None) else
                       ("yok" if not slot.is_reefer else None)),
        foto_urls=payload.foto_urls or None,
        detay=tally_detay or None,
        notlar=payload.notlar,
        puantor=current_user.kullanici_adi,
        zaman=now_utc(),
    )
    db.add(tally)
    db.commit()
    db.refresh(slot)
    db.refresh(move)

    seviye = "warning" if (mismatch or payload.hasar_var) else "success"
    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.tahliye",
            mesaj=(
                f"Tahliye: {slot.slot_kodu or '?'} -> {okunan_kont} "
                + ("[MISMATCH] " if mismatch else "")
                + ("[HASARLI] " if payload.hasar_var else "")
                + f"(plan #{plan.id})"
            ),
            entity_tipi="stowage_slot", entity_id=slot.id,
            kullanici=current_user.kullanici_adi, seviye=seviye,
        )
        db.commit()
    except Exception:
        pass

    return {
        "slot_id": slot.id,
        "konteyner_no": okunan_kont,
        "durum": slot.durum,
        "mismatch": mismatch,
        "expected_konteyner_no": expected_kont if mismatch else None,
        "move_id": move.id,
        "tally_id": tally.id,
        "hasar_var": payload.hasar_var,
        "reefer_real_temp": payload.reefer_real_temp,
    }


# ============================================================
# El terminali listeleri
# ============================================================


@router.get("/vessel-calls/{call_id}/yuklenecek-konteynerler")
def yuklenecek_konteynerler(
    call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bu sefer icin yuklenecek konteynerler (el terminali yukleme).

    Aktif outbound plan'in placeholder slotlari (bay >= 900) — POD bazli
    grupli liste.
    """
    plan = (
        db.query(StowagePlan)
        .filter(StowagePlan.vessel_call_id == call_id)
        .filter(StowagePlan.yon == "outbound")
        .filter(StowagePlan.aktif.is_(True))
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        return {"plan": None, "items": [], "pod_groups": {}}

    slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan.id)
        .filter(StowageSlot.bay >= 900)
        .filter(StowageSlot.konteyner_no.isnot(None))
        .order_by(StowageSlot.pod, StowageSlot.konteyner_no)
        .all()
    )
    items = []
    pod_groups: dict = {}
    for s in slots:
        item = {
            "slot_id": s.id,
            "konteyner_no": s.konteyner_no,
            "iso_tip": s.iso_tip,
            "boy_ft": s.boy_ft,
            "pol": s.pol,
            "pod": s.pod,
            "weight_kg": s.weight_kg,
            "operator_kod": s.operator_kod,
            "is_dg": s.is_dg,
            "is_reefer": s.is_reefer,
            "imdg_class": s.imdg_class,
        }
        items.append(item)
        pod_key = (s.pod or "BILINMIYOR").upper()
        pod_groups.setdefault(pod_key, []).append(item)

    return {
        "plan": {
            "id": plan.id,
            "yon": plan.yon,
            "surum": plan.surum,
            "teyit_edildi": plan.teyit_edildi,
        },
        "items": items,
        "pod_groups": pod_groups,
    }


@router.get("/vessel-calls/{call_id}/tahliye-edilecek-konteynerler")
def tahliye_edilecek_konteynerler(
    call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bu sefer icin tahliye edilecek konteynerler (el terminali tahliye).

    Aktif inbound plan'in dolu slotlari (durum=onboard_inbound) — POD bazli
    grupli liste.
    """
    plan = (
        db.query(StowagePlan)
        .filter(StowagePlan.vessel_call_id == call_id)
        .filter(StowagePlan.yon == "inbound")
        .filter(StowagePlan.aktif.is_(True))
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        return {"plan": None, "items": [], "pod_groups": {}}

    slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan.id)
        .filter(StowageSlot.konteyner_no.isnot(None))
        .filter(StowageSlot.durum != "discharged")
        .filter((StowageSlot.bay.is_(None)) | (StowageSlot.bay < 900))
        .order_by(StowageSlot.pod, StowageSlot.bay, StowageSlot.tier.desc())
        .all()
    )
    items = []
    pod_groups: dict = {}
    for s in slots:
        item = {
            "slot_id": s.id,
            "slot_kodu": s.slot_kodu,
            "bay": s.bay, "row": s.row, "tier": s.tier,
            "konteyner_no": s.konteyner_no,
            "iso_tip": s.iso_tip,
            "boy_ft": s.boy_ft,
            "pol": s.pol,
            "pod": s.pod,
            "weight_kg": s.weight_kg,
            "is_dg": s.is_dg,
            "is_reefer": s.is_reefer,
            "imdg_class": s.imdg_class,
            "ftx_notlar": s.ftx_notlar,
            "durum": s.durum,
        }
        items.append(item)
        pod_key = (s.pod or "BILINMIYOR").upper()
        pod_groups.setdefault(pod_key, []).append(item)

    return {
        "plan": {
            "id": plan.id,
            "yon": plan.yon,
            "surum": plan.surum,
            "teyit_edildi": plan.teyit_edildi,
        },
        "items": items,
        "pod_groups": pod_groups,
    }


@router.get("/stowage-slots/by-konteyner/{konteyner_no}")
def find_slot_by_konteyner(
    konteyner_no: str,
    vessel_call_id: int = Query(...),
    yon: str = Query("inbound", pattern="^(inbound|outbound)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Konteyner numarasi ile slot bul (el terminali tahliye barkod okuma).

    Aktif yon-plan'inda bu konteyner_no'ya sahip slot doner.
    """
    konteyner_no = (konteyner_no or "").strip().upper()
    plan = (
        db.query(StowagePlan)
        .filter(StowagePlan.vessel_call_id == vessel_call_id)
        .filter(StowagePlan.yon == yon)
        .filter(StowagePlan.aktif.is_(True))
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        raise HTTPException(404, f"Aktif {yon} plan yok")
    slot = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan.id)
        .filter(StowageSlot.konteyner_no == konteyner_no)
        .first()
    )
    if not slot:
        raise HTTPException(404, f"Konteyner {konteyner_no} bu sefer plan'inda bulunamadi")
    return {
        "slot_id": slot.id,
        "slot_kodu": slot.slot_kodu,
        "bay": slot.bay, "row": slot.row, "tier": slot.tier,
        "konteyner_no": slot.konteyner_no,
        "iso_tip": slot.iso_tip,
        "boy_ft": slot.boy_ft,
        "pol": slot.pol, "pod": slot.pod,
        "weight_kg": slot.weight_kg,
        "is_dg": slot.is_dg,
        "is_reefer": slot.is_reefer,
        "imdg_class": slot.imdg_class,
        "ftx_notlar": slot.ftx_notlar,
        "durum": slot.durum,
    }


@router.post("/vessel-calls/{call_id}/stowage/reset", status_code=200)
def reset_vessel_call_stowage(
    call_id: int,
    confirm: bool = Query(False, description="Onay (true gonderilmeli)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tum sefer plan + slot + load_list + BAPLIE'yi sil (sifirlama).

    User feedback: 'Calismayi tamamen baska bastan baslamak istiyorum'.
    Tehlikeli — confirm=true zorunlu.

    Silinecekler:
      - StowagePlan'lar (bu sefer)
      - StowageSlot'lar (cascade)
      - LoadList satirlari (bu sefer)
      - BaplieFile'lar (bu sefer)
      - ContainerMove'lar (bu sefer)
    """
    if not confirm:
        raise HTTPException(400, "Reset icin confirm=true zorunlu")

    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "VesselCall bulunamadi")

    counts = {}
    # ContainerMove
    counts["moves"] = db.query(ContainerMove).filter(
        ContainerMove.vessel_call_id == call_id
    ).delete(synchronize_session=False)
    # LoadList
    counts["load_list"] = db.query(LoadList).filter(
        LoadList.vessel_call_id == call_id
    ).delete(synchronize_session=False)
    # StowageSlot (plan'lar uzerinden)
    plans = db.query(StowagePlan).filter(StowagePlan.vessel_call_id == call_id).all()
    counts["slots"] = 0
    for p in plans:
        counts["slots"] += db.query(StowageSlot).filter(
            StowageSlot.stowage_plan_id == p.id
        ).delete(synchronize_session=False)
    # StowagePlan
    counts["plans"] = db.query(StowagePlan).filter(
        StowagePlan.vessel_call_id == call_id
    ).delete(synchronize_session=False)
    # BaplieFile
    counts["baplie_files"] = db.query(BaplieFile).filter(
        BaplieFile.vessel_call_id == call_id
    ).delete(synchronize_session=False)

    db.commit()

    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.sefer_reset",
            mesaj=(
                f"Sefer #{call_id} stowage tamamen reset edildi: "
                f"{counts['plans']} plan, {counts['slots']} slot, "
                f"{counts['load_list']} load_list, {counts['moves']} move, "
                f"{counts['baplie_files']} dosya"
            ),
            entity_tipi="vessel_call", entity_id=call_id,
            kullanici=current_user.kullanici_adi, seviye="warning",
        )
        db.commit()
    except Exception:
        pass

    return {"vessel_call_id": call_id, "silinen": counts}


@router.post("/stowage-plans/{plan_id}/auto-fill-grid")
def auto_fill_grid(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Plan'in tum bay'leri icin global tier × row kombinasyonu boş slot olarak ekle.

    User feedback: 'guvertede drag-drop ok ama ambar icine drug yapmiyor'.
    Sebep: BAPLIE'de sadece dolu slotlar var, hold (ambar) tier'lari icin
    kayit yok -> drop target yok. Bu endpoint plan'in mevcut bay/row/tier
    araligi icin eksik bos slotlari ekler.

    Acente bildirimi (COPRAR) sonrasinda, sanal yukleme oncesi cagrilir.
    Idempotent: zaten var olan slot key'leri atlanir.

    Sentinel placeholder slotlar (bay >= 900) hariç tutulur.
    """
    plan = db.query(StowagePlan).filter(StowagePlan.id == plan_id).first()
    if not plan:
        raise HTTPException(404, "Plan bulunamadi")
    if plan.teyit_edildi:
        raise HTTPException(400, "Plan teyit edildi — degistirilemez")

    slots = (
        db.query(StowageSlot)
        .filter(StowageSlot.stowage_plan_id == plan_id)
        .filter(StowageSlot.bay < 900)
        .all()
    )
    if not slots:
        raise HTTPException(400, "Plan'da bay slotu yok — onceki seferden klonla veya BAPLIE yukle")

    # Her bay icin tier ve row aralig
    bays_meta: dict = {}
    for s in slots:
        if s.bay not in bays_meta:
            bays_meta[s.bay] = {"tiers": set(), "rows": set()}
        if s.tier is not None:
            bays_meta[s.bay]["tiers"].add(s.tier)
        if s.row is not None:
            bays_meta[s.bay]["rows"].add(s.row)

    # Global tier seti — tum bay'lerin tier'larinin birlesimi
    global_tiers = set()
    for m in bays_meta.values():
        global_tiers.update(m["tiers"])

    # Global row seti (her bay'de var olan row'lar farkli olabilir, ama global de yararli)
    # Ancak ISO 9711 row 00, 01-iskele tek, 02-sancak cift olarak gemiye gore farklidir.
    # Bay bazli row'lari kullaniyoruz (her bay kendi row aralig).

    existing = set((s.bay, s.row, s.tier) for s in slots if s.tier is not None and s.row is not None)
    yeni_count = 0
    yeni_slots = []

    for bay, m in bays_meta.items():
        rows = m["rows"] or {0}
        for tier in sorted(global_tiers):
            for row in sorted(rows):
                if (bay, row, tier) in existing:
                    continue
                # slot_kodu String(10) limit + composite unique (plan_id, slot_kodu)
                # Format: 'A' + bay(3) + row(2) + tier(2) = 8 char (BAPLIE 7 char ile cakismaz)
                slot_kodu = f"A{bay:03d}{row:02d}{tier:02d}"
                ns = StowageSlot(
                    tenant_id=plan.tenant_id,
                    stowage_plan_id=plan_id,
                    slot_kodu=slot_kodu,
                    bay=bay, row=row, tier=tier,
                    deck_ustu=(tier >= 60),
                    durum="empty",
                )
                yeni_slots.append(ns)
                yeni_count += 1

    if yeni_slots:
        db.add_all(yeni_slots)
        db.commit()

    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.grid_auto_fill",
            mesaj=f"Plan #{plan_id} grid tamamlandi — {yeni_count} bos slot eklendi",
            entity_tipi="stowage_plan", entity_id=plan_id,
            kullanici=current_user.kullanici_adi, seviye="info",
        )
        db.commit()
    except Exception:
        pass

    return {
        "plan_id": plan_id,
        "yeni_slot": yeni_count,
        "global_tiers": sorted(global_tiers),
        "bay_sayisi": len(bays_meta),
    }


@router.post("/stowage-slots/{slot_id}/yukleme-geri-al")
def slot_yukleme_geri_al(
    slot_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Slot'a yuklenmis konteyneri geri al (yukleme listesine geri).

    User feedback: 'Listeden bay plana drag-drop ok ama tikla tahliye yerine
    yuklemeyi geri al ekle.'

    Akis:
      1. Slot dolu olmali
      2. Plan teyit edilmis ise iptal edilemez (operasyon basladi sayilir)
      3. LoadList satiri varsa: durum=bekliyor, atandigi_slot_id=NULL
      4. Slot tum konteyner alanlari NULL'a, durum=empty
      5. Bu slot'a baglanmis ContainerMove(load) varsa sil (plan teyit edilmediyse)
    """
    slot = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(404, "Slot bulunamadi")
    if not slot.konteyner_no:
        raise HTTPException(400, "Slot zaten bos")

    plan = db.query(StowagePlan).filter(StowagePlan.id == slot.stowage_plan_id).first()
    if plan and plan.teyit_edildi:
        raise HTTPException(
            400,
            "Plan teyit edildi — yuklemeyi geri almak icin once teyit iptal edilmeli."
        )

    konteyner_no = slot.konteyner_no

    # LoadList satirini bekliyor'a dondur
    ll = (
        db.query(LoadList)
        .filter(LoadList.atandigi_slot_id == slot_id)
        .first()
    )
    if ll:
        ll.durum = "bekliyor"
        ll.atandigi_slot_id = None

    # Slot'u temizle
    slot.konteyner_no = None
    slot.container_id = None
    slot.weight_kg = None
    slot.pol = None
    slot.pod = None
    slot.operator_kod = None
    slot.is_full = False
    slot.is_dg = False
    slot.is_reefer = False
    slot.is_oog = False
    slot.imdg_class = None
    slot.un_no = None
    slot.ftx_notlar = None
    slot.durum = "empty"
    slot.yon = None

    # ContainerMove(load) sil (plan teyit edilmediyse zaten taslak operasyon)
    db.query(ContainerMove).filter(
        ContainerMove.stowage_slot_id == slot_id,
        ContainerMove.hareket == "load",
    ).delete(synchronize_session=False)

    db.commit()
    db.refresh(slot)

    try:
        from app.events import record_event
        record_event(
            db, tip="stowage.yukleme_geri_alindi",
            mesaj=(
                f"Slot {slot.slot_kodu or '?'} -> {konteyner_no} yuklemesi geri alindi"
                + (" (LoadList'e bekliyor)" if ll else "")
            ),
            entity_tipi="stowage_slot", entity_id=slot.id,
            kullanici=current_user.kullanici_adi, seviye="info",
        )
        db.commit()
    except Exception:
        pass

    return {
        "slot_id": slot.id,
        "slot_kodu": slot.slot_kodu,
        "konteyner_no": konteyner_no,
        "load_list_id": ll.id if ll else None,
        "durum": slot.durum,
    }


@router.post("/stowage-plans/{plan_id}/teyit-iptal")
def teyit_iptal_stowage_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Teyit'i geri al (yanlis teyit edildiyse)."""
    plan = db.query(StowagePlan).filter(StowagePlan.id == plan_id).first()
    if not plan:
        raise HTTPException(404, "Stowage plan bulunamadi")
    plan.teyit_edildi = False
    plan.teyit_at = None
    plan.teyit_kullanici = None
    db.commit()
    return {"plan_id": plan_id, "teyit_edildi": False}


@router.post("/stowage-slots/swap")
def swap_slots(
    payload: SlotSwapRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Iki slot'un konteyner bilgilerini takas et (drag-drop).

    Slot'larin lokasyon (bay/row/tier) bilgileri DEGISMEZ — sadece konteyner
    + ozellikleri swap edilir. Iki slot da AYNI plan'da olmalidir.

    Use case:
      - Outbound plan'da operator yard'dan yeni konteyneri bos slota tasir
        (source = mevcut konteyner, target = bos slot — sonra source'u empty)
      - Bay icinde restow: iki dolu slot arasi takas
    """
    if payload.source_slot_id == payload.target_slot_id:
        raise HTTPException(400, "Ayni slot")

    source = db.query(StowageSlot).filter(StowageSlot.id == payload.source_slot_id).first()
    target = db.query(StowageSlot).filter(StowageSlot.id == payload.target_slot_id).first()
    if not source or not target:
        raise HTTPException(404, "Slot bulunamadi")
    if source.stowage_plan_id != target.stowage_plan_id:
        raise HTTPException(400, "Slot'lar farkli plan'larda")

    # Ozellikleri takas et — slot konumu (bay/row/tier/slot_kodu/deck_ustu) sabit kalir
    swap_fields = [
        "konteyner_no", "container_id", "iso_tip", "boy_ft", "operator_kod",
        "pol", "pod", "weight_kg",
        "is_full", "is_dg", "is_reefer", "is_oog", "imdg_class", "un_no",
        "durum", "yon", "ftx_notlar",
    ]
    snap_source = {f: getattr(source, f) for f in swap_fields}
    snap_target = {f: getattr(target, f) for f in swap_fields}
    for f in swap_fields:
        setattr(source, f, snap_target[f])
        setattr(target, f, snap_source[f])

    db.commit()
    db.refresh(source)
    db.refresh(target)
    return {
        "source": _serialize_slot(source),
        "target": _serialize_slot(target),
    }


@router.patch("/stowage-slots/{slot_id}")
def patch_slot(
    slot_id: int,
    payload: SlotPatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Slot durumunu/yonunu guncelle (operator manuel)."""
    s = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not s:
        raise HTTPException(404, "Slot bulunamadi")

    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Guncellenecek alan yok")

    # Otomatik timestamp damga
    if data.get("durum") == "discharged" and not s.discharged_at:
        s.discharged_at = now_utc()
    if data.get("durum") in ("loaded", "onboard_outbound") and not s.loaded_at:
        s.loaded_at = now_utc()

    for k, v in data.items():
        setattr(s, k, v)

    db.commit()
    db.refresh(s)
    return _serialize_slot(s)
