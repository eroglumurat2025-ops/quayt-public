"""
Quayt - Sample AIS Data
Realistic vessel data for offline testing.
4 vessels navigating Alsancak Port, Izmir (38.4399, 27.1490).
"""

SAMPLE_STATIC_DATA = [
    {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": 248788000, "ShipName": "ARKAS AEGEAN"},
        "Message": {
            "ShipStaticData": {
                "ImoNumber": 9136876,
                "CallSign": "9HA2345",
                "Type": 70,
                "Destination": "TRIZM",
            }
        },
    },
    {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": 636019723, "ShipName": "MSC LILLIAN"},
        "Message": {
            "ShipStaticData": {
                "ImoNumber": 8009545,
                "CallSign": "D5TR8",
                "Type": 70,
                "Destination": "TRIZM",
            }
        },
    },
    {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": 228353600, "ShipName": "CMA CGM OTELLO"},
        "Message": {
            "ShipStaticData": {
                "ImoNumber": 9033866,
                "CallSign": "FCMA",
                "Type": 70,
                "Destination": "TRIZM",
            }
        },
    },
    {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": 477123400, "ShipName": "COSCO ISTANBUL"},
        "Message": {
            "ShipStaticData": {
                "ImoNumber": 9285419,
                "CallSign": "VRZC6",
                "Type": 70,
                "Destination": "TRIZM",
            }
        },
    },
]

SAMPLE_POSITIONS = [
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 248788000, "ShipName": "ARKAS AEGEAN"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.5500, "Longitude": 26.8500,
                "Sog": 12.5, "Cog": 135, "TrueHeading": 135,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 636019723, "ShipName": "MSC LILLIAN"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.3500, "Longitude": 27.0500,
                "Sog": 8.2, "Cog": 45, "TrueHeading": 48,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 228353600, "ShipName": "CMA CGM OTELLO"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.4399, "Longitude": 27.1490,
                "Sog": 0.1, "Cog": 0, "TrueHeading": 90,
                "NavigationalStatus": 1,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 477123400, "ShipName": "COSCO ISTANBUL"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.1500, "Longitude": 26.7000,
                "Sog": 15.8, "Cog": 60, "TrueHeading": 62,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 248788000, "ShipName": "ARKAS AEGEAN"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.5200, "Longitude": 26.9500,
                "Sog": 10.1, "Cog": 140, "TrueHeading": 138,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 636019723, "ShipName": "MSC LILLIAN"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.4000, "Longitude": 27.1000,
                "Sog": 4.5, "Cog": 50, "TrueHeading": 55,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 477123400, "ShipName": "COSCO ISTANBUL"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.2500, "Longitude": 26.8500,
                "Sog": 14.2, "Cog": 65, "TrueHeading": 66,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 248788000, "ShipName": "ARKAS AEGEAN"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.4800, "Longitude": 27.0500,
                "Sog": 6.5, "Cog": 150, "TrueHeading": 145,
                "NavigationalStatus": 0,
            }
        },
    },
    {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": 636019723, "ShipName": "MSC LILLIAN"},
        "Message": {
            "PositionReport": {
                "Latitude": 38.4250, "Longitude": 27.1350,
                "Sog": 1.8, "Cog": 55, "TrueHeading": 60,
                "NavigationalStatus": 0,
            }
        },
    },
]


def get_all_messages():
    """Returns static + position messages for simulation."""
    return SAMPLE_STATIC_DATA + SAMPLE_POSITIONS