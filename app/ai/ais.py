"""
Quayt - AIS Adapter (Faz 3)

Gemi pozisyon verisi:
  - mock: deterministic random pozisyon (IMO bazlı)
  - aisstream: aisstream.io WebSocket (gerçek zamanlı, ücretsiz)
  - marinetraffic: MarineTraffic REST API (ücretli)

Production setup:
  AIS_PROVIDER=aisstream
  AIS_API_KEY=your_key

VesselPosition tablosu zaten var; bu adapter pozisyon güncellemesi yazar.
"""

import math
import random
from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from app.ai.config import AIS_PROVIDER, AIS_API_KEY


# Türkiye limanları yakın koordinatlar (mock için referans)
PORT_COORDS = {
    "ALSANCAK": (38.4416, 27.1500),
    "AMBARLI": (40.9667, 28.6833),
    "MERSIN": (36.7833, 34.6167),
    "TEKIRDAG": (40.9783, 27.5111),
    "GEMLIK": (40.4319, 29.1500),
    "ALIAGA": (38.7986, 26.9678),
    "DERINCE": (40.7547, 29.8214),
}


class AISPosition:
    """Tek bir gemi pozisyonu — JSON serializable."""
    def __init__(
        self,
        imo: int,
        lat: float,
        lon: float,
        sog: float = 0,    # speed over ground (knots)
        cog: float = 0,    # course over ground (degrees)
        heading: Optional[float] = None,
        timestamp: Optional[datetime] = None,
        nav_status: Optional[str] = None,
        mmsi: Optional[int] = None,
        name: Optional[str] = None,
        destination: Optional[str] = None,
    ):
        self.imo = imo
        self.lat = lat
        self.lon = lon
        self.sog = sog
        self.cog = cog
        self.heading = heading
        self.timestamp = timestamp or now_utc()
        self.nav_status = nav_status
        self.mmsi = mmsi
        self.name = name
        self.destination = destination

    def to_dict(self) -> dict:
        return {
            "imo": self.imo, "mmsi": self.mmsi, "name": self.name,
            "lat": self.lat, "lon": self.lon,
            "sog": self.sog, "cog": self.cog, "heading": self.heading,
            "timestamp": self.timestamp.isoformat(),
            "nav_status": self.nav_status, "destination": self.destination,
        }


def _mock_position(imo: int, name: Optional[str] = None) -> AISPosition:
    """IMO bazlı deterministic mock pozisyon (Türkiye yakını)."""
    rng = random.Random(imo + int(now_utc().timestamp()) // 60)
    # Türkiye Akdeniz/Ege civarı
    base_lat = 37 + rng.uniform(0, 5)
    base_lon = 26 + rng.uniform(0, 10)
    return AISPosition(
        imo=imo,
        mmsi=200000000 + (imo % 1000000),
        name=name,
        lat=round(base_lat, 5),
        lon=round(base_lon, 5),
        sog=round(rng.uniform(0, 18), 1),
        cog=round(rng.uniform(0, 359), 1),
        heading=round(rng.uniform(0, 359), 1),
        nav_status=rng.choice(["under_way", "moored", "at_anchor"]),
        destination=rng.choice(list(PORT_COORDS.keys())),
    )


def get_position(imo: int, name: Optional[str] = None) -> AISPosition:
    """Tek gemi için son pozisyonu döner. Provider'a göre dispatch."""
    if AIS_PROVIDER == "mock":
        return _mock_position(imo, name)

    if AIS_PROVIDER == "marinetraffic":
        # Real implementation iskeleti — production'da httpx ile
        # GET https://services.marinetraffic.com/api/exportvessel/v:5/{key}/imo:{imo}/...
        try:
            import httpx
            url = f"https://services.marinetraffic.com/api/exportvessel/v:5/{AIS_API_KEY}"
            params = {"imo": imo, "protocol": "jsono"}
            r = httpx.get(url, params=params, timeout=10)
            data = r.json()
            if isinstance(data, list) and data:
                d = data[0]
                return AISPosition(
                    imo=imo,
                    mmsi=int(d.get("MMSI", 0)) or None,
                    lat=float(d["LAT"]), lon=float(d["LON"]),
                    sog=float(d.get("SPEED", 0)) / 10.0,
                    cog=float(d.get("COURSE", 0)),
                    heading=float(d.get("HEADING", 0)),
                    nav_status=d.get("STATUS"),
                    destination=d.get("DESTINATION"),
                )
        except Exception as e:
            # Fallback to mock
            pos = _mock_position(imo, name)
            pos.nav_status = f"fallback_mock ({e})"
            return pos

    # aisstream: WebSocket-based, sürekli akış. Sync API'de doğrudan kullanılmaz —
    # bu adapter cache'ten okur. Cache yoksa mock döner.
    if AIS_PROVIDER == "aisstream":
        # Production'da: AIS Listener task event_logs/positions tablosuna yazar,
        # bu fonksiyon DB'den son kaydı okur. Şimdilik mock fallback.
        return _mock_position(imo, name)

    return _mock_position(imo, name)


def calculate_eta(
    pos: AISPosition,
    dest_lat: float,
    dest_lon: float,
) -> tuple[float, datetime]:
    """
    Pozisyon ve hızdan ETA hesaplar.
    Returns: (mesafe_km, beklenen_varis_tarihi)
    """
    # Haversine mesafe
    R = 6371.0  # km
    lat1, lon1 = math.radians(pos.lat), math.radians(pos.lon)
    lat2, lon2 = math.radians(dest_lat), math.radians(dest_lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    distance_km = R * c

    # Knots -> km/h: 1 knot = 1.852 km/h
    speed_kmh = max(pos.sog * 1.852, 1.0)  # Min 1 km/h to avoid div0
    hours = distance_km / speed_kmh

    eta = pos.timestamp.replace(microsecond=0)
    from datetime import timedelta
    eta = pos.timestamp + timedelta(hours=hours)
    return round(distance_km, 1), eta


def get_port_coords(port_name: str) -> Optional[tuple[float, float]]:
    return PORT_COORDS.get(port_name.upper())
