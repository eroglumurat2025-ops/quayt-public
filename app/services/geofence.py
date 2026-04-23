"""
Quayt - Geofence Service
Calculates distances and detects when vessels enter port perimeter.

Quayt's signature feature: Automatic alerts when vessels approach the port.
"""

import logging
import math
from typing import Optional

from app.config import settings

logger = logging.getLogger("quayt.geofence")


# Earth radius in various units
EARTH_RADIUS_KM = 6371.0
EARTH_RADIUS_NM = 3440.065  # nautical miles


def haversine_distance_nm(
    lat1: float, lon1: float,
    lat2: float, lon2: float,
) -> float:
    """
    Calculates great-circle distance between two points in nautical miles.
    Uses the Haversine formula.
    """
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)

    a = (math.sin(dlat / 2) ** 2 +
         math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2)
    c = 2 * math.asin(math.sqrt(a))

    return EARTH_RADIUS_NM * c


def estimate_arrival_minutes(distance_nm: float, speed_knots: float) -> Optional[int]:
    """Estimates arrival time in minutes based on distance and speed."""
    if speed_knots < 0.5:  # vessel is nearly stationary
        return None
    hours = distance_nm / speed_knots
    return int(hours * 60)


class GeofenceMonitor:
    """
    Monitors vessels against port geofence perimeter.
    Triggers alerts at multiple distance thresholds:
    - 500 NM: Long-range awareness
    - 100 NM: Medium-range alert
    - 12 NM:  Port perimeter (main alert)
    - 2 NM:   Near-arrival (VTS notification)
    - 0.5 NM: Approaching berth
    """

    # Alert thresholds in nautical miles
    THRESHOLD_FAR = 500.0
    THRESHOLD_MID = 100.0
    THRESHOLD_PERIMETER = 12.0  # main Quayt trigger
    THRESHOLD_NEAR = 2.0
    THRESHOLD_BERTHING = 0.5

    def __init__(
        self,
        port_lat: float = None,
        port_lng: float = None,
        port_name: str = None,
    ):
        self.port_lat = port_lat or settings.DEFAULT_PORT_LAT
        self.port_lng = port_lng or settings.DEFAULT_PORT_LNG
        self.port_name = port_name or settings.DEFAULT_PORT_NAME

        # Tracks which threshold each vessel has already crossed (prevent spam)
        self._vessel_state: dict = {}

    def check_vessel(self, vessel: dict) -> Optional[dict]:
        """
        Checks vessel position against geofence thresholds.
        Returns an event dict if a threshold was just crossed, None otherwise.
        """
        mmsi = vessel.get("mmsi")
        if not mmsi:
            return None

        lat = vessel.get("latitude")
        lng = vessel.get("longitude")
        if lat is None or lng is None:
            return None

        distance_nm = haversine_distance_nm(
            self.port_lat, self.port_lng, lat, lng
        )

        speed = vessel.get("speed", 0)
        eta_min = estimate_arrival_minutes(distance_nm, speed)

        # Determine current zone
        current_zone = self._get_zone(distance_nm)
        previous_zone = self._vessel_state.get(mmsi)

        # Update state
        self._vessel_state[mmsi] = current_zone

        # Log current status always
        eta_str = f"{eta_min}min" if eta_min else "stopped"
        logger.info(
            f"  >> Distance to {self.port_name.split(',')[0]}: "
            f"{distance_nm:6.2f} NM | ETA: {eta_str} | Zone: {current_zone}"
        )

        # Trigger alert only if zone changed to closer zone
        if previous_zone and self._zone_priority(current_zone) > self._zone_priority(previous_zone):
            return {
                "event": "zone_entered",
                "vessel_mmsi": mmsi,
                "vessel_name": vessel.get("ship_name", "Unknown"),
                "zone": current_zone,
                "distance_nm": round(distance_nm, 2),
                "eta_minutes": eta_min,
                "port": self.port_name,
                "lat": lat,
                "lng": lng,
                "speed": speed,
            }

        return None

    def _get_zone(self, distance_nm: float) -> str:
        """Returns zone name based on distance."""
        if distance_nm <= self.THRESHOLD_BERTHING:
            return "BERTHING"
        elif distance_nm <= self.THRESHOLD_NEAR:
            return "NEAR"
        elif distance_nm <= self.THRESHOLD_PERIMETER:
            return "PERIMETER"
        elif distance_nm <= self.THRESHOLD_MID:
            return "MID_RANGE"
        elif distance_nm <= self.THRESHOLD_FAR:
            return "FAR_RANGE"
        else:
            return "OUT_OF_RANGE"

    @staticmethod
    def _zone_priority(zone: str) -> int:
        """Higher number = closer to port."""
        priorities = {
            "OUT_OF_RANGE": 0,
            "FAR_RANGE": 1,
            "MID_RANGE": 2,
            "PERIMETER": 3,
            "NEAR": 4,
            "BERTHING": 5,
        }
        return priorities.get(zone, 0)

    def format_alert(self, event: dict) -> str:
        """Formats a zone event as a human-readable alert."""
        zone_emojis = {
            "FAR_RANGE":  "[FAR]   ",
            "MID_RANGE":  "[MID]   ",
            "PERIMETER":  "[ALERT] ",
            "NEAR":       "[NEAR]  ",
            "BERTHING":   "[BERTH] ",
        }
        zone = event["zone"]
        prefix = zone_emojis.get(zone, "[INFO]  ")

        eta_str = f"ETA {event['eta_minutes']}min" if event['eta_minutes'] else "drifting"

        return (
            f"{prefix} {event['vessel_name']:22s} entered {zone} zone! "
            f"Distance: {event['distance_nm']} NM | {eta_str}"
        )