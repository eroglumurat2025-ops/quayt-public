"""
Quayt — Report Builder (Faz 22)

Sektor raporlari — Gumruk + GTHB sablonlari + custom BI exports.

Format'lar:
  - csv (Excel uyumlu — UTF-8 BOM)
  - xlsx (openpyxl ile)
  - json (API icin)

Hazir sablonlar (gumruk + sektor uyumlu):
  - gumruk_konteyner: konteyner hareket dokumu (gate-in/out + tarih)
  - gumruk_yuk: BL bazli yuk dokumu (manifesto + agirlik + miktar)
  - sektor_aylik: aylik istatistik (gemi + konteyner sayim)
  - acente_summary: acente bazli aylik fatura/operasyon ozeti
"""
import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from app.models import (
    Container, GateEvent, Manifesto, BL,
    VesselCall, Vessel,
    Calculation, Customer, Invoice,
    ContainerMove,
)


# ============ Hazir sablonlar ============


def report_gumruk_konteyner(
    db: Session, baslangic: datetime, bitis: datetime, tenant_id: int = 1,
) -> list[dict]:
    """Gumruk — konteyner hareket dokumu.

    Tarih araliginda gate-in/out kayitlari + konteyner detay.
    """
    rows = (
        db.query(GateEvent, Container)
        .outerjoin(Container, Container.id == GateEvent.container_id)
        .filter(GateEvent.tenant_id == tenant_id)
        .filter(GateEvent.zaman >= baslangic)
        .filter(GateEvent.zaman <= bitis)
        .order_by(GateEvent.zaman)
        .all()
    )

    result = []
    for ge, cont in rows:
        result.append({
            "tarih": ge.zaman.isoformat() if ge.zaman else None,
            "gate_tip": ge.tip,
            "konteyner_no": cont.konteyner_no if cont else None,
            "iso_tip": cont.tip if cont else None,
            "boy_ft": cont.boy if cont and hasattr(cont, "boy") else None,
            "operator": cont.operator if cont and hasattr(cont, "operator") else None,
            "tir_plaka": ge.tir_plaka if hasattr(ge, "tir_plaka") else None,
            "rejim": cont.rejim if cont and hasattr(cont, "rejim") else None,
        })
    return result


def report_gumruk_yuk(
    db: Session, baslangic: datetime, bitis: datetime, tenant_id: int = 1,
) -> list[dict]:
    """Gumruk — BL/manifesto bazli yuk dokumu."""
    rows = (
        db.query(BL, Manifesto)
        .join(Manifesto, BL.manifesto_id == Manifesto.id)
        .filter(Manifesto.tenant_id == tenant_id)
        .filter(Manifesto.created_at >= baslangic)
        .filter(Manifesto.created_at <= bitis)
        .order_by(BL.id)
        .all()
    )

    result = []
    for bl, manifesto in rows:
        result.append({
            "manifesto_no": manifesto.manifesto_no,
            "gemi_adi": manifesto.gemi_adi,
            "sefer_no": manifesto.sefer_no,
            "bl_no": bl.bl_no if hasattr(bl, "bl_no") else None,
            "yuk_aciklama": bl.yuk_aciklama if hasattr(bl, "yuk_aciklama") else None,
            "agirlik_kg": bl.agirlik_kg if hasattr(bl, "agirlik_kg") else None,
            "miktar": bl.miktar if hasattr(bl, "miktar") else None,
            "yuk_cinsi": bl.yuk_cinsi if hasattr(bl, "yuk_cinsi") else None,
            "yukleyici": bl.yukleyici if hasattr(bl, "yukleyici") else None,
            "alici": bl.alici if hasattr(bl, "alici") else None,
        })
    return result


def report_sektor_aylik(
    db: Session, yil: int, ay: int, tenant_id: int = 1,
) -> dict:
    """Aylik sektor raporu — gemi + konteyner istatistik."""
    baslangic = datetime(yil, ay, 1, tzinfo=timezone.utc)
    if ay == 12:
        bitis = datetime(yil + 1, 1, 1, tzinfo=timezone.utc)
    else:
        bitis = datetime(yil, ay + 1, 1, tzinfo=timezone.utc)

    # Sefer sayisi
    sefer_count = (
        db.query(func.count(VesselCall.id))
        .filter(VesselCall.tenant_id == tenant_id)
        .filter(VesselCall.created_at >= baslangic)
        .filter(VesselCall.created_at < bitis)
        .scalar() or 0
    )

    # Konteyner hareket sayisi
    move_count = (
        db.query(func.count(ContainerMove.id))
        .filter(ContainerMove.timestamp >= baslangic)
        .filter(ContainerMove.timestamp < bitis)
        .scalar() or 0
    )

    # Gate-in/out
    gate_in = (
        db.query(func.count(GateEvent.id))
        .filter(GateEvent.tenant_id == tenant_id)
        .filter(GateEvent.tip == "GATE_IN")
        .filter(GateEvent.zaman >= baslangic)
        .filter(GateEvent.zaman < bitis)
        .scalar() or 0
    )
    gate_out = (
        db.query(func.count(GateEvent.id))
        .filter(GateEvent.tenant_id == tenant_id)
        .filter(GateEvent.tip == "GATE_OUT")
        .filter(GateEvent.zaman >= baslangic)
        .filter(GateEvent.zaman < bitis)
        .scalar() or 0
    )

    # Toplam tahakkuk (USD)
    total_revenue = (
        db.query(func.coalesce(func.sum(Calculation.genel_toplam_usd), 0))
        .filter(Calculation.tenant_id == tenant_id)
        .filter(Calculation.created_at >= baslangic)
        .filter(Calculation.created_at < bitis)
        .filter(Calculation.durum == "kesinlesmis")
        .scalar() or 0
    )

    return {
        "donem": {"yil": yil, "ay": ay, "baslangic": baslangic.isoformat(), "bitis": bitis.isoformat()},
        "tenant_id": tenant_id,
        "sefer_sayisi": sefer_count,
        "konteyner_hareket_sayisi": move_count,
        "gate_in_sayisi": gate_in,
        "gate_out_sayisi": gate_out,
        "toplam_tahakkuk_usd": float(total_revenue),
    }


def report_acente_summary(
    db: Session, baslangic: datetime, bitis: datetime, tenant_id: int = 1,
) -> list[dict]:
    """Acente bazli ozet — operasyon + fatura sayim."""
    rows = (
        db.query(
            Customer.id, Customer.unvan, Customer.tip,
            func.count(Calculation.id).label("calc_count"),
            func.coalesce(func.sum(Calculation.genel_toplam_usd), 0).label("toplam_usd"),
        )
        .outerjoin(Calculation, and_(
            Calculation.customer_id == Customer.id,
            Calculation.created_at >= baslangic,
            Calculation.created_at <= bitis,
        ))
        .filter(Customer.tenant_id == tenant_id)
        .group_by(Customer.id, Customer.unvan, Customer.tip)
        .order_by(func.sum(Calculation.genel_toplam_usd).desc().nullslast())
        .all()
    )

    return [
        {
            "customer_id": cid,
            "unvan": unvan,
            "tip": tip,
            "tahakkuk_sayisi": cc,
            "toplam_usd": float(toplam),
        }
        for cid, unvan, tip, cc, toplam in rows
    ]


# ============ Format converters ============


def to_csv(rows: list[dict], filename: Optional[str] = None) -> str:
    """List of dicts -> CSV string (UTF-8 BOM, Excel uyumlu)."""
    if not rows:
        return "﻿"  # BOM only

    output = io.StringIO()
    output.write("﻿")  # UTF-8 BOM
    writer = csv.DictWriter(
        output, fieldnames=list(rows[0].keys()),
        delimiter=";",  # Excel TR locale icin ; tercih edilir
    )
    writer.writeheader()
    for row in rows:
        # None -> bos string, datetime -> isoformat (zaten string)
        cleaned = {k: ("" if v is None else v) for k, v in row.items()}
        writer.writerow(cleaned)
    return output.getvalue()


def to_json(data: dict | list) -> str:
    """JSON string (UTF-8, Turkce karakterler)."""
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)
