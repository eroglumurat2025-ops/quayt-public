"""
Quayt - AIS Simulator
Offline testing: replays sample AIS data with geofence detection.
"""

import asyncio
import json
import logging
from datetime import datetime
from app.utils.dt import now_utc

from app.services.sample_ais_data import get_all_messages
from app.services.geofence import GeofenceMonitor

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("quayt.ais-sim")


class AISSimulator:
    """Drop-in replacement for AISStreamClient using sample data."""

    def __init__(self, interval_seconds: float = 1.5):
        self.interval = interval_seconds
        self.on_position_update = None
        self.on_static_update = None
        self._running = False
        self.geofence = GeofenceMonitor()

    async def connect_and_stream(self, imo_numbers=None, bounding_boxes=None):
        logger.info("=" * 70)
        logger.info("AIS SIMULATOR - Offline Test Mode")
        logger.info(f"Interval: {self.interval}s between messages")
        logger.info(f"Port: {self.geofence.port_name}")
        logger.info(f"Center: {self.geofence.port_lat}, {self.geofence.port_lng}")
        logger.info("=" * 70)

        self._running = True
        messages = get_all_messages()

        for msg in messages:
            if not self._running:
                break
            await self._handle_message(json.dumps(msg))
            await asyncio.sleep(self.interval)

        logger.info("=" * 70)
        logger.info(f"Simulation complete. Processed {len(messages)} messages.")
        logger.info("=" * 70)

    async def _handle_message(self, message: str):
        try:
            data = json.loads(message)
            mtype = data.get("MessageType")

            if mtype == "PositionReport":
                await self._handle_position(data)
            elif mtype == "ShipStaticData":
                await self._handle_static(data)
        except Exception as e:
            logger.error(f"Error: {e}")

    async def _handle_position(self, data):
        position = data.get("Message", {}).get("PositionReport", {})
        metadata = data.get("MetaData", {})

        vessel = {
            "mmsi": metadata.get("MMSI"),
            "ship_name": metadata.get("ShipName", "Unknown").strip(),
            "latitude": position.get("Latitude"),
            "longitude": position.get("Longitude"),
            "speed": position.get("Sog", 0),
            "course": position.get("Cog", 0),
            "timestamp": now_utc().isoformat(),
        }

        logger.info(
            f"[VESSEL] {vessel['ship_name']:22s} | "
            f"Pos: {vessel['latitude']:.4f}, {vessel['longitude']:.4f} | "
            f"Spd: {vessel['speed']:4.1f}kn | "
            f"Crs: {vessel['course']:3.0f}"
        )

        # Check geofence
        event = self.geofence.check_vessel(vessel)
        if event:
            alert_msg = self.geofence.format_alert(event)
            logger.info(f"    >>> {alert_msg}")

        if self.on_position_update:
            await self.on_position_update(vessel)

    async def _handle_static(self, data):
        static = data.get("Message", {}).get("ShipStaticData", {})
        metadata = data.get("MetaData", {})

        info = {
            "mmsi": metadata.get("MMSI"),
            "imo": static.get("ImoNumber"),
            "ship_name": metadata.get("ShipName", "Unknown").strip(),
            "destination": static.get("Destination", "").strip(),
        }

        logger.info(
            f"[STATIC] {info['ship_name']:22s} | "
            f"IMO: {info['imo']} | "
            f"Dest: {info['destination']}"
        )

        if self.on_static_update:
            await self.on_static_update(info)

    def stop(self):
        self._running = False


async def main():
    sim = AISSimulator(interval_seconds=1.5)
    await sim.connect_and_stream()


if __name__ == "__main__":
    asyncio.run(main())