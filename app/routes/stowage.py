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
from app.auth import require_admin
from app.models import (
    BaplieFile, StowagePlan, StowageSlot, ContainerMove,
    VesselCall, Vessel, User,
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


class SlotPatch(BaseModel):
    durum: Optional[str] = Field(None, pattern="^(empty|onboard_inbound|discharged|loaded|onboard_outbound|restow_planned)$")
    yon: Optional[str] = Field(None, pattern="^(discharge|load|restow|transit)$")
    konteyner_no: Optional[str] = Field(None, max_length=20)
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
    yon: str = Query("inbound", pattern="^(inbound|outbound|coarri|movins)$"),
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
        parse_log="\n".join(parsed.uyarilar) if parsed.uyarilar else parsed.hata,
        konteyner_sayisi=len(parsed.konteynerler),
        ham_metin=text if len(text) < 1_000_000 else None,
        yukleyen_user_id=current_user.id,
    )
    db.add(bfile)
    db.flush()

    plan_id: Optional[int] = None

    if parsed.konteynerler:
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

        # Slot'lari yarat
        for c in parsed.konteynerler:
            if not c.slot_kodu or c.bay is None:
                continue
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
    )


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


@router.get("/vessel-calls/{call_id}/stowage")
def get_vessel_call_stowage(
    call_id: int,
    yon: str = Query("inbound", pattern="^(inbound|outbound|current)$"),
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

    # Bay'a gore grupla
    bays: dict = {}
    summary = {
        "toplam": len(slots),
        "dolu": 0,
        "bos": 0,
        "dg": 0,
        "reefer": 0,
        "oog": 0,
        "discharge": 0,
        "load": 0,
    }
    for s in slots:
        bay_key = str(s.bay).zfill(3)
        if bay_key not in bays:
            bays[bay_key] = []
        bays[bay_key].append(_serialize_slot(s))
        if s.konteyner_no:
            summary["dolu"] += 1
        else:
            summary["bos"] += 1
        if s.is_dg:
            summary["dg"] += 1
        if s.is_reefer:
            summary["reefer"] += 1
        if s.is_oog:
            summary["oog"] += 1
        if s.yon == "discharge":
            summary["discharge"] += 1
        elif s.yon == "load":
            summary["load"] += 1

    return {
        "plan": {
            "id": plan.id,
            "vessel_call_id": plan.vessel_call_id,
            "yon": plan.yon,
            "surum": plan.surum,
            "kaynak_baplie_id": plan.kaynak_baplie_id,
            "aktif": plan.aktif,
            "created_at": plan.created_at.isoformat() if plan.created_at else None,
        },
        "bays": bays,
        "summary": summary,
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
