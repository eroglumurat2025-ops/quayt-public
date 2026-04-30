"""
Quayt - Anchor Zone Yonetimi (admin)

Demir alani polygon kayitlari — AIS tracker bu alanlari kullanip gemiyi
'anchor' zone'una geldiginde event uretir.

Sadece admin yaratir/duzenler.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import require_admin
from app.models import AnchorZone, User


router = APIRouter(prefix="/api/admin/anchor-zones", tags=["admin-anchor-zones"])


class AnchorZoneBase(BaseModel):
    kod: str = Field(..., min_length=2, max_length=50)
    ad: str = Field(..., min_length=2, max_length=150)
    aciklama: Optional[str] = Field(None, max_length=500)
    port_code: Optional[str] = Field(None, max_length=30)
    polygon: List[List[float]] = Field(..., min_length=3,
        description="List of [lat, lon] pairs, min 3 points")
    zone_tipi: str = Field("demir", pattern="^(demir|beklemede|pilot)$")
    aktif: bool = True


class AnchorZoneCreate(AnchorZoneBase):
    pass


class AnchorZoneUpdate(BaseModel):
    kod: Optional[str] = None
    ad: Optional[str] = None
    aciklama: Optional[str] = None
    port_code: Optional[str] = None
    polygon: Optional[List[List[float]]] = None
    zone_tipi: Optional[str] = Field(None, pattern="^(demir|beklemede|pilot)$")
    aktif: Optional[bool] = None


class AnchorZoneOut(AnchorZoneBase):
    id: int
    bbox_min_lat: Optional[float] = None
    bbox_max_lat: Optional[float] = None
    bbox_min_lon: Optional[float] = None
    bbox_max_lon: Optional[float] = None


def _to_dict(z: AnchorZone) -> dict:
    return {
        "id": z.id,
        "kod": z.kod,
        "ad": z.ad,
        "aciklama": z.aciklama,
        "port_code": z.port_code,
        "polygon": z.polygon,
        "zone_tipi": z.zone_tipi,
        "aktif": z.aktif,
        "bbox_min_lat": z.bbox_min_lat,
        "bbox_max_lat": z.bbox_max_lat,
        "bbox_min_lon": z.bbox_min_lon,
        "bbox_max_lon": z.bbox_max_lon,
    }


@router.get("")
def list_zones(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    zones = db.query(AnchorZone).order_by(AnchorZone.kod).all()
    return [_to_dict(z) for z in zones]


@router.post("", status_code=201)
def create_zone(
    payload: AnchorZoneCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    # Polygon validation
    if any(len(p) != 2 for p in payload.polygon):
        raise HTTPException(400, "Her polygon noktasi [lat, lon] olmali")
    if any(not (-90 <= p[0] <= 90 and -180 <= p[1] <= 180) for p in payload.polygon):
        raise HTTPException(400, "Lat -90..90, lon -180..180 araliginda olmali")

    existing = db.query(AnchorZone).filter(AnchorZone.kod == payload.kod).first()
    if existing:
        raise HTTPException(409, f"Bu kod zaten kullanimda: {payload.kod}")

    zone = AnchorZone(
        kod=payload.kod,
        ad=payload.ad,
        aciklama=payload.aciklama,
        port_code=payload.port_code,
        polygon=payload.polygon,
        zone_tipi=payload.zone_tipi,
        aktif=payload.aktif,
    )
    zone.compute_bbox()
    db.add(zone)
    db.commit()
    db.refresh(zone)
    return _to_dict(zone)


@router.patch("/{zone_id}")
def update_zone(
    zone_id: int,
    payload: AnchorZoneUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    zone = db.query(AnchorZone).filter(AnchorZone.id == zone_id).first()
    if not zone:
        raise HTTPException(404, "Zone bulunamadi")

    if payload.kod is not None:
        zone.kod = payload.kod
    if payload.ad is not None:
        zone.ad = payload.ad
    if payload.aciklama is not None:
        zone.aciklama = payload.aciklama
    if payload.port_code is not None:
        zone.port_code = payload.port_code
    if payload.zone_tipi is not None:
        zone.zone_tipi = payload.zone_tipi
    if payload.aktif is not None:
        zone.aktif = payload.aktif
    if payload.polygon is not None:
        if any(len(p) != 2 for p in payload.polygon):
            raise HTTPException(400, "Her polygon noktasi [lat, lon] olmali")
        zone.polygon = payload.polygon
        zone.compute_bbox()

    db.commit()
    db.refresh(zone)
    return _to_dict(zone)


@router.delete("/{zone_id}", status_code=204)
def delete_zone(
    zone_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    zone = db.query(AnchorZone).filter(AnchorZone.id == zone_id).first()
    if not zone:
        raise HTTPException(404, "Zone bulunamadi")
    db.delete(zone)
    db.commit()
    return None
