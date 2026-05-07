"""
Quayt — DB Index Audit (Faz 15.1)

Tum SQLAlchemy modellerini tarayip:
  1. Mevcut index'leri (per-table)
  2. Foreign key olan ama index'i olmayan kolonlari (FK-without-index)
  3. Sik filtre/order edilen ama index'i olmayan kolonlari (estimate)
  4. Multi-column composite index onerileri

raporu yazar.

Kullanim:
    python scripts/db_index_audit.py
"""
import os
import sys
from collections import defaultdict
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Tum modellerin kayitli olmasi icin import
from app.models import *  # noqa: F401,F403
from app.database import Base


# Tipik filter/order pattern'lari — query'lerde gorulen kolonlar
# (manuel kuratorluk; otomatik grep ile genisletilebilir)
HOT_FILTER_COLUMNS: Dict[str, Set[str]] = {
    # Konteyner sorgu, tahliye/yukleme listeleri sik bunu kullaniyor
    "containers": {"konteyner_no", "tenant_id", "manifesto_id", "bl_id", "durum"},
    "container_events": {"container_id", "tip", "zaman"},
    "gate_events": {"container_id", "tip", "zaman", "tenant_id"},
    "container_interchanges": {"gate_event_id"},
    "container_slot_assignments": {"container_id", "slot_id", "gate_in_tarihi", "gate_out_tarihi"},
    # CFS multi-konteyner + posta bekleme
    "cfs_requests": {"durum", "atanan_user_id", "customer_id", "tenant_id"},
    "cfs_containers": {"cfs_request_id", "konteyner_no", "durum"},
    "posta_bekleme": {"cfs_request_id", "durum"},
    # Tally + service request
    "tally_records": {"konteyner_no", "container_id", "cfs_request_id", "cfs_container_id", "nokta", "zaman"},
    "service_requests": {"customer_id", "container_id", "kategori", "durum", "talep_tarihi"},
    "load_list": {"vessel_call_id", "durum", "konteyner_no"},
    # Stowage
    "stowage_slots": {"stowage_plan_id", "bay", "konteyner_no", "durum"},
    "stowage_plans": {"vessel_call_id", "yon", "aktif"},
    "container_moves": {"vessel_call_id", "konteyner_no", "stowage_slot_id", "timestamp"},
    # Sefer + manifest
    "vessel_calls": {"vessel_id", "durum", "tenant_id"},
    # NOT: manifestos.vessel_id yerine vessel_call_id (audit hint guncellendi)
    "manifestos": {"vessel_call_id", "tenant_id"},
    "bls": {"manifesto_id", "tenant_id"},
    # Tahakkuk + fatura
    "calculations": {"customer_id", "vessel_call_id", "durum", "tenant_id"},
    # NOT: konteyner_no calculation_items'ta yok — kaldirildi
    "calculation_items": {"calculation_id", "kaynak_tip", "kaynak_id"},
    "invoices": {"calculation_id", "musteri_id", "durum", "acente_onay_durumu"},
    # WO
    "work_orders": {"vessel_call_id", "atanan_user_id", "durum", "service_request_id"},
    # Yard
    "yard_slots": {"block_id", "kod"},
    # Audit
    "event_logs": {"entity_tipi", "entity_id", "zaman", "tip"},
    # NOT: page_visits.kullanici (string), user_id yok — kaldirildi
    "page_visits": {"zaman", "path"},
}


def get_existing_indexes(table) -> Set[Tuple[str, ...]]:
    """Tablonun tanimli index/FK/unique'larindan kolon kombinasyonlari."""
    keys = set()
    for idx in table.indexes:
        cols = tuple(c.name for c in idx.columns)
        keys.add(cols)
    for col in table.columns:
        if col.index:
            keys.add((col.name,))
        if col.primary_key:
            keys.add((col.name,))
    # Unique constraints da index olusturur
    for c in table.constraints:
        if c.__class__.__name__ in ("UniqueConstraint",):
            cols = tuple(col.name for col in c.columns)
            if cols:
                keys.add(cols)
    return keys


def get_foreign_keys(table) -> List[str]:
    """FK kolonlari listesi."""
    fks = []
    for col in table.columns:
        if col.foreign_keys:
            fks.append(col.name)
    return fks


def audit() -> Dict:
    rapor = {
        "tablolar": {},
        "ozet": {
            "toplam_tablo": 0,
            "toplam_index": 0,
            "fk_index_eksigi": 0,
            "hot_filter_eksigi": 0,
        },
        "oneriler": [],
    }

    for table_name, table in sorted(Base.metadata.tables.items()):
        existing = get_existing_indexes(table)
        existing_single = {k[0] for k in existing if len(k) == 1}
        fks = get_foreign_keys(table)
        hot = HOT_FILTER_COLUMNS.get(table_name, set())

        # 1) FK-without-index
        fk_eksik = [c for c in fks if c not in existing_single]
        # 2) Hot filter without index
        hot_eksik = [c for c in hot if c not in existing_single]

        info = {
            "kolon_sayisi": len(table.columns),
            "index_sayisi": len(existing),
            "fk_kolonlari": fks,
            "fk_index_eksigi": fk_eksik,
            "hot_filter_eksigi": hot_eksik,
            "mevcut_indexler": [list(k) for k in existing],
        }
        rapor["tablolar"][table_name] = info

        rapor["ozet"]["toplam_tablo"] += 1
        rapor["ozet"]["toplam_index"] += len(existing)
        rapor["ozet"]["fk_index_eksigi"] += len(fk_eksik)
        rapor["ozet"]["hot_filter_eksigi"] += len(hot_eksik)

        # Oneri uret
        for col in fk_eksik:
            rapor["oneriler"].append({
                "tablo": table_name, "kolonlar": [col],
                "tip": "fk_index", "oncelik": "P1",
                "isim": f"ix_{table_name}_{col}",
            })
        for col in hot_eksik:
            if col not in fk_eksik:  # FK olarak zaten oneri var
                rapor["oneriler"].append({
                    "tablo": table_name, "kolonlar": [col],
                    "tip": "hot_filter", "oncelik": "P2",
                    "isim": f"ix_{table_name}_{col}",
                })

    return rapor


def main():
    rapor = audit()

    print("=" * 70)
    print("Quayt DB Index Audit Raporu (Faz 15.1)")
    print("=" * 70)
    print()
    print(f"Toplam tablo:              {rapor['ozet']['toplam_tablo']}")
    print(f"Toplam mevcut index:       {rapor['ozet']['toplam_index']}")
    print(f"FK kolonu indexsiz:        {rapor['ozet']['fk_index_eksigi']}")
    print(f"Hot filter kolonu indexsiz:{rapor['ozet']['hot_filter_eksigi']}")
    print()

    print("-" * 70)
    print("ONERILER (yeni eklenecek index'ler)")
    print("-" * 70)
    by_priority = defaultdict(list)
    for o in rapor["oneriler"]:
        by_priority[o["oncelik"]].append(o)

    for prio in ("P1", "P2"):
        items = by_priority.get(prio, [])
        print(f"\n[{prio}] {len(items)} oneri:")
        for o in items:
            cols = ", ".join(o["kolonlar"])
            print(f"  - {o['tablo']}.{cols:30s} ({o['tip']})  -> {o['isim']}")

    print()
    print("-" * 70)
    print("TABLO DETAYI (sadece eksikleri olan)")
    print("-" * 70)
    for tname, info in sorted(rapor["tablolar"].items()):
        if not info["fk_index_eksigi"] and not info["hot_filter_eksigi"]:
            continue
        print(f"\n{tname}:")
        print(f"  Mevcut indexler: {info['index_sayisi']}")
        if info["fk_index_eksigi"]:
            print(f"  [!] FK indexsiz:    {info['fk_index_eksigi']}")
        if info["hot_filter_eksigi"]:
            print(f"  [!] Hot filter:     {info['hot_filter_eksigi']}")

    print()
    print("=" * 70)
    print(f"TOPLAM ONERI: {len(rapor['oneriler'])}")
    print("=" * 70)


if __name__ == "__main__":
    main()
