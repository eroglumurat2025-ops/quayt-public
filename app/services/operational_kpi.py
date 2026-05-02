"""
Quayt — Operational KPI (Faz 8a/b/c)

Bir vessel call icin operasyonel verim KPI'lari:
  - Toplam hareket (discharge / load / restow / shifting)
  - Sure (op start -> op end), gross/net moves per hour
  - Crane bazli verim (move count, ortalama saniye, idle, max gap)
  - Vardiya bazli (posta) verim
  - SLA gostergeleri (NOR -> first_line, ETB sapmasi, vs.)
  - Saatlik dagilim (move count per hour)

Tenant-wide:
  - Belirli tarih araliginda toplam call, toplam move, ortalama verim
"""

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from app.models import (
    VesselCall, VesselCallEvent, NoticeOfReadiness,
    ContainerMove, CraneAssignment, VardiyaPostasi,
    Equipment, Vessel,
)


# ---- Yardimci ----

def _to_iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _diff_min(t1: Optional[datetime], t0: Optional[datetime]) -> Optional[float]:
    if not (t0 and t1):
        return None
    delta = (t1 - t0).total_seconds() / 60.0
    return round(delta, 1)


def _first_event(events: list, types: tuple[str, ...]) -> Optional[datetime]:
    for e in events:
        if e.event_type in types:
            return e.timestamp
    return None


def _shift_label(ts: datetime) -> str:
    """00-08, 08-16, 16-24."""
    h = ts.hour
    if h < 8:
        return "00-08"
    if h < 16:
        return "08-16"
    return "16-24"


# ---- Ana servis ----

def compute_call_kpi(db: Session, call_id: int) -> dict:
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        return {"error": "vessel_call bulunamadi"}

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    events = (
        db.query(VesselCallEvent)
        .filter(VesselCallEvent.vessel_call_id == call_id)
        .order_by(VesselCallEvent.timestamp)
        .all()
    )
    moves = (
        db.query(ContainerMove)
        .filter(ContainerMove.vessel_call_id == call_id)
        .order_by(ContainerMove.timestamp)
        .all()
    )
    cranes = (
        db.query(CraneAssignment)
        .filter(CraneAssignment.vessel_call_id == call_id)
        .order_by(CraneAssignment.basla)
        .all()
    )
    nors = (
        db.query(NoticeOfReadiness)
        .filter(NoticeOfReadiness.vessel_call_id == call_id)
        .order_by(NoticeOfReadiness.tendered_at)
        .all()
    )

    # ============ Timeline ============
    first_line_ts = _first_event(events, ("first_line",))
    last_line_ts = _first_event(events, ("last_line",))
    pilot_on_ts = _first_event(events, ("pilot_on_board",))
    pilot_off_ts = _first_event(events, ("pilot_off",))

    op_start = call.atso or first_line_ts or call.atb
    op_end = call.atd or last_line_ts

    # ============ Hareket sayilari ============
    by_hareket: dict[str, int] = defaultdict(int)
    for m in moves:
        by_hareket[m.hareket] += 1

    total_moves = len(moves)
    discharge = by_hareket.get("discharge", 0)
    load = by_hareket.get("load", 0)
    restow = by_hareket.get("restow_off", 0) + by_hareket.get("restow_on", 0)
    shifting = by_hareket.get("shifting", 0)

    # Operasyon suresi (saat) — gross
    op_hours_gross = None
    if op_start and op_end:
        op_hours_gross = max((op_end - op_start).total_seconds() / 3600.0, 0)

    # GMpH (Gross Moves per Hour) — total move / op gross hours
    gmph = None
    if op_hours_gross and op_hours_gross > 0:
        gmph = round(total_moves / op_hours_gross, 2)

    # ============ Crane bazli ============
    crane_stats: list[dict] = []
    crane_eq_map = {}
    eq_ids = list({c.equipment_id for c in cranes if c.equipment_id})
    if eq_ids:
        eqs = db.query(Equipment).filter(Equipment.id.in_(eq_ids)).all()
        crane_eq_map = {e.id: e for e in eqs}

    moves_by_crane: dict[Optional[int], list[ContainerMove]] = defaultdict(list)
    for m in moves:
        moves_by_crane[m.crane_assignment_id].append(m)

    for cr in cranes:
        cr_moves = moves_by_crane.get(cr.id, [])
        cr_count = len(cr_moves)

        avg_sec = None
        sure_var = [m.sure_saniye for m in cr_moves if m.sure_saniye]
        if sure_var:
            avg_sec = round(sum(sure_var) / len(sure_var), 1)

        # Idle: ardisik move'lar arasi 5 dakika+ bosluklar toplami
        idle_min = 0.0
        max_gap_min = 0.0
        if len(cr_moves) >= 2:
            ts_sorted = sorted([m.timestamp for m in cr_moves if m.timestamp])
            for i in range(1, len(ts_sorted)):
                gap = (ts_sorted[i] - ts_sorted[i - 1]).total_seconds() / 60.0
                if gap > max_gap_min:
                    max_gap_min = gap
                if gap >= 5.0:
                    idle_min += gap

        cr_hours = None
        if cr.basla and cr.bitis:
            cr_hours = max((cr.bitis - cr.basla).total_seconds() / 3600.0, 0)
        cr_mph = round(cr_count / cr_hours, 2) if cr_hours and cr_hours > 0 else None

        eq = crane_eq_map.get(cr.equipment_id)
        crane_stats.append({
            "crane_assignment_id": cr.id,
            "equipment_id": cr.equipment_id,
            "ekipman_kod": eq.kod if eq else None,
            "ekipman_ad": eq.ad if eq else None,
            "basla": _to_iso(cr.basla),
            "bitis": _to_iso(cr.bitis),
            "sure_saat": round(cr_hours, 2) if cr_hours else None,
            "hareket_sayisi": cr_count,
            "ortalama_sure_saniye": avg_sec,
            "idle_dk_5m+": round(idle_min, 1),
            "max_gap_dk": round(max_gap_min, 1),
            "moves_per_hour": cr_mph,
        })

    # ============ Vardiya / posta bazli ============
    by_shift: dict[str, dict] = defaultdict(lambda: {"hareket": 0, "discharge": 0, "load": 0, "restow": 0})
    for m in moves:
        if not m.timestamp:
            continue
        date_key = m.timestamp.strftime("%Y-%m-%d")
        sh = _shift_label(m.timestamp)
        key = f"{date_key} {sh}"
        bucket = by_shift[key]
        bucket["hareket"] += 1
        if m.hareket == "discharge":
            bucket["discharge"] += 1
        elif m.hareket == "load":
            bucket["load"] += 1
        elif m.hareket in ("restow_off", "restow_on"):
            bucket["restow"] += 1

    shift_rows = [{"vardiya": k, **v} for k, v in sorted(by_shift.items())]

    # ============ Saatlik dagilim ============
    by_hour: dict[str, int] = defaultdict(int)
    for m in moves:
        if not m.timestamp:
            continue
        bucket = m.timestamp.strftime("%Y-%m-%d %H:00")
        by_hour[bucket] += 1
    hourly = [{"saat": k, "hareket": v} for k, v in sorted(by_hour.items())]

    # ============ SLA gostergeleri ============
    nor_first_tendered = nors[0].tendered_at if nors else None
    nor_first_accepted = next((n.accepted_at for n in nors if n.accepted_at), None)

    sla = {
        # NOR tendered -> NOR accepted
        "nor_tendered_to_accepted_min": _diff_min(nor_first_accepted, nor_first_tendered),
        # NOR accepted -> first_line (gemi yanasti)
        "nor_accepted_to_first_line_min": _diff_min(first_line_ts, nor_first_accepted),
        # ETB - ATB sapmasi
        "etb_vs_atb_dk": _diff_min(call.atb, call.etb),
        # ETSO - ATSO sapmasi
        "etso_vs_atso_dk": _diff_min(call.atso, call.etso),
        # First_line -> ATSO
        "first_line_to_op_start_min": _diff_min(op_start, first_line_ts),
        # Op_start -> Op_end
        "op_duration_hours_gross": round(op_hours_gross, 2) if op_hours_gross else None,
        # Last_line -> ATD
        "last_line_to_atd_min": _diff_min(call.atd, last_line_ts),
        # ATA -> ATD (toplam port stay)
        "port_stay_hours": (
            round((call.atd - call.ata).total_seconds() / 3600.0, 2)
            if (call.ata and call.atd) else None
        ),
    }

    # ============ Geri donus ============
    return {
        "vessel_call_id": call_id,
        "vessel": {
            "id": vessel.id if vessel else None,
            "ad": vessel.name if vessel else None,
            "imo": vessel.imo if vessel else None,
        } if vessel else None,
        "sefer_no": call.sefer_no,
        "voyage_no": call.voyage_no,
        "durum": call.durum,
        "timeline": {
            "eta": _to_iso(call.eta), "ata": _to_iso(call.ata),
            "etb": _to_iso(call.etb), "atb": _to_iso(call.atb),
            "etso": _to_iso(call.etso), "atso": _to_iso(call.atso),
            "etd": _to_iso(call.etd), "atd": _to_iso(call.atd),
            "first_line": _to_iso(first_line_ts),
            "last_line": _to_iso(last_line_ts),
            "pilot_on_board": _to_iso(pilot_on_ts),
            "pilot_off": _to_iso(pilot_off_ts),
            "op_start": _to_iso(op_start),
            "op_end": _to_iso(op_end),
        },
        "moves": {
            "total": total_moves,
            "discharge": discharge,
            "load": load,
            "restow": restow,
            "shifting": shifting,
            "by_hareket": dict(by_hareket),
        },
        "productivity": {
            "op_hours_gross": round(op_hours_gross, 2) if op_hours_gross else None,
            "gross_moves_per_hour": gmph,
            "crane_count": len(cranes),
            "moves_per_crane_avg": round(total_moves / len(cranes), 1) if cranes else None,
        },
        "sla": sla,
        "cranes": crane_stats,
        "vardiya": shift_rows,
        "hourly": hourly,
    }


# ---- Tenant-wide aggregate ----

def compute_tenant_kpi(
    db: Session,
    tenant_id: int,
    date_from: datetime,
    date_to: datetime,
) -> dict:
    """Tenant-wide operasyonel ozet — tarih araliginda."""
    # Calls in range (etb veya atb tarihinde)
    calls_q = (
        db.query(VesselCall)
        .filter(VesselCall.tenant_id == tenant_id)
        .filter(
            ((VesselCall.atb >= date_from) & (VesselCall.atb <= date_to))
            | ((VesselCall.atb.is_(None)) & (VesselCall.eta >= date_from) & (VesselCall.eta <= date_to))
        )
    )
    calls = calls_q.all()
    call_ids = [c.id for c in calls]

    # Moves in range
    move_count = 0
    if call_ids:
        move_count = (
            db.query(func.count(ContainerMove.id))
            .filter(ContainerMove.vessel_call_id.in_(call_ids))
            .scalar() or 0
        )

    # Crane count
    crane_count = 0
    if call_ids:
        crane_count = (
            db.query(func.count(CraneAssignment.id))
            .filter(CraneAssignment.vessel_call_id.in_(call_ids))
            .scalar() or 0
        )

    # Tip dagilimi
    by_tip: dict[str, int] = defaultdict(int)
    for c in calls:
        by_tip[c.tip] += 1

    # Durum dagilimi
    by_durum: dict[str, int] = defaultdict(int)
    for c in calls:
        by_durum[c.durum] += 1

    # Bekleme (ata -> atb) ortalama
    bekleme_dks = []
    for c in calls:
        if c.ata and c.atb:
            bekleme_dks.append((c.atb - c.ata).total_seconds() / 60.0)
    avg_bekleme = round(sum(bekleme_dks) / len(bekleme_dks), 1) if bekleme_dks else None

    # Port stay (ata -> atd) ortalama
    stay_hrs = []
    for c in calls:
        if c.ata and c.atd:
            stay_hrs.append((c.atd - c.ata).total_seconds() / 3600.0)
    avg_stay_hrs = round(sum(stay_hrs) / len(stay_hrs), 2) if stay_hrs else None

    return {
        "tenant_id": tenant_id,
        "donem": {
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
        },
        "ozet": {
            "call_sayisi": len(calls),
            "toplam_move": move_count,
            "vinc_atamalari": crane_count,
            "ortalama_bekleme_dk": avg_bekleme,
            "ortalama_port_stay_saat": avg_stay_hrs,
            "moves_per_call_avg": round(move_count / len(calls), 1) if calls else 0,
        },
        "tip_dagilimi": dict(by_tip),
        "durum_dagilimi": dict(by_durum),
    }
