"""
Quayt - Database Seeder
Populates the database with initial test data.
4 vessels commonly operating at Alsancak Port.
"""

from datetime import datetime

from app.database import SessionLocal, init_db
from app.models import Vessel, VesselSubscription


# Initial vessel data - Alsancak Port regulars
INITIAL_VESSELS = [
    {
        "imo": 9136876,
        "mmsi": 248788000,
        "name": "ARKAS AEGEAN",
        "call_sign": "9HA2345",
        "ship_type": 70,  # Cargo
        "flag": "MT",  # Malta
        "length_m": 200.0,
        "width_m": 30.0,
        "teu": 2500,
    },
    {
        "imo": 8009545,
        "mmsi": 636019723,
        "name": "MSC LILLIAN",
        "call_sign": "D5TR8",
        "ship_type": 70,
        "flag": "LR",  # Liberia
        "length_m": 220.0,
        "width_m": 32.0,
        "teu": 3500,
    },
    {
        "imo": 9033866,
        "mmsi": 228353600,
        "name": "CMA CGM OTELLO",
        "call_sign": "FCMA",
        "ship_type": 70,
        "flag": "FR",  # France
        "length_m": 260.0,
        "width_m": 36.0,
        "teu": 6500,
    },
    {
        "imo": 9285419,
        "mmsi": 477123400,
        "name": "COSCO ISTANBUL",
        "call_sign": "VRZC6",
        "ship_type": 70,
        "flag": "HK",  # Hong Kong
        "length_m": 300.0,
        "width_m": 40.0,
        "teu": 10000,
    },
]


# Sample subscriptions (Alsancak customer)
INITIAL_SUBSCRIPTIONS = [
    {
        "vessel_imo": 9136876,  # ARKAS AEGEAN
        "subscriber_name": "Arkas Shipping Agency",
        "subscriber_email": "operations@arkas.com.tr",
        "notify_perimeter": True,
        "notify_near": True,
        "notify_berthing": True,
    },
    {
        "vessel_imo": 8009545,  # MSC LILLIAN
        "subscriber_name": "MSC Turkey",
        "subscriber_email": "izmir@msc.com",
        "notify_perimeter": True,
        "notify_near": True,
        "notify_berthing": True,
    },
]


def seed_database():
    """Seed the database with initial vessels and subscriptions."""
    # Make sure tables exist
    init_db()

    session = SessionLocal()

    try:
        # Check if vessels already exist
        existing = session.query(Vessel).count()
        if existing > 0:
            print(f"[SEED] Database already has {existing} vessels. Skipping.")
            print("[SEED] To re-seed, delete quayt.db and run this script again.")
            return

        print("=" * 60)
        print("Quayt Database Seeder")
        print("=" * 60)

        # Add vessels
        print("\n[1/2] Adding vessels...")
        vessels_by_imo = {}
        for v_data in INITIAL_VESSELS:
            vessel = Vessel(**v_data)
            session.add(vessel)
            vessels_by_imo[v_data["imo"]] = vessel
            print(f"  + {v_data['name']:20s} (IMO {v_data['imo']})")

        session.flush()  # Get IDs assigned

        # Add subscriptions
        print("\n[2/2] Adding subscriptions...")
        for s_data in INITIAL_SUBSCRIPTIONS:
            imo = s_data.pop("vessel_imo")
            vessel = vessels_by_imo[imo]
            sub = VesselSubscription(vessel_id=vessel.id, **s_data)
            session.add(sub)
            print(f"  + {s_data['subscriber_name']:25s} -> {vessel.name}")

        session.commit()

        print("\n" + "=" * 60)
        print(f"Seed complete! {len(INITIAL_VESSELS)} vessels, "
              f"{len(INITIAL_SUBSCRIPTIONS)} subscriptions added.")
        print("=" * 60)

    except Exception as e:
        session.rollback()
        print(f"[ERROR] Seed failed: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    seed_database()