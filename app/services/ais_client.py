"""
Quayt - AIS Stream Client
Connects to aisstream.io WebSocket API to track vessels in real-time.

This is Quayt's signature feature: IMO-based live vessel tracking.
"""

import asyncio
import json
import logging
from datetime import datetime
from app.utils.dt import now_utc
from typing import Callable, Optional

import websockets
from websockets.exceptions import ConnectionClosed

from app.config import settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("quayt.ais")


AISSTREAM_URL = "wss://stream.aisstream.io/v0/stream"


class AISStreamClient:
    """
    WebSocket client for aisstream.io real-time AIS data.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.AISSTREAM_API_KEY
        if not self.api_key:
            raise ValueError("AISSTREAM_API_KEY is not configured in .env")

        self.on_position_update: Optional[Callable] = None
        self.on_static_update: Optional[Callable] = None
        self._running = False

    async def connect_and_stream(
        self,
        imo_numbers: Optional[list[int]] = None,
        bounding_boxes: Optional[list[list[list[float]]]] = None,
    ):
        """Connect to AIS Stream and listen for vessel updates."""
        if bounding_boxes is None:
            bounding_boxes = [
                [
                    [38.2, 26.8],
                    [38.7, 27.4],
                ]
            ]

        subscription = {
            "APIKey": self.api_key,
            "BoundingBoxes": bounding_boxes,
            "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
        }

        if imo_numbers:
            subscription["FiltersShipIMO"] = [str(imo) for imo in imo_numbers]

        logger.info("Connecting to AIS Stream...")
        logger.info(f"Monitoring area: {bounding_boxes[0]}")
        if imo_numbers:
            logger.info(f"Tracking IMOs: {imo_numbers}")

        self._running = True

        try:
            async with websockets.connect(AISSTREAM_URL) as websocket:
                await websocket.send(json.dumps(subscription))
                logger.info("Connected to AIS Stream. Listening for vessels...")
                logger.info("=" * 70)

                async for message in websocket:
                    if not self._running:
                        break
                    await self._handle_message(message)

        except ConnectionClosed:
            logger.warning("AIS Stream connection closed.")
        except Exception as e:
            logger.error(f"AIS Stream error: {e}")
            raise

    async def _handle_message(self, message: str):
        """Process incoming AIS message."""
        try:
            data = json.loads(message)
            message_type = data.get("MessageType", "Unknown")

            if message_type == "PositionReport":
                await self._handle_position(data)
            elif message_type == "ShipStaticData":
                await self._handle_static(data)

        except json.JSONDecodeError:
            logger.error(f"Invalid JSON: {message[:100]}")
        except Exception as e:
            logger.error(f"Message handling error: {e}")

    async def _handle_position(self, data: dict):
        """Handle PositionReport message."""
        position = data.get("Message", {}).get("PositionReport", {})
        metadata = data.get("MetaData", {})

        vessel_info = {
            "mmsi": metadata.get("MMSI"),
            "ship_name": metadata.get("ShipName", "Unknown").strip(),
            "latitude": position.get("Latitude"),
            "longitude": position.get("Longitude"),
            "speed": position.get("Sog", 0),
            "course": position.get("Cog", 0),
            "heading": position.get("TrueHeading"),
            "nav_status": position.get("NavigationalStatus"),
            "timestamp": now_utc().isoformat(),
        }

        logger.info(
            f"[VESSEL] {vessel_info['ship_name']:30s} | "
            f"MMSI: {vessel_info['mmsi']} | "
            f"Pos: {vessel_info['latitude']:.4f}, {vessel_info['longitude']:.4f} | "
            f"Speed: {vessel_info['speed']:.1f} kn | "
            f"Course: {vessel_info['course']:.0f} deg"
        )

        if self.on_position_update:
            await self.on_position_update(vessel_info)

    async def _handle_static(self, data: dict):
        """Handle ShipStaticData message."""
        static = data.get("Message", {}).get("ShipStaticData", {})
        metadata = data.get("MetaData", {})

        ship_info = {
            "mmsi": metadata.get("MMSI"),
            "imo": static.get("ImoNumber"),
            "ship_name": metadata.get("ShipName", "Unknown").strip(),
            "call_sign": static.get("CallSign", "").strip(),
            "ship_type": static.get("Type"),
            "destination": static.get("Destination", "").strip(),
        }

        if ship_info["imo"]:
            logger.info(
                f"[STATIC] {ship_info['ship_name']:30s} | "
                f"IMO: {ship_info['imo']} | "
                f"Dest: {ship_info['destination']}"
            )

        if self.on_static_update:
            await self.on_static_update(ship_info)

    def stop(self):
        self._running = False
        logger.info("Stopping AIS Stream client...")


async def main():
    """Standalone test runner."""
    client = AISStreamClient()

    izmir_bay = [
        [
            [38.2, 26.8],
            [38.7, 27.4],
        ]
    ]

    try:
        await client.connect_and_stream(bounding_boxes=izmir_bay)
    except KeyboardInterrupt:
        client.stop()


if __name__ == "__main__":
    asyncio.run(main())