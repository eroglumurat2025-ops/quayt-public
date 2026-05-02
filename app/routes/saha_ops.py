"""
Quayt — Saha Operasyon API (mobil/el terminali)

Vinç operatöru tahliye/yükleme yaparken kullanir. UI mobile-first
(/vessel-calls/{id}/discharge ve /load).

Endpoint'ler ozellikle ozetli + hizli:
  GET  /api/saha/discharge/{call_id}/bays           bay listesi (pending count)
  GET  /api/saha/discharge/{call_id}/bays/{bay}     bay detayi (slot grid + pending)
  POST /api/saha/discharge/{call_id}/slot/{slot_id} discharge confirm + EIR
  GET  /api/saha/load/{call_id}/suggest             konteyner no'ya gore slot oner
  POST /api/saha/load/{call_id}/slot/{slot_id}      load confirm
"""

import hashlib
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func

from app.database import get_db
from app.auth import require_admin
from app.models import (
    VesselCall, StowagePlan, StowageSlot, ContainerMove,
    ContainerInterchange, User,
)
from app.utils.dt import now_utc
from app.services.event_stream import event_manager


router = APIRouter(prefix="/api/saha", tags=["saha-ops"])


# =====================================================
# Schemas
# =====================================================

class DischargeConfirm(BaseModel):
    konteyner_no: Optional[str] = Field(None, max_length=20)
    muhur_durumu: str = Field(..., pattern="^(saglam|bozuk|eksik|yok)$")
    muhur_no: Optional[str] = Field(None, max_length=40)
    hasar_var: bool = False
    hasar_aciklama: Optional[str] = None
    foto_path: Optional[str] = None  # multipart upload sonrasi path
    crane_assignment_id: Optional[int] = None
    notlar: Optional[str] = None


class LoadConfirm(BaseModel):
    konteyner_no: str = Field(..., max_length=20)
    crane_assignment_id: Optional[int] = None
    notlar: Optional[str] = None


# =====================================================
# Discharge endpoints
# =====================================================

@router.get("/discharge/{call_id}/bays")
def discharge_bay_list(
    call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tahliye edilecek bay'lerin listesi — operator panelinde ilk ekran.

    Bay'leri pending (henuz discharge edilmemis) konteyner sayisina gore
    siralar. Operator hangi bay'a baslayacagini gorur.
    """
    plan = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == "inbound",
            StowagePlan.aktif.is_(True),
        )
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        raise HTTPException(404, "Aktif inbound stowage plan yok")

    # Bay başına pending + discharged sayim
    rows = (
        db.query(
            StowageSlot.bay,
            sa_func.count(StowageSlot.id).label("toplam"),
            sa_func.sum(
                sa_func.cast(
                    (StowageSlot.durum == "discharged"), sa_func.Integer
                )
            ).label("bitti"),
        )
        .filter(
            StowageSlot.stowage_plan_id == plan.id,
            StowageSlot.konteyner_no.isnot(None),
        )
        .group_by(StowageSlot.bay)
        .order_by(StowageSlot.bay)
        .all()
    )

    return {
        "plan_id": plan.id,
        "plan_surum": plan.surum,
        "bays": [
            {
                "bay": r.bay,
                "toplam": int(r.toplam or 0),
                "bitti": int(r.bitti or 0),
                "kalan": int((r.toplam or 0) - (r.bitti or 0)),
            }
            for r in rows
        ],
    }


@router.get("/discharge/{call_id}/bays/{bay}")
def discharge_bay_detail(
    call_id: int,
    bay: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tek bir bay'deki slot detayi — bay grid render icin (compact, sadece
    konteynerli + pending).
    """
    plan = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == "inbound",
            StowagePlan.aktif.is_(True),
        )
        .first()
    )
    if not plan:
        raise HTTPException(404, "Aktif inbound stowage plan yok")

    slots = (
        db.query(StowageSlot)
        .filter(
            StowageSlot.stowage_plan_id == plan.id,
            StowageSlot.bay == bay,
        )
        .order_by(StowageSlot.tier.desc(), StowageSlot.row)
        .all()
    )

    return {
        "bay": bay,
        "plan_id": plan.id,
        "slots": [
            {
                "id": s.id,
                "slot_kodu": s.slot_kodu,
                "tier": s.tier,
                "row": s.row,
                "deck_ustu": s.deck_ustu,
                "konteyner_no": s.konteyner_no,
                "iso_tip": s.iso_tip,
                "boy_ft": s.boy_ft,
                "weight_kg": s.weight_kg,
                "pol": s.pol, "pod": s.pod,
                "is_dg": s.is_dg, "is_reefer": s.is_reefer, "is_oog": s.is_oog,
                "imdg_class": s.imdg_class, "un_no": s.un_no,
                "durum": s.durum,
            }
            for s in slots
        ],
    }


@router.post("/discharge/{call_id}/slot/{slot_id}")
async def discharge_confirm(
    call_id: int,
    slot_id: int,
    payload: DischargeConfirm,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tahliye onayla — ContainerMove + ContainerInterchange (EIR) kaydi.

    Operator vinç ile konteyneri indirir, ekrandan onaylar:
      - Konteyner no eslesti mi (BAPLIE'deki ile)
      - Muhur durumu (saglam/bozuk/eksik/yok) + numarasi
      - Hasar var mi + aciklama + foto
    """
    slot = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(404, "Slot bulunamadi")

    # Konteyner no uyari (kullanici override edebilir, ama isaretli kalir)
    konteyner_no = (payload.konteyner_no or slot.konteyner_no or "").upper().strip()
    if not konteyner_no:
        raise HTTPException(400, "Konteyner no gerekli")

    mismatch_warning = None
    is_mismatch = False
    expected_kn = None
    if slot.konteyner_no and konteyner_no != slot.konteyner_no.upper():
        is_mismatch = True
        expected_kn = slot.konteyner_no
        mismatch_warning = (
            f"BAPLIE'de '{slot.konteyner_no}' yazıyordu, operator '{konteyner_no}' girdi"
        )

    timestamp = now_utc()

    # 1) ContainerMove (mismatch'i kalici sakla — sefer raporunda kullanilir)
    move = ContainerMove(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        konteyner_no=konteyner_no,
        hareket="discharge",
        timestamp=timestamp,
        slot_kodu=slot.slot_kodu,
        stowage_slot_id=slot.id,
        crane_assignment_id=payload.crane_assignment_id,
        operator_user_id=current_user.id,
        notlar=payload.notlar,
        mismatch_baplie=is_mismatch,
        expected_konteyner_no=expected_kn,
    )
    db.add(move)

    # 2) Slot durum guncelle
    slot.durum = "discharged"
    slot.discharged_at = timestamp

    # 3) Crane KPI sayaci
    if payload.crane_assignment_id:
        from app.models import CraneAssignment
        ca = db.query(CraneAssignment).filter(CraneAssignment.id == payload.crane_assignment_id).first()
        if ca:
            ca.hareket_sayisi = (ca.hareket_sayisi or 0) + 1

    # 4) ContainerInterchange (EIR — Equipment Interchange Receipt)
    # gate_event_id NULL — kaynak='shipside' (gemi yaninda fiziksel kontrol)
    foto_paths = [payload.foto_path] if payload.foto_path else None
    eir = ContainerInterchange(
        tenant_id=current_user.tenant_id,
        gate_event_id=None,
        kaynak="shipside",
        vessel_call_id=call_id,
        konteyner_no=konteyner_no,
        muhur_var=(payload.muhur_durumu in ("saglam", "bozuk", "kirik")),
        muhur_no=payload.muhur_no,
        muhur_durumu=payload.muhur_durumu,
        on_hasarli=payload.hasar_var,
        on_aciklama=payload.hasar_aciklama if payload.hasar_var else None,
        # Detayli bolge isaretleri sonraki sprint — su an sadece on tarafa not
        genel_durum=(
            "A_temiz" if not payload.hasar_var
            else ("C_orta" if payload.muhur_durumu in ("bozuk", "kirik") else "B_hafif")
        ),
        foto_paths=foto_paths,
        notlar=payload.notlar,
        olusturan_kullanici=current_user.kullanici_adi,
    )
    db.add(eir)

    db.commit()
    db.refresh(move)

    # SSE broadcast — ilgili sefer'in operasyon stream'ine push
    try:
        await event_manager.publish(call_id, {
            "type": "move",
            "hareket": "discharge",
            "konteyner_no": konteyner_no,
            "slot_kodu": slot.slot_kodu,
            "stowage_slot_id": slot.id,
            "move_id": move.id,
            "mismatch_warning": mismatch_warning,
            "timestamp": timestamp.isoformat(),
        })
    except Exception:
        pass  # publish hatasi endpoint'i bozmasin

    return {
        "move_id": move.id,
        "slot_id": slot.id,
        "konteyner_no": konteyner_no,
        "durum": slot.durum,
        "discharged_at": slot.discharged_at.isoformat(),
        "mismatch_warning": mismatch_warning,
        "eir_id": eir.id,
    }


# =====================================================
# Load endpoints
# =====================================================

@router.get("/load/{call_id}/suggest")
def load_suggest_slot(
    call_id: int,
    konteyner_no: str = Query(..., max_length=20),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Yuklenecek konteyner icin uygun bos slot oner.

    Mantik:
      1. Outbound aktif plan'da ayni konteyner_no zaten yerlestirilmis mi?
         -> O slot'u dondur (idempotent)
      2. Yard'da bu konteyneri bul (POD bilgisi icin)
      3. Outbound plan'da bos + tonaj uyumlu + POD bazli slot oner
      4. Hicbir uygun yoksa first-fit bos slot
    """
    plan = (
        db.query(StowagePlan)
        .filter(
            StowagePlan.vessel_call_id == call_id,
            StowagePlan.yon == "outbound",
            StowagePlan.aktif.is_(True),
        )
        .order_by(StowagePlan.surum.desc())
        .first()
    )
    if not plan:
        raise HTTPException(
            404,
            "Outbound stowage plan yok — once 'Inbound'dan Outbound Klonla' yapin",
        )

    knu = konteyner_no.upper().strip()

    # 1) Zaten yerlestirilmis mi
    existing = (
        db.query(StowageSlot)
        .filter(
            StowageSlot.stowage_plan_id == plan.id,
            sa_func.upper(StowageSlot.konteyner_no) == knu,
        )
        .first()
    )
    if existing:
        return {
            "match_type": "already_placed",
            "slot": _slot_summary(existing),
            "message": f"{knu} zaten {existing.slot_kodu}'da yerlestirilmis",
        }

    # 2) Bos slot bul (konteyner_no=NULL)
    empty_slots = (
        db.query(StowageSlot)
        .filter(
            StowageSlot.stowage_plan_id == plan.id,
            StowageSlot.konteyner_no.is_(None),
        )
        .order_by(StowageSlot.bay, StowageSlot.tier, StowageSlot.row)
        .limit(20)
        .all()
    )

    if not empty_slots:
        return {
            "match_type": "no_slot",
            "slot": None,
            "message": "Outbound plan'da bos slot kalmadi — restow gerekli",
        }

    # First-fit (sonraki sprint: tonaj/POD/DG kurallarina gore optimize)
    suggest = empty_slots[0]
    return {
        "match_type": "suggest",
        "slot": _slot_summary(suggest),
        "alternatives": [_slot_summary(s) for s in empty_slots[1:6]],
        "message": f"Onerilen slot: {suggest.slot_kodu} (Bay {suggest.bay} / Row {suggest.row} / Tier {suggest.tier})",
    }


def _slot_summary(s: StowageSlot) -> dict:
    return {
        "id": s.id,
        "slot_kodu": s.slot_kodu,
        "bay": s.bay, "row": s.row, "tier": s.tier,
        "deck_ustu": s.deck_ustu,
        "konteyner_no": s.konteyner_no,
        "iso_tip": s.iso_tip,
        "boy_ft": s.boy_ft,
        "weight_kg": s.weight_kg,
        "pol": s.pol, "pod": s.pod,
        "durum": s.durum, "yon": s.yon,
    }


@router.post("/load/{call_id}/slot/{slot_id}")
async def load_confirm(
    call_id: int,
    slot_id: int,
    payload: LoadConfirm,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Yukleme onayla — slot'u doldur + ContainerMove (load) kaydet."""
    slot = db.query(StowageSlot).filter(StowageSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(404, "Slot bulunamadi")

    knu = payload.konteyner_no.upper().strip()
    if not knu:
        raise HTTPException(400, "Konteyner no zorunlu")

    timestamp = now_utc()

    # Slot'u guncelle (mevcut bos slot ya da overwrite)
    slot.konteyner_no = knu
    slot.durum = "loaded"
    slot.yon = "load"
    slot.loaded_at = timestamp
    slot.is_full = True

    move = ContainerMove(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        konteyner_no=knu,
        hareket="load",
        timestamp=timestamp,
        slot_kodu=slot.slot_kodu,
        stowage_slot_id=slot.id,
        crane_assignment_id=payload.crane_assignment_id,
        operator_user_id=current_user.id,
        notlar=payload.notlar,
    )
    db.add(move)

    if payload.crane_assignment_id:
        from app.models import CraneAssignment
        ca = db.query(CraneAssignment).filter(CraneAssignment.id == payload.crane_assignment_id).first()
        if ca:
            ca.hareket_sayisi = (ca.hareket_sayisi or 0) + 1

    db.commit()
    db.refresh(move)

    try:
        await event_manager.publish(call_id, {
            "type": "move",
            "hareket": "load",
            "konteyner_no": knu,
            "slot_kodu": slot.slot_kodu,
            "stowage_slot_id": slot.id,
            "move_id": move.id,
            "timestamp": timestamp.isoformat(),
        })
    except Exception:
        pass

    return {
        "move_id": move.id,
        "slot_id": slot.id,
        "slot_kodu": slot.slot_kodu,
        "konteyner_no": knu,
        "durum": slot.durum,
        "loaded_at": timestamp.isoformat(),
    }


# =====================================================
# Foto upload (saha hasar fotograflari icin)
# =====================================================

# Upload dizini — production'da volume mount edilebilir.
# Default /tmp (CI ve geliştirme için izin sorunu cikarmaz).
# Production ortamında UPLOAD_DIR env var ile /var/lib/quayt/uploads vb. set edilir.
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "/tmp/quayt_uploads"))


def _ensure_upload_dir(target_dir: Path) -> None:
    """Klasoru lazy yarat — module load aninda izin sorunu olmasin."""
    target_dir.mkdir(parents=True, exist_ok=True)

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
MAX_PHOTO_SIZE = 10 * 1024 * 1024  # 10 MB


@router.get("/foto/{path:path}")
def get_foto(
    path: str,
    current_user: User = Depends(require_admin),
):
    """Saha foto serve — auth + path traversal koruma + tenant izolasyon.

    Path format: tenant_X/YYYYMM/DD/filename.ext
    Tenant kontrol: kullanicinin tenant_id'si yola yansir, baska tenant
    fotosuna erisilemez.
    """
    from fastapi.responses import FileResponse

    # Path traversal koruma
    if ".." in path or path.startswith("/") or "\\" in path:
        raise HTTPException(400, "Gecersiz path")

    target = (UPLOAD_DIR / path).resolve()
    upload_root = UPLOAD_DIR.resolve()
    # Resolved path UPLOAD_DIR icinde mi?
    try:
        target.relative_to(upload_root)
    except ValueError:
        raise HTTPException(400, "Path UPLOAD_DIR disinda")

    # Tenant izolasyonu — admin disi roller icin (admin tum tenant'lara bakabilir
    # senaryosu disi tutuldu, simdilik herkes sadece kendi tenant'ina)
    expected_prefix = f"tenant_{current_user.tenant_id}/"
    if not path.startswith(expected_prefix):
        raise HTTPException(403, "Bu foto baska bir tenant'a ait")

    if not target.exists() or not target.is_file():
        raise HTTPException(404, "Foto bulunamadi")

    # Content-type guess by extension
    ext = target.suffix.lower()
    media_type = {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".webp": "image/webp",
        ".heic": "image/heic", ".gif": "image/gif",
    }.get(ext, "application/octet-stream")

    return FileResponse(target, media_type=media_type)


@router.post("/upload-foto")
async def upload_foto(
    file: UploadFile = File(...),
    current_user: User = Depends(require_admin),
):
    """Saha hasar fotografi upload — multipart/form-data.

    Donen path EIR/ContainerMove notlarina referans olarak kaydedilir.
    Production'da bu dosyalar volume'a yazilir; backup ve retention politikasi
    DevOps tarafindan yonetilir.
    """
    if not file.filename:
        raise HTTPException(400, "Dosya adi yok")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(400, f"Format desteklenmiyor: {ext}. Izinli: {ALLOWED_IMAGE_EXTS}")

    # Boyut kontrolu (stream okumak yerine seek)
    content = await file.read()
    if len(content) > MAX_PHOTO_SIZE:
        raise HTTPException(413, f"Foto cok buyuk ({len(content)} byte). Max: {MAX_PHOTO_SIZE // (1024*1024)} MB")

    # Tenant + tarih bazli klasor (lazy mkdir)
    today = datetime.utcnow().strftime("%Y%m/%d")
    target_dir = UPLOAD_DIR / f"tenant_{current_user.tenant_id}" / today
    try:
        _ensure_upload_dir(target_dir)
    except PermissionError as e:
        raise HTTPException(500, f"Upload dizini yazilamiyor ({UPLOAD_DIR}): {e}")

    # Hash ile unique isim (duplicate de coexist edebilir)
    file_hash = hashlib.sha256(content).hexdigest()[:16]
    final_name = f"{uuid.uuid4().hex[:8]}_{file_hash}{ext}"
    target_path = target_dir / final_name

    target_path.write_bytes(content)

    # Frontend'e relative path (DB'ye kaydedilecek)
    rel_path = str(target_path.relative_to(UPLOAD_DIR))
    return {
        "path": rel_path,
        "size": len(content),
        "filename": file.filename,
    }
