"""
Quayt - Demir Alani (Anchor Zone) Modeli

Gercek demir alani polygon olarak saklanir (lat/lon noktalari listesi).
AIS pozisyon takibinde gemi bu polygon'un icine girdiginde 'ANCHOR'
zone transition kaydedilir, acenteye bildirim gider.

Polygon format:
    [[lat1, lon1], [lat2, lon2], [lat3, lon3], ...]
    Minimum 3 nokta (ucgen). Kapali polygon — son nokta otomatik
    ilkine baglanir.

Birden fazla zone tanimlanabilir (orn: PORT_TANGER_OUTER,
PORT_TANGER_INNER) — her gemi cesidi farkli alanda demirleyebilir.

Liman secimi: port_code (PORT_COORDS sozlugundeki kod, orn 'TANGER_MED').
Bos olabilir — global bir alan tanimlamak icin.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Integer, String, Boolean, DateTime, ForeignKey, JSON, Index, Float,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.dt import now_utc


class AnchorZone(Base):
    """
    Demir alani polygon kaydi — coğrafi alan tanimi.

    AIS pozisyon listener'i her pozisyon guncellemesinde gemi'nin bu
    alana girip girmedigini kontrol eder. Girise = ENTER event,
    cikis = EXIT event uretilir, abone'lere bildirim gider.
    """
    __tablename__ = "anchor_zones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Tanimlama
    kod: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    ad: Mapped[str] = mapped_column(String(150), nullable=False)
    aciklama: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Liman bagi (opsiyonel) — PORT_COORDS sozlugundeki kod (orn TANGER_MED)
    port_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)

    # Polygon: List[[lat, lon], ...] — minimum 3 nokta
    polygon: Mapped[list] = mapped_column(JSON, nullable=False)

    # Hizli kontrol icin polygon'un bounding box'i (lazy update — polygon
    # degisirse trigger ile guncellenebilir; ilk surumde hesaplanmaz).
    bbox_min_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bbox_max_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bbox_min_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bbox_max_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Zone tipi (acenteye gonderilen mesajda kullanilir)
    # 'demir' (anchor)  | 'beklemede' (wait area) | 'pilot' (pilot zone)
    zone_tipi: Mapped[str] = mapped_column(
        String(20), default="demir", nullable=False, index=True,
    )

    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc, nullable=False,
    )

    __table_args__ = (
        Index("ix_anchor_zones_aktif_port", "aktif", "port_code"),
    )

    def compute_bbox(self) -> None:
        """Polygon noktalarindan bounding box hesapla."""
        if not self.polygon or len(self.polygon) < 3:
            return
        lats = [p[0] for p in self.polygon]
        lons = [p[1] for p in self.polygon]
        self.bbox_min_lat = min(lats)
        self.bbox_max_lat = max(lats)
        self.bbox_min_lon = min(lons)
        self.bbox_max_lon = max(lons)

    def __repr__(self):
        return f"<AnchorZone {self.kod} {self.zone_tipi} port={self.port_code}>"


def point_in_polygon(lat: float, lon: float, polygon: list) -> bool:
    """
    Ray casting algoritmasi — point-in-polygon kontrolu.
    polygon: List[[lat, lon], ...]
    Kosegen kenara isabet etmedikce dogrudur (polygon kapali kabul edilir).
    """
    if not polygon or len(polygon) < 3:
        return False

    n = len(polygon)
    inside = False
    j = n - 1
    for i in range(n):
        lat_i, lon_i = polygon[i][0], polygon[i][1]
        lat_j, lon_j = polygon[j][0], polygon[j][1]
        if ((lon_i > lon) != (lon_j > lon)) and (
            lat < (lat_j - lat_i) * (lon - lon_i) / (lon_j - lon_i + 1e-12) + lat_i
        ):
            inside = not inside
        j = i
    return inside


def point_in_bbox(lat: float, lon: float, zone: AnchorZone) -> bool:
    """Hizli on-filter — bbox icinde mi? Polygon kontrolu pahali."""
    if zone.bbox_min_lat is None:
        return True  # bbox hesaplanmamissa skip et
    return (
        zone.bbox_min_lat <= lat <= zone.bbox_max_lat
        and zone.bbox_min_lon <= lon <= zone.bbox_max_lon
    )
