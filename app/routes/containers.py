"""
Container and BL management API.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from app.database import get_db
from app.models import Container, BL, Manifesto


router = APIRouter(prefix="/api/containers", tags=["containers"])


@router.get("/")
def list_containers(
    q: Optional[str] = Query(None, description="Search in container no, BL no, muhur"),
    tip: Optional[str] = Query(None, description="Container size: 20, 40, 45"),
    sinif: Optional[str] = Query(None, description="Container class: gp, hc, rf, etc"),
    durum: Optional[str] = Query(None, description="Status: dolu, bos"),
    manifesto_id: Optional[int] = None,
    bl_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    """Search and filter containers across all manifests."""
    query = db.query(Container)
    
    if q:
        query = query.outerjoin(BL).filter(
            or_(
                Container.konteyner_no.ilike(f"%{q}%"),
                Container.muhur_no.ilike(f"%{q}%"),
                BL.bl_no.ilike(f"%{q}%"),
            )
        )
    
    if tip:
        query = query.filter(Container.tip == tip)
    if sinif:
        query = query.filter(Container.sinif == sinif)
    if durum:
        query = query.filter(Container.durum == durum)
    if manifesto_id:
        query = query.filter(Container.manifesto_id == manifesto_id)
    if bl_id:
        query = query.filter(Container.bl_id == bl_id)
    
    total = query.count()
    containers = query.order_by(desc(Container.created_at)).offset(skip).limit(limit).all()
    
    result = []
    for c in containers:
        bl_info = None
        if c.bl:
            bl_info = {
                "id": c.bl.id,
                "bl_no": c.bl.bl_no,
                "shipper": c.bl.shipper,
                "consignee": c.bl.consignee,
            }
        
        manifest_info = None
        if c.manifesto:
            manifest_info = {
                "id": c.manifesto.id,
                "manifesto_no": c.manifesto.manifesto_no,
                "gemi_adi": c.manifesto.gemi_adi,
                "sefer_no": c.manifesto.sefer_no,
            }
        
        result.append({
            "id": c.id,
            "konteyner_no": c.konteyner_no,
            "iso_kod": c.iso_kod,
            "tip": c.tip,
            "sinif": c.sinif,
            "durum": c.durum,
            "rejim": c.rejim,
            "net_agirlik_kg": c.net_agirlik_kg,
            "muhur_no": c.muhur_no,
            "cargo_description": c.cargo_description,
            "pol": c.pol,
            "pod": c.pod,
            "bl": bl_info,
            "manifesto": manifest_info,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        })
    
    return {"total": total, "containers": result}


@router.get("/lookup")
def lookup_container(
    konteyner_no: str = Query(..., min_length=4, description="Container number to look up"),
    db: Session = Depends(get_db),
):
    """
    Auto-fill helper: find the most recent manifest entry for a container.
    Used by Yeni Hesap / Service Ekle to pre-populate tip/sinif/durum/bl_no.

    Returns the most recently created Container record matching konteyner_no.
    Why "most recent": a container can appear in multiple manifests over time
    (different voyages); for hesap creation the latest entry is almost
    always the relevant one. If this turns out to be wrong, callers can
    pass an explicit manifesto_id to /api/containers/?manifesto_id=...
    """
    konteyner_no = konteyner_no.strip().upper()
    if not konteyner_no:
        raise HTTPException(400, "Konteyner no bos olamaz")

    c = (
        db.query(Container)
        .filter(Container.konteyner_no == konteyner_no)
        .order_by(desc(Container.created_at))
        .first()
    )
    if not c:
        raise HTTPException(404, f"'{konteyner_no}' hicbir manifestoda bulunamadi")

    return {
        "konteyner_no": c.konteyner_no,
        "iso_kod": c.iso_kod,
        "tip": c.tip,
        "sinif": c.sinif,
        "durum": c.durum,
        "muhur_no": c.muhur_no,
        "net_agirlik_kg": c.net_agirlik_kg,
        "bl": {
            "id": c.bl.id,
            "bl_no": c.bl.bl_no,
        } if c.bl else None,
        "manifesto": {
            "id": c.manifesto.id,
            "manifesto_no": c.manifesto.manifesto_no,
            "gemi_adi": c.manifesto.gemi_adi,
            "sefer_no": c.manifesto.sefer_no,
        } if c.manifesto else None,
    }


@router.get("/{container_id}")
def get_container(container_id: int, db: Session = Depends(get_db)):
    """Get container details with full BL and manifest info."""
    c = db.query(Container).filter(Container.id == container_id).first()
    if not c:
        raise HTTPException(404, "Konteyner bulunamadi")
    
    return {
        "id": c.id,
        "konteyner_no": c.konteyner_no,
        "iso_kod": c.iso_kod,
        "tip": c.tip,
        "sinif": c.sinif,
        "durum": c.durum,
        "rejim": c.rejim,
        "net_agirlik_kg": c.net_agirlik_kg,
        "darak_agirlik_kg": c.darak_agirlik_kg,
        "mhlo_kg": c.mhlo_kg,
        "muhur_no": c.muhur_no,
        "muhur2_no": c.muhur2_no,
        "cargo_description": c.cargo_description,
        "imco_class": c.imco_class,
        "un_no": c.un_no,
        "pol": c.pol,
        "pod": c.pod,
        "aciklama": c.aciklama,
        "bl": {
            "id": c.bl.id,
            "bl_no": c.bl.bl_no,
            "shipper": c.bl.shipper,
            "consignee": c.bl.consignee,
            "notify_party": c.bl.notify_party,
            "pol": c.bl.pol,
            "pod": c.bl.pod,
            "acente": c.bl.acente,
        } if c.bl else None,
        "manifesto": {
            "id": c.manifesto.id,
            "manifesto_no": c.manifesto.manifesto_no,
            "gemi_adi": c.manifesto.gemi_adi,
            "sefer_no": c.manifesto.sefer_no,
            "acente": c.manifesto.acente,
            "dosya_adi": c.manifesto.dosya_adi,
        } if c.manifesto else None,
        "events_count": len(c.events) if c.events else 0,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }