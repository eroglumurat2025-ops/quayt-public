"""
Quayt — BAPLIE / COARRI Generator (Faz 2.7)

StowagePlan + StowageSlot listesinden UN/EDIFACT formatinda BAPLIE 2.2
veya COARRI metni uretir. Outbound BAPLIE acenteye/limana export edilir;
COARRI operasyon raporu olarak gonderilir (discharge/load adetleri).

Format: SMDG BAPLIE 2.2 (D:00B) — sektorde yaygin.

Segment yapisi (parser ile birebir uyumlu):
    UNB+UNOA:1+SENDER+RECEIVER+DATE:TIME+REF'
    UNH+REF+BAPLIE:D:00B:UN:SMDG20'
    BGM+45+REF+9'
    DTM+137:YYYYMMDDHHMM:201'
    TDT+20+VOY+1+...+IMO:11:103::VESSEL_NAME'
    LOC+5+POL'
    LOC+61+POD'
    EQD+CN+CONT_NO+ISO:6346:5+++4'   (4=empty, 5=full)
    LOC+147+slot_kodu:139:5'
    MEA+VGM++KGM:weight'
    LOC+9+POL'
    LOC+11+POD'
    NAD+CF+OPERATOR_CODE'
    DGS+IMD+IMDG_CLASS+UN_NO'        (DG ise)
    TMP+2++C'                         (Reefer ise)
    UNT+segment_count+REF'
    UNZ+1+REF'
"""

from datetime import datetime
from typing import Iterable, Optional

from app.models import StowagePlan, StowageSlot, VesselCall, Vessel
from app.utils.dt import now_utc


GENERATOR_VERSION = "quayt-baplie-gen-1.0"


def generate_outbound_baplie(
    call: VesselCall,
    vessel: Optional[Vessel],
    plan: StowagePlan,
    slots: Iterable[StowageSlot],
    sender: str = "QUAYT",
    receiver: str = "CARRIER",
    pol: Optional[str] = None,
    pod: Optional[str] = None,
    msg_ref: Optional[str] = None,
) -> str:
    """Outbound BAPLIE 2.2 metni uret.

    Yon='outbound' olarak isaretlenmis StowagePlan'a uygulanir; bu plandaki
    slot'lar geminin cikis durumundaki konteyner yerlesimini temsil eder
    (gelenler bosaltildi yerine yenileri yuklendi vs.).
    """
    now = now_utc()
    ref = msg_ref or f"BAPL{now.strftime('%y%m%d%H%M%S')}"
    date_yymmdd = now.strftime("%y%m%d")
    time_hhmm = now.strftime("%H%M")
    dtm = now.strftime("%Y%m%d%H%M")

    sender = _safe(sender, 35).upper()
    receiver = _safe(receiver, 35).upper()
    voyage_no = _safe(call.voyage_no or call.sefer_no or "", 17).upper()

    segments: list[str] = []

    # Header
    segments.append(f"UNB+UNOA:1+{sender}+{receiver}+{date_yymmdd}:{time_hhmm}+{ref}")
    segments.append(f"UNH+{ref}+BAPLIE:D:00B:UN:SMDG20")
    segments.append(f"BGM+45+{ref}+9")
    segments.append(f"DTM+137:{dtm}:201")

    # TDT + vessel
    if vessel and vessel.imo:
        vname = _safe(vessel.name or "", 35)
        segments.append(f"TDT+20+{voyage_no}+1+++++{vessel.imo}:11:103::{vname}")
    else:
        segments.append(f"TDT+20+{voyage_no}+1")

    # POL / POD (sefer geneli)
    pol = _safe((pol or call.port_of_origin or "").upper(), 25)
    pod = _safe((pod or call.port_of_destination or "").upper(), 25)
    if pol:
        segments.append(f"LOC+5+{pol}")
    if pod:
        segments.append(f"LOC+61+{pod}")

    # Container segments — sirali (bay, tier desc, row)
    sorted_slots = sorted(
        [s for s in slots if s.konteyner_no],  # bos slotlari atla outbound'da
        key=lambda s: (s.bay or 0, -(s.tier or 0), s.row or 0),
    )

    for s in sorted_slots:
        full_flag = "5" if s.is_full else "4"
        iso = _safe(s.iso_tip or "22G1", 10)
        cont = _safe(s.konteyner_no or "", 17)
        # EQD+CN+CONT_NO+ISO:6346:5+++FULL_FLAG
        segments.append(f"EQD+CN+{cont}+{iso}:6346:5+++{full_flag}")

        # LOC+147 stowage location
        if s.slot_kodu:
            segments.append(f"LOC+147+{_safe(s.slot_kodu, 17)}:139:5")

        # MEA+VGM weight
        if s.weight_kg:
            segments.append(f"MEA+VGM++KGM:{int(round(s.weight_kg))}")

        # POL / POD container-level
        if s.pol:
            segments.append(f"LOC+9+{_safe(s.pol.upper(), 25)}")
        if s.pod:
            segments.append(f"LOC+11+{_safe(s.pod.upper(), 25)}")

        # Operator
        if s.operator_kod:
            segments.append(f"NAD+CF+{_safe(s.operator_kod, 17)}")

        # Dangerous goods
        if s.is_dg:
            cls = _safe(s.imdg_class or "", 4)
            un = _safe(s.un_no or "", 4)
            segments.append(f"DGS+IMD+{cls}+{un}")

        # Reefer
        if s.is_reefer:
            segments.append("TMP+2++C")

    # Footer
    segment_count = len(segments) - 1  # UNB haric (UNH'den UNT'ye sayim)
    # Aslında UNT segment_count UNH dahil tum segmentleri sayar (UNB ve UNZ haric)
    # UNB sonrasi tum segments + UNT kendisi
    inner_segments = len(segments) - 1 + 1  # UNB cikar, UNT eklenir
    segments.append(f"UNT+{inner_segments}+{ref}")
    segments.append(f"UNZ+1+{ref}")

    return "'".join(segments) + "'\n"


def generate_coarri(
    call: VesselCall,
    vessel: Optional[Vessel],
    discharge_moves: Iterable[tuple],  # (slot_kodu, konteyner_no, iso_tip, timestamp)
    load_moves: Iterable[tuple],
    sender: str = "QUAYT",
    receiver: str = "CARRIER",
    msg_ref: Optional[str] = None,
) -> str:
    """COARRI = Container Discharge/Load Report message.

    Operasyon sonrasi rapor — hangi konteynerler discharge edildi, hangileri
    yuklendi (timestamp ile birlikte). Acenteye gonderilir.
    """
    now = now_utc()
    ref = msg_ref or f"COAR{now.strftime('%y%m%d%H%M%S')}"
    date_yymmdd = now.strftime("%y%m%d")
    time_hhmm = now.strftime("%H%M")
    dtm = now.strftime("%Y%m%d%H%M")

    sender = _safe(sender, 35).upper()
    receiver = _safe(receiver, 35).upper()

    segments: list[str] = []
    segments.append(f"UNB+UNOA:1+{sender}+{receiver}+{date_yymmdd}:{time_hhmm}+{ref}")
    segments.append(f"UNH+{ref}+COARRI:D:00B:UN:SMDG20")
    segments.append(f"BGM+34+{ref}+9")
    segments.append(f"DTM+137:{dtm}:201")

    if vessel and vessel.imo:
        vname = _safe(vessel.name or "", 35)
        voy = _safe(call.voyage_no or call.sefer_no or "", 17)
        segments.append(f"TDT+20+{voy}+1+++++{vessel.imo}:11:103::{vname}")

    # Discharge events: G1 = unloaded
    for slot_kodu, cont_no, iso, ts in discharge_moves:
        ts_str = ts.strftime("%Y%m%d%H%M") if isinstance(ts, datetime) else str(ts)
        segments.append(f"EQD+CN+{_safe(cont_no, 17)}+{_safe(iso or '22G1', 10)}:6346:5+++5")
        segments.append("RFF+OPS:G1")  # G1 = discharged
        segments.append(f"DTM+136:{ts_str}:201")
        if slot_kodu:
            segments.append(f"LOC+147+{_safe(slot_kodu, 17)}:139:5")

    # Load events: B1 = loaded
    for slot_kodu, cont_no, iso, ts in load_moves:
        ts_str = ts.strftime("%Y%m%d%H%M") if isinstance(ts, datetime) else str(ts)
        segments.append(f"EQD+CN+{_safe(cont_no, 17)}+{_safe(iso or '22G1', 10)}:6346:5+++5")
        segments.append("RFF+OPS:B1")  # B1 = loaded
        segments.append(f"DTM+137:{ts_str}:201")
        if slot_kodu:
            segments.append(f"LOC+147+{_safe(slot_kodu, 17)}:139:5")

    inner_segments = len(segments) - 1 + 1
    segments.append(f"UNT+{inner_segments}+{ref}")
    segments.append(f"UNZ+1+{ref}")

    return "'".join(segments) + "'\n"


def _safe(s: Optional[str], maxlen: int) -> str:
    """EDIFACT'a guvenli karakter (escape karakterleri kacir, basit ASCII)."""
    if not s:
        return ""
    out = (
        str(s)
        .replace("?", "??")
        .replace("'", "?'")
        .replace("+", "?+")
        .replace(":", "?:")
    )
    if len(out) > maxlen:
        out = out[:maxlen]
    return out
