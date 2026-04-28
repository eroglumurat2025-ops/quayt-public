"""
Quayt - Demo Data Seeder (Faz 2F)

Tek tikla sentetik liman verisi olusturur. Kullanici verisi olmasa bile
sistemi tum modulleriyle deneyebilsin.

Kapsam:
  - 5 musteri, 8 gemi
  - 3 yard block + 60+ slot
  - 30 konteyner (20 yard'da)
  - 10 hesap (5 kesinles, 3 taslak), 5 tahakkuk
  - 15 gate hareketi
  - 4 GYT, 6 CFS, 3 sivi op, 8 talep, 12 puantor
  - 50 page visit (kullanim grafigi icin)
  - 5 berth allocation

Endpoint:
  POST /api/admin/seed-demo  -> sadece admin
  POST /api/admin/wipe-demo  -> sadece test/staging icin
"""

import random
from datetime import datetime, timedelta
from app.utils.dt import now_utc
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import require_admin
from app.database import get_db
from app.models import (
    Customer, CustomerTariff, Vessel,
    Calculation, CalculationItem, RefCounter,
    Container, Manifesto, BL,
    YardBlock, YardSlot, ContainerSlotAssignment,
    GateEvent, Berth, BerthAllocation, Equipment,
    ServiceCategory, Service, ServiceRate,
    User, EventLog, ArrivalRequest, CfsRequest,
    LiquidTank, LiquidOperation, ServiceRequest, TallyRecord,
    PageVisit, Invoice, InvoiceItem,
)
from app.events import record_event


router = APIRouter(prefix="/api/admin", tags=["admin"])


# ============================================================
# Sentetik veri kaynaklari
# ============================================================

CUSTOMER_NAMES = [
    "MAERSK Türkiye Ltd.",
    "MSC Mediterranean Shipping",
    "CMA CGM Türkiye",
    "Hapag Lloyd Turkey",
    "Evergreen Marine",
    "ARKAS Denizcilik",
    "TURKON Container",
]

VESSEL_NAMES = [
    "MS ATLANTIC", "MV PIRI REIS", "MV BARBAROS", "MV TURGUT REIS",
    "CMA CGM MARSEILLE", "MAERSK ELBA", "EVER GIVEN", "MSC OSCAR",
]

ACENTE_NAMES = [
    "BARWIL Agencies", "MEDITERRANEAN MARITIME", "INCHCAPE Shipping",
    "ARKAS Lojistik", "TURKON Logistics",
]


def _rand_imo() -> int:
    return random.randint(9_000_000, 9_999_999)


def _rand_konteyner_no(prefix: str = None) -> str:
    """ISO 6346 format CCCU1234567."""
    prefix = prefix or random.choice(["MAEU", "MSCU", "CMAU", "HLXU", "EVRU", "TLLU", "TGHU"])
    n = random.randint(1_000_000, 9_999_999)
    return f"{prefix}{n}"


def _rand_plaka() -> str:
    cities = ["34", "35", "06", "16", "07"]
    letters = "ABCDEFGHJKLMNPRSTUVYZ"
    return f"{random.choice(cities)} {random.choice(letters)}{random.choice(letters)} {random.randint(1, 999):03d}"


def _now_minus(days=0, hours=0):
    return now_utc() - timedelta(days=days, hours=hours)


# ============================================================
# Seed builder
# ============================================================

def seed_all(db: Session, *, kullanici: str = "demo-seeder") -> dict[str, int]:
    """Tum modullere sentetik veri yaz. Idempotent degil — tekrar calistirilirsa cogalir."""
    counts = {}
    rnd = random.Random(42)  # Deterministic-ish

    # === Service Catalog (yoksa olustur) ===
    cat = db.query(ServiceCategory).filter(ServiceCategory.kod == "DEMO").first()
    if not cat:
        cat = ServiceCategory(kod="DEMO", ad="Demo Hizmetler", sira=99, aktif=True)
        db.add(cat)
        db.flush()

    services = []
    svc_defs = [
        ("DEMO_KYB", "Demo Konteyner Yükleme/Boşaltma", 95.0),
        ("DEMO_ARD", "Demo Ardiye (gunluk)", 8.5),
        ("DEMO_THC", "Demo Terminal Handling", 60.0),
    ]
    for kod, ad, fiyat in svc_defs:
        s = db.query(Service).filter(Service.hizmet_kodu == kod).first()
        if not s:
            s = Service(
                hizmet_kodu=kod, hizmet_adi=ad,
                category_id=cat.id, olcum_birimi="konteyner",
                kapsam="ship", formul_tipi="duz",
                kdv_orani=18.0, aktif=True,
            )
            db.add(s); db.flush()
            db.add(ServiceRate(
                service_id=s.id, yil=2026, birim_fiyat_usd=fiyat,
                gecerlilik_basla=datetime(2024, 1, 1).date(),
                aktif=True,
            ))
        services.append(s)
    counts["services"] = len(services)

    # === Customers ===
    customers = []
    for name in CUSTOMER_NAMES:
        c = db.query(Customer).filter(Customer.unvan == name).first()
        if not c:
            c = Customer(unvan=name, aktif=True)
            db.add(c); db.flush()
        customers.append(c)
    counts["customers"] = len(customers)

    # === Vessels ===
    vessels = []
    for name in VESSEL_NAMES:
        v = db.query(Vessel).filter(Vessel.name == name).first()
        if not v:
            v = Vessel(name=name, imo=_rand_imo(), ship_type=70)  # 70=container
            db.add(v); db.flush()
        vessels.append(v)
    counts["vessels"] = len(vessels)

    # === Yard blocks + slots ===
    blocks_created = 0
    slots_created = 0
    block_defs = [
        ("DEMO-A", "Demo Blok A", "import", 5, 6, 4),
        ("DEMO-B", "Demo Blok B", "export", 4, 5, 3),
        ("DEMO-C", "Demo Reefer", "rf", 3, 4, 2),
    ]
    blocks = []
    for kod, ad, tip, sira, kolon, yukseklik in block_defs:
        b = db.query(YardBlock).filter(YardBlock.kod == kod).first()
        if not b:
            b = YardBlock(
                kod=kod, ad=ad, tip=tip, aktif=True,
                max_sira=sira, max_kolon=kolon, max_yukseklik=yukseklik,
            )
            db.add(b); db.flush()
            blocks_created += 1
            slot_tipi = "reefer" if tip == "rf" else "genel"
            for s_idx in range(1, sira + 1):
                for k_idx in range(1, kolon + 1):
                    for y_idx in range(1, yukseklik + 1):
                        slot = YardSlot(
                            block_id=b.id,
                            sira=s_idx, kolon=k_idx, kat=y_idx,
                            kod=f"{kod}-{s_idx:02d}-{k_idx:02d}-{y_idx:02d}",
                            slot_tipi=slot_tipi,
                            aktif=True,
                        )
                        db.add(slot)
                        slots_created += 1
            db.flush()
        blocks.append(b)
    counts["blocks"] = blocks_created
    counts["slots"] = slots_created

    # === Manifesto + BL + Containers ===
    manifest = db.query(Manifesto).filter(Manifesto.dosya_adi == "demo_seed.xml").first()
    if not manifest:
        manifest = Manifesto(
            manifesto_no="DEMO-MAN-001",
            gemi_adi=vessels[0].name,
            sefer_no="V001",
            acente="DEMO Agency",
            dosya_adi="demo_seed.xml",
            dosya_format="xml",
            dosya_hash="demo_hash_001",
            parse_status="success",
            toplam_bl=2,
            toplam_konteyner=10,
        )
        db.add(manifest); db.flush()

    bl = db.query(BL).filter(BL.bl_no == "DEMO-BL-001").first()
    if not bl:
        bl = BL(
            manifesto_id=manifest.id,
            bl_no="DEMO-BL-001",
            shipper="DEMO SHIPPER LTD",
            consignee="DEMO CONSIGNEE AS",
            pol="HKG", pod="ALSANCAK",
            acente="DEMO Agency",
        )
        db.add(bl); db.flush()

    # 30 konteyner
    containers_created = 0
    cont_objs = []
    for i in range(30):
        cn = _rand_konteyner_no()
        existing = db.query(Container).filter(Container.konteyner_no == cn).first()
        if existing:
            cont_objs.append(existing)
            continue
        ctype = rnd.choice(["20", "40", "40"])
        cclass = rnd.choice(["gp", "gp", "hc", "rf", "tk"])
        cdurum = rnd.choice(["dolu", "dolu", "bos"])
        c = Container(
            manifesto_id=manifest.id,
            bl_id=bl.id,
            konteyner_no=cn,
            iso_kod=f"{ctype}{cclass.upper()}",
            tip=ctype,
            sinif=cclass,
            durum=cdurum,
            rejim=rnd.choice(["ithal", "ihrac", "transit"]),
            net_agirlik_kg=rnd.uniform(8000, 24000) if cdurum == "dolu" else 0,
            darak_agirlik_kg=2200,
            muhur_no=f"SL{rnd.randint(100000, 999999)}",
            cargo_description="DEMO CARGO",
            pol="HKG", pod="ALSANCAK",
        )
        db.add(c); db.flush()
        cont_objs.append(c)
        containers_created += 1
    counts["containers"] = containers_created

    # 20 konteyneri yard'a ata
    free_slots = (
        db.query(YardSlot)
        .filter(YardSlot.aktif == True)
        .outerjoin(
            ContainerSlotAssignment,
            (ContainerSlotAssignment.slot_id == YardSlot.id)
            & (ContainerSlotAssignment.gate_out_tarihi.is_(None)),
        )
        .filter(ContainerSlotAssignment.id.is_(None))
        .limit(20).all()
    )
    assignments_created = 0
    for slot, container in zip(free_slots, cont_objs[:20]):
        a = ContainerSlotAssignment(
            slot_id=slot.id,
            container_id=container.id,
            gate_in_tarihi=_now_minus(days=rnd.randint(1, 15)),
            yerlestirme_kullanici=kullanici,
            aciklama="Demo seed",
        )
        db.add(a)
        assignments_created += 1
    counts["yard_assignments"] = assignments_created

    # === Calculations ===
    calc_count = 0
    for i in range(10):
        ref_no = f"DEMO-CALC-{rnd.randint(10000, 99999)}"
        if db.query(Calculation).filter(Calculation.ref_no == ref_no).first():
            continue
        cust = rnd.choice(customers)
        ves = rnd.choice(vessels)
        # Toplam: 3 kalem * fiyat * adet
        items_data = []
        toplam = 0.0
        for j in range(rnd.randint(2, 4)):
            svc = rnd.choice(services)
            adet = rnd.randint(1, 20)
            fiyat = svc.rates[0].birim_fiyat_usd if svc.rates else 50.0
            tutar = adet * float(fiyat)
            toplam += tutar
            items_data.append((svc, adet, float(fiyat), tutar))

        kdv = round(toplam * 0.18, 2)
        durum = "kesinlesmis" if i < 5 else ("taslak" if i < 8 else "iptal")
        calc = Calculation(
            ref_no=ref_no, customer_id=cust.id,
            gemi_adi=ves.name, sefer_no=f"V{rnd.randint(100,999)}",
            durum=durum,
            kdv_pct=18.0, kur_usd_tl=33.5,
            toplam_usd=round(toplam, 2),
            kdv_usd=kdv,
            genel_toplam_usd=round(toplam + kdv, 2),
            genel_toplam_tl=round((toplam + kdv) * 33.5, 2),
            aciklama="Demo seed",
            created_at=_now_minus(days=rnd.randint(1, 30)),
        )
        db.add(calc); db.flush()

        for svc, adet, fiyat, tutar in items_data:
            db.add(CalculationItem(
                calculation_id=calc.id,
                kategori="konteyner",
                hizmet_kodu=svc.hizmet_kodu,
                hizmet_adi=svc.hizmet_adi,
                miktar=float(adet),
                miktar_birim="adet",
                birim_fiyat=fiyat,
                tutar_usd=tutar,
                tutar_tl=tutar * 33.5,
            ))
        calc_count += 1
    counts["calculations"] = calc_count

    # === Berths + Allocations ===
    berths = []
    for kod, ad in [("DEMO-P1", "Demo Pier 1"), ("DEMO-P2", "Demo Pier 2")]:
        b = db.query(Berth).filter(Berth.kod == kod).first()
        if not b:
            b = Berth(
                kod=kod, ad=ad,
                uzunluk_m=300.0,
                derinlik_m=14.0,
                max_loa_m=350.0,
                aktif=True,
            )
            db.add(b); db.flush()
        berths.append(b)
    counts["berths"] = len(berths)

    alloc_count = 0
    for i in range(5):
        ves = rnd.choice(vessels)
        b = rnd.choice(berths)
        eta = _now_minus(days=rnd.randint(-2, 3))
        etd = eta + timedelta(hours=rnd.randint(8, 36))
        durum = rnd.choice(["planli", "yanasti", "tamamlandi"])
        ata = eta if durum in ("yanasti", "tamamlandi") else None
        atd = etd if durum == "tamamlandi" else None
        alloc = BerthAllocation(
            berth_id=b.id,
            vessel_id=ves.id,
            vessel_name=ves.name,
            sefer_no=f"V{rnd.randint(100,999)}",
            imo=ves.imo,
            basla=eta, bitis=etd,
            eta=eta, etd=etd, ata=ata, atd=atd,
            durum=durum,
            servis_tipi="konteyner",
            olusturan_kullanici=kullanici,
        )
        db.add(alloc)
        alloc_count += 1
    counts["berth_allocations"] = alloc_count

    # === Gate Events ===
    gate_count = 0
    for i in range(15):
        c = rnd.choice(cont_objs)
        tip = rnd.choice(["gate_in", "gate_in", "gate_out"])
        ge = GateEvent(
            tip=tip,
            container_id=c.id,
            tir_plaka=_rand_plaka(),
            surucu_ad=f"Demo Sofor {rnd.randint(1, 50)}",
            kapi_no="GATE-A",
            zaman=_now_minus(days=rnd.randint(0, 10), hours=rnd.randint(0, 23)),
            gate_kullanici=kullanici,
            aciklama="Demo seed",
        )
        db.add(ge)
        gate_count += 1
    counts["gate_events"] = gate_count

    # === Arrival Requests (GYT) ===
    yil = now_utc().year
    gyt_count = 0
    gyt_seq = db.query(ArrivalRequest).filter(
        ArrivalRequest.talep_no.like(f"GYT-{yil}-%")
    ).count()
    for i in range(4):
        gyt_seq += 1
        no = f"GYT-{yil}-{gyt_seq:06d}"
        ar = ArrivalRequest(
            talep_no=no,
            servis_tipi=rnd.choice(["konteyner", "konteyner", "roro", "sivi"]),
            durum=rnd.choice(["acik", "onaylandi", "operasyonda", "tamamlandi"]),
            gemi_adi=rnd.choice(VESSEL_NAMES),
            imo=_rand_imo(),
            acente=rnd.choice(ACENTE_NAMES),
            eta=_now_minus(days=-rnd.randint(0, 3)),
            etd=_now_minus(days=-rnd.randint(3, 7)),
            talep_tarihi=_now_minus(days=rnd.randint(0, 5)),
            olusturan_kullanici=kullanici,
        )
        db.add(ar)
        gyt_count += 1
    counts["gyt"] = gyt_count

    # === CFS ===
    cfs_count = 0
    cfs_seq = db.query(CfsRequest).filter(
        CfsRequest.talep_no.like(f"CFS-{yil}-%")
    ).count()
    for i in range(6):
        cfs_seq += 1
        no = f"CFS-{yil}-{cfs_seq:06d}"
        cfs = CfsRequest(
            talep_no=no,
            tip=rnd.choice(["stuffing", "stripping", "transit"]),
            durum=rnd.choice(["acik", "operasyonda", "tamamlandi"]),
            konteyner_no=_rand_konteyner_no(),
            toplam_agirlik_kg=rnd.uniform(8000, 22000),
            paket_sayisi=rnd.randint(50, 500),
            talep_tarihi=_now_minus(days=rnd.randint(0, 14)),
            olusturan_kullanici=kullanici,
        )
        db.add(cfs)
        cfs_count += 1
    counts["cfs"] = cfs_count

    # === Liquid Tanks + Operations ===
    tanks_count = 0
    tank_objs = []
    for kod, ad, kap in [("DEMO-T1", "Demo Tank 1", 5000), ("DEMO-T2", "Demo Tank 2", 8000)]:
        t = db.query(LiquidTank).filter(LiquidTank.kod == kod).first()
        if not t:
            t = LiquidTank(
                kod=kod, ad=ad,
                akiskan_tipi="petrol_urunleri",
                kapasite_m3=kap,
                mevcut_m3=rnd.uniform(0, kap * 0.7),
                aktif=True,
            )
            db.add(t); db.flush()
            tanks_count += 1
        tank_objs.append(t)
    counts["liquid_tanks"] = tanks_count

    sivi_op_count = 0
    svi_seq = db.query(LiquidOperation).filter(
        LiquidOperation.operasyon_no.like(f"SVI-{yil}-%")
    ).count()
    for i in range(3):
        svi_seq += 1
        no = f"SVI-{yil}-{svi_seq:06d}"
        op = LiquidOperation(
            operasyon_no=no,
            yon=rnd.choice(["tahliye", "yukleme"]),
            durum=rnd.choice(["planli", "operasyonda", "tamamlandi"]),
            tank_id=rnd.choice(tank_objs).id,
            gemi_adi=rnd.choice(VESSEL_NAMES),
            akiskan_tipi="petrol_urunleri",
            plan_miktar_m3=rnd.uniform(500, 3000),
            gerceklesen_m3=rnd.uniform(400, 2800),
            olusturan_kullanici=kullanici,
        )
        db.add(op)
        sivi_op_count += 1
    counts["liquid_operations"] = sivi_op_count

    # === Service Requests (Talep) ===
    talep_count = 0
    sr_seq = db.query(ServiceRequest).filter(
        ServiceRequest.talep_no.like(f"SR-{yil}-%")
    ).count()
    for i in range(8):
        sr_seq += 1
        no = f"SR-{yil}-{sr_seq:06d}"
        sr = ServiceRequest(
            talep_no=no,
            kategori=rnd.choice(["ekipman", "izin", "rapor", "ozel_islem"]),
            oncelik=rnd.choice(["dusuk", "normal", "normal", "yuksek", "acil"]),
            durum=rnd.choice(["yeni", "atandi", "islemde", "tamamlandi"]),
            baslik=rnd.choice([
                "RTG-3 ariza tespit", "Vinç bakım talebi",
                "Ekstra forklift ihtiyacı", "Özel kontrol talebi",
                "Müşteri raporu", "Aciliyet kontrolu",
            ]),
            aciklama="Demo seed talep",
            iletisim_adi=f"Demo Iletişim {rnd.randint(1, 30)}",
            iletisim_telefon=f"0532 {rnd.randint(100,999)} {rnd.randint(10,99)} {rnd.randint(10,99)}",
            talep_tarihi=_now_minus(days=rnd.randint(0, 20)),
            olusturan_kullanici=kullanici,
        )
        db.add(sr)
        talep_count += 1
    counts["talep"] = talep_count

    # === Tally Records (Puantor) ===
    tally_count = 0
    for i in range(12):
        c = rnd.choice(cont_objs)
        t = TallyRecord(
            nokta=rnd.choice(["kapi", "yard", "cfs", "gemi"]),
            puantor=kullanici,
            konteyner_no=c.konteyner_no,
            sayim_adet=1,
            sayim_agirlik_kg=float(c.net_agirlik_kg or 0),
            durum_tespit=rnd.choice(["saglam", "saglam", "saglam", "hasarli"]),
            notlar=f"Demo puantör kayit #{i+1}",
            zaman=_now_minus(days=rnd.randint(0, 7), hours=rnd.randint(0, 23)),
        )
        db.add(t)
        tally_count += 1
    counts["tally"] = tally_count

    # === Page Visits (kullanım grafiği) ===
    pv_count = 0
    page_options = [
        "/yard", "/yard", "/yard", "/gate", "/gate",
        "/calculations", "/calculations", "/vezne",
        "/dashboard", "/dashboard", "/wallboard",
        "/arrival", "/cfs", "/talepler",
    ]
    for _ in range(50):
        pv = PageVisit(
            path=rnd.choice(page_options),
            kullanici=kullanici,
            rol="admin",
            zaman=_now_minus(days=rnd.randint(0, 6), hours=rnd.randint(0, 23)),
        )
        pv.modul_ad = pv.path.lstrip("/").title()
        db.add(pv)
        pv_count += 1
    counts["page_visits"] = pv_count

    record_event(
        db, "admin.demo_seeded",
        f"Demo veri yuklendi: {sum(counts.values())} kayit",
        kullanici=kullanici, seviye="success",
        detaylar=counts,
    )

    db.commit()
    return counts


def wipe_demo(db: Session) -> dict[str, int]:
    """
    Sadece prefix=DEMO olan demo kayitlari siler.
    (Tum prod veriyi degil — sadece seed_all'dan gelenleri.)
    """
    counts = {}
    # 1. Tum DEMO konteynerlere bagli assignment'lari sil (FK)
    demo_container_ids = [c.id for c in db.query(Container).filter(
        Container.cargo_description == "DEMO CARGO"
    ).all()]
    if demo_container_ids:
        counts["yard_assignments"] = db.query(ContainerSlotAssignment).filter(
            ContainerSlotAssignment.container_id.in_(demo_container_ids)
        ).delete(synchronize_session=False)
    else:
        counts["yard_assignments"] = 0
    # 2. Demo seeder yerlestirme'leri (varsa daha)
    counts["yard_assignments"] += db.query(ContainerSlotAssignment).filter(
        ContainerSlotAssignment.yerlestirme_kullanici == "demo-seeder"
    ).delete(synchronize_session=False)
    # 3. Gate event'leri (FK to containers)
    if demo_container_ids:
        db.query(GateEvent).filter(
            GateEvent.container_id.in_(demo_container_ids)
        ).delete(synchronize_session=False)
    # 4. Konteynerleri sil
    counts["containers"] = db.query(Container).filter(
        Container.cargo_description == "DEMO CARGO",
    ).delete(synchronize_session=False)
    counts["bls"] = db.query(BL).filter(BL.bl_no.like("DEMO-%")).delete(synchronize_session=False)
    counts["manifests"] = db.query(Manifesto).filter(Manifesto.manifesto_no.like("DEMO-%")).delete(synchronize_session=False)

    # Yard
    demo_blocks = db.query(YardBlock).filter(YardBlock.kod.like("DEMO-%")).all()
    for b in demo_blocks:
        db.query(YardSlot).filter(YardSlot.block_id == b.id).delete(synchronize_session=False)
    counts["blocks"] = db.query(YardBlock).filter(YardBlock.kod.like("DEMO-%")).delete(synchronize_session=False)

    # Calculations
    counts["calc_items"] = db.query(CalculationItem).filter(
        CalculationItem.calculation_id.in_(
            db.query(Calculation.id).filter(Calculation.ref_no.like("DEMO-%"))
        )
    ).delete(synchronize_session=False)
    counts["calculations"] = db.query(Calculation).filter(
        Calculation.ref_no.like("DEMO-%")
    ).delete(synchronize_session=False)

    # Berth
    demo_berth_ids = [b.id for b in db.query(Berth).filter(Berth.kod.like("DEMO-%")).all()]
    if demo_berth_ids:
        counts["berth_allocations"] = db.query(BerthAllocation).filter(
            BerthAllocation.berth_id.in_(demo_berth_ids)
        ).delete(synchronize_session=False)
    counts["berths"] = db.query(Berth).filter(Berth.kod.like("DEMO-%")).delete(synchronize_session=False)

    # Liquid
    counts["liquid_ops"] = db.query(LiquidOperation).filter(
        LiquidOperation.tank_id.in_(
            db.query(LiquidTank.id).filter(LiquidTank.kod.like("DEMO-%"))
        )
    ).delete(synchronize_session=False)
    counts["liquid_tanks"] = db.query(LiquidTank).filter(LiquidTank.kod.like("DEMO-%")).delete(synchronize_session=False)

    # 2C / Audit / GYT/CFS/SR/Tally — only those by demo-seeder
    counts["gyt"] = db.query(ArrivalRequest).filter(ArrivalRequest.olusturan_kullanici == "demo-seeder").delete(synchronize_session=False)
    counts["cfs"] = db.query(CfsRequest).filter(CfsRequest.olusturan_kullanici == "demo-seeder").delete(synchronize_session=False)
    counts["talep"] = db.query(ServiceRequest).filter(ServiceRequest.olusturan_kullanici == "demo-seeder").delete(synchronize_session=False)
    counts["tally"] = db.query(TallyRecord).filter(TallyRecord.puantor == "demo-seeder").delete(synchronize_session=False)
    counts["gate_events"] = db.query(GateEvent).filter(GateEvent.gate_kullanici == "demo-seeder").delete(synchronize_session=False)
    counts["page_visits"] = db.query(PageVisit).filter(PageVisit.kullanici == "demo-seeder").delete(synchronize_session=False)

    # Demo services
    counts["services"] = db.query(Service).filter(Service.hizmet_kodu.like("DEMO_%")).delete(synchronize_session=False)
    counts["service_categories"] = db.query(ServiceCategory).filter(ServiceCategory.kod == "DEMO").delete(synchronize_session=False)

    db.commit()
    return counts


# ============================================================
# Endpoints
# ============================================================

@router.post("/seed-demo")
def seed_demo(
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    """Tek tikla sentetik liman verisi olustur (sadece admin)."""
    counts = seed_all(db, kullanici=current_user.kullanici_adi)
    return {
        "ok": True,
        "yuklenen": counts,
        "toplam": sum(counts.values()),
    }


@router.post("/wipe-demo")
def wipe_demo_endpoint(
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    """Demo verisini sil (sadece admin). DEMO- prefix'li kayitlar."""
    counts = wipe_demo(db)
    return {"ok": True, "silindi": counts, "toplam": sum(counts.values())}
