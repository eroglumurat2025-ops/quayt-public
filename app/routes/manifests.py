"""
Manifesto upload and management API.
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.models import Manifesto, BL, Container
from app.services.manifest_parser import parse_manifest_bytes, bytes_hash


router = APIRouter(prefix="/api/manifests", tags=["manifests"])


def _parse_tarih(tarih_str: str) -> Optional[datetime]:
    """Parse date string like '06/04/2026' to datetime."""
    if not tarih_str:
        return None
    for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d.%m.%Y'):
        try:
            return datetime.strptime(tarih_str, fmt).date()
        except ValueError:
            continue
    return None


@router.post("/upload", status_code=201)
async def upload_manifest(
    file: UploadFile = File(...),
    yukleyen: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """
    Upload and parse a manifest file.
    Performs SHA256 duplicate check.
    Creates Manifesto, BL, and Container rows.
    """
    contents = await file.read()
    file_hash = bytes_hash(contents)
    
    # Duplicate check
    existing = db.query(Manifesto).filter(Manifesto.dosya_hash == file_hash).first()
    if existing:
        raise HTTPException(
            400,
            f"Bu dosya daha onceden yuklenmis (ID: {existing.id}, {existing.dosya_adi})"
        )
    
    # Parse
    try:
        parsed = parse_manifest_bytes(contents, file.filename or '')
    except Exception as e:
        raise HTTPException(400, f"Parser hatasi: {str(e)}")
    
    # Create Manifesto record
    ext = (file.filename or '').split('.')[-1].lower()
    manifest = Manifesto(
        dosya_adi=file.filename or 'unknown',
        dosya_boyut=len(contents),
        dosya_hash=file_hash,
        dosya_format=ext or 'txt',
        parser_version='quayt-1.0',
        parsed_at=now_utc(),
        parse_status='success',
        manifesto_no=parsed.get('manifesto_no'),
        gemi_adi=parsed.get('gemi_adi'),
        sefer_no=parsed.get('sefer_no'),
        gemi_gelis=_parse_tarih(parsed.get('tarih', '')),
        acente=parsed.get('acente'),
        toplam_konteyner=parsed.get('konteyner_sayisi', 0),
        toplam_bl=parsed.get('bl_sayisi', 0),
        yukleyen=yukleyen or 'admin',
    )
    db.add(manifest)
    db.flush()
    
    # Create BL + Container records
    bl_count = 0
    cont_count = 0
    
    for bl_data in parsed.get('bl_list', []):
        bl = BL(
            manifesto_id=manifest.id,
            bl_no=bl_data.get('bl_no', 'UNKNOWN'),
            shipper=bl_data.get('shipper'),
            consignee=bl_data.get('consignee'),
            notify_party=bl_data.get('notify'),
            pol=parsed.get('pol'),
            pod=parsed.get('pod'),
            acente=parsed.get('acente'),
        )
        db.add(bl)
        db.flush()
        bl_count += 1
        
        for k_data in bl_data.get('konteynerler', []):
            container = Container(
                manifesto_id=manifest.id,
                bl_id=bl.id,
                konteyner_no=k_data.get('konteyner_no', ''),
                iso_kod=bl_data.get('boyut_kod'),
                tip=bl_data.get('tip', '20'),
                sinif=bl_data.get('sinif', 'gp'),
                durum='bos' if k_data.get('bos') else 'dolu',
                net_agirlik_kg=k_data.get('agirlik_kg'),
                muhur_no=k_data.get('muhur_no'),
                cargo_description=k_data.get('yuk_cinsi'),
                pol=parsed.get('pol'),
                pod=parsed.get('pod'),
            )
            db.add(container)
            cont_count += 1
    
    db.commit()
    db.refresh(manifest)
    
    return {
        "id": manifest.id,
        "dosya_adi": manifest.dosya_adi,
        "manifesto_no": manifest.manifesto_no,
        "gemi_adi": manifest.gemi_adi,
        "sefer_no": manifest.sefer_no,
        "acente": manifest.acente,
        "bl_sayisi": bl_count,
        "konteyner_sayisi": cont_count,
    }


@router.get("/")
def list_manifests(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """List all manifests."""
    manifests = db.query(Manifesto).order_by(
        desc(Manifesto.created_at)
    ).offset(skip).limit(limit).all()
    
    return [
        {
            "id": m.id,
            "dosya_adi": m.dosya_adi,
            "dosya_format": m.dosya_format,
            "dosya_boyut": m.dosya_boyut,
            "manifesto_no": m.manifesto_no,
            "gemi_adi": m.gemi_adi,
            "sefer_no": m.sefer_no,
            "gemi_gelis": m.gemi_gelis.isoformat() if m.gemi_gelis else None,
            "acente": m.acente,
            "toplam_konteyner": m.toplam_konteyner,
            "toplam_bl": m.toplam_bl,
            "parse_status": m.parse_status,
            "yukleyen": m.yukleyen,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in manifests
    ]


@router.get("/{manifest_id}")
def get_manifest(manifest_id: int, db: Session = Depends(get_db)):
    """Get detailed info for a manifest including BLs."""
    m = db.query(Manifesto).filter(Manifesto.id == manifest_id).first()
    if not m:
        raise HTTPException(404, "Manifesto bulunamadi")
    
    return {
        "id": m.id,
        "dosya_adi": m.dosya_adi,
        "dosya_format": m.dosya_format,
        "dosya_boyut": m.dosya_boyut,
        "dosya_hash": m.dosya_hash,
        "manifesto_no": m.manifesto_no,
        "gemi_adi": m.gemi_adi,
        "sefer_no": m.sefer_no,
        "gemi_gelis": m.gemi_gelis.isoformat() if m.gemi_gelis else None,
        "acente": m.acente,
        "toplam_konteyner": m.toplam_konteyner,
        "toplam_bl": m.toplam_bl,
        "parse_status": m.parse_status,
        "yukleyen": m.yukleyen,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "bls": [
            {
                "id": bl.id,
                "bl_no": bl.bl_no,
                "shipper": bl.shipper,
                "consignee": bl.consignee,
                "pol": bl.pol,
                "pod": bl.pod,
                "konteyner_sayisi": len(bl.containers),
            }
            for bl in m.bls
        ]
    }


@router.get("/{manifest_id}/containers")
def get_manifest_containers(manifest_id: int, db: Session = Depends(get_db)):
    """Get all containers in a manifest, with their BL number."""
    # Outer join so containers without a BL still appear (defensive — should not happen)
    rows = (
        db.query(Container, BL.bl_no)
        .outerjoin(BL, Container.bl_id == BL.id)
        .filter(Container.manifesto_id == manifest_id)
        .all()
    )

    return [
        {
            "id": c.id,
            "bl_id": c.bl_id,
            "bl_no": bl_no,
            "konteyner_no": c.konteyner_no,
            "iso_kod": c.iso_kod,
            "tip": c.tip,
            "sinif": c.sinif,
            "durum": c.durum,
            "net_agirlik_kg": c.net_agirlik_kg,
            "muhur_no": c.muhur_no,
            "cargo_description": c.cargo_description,
            "pol": c.pol,
            "pod": c.pod,
        }
        for c, bl_no in rows
    ]


@router.delete("/{manifest_id}")
def delete_manifest(manifest_id: int, db: Session = Depends(get_db)):
    """Delete a manifest and all related BL/Container records (cascade)."""
    m = db.query(Manifesto).filter(Manifesto.id == manifest_id).first()
    if not m:
        raise HTTPException(404, "Manifesto bulunamadi")
    
    db.delete(m)
    db.commit()
    return {"ok": True, "deleted_id": manifest_id}