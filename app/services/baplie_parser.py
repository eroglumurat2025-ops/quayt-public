"""
Quayt — BAPLIE / EDIFACT Parser (custom)

UN/EDIFACT message format'inda BAPLIE 2.0/2.2/3.0 ayristirmasi.

BAPLIE = Bay Plan / Stowage Plan Occupied and Empty Locations Message.
Bir gemideki tum konteyner yerlesim bilgisini tasir.

Segment yapisi:
    UNB+UNOA:1+SENDER+RECEIVER+DATE:TIME+REF'
    UNH+REF+BAPLIE:D:00B:UN:SMDG20'
    BGM+45+REF+9'
    DTM+137:202604301200:201'
    NAD+CA+ARKAS::ZZZ'
    TDT+20+VOY01+1+...+...+IMO9839179:11:103::MAERSK SARAT'
    LOC+5+TANGER MED'
    LOC+61+MERSIN'

    EQD+CN+CAAU8604032+22G1:6346:5+++4'
    LOC+147+0050286:139:5'             # Stowage location bay/row/tier
    MEA+VGM++KGM:24500'                # Verified gross mass
    LOC+9+TANGER MED'                   # POL
    LOC+11+MERSIN'                      # POD
    NAD+CF+CMA::ZZZ'                    # Carrier
    DGS+IMD+3+UN1234'                   # Dangerous goods (varsa)
    TMP+2++C'                           # Reefer (varsa)
    FTX+AAY+++Damage on door'           # Free text

    UNT+...+REF'
    UNZ+1+REF'

Segment delimiter: ' (apostrof)
Element delimiter: + (plus)
Component delimiter: : (colon)
Release character: ? (question mark — escape)

Slot kodu format (LOC+147 ilk komponent):
    bbbrrtt = bay (3 hane) + row (2 hane) + tier (2 hane)
    Ornek: '0050286' -> bay=005, row=02, tier=86

Bay numerasyonu:
    20': tek (001, 003, 005...)
    40': cift (002, 004, 006...) — 20'lik iki bay'i kapsar
    Ornek: 002 bay = 001 + 003 (40' veya iki 20' yan yana)

Tier:
    Deck altı: 02, 04, 06, 08, 10, 12, ...
    Deck üstü: 80, 82, 84, 86, 88, 90, 92

Row (sira):
    00 = ortada
    Tek = iskele (port)
    Cift = sancak (starboard)
"""

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional


PARSER_VERSION = "quayt-1.0"


@dataclass
class BaplieContainer:
    """BAPLIE/COPRAR'dan parse edilen bir konteyner kaydi."""
    konteyner_no: str
    iso_tip: Optional[str] = None  # 22G1, 42G1, ...
    boy_ft: Optional[int] = None
    operator_kod: Optional[str] = None
    slot_kodu: Optional[str] = None
    bay: Optional[int] = None
    row: Optional[int] = None
    tier: Optional[int] = None
    deck_ustu: bool = False
    pol: Optional[str] = None  # port of loading
    pod: Optional[str] = None  # port of discharge
    weight_kg: Optional[float] = None
    is_full: bool = True
    is_dg: bool = False
    is_reefer: bool = False
    is_oog: bool = False
    imdg_class: Optional[str] = None
    un_no: Optional[str] = None
    ftx_notlar: Optional[str] = None
    # COPRAR/load list ek alanlari
    booking_no: Optional[str] = None  # RFF+BN
    place_of_delivery: Optional[str] = None  # LOC+7


@dataclass
class BaplieParseResult:
    """Parse cikti ozeti."""
    parser_version: str = PARSER_VERSION
    format: Optional[str] = None    # BAPLIE_2_0 / BAPLIE_2_2 / ...
    sender: Optional[str] = None
    receiver: Optional[str] = None
    vessel_imo: Optional[int] = None
    vessel_name: Optional[str] = None
    voyage_no: Optional[str] = None
    pol: Optional[str] = None
    pod: Optional[str] = None
    konteynerler: list[BaplieContainer] = field(default_factory=list)
    uyarilar: list[str] = field(default_factory=list)
    hata: Optional[str] = None
    segment_sayisi: int = 0
    segment_tag_counts: dict = field(default_factory=dict)  # {EQD: 120, LOC: 240, ...}
    delimiters: dict = field(default_factory=dict)  # {seg, elem, comp, esc}


# =====================================================
# Tokenizer
# =====================================================

@dataclass
class Segment:
    """Tokenize edilmis bir EDIFACT segment'i."""
    tag: str
    elements: list[list[str]]  # her element bir component listesi

    def elem(self, idx: int, comp: int = 0, default: str = "") -> str:
        """element[idx] -> component[comp] (yoksa default)."""
        if idx >= len(self.elements):
            return default
        comps = self.elements[idx]
        if comp >= len(comps):
            return default
        return comps[comp]

    def has(self, idx: int, comp: int = 0) -> bool:
        return idx < len(self.elements) and comp < len(self.elements[idx]) and self.elements[idx][comp] != ""


def tokenize_edifact(text: str) -> tuple[list["Segment"], dict]:
    """EDIFACT metni segment listesine ayrir.

    Standart delimiter'lar varsayilir:
        ' segment, + element, : component, ? escape
    UNA segment'i ile delimiter override edilebilir (basit destek).

    Returns: (segments, delimiters_used) — debug icin delimiter raporlanir.
    """
    if not text:
        return [], {}

    # UTF-8 BOM strip — bazi acente sistemleri BOM ekler, "UNA" tanimini bozar
    if text.startswith("﻿"):
        text = text[1:]
    # Bazen iki katli BOM (rare)
    text = text.lstrip("﻿")

    seg_sep = "'"
    elem_sep = "+"
    comp_sep = ":"
    esc = "?"

    # UNA segment varsa delimiter okuma (UNA:+.? ')
    text = text.lstrip()
    if text.startswith("UNA"):
        # UNA komp_sep elem_sep dec_mark esc seg_sep
        if len(text) >= 9:
            comp_sep = text[3]
            elem_sep = text[4]
            esc = text[6]
            seg_sep = text[8]
        # UNA segment'ini at
        text = text[9:].lstrip("\r\n ")

    delimiters_used = {
        "seg": repr(seg_sep), "elem": repr(elem_sep),
        "comp": repr(comp_sep), "esc": repr(esc),
    }

    # CR/LF temizle (segment ayraci ' veya \n olabilir farkli sistemlerde)
    text = text.replace("\r", "").replace("\n", "")

    # Segment ayir — escape karakterli ayraclari atla
    segments_raw = []
    buf = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == esc and i + 1 < len(text):
            buf.append(text[i + 1])
            i += 2
        elif c == seg_sep:
            if buf:
                segments_raw.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(c)
            i += 1
    if buf:
        leftover = "".join(buf).strip()
        if leftover:
            segments_raw.append(leftover)

    # Her raw segment -> Segment dataclass
    out: list[Segment] = []
    for s in segments_raw:
        if not s:
            continue
        elems_raw = _split_escaped(s, elem_sep, esc)
        if not elems_raw:
            continue
        tag = elems_raw[0].strip()
        elements = [
            _split_escaped(e, comp_sep, esc) for e in elems_raw[1:]
        ]
        out.append(Segment(tag=tag, elements=elements))
    return out, delimiters_used


def _split_escaped(s: str, sep: str, esc: str) -> list[str]:
    """Escape karakterli string'i delimiter ile boler."""
    parts: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == esc and i + 1 < len(s):
            buf.append(s[i + 1])
            i += 2
        elif c == sep:
            parts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(c)
            i += 1
    parts.append("".join(buf))
    return parts


# =====================================================
# Parser
# =====================================================

def parse_baplie(text: str) -> BaplieParseResult:
    """BAPLIE metnini parse eder, container listesi + meta doner."""
    result = BaplieParseResult()

    if not text or not text.strip():
        result.hata = "Bos icerik"
        return result

    try:
        segments, delim = tokenize_edifact(text)
    except Exception as e:
        result.hata = f"Tokenize hatasi: {e}"
        return result

    result.segment_sayisi = len(segments)
    result.delimiters = delim

    if not segments:
        result.hata = "Segment bulunamadi (delimiter sorunu olabilir — UNA kontrol et)"
        return result

    # Segment tag istatistikleri (debug icin)
    tag_counts: dict = {}
    for seg in segments:
        tag_counts[seg.tag] = tag_counts.get(seg.tag, 0) + 1
    result.segment_tag_counts = tag_counts

    current: Optional[BaplieContainer] = None

    for seg in segments:
        tag = seg.tag

        # Header bilgileri
        if tag == "UNB":
            result.sender = seg.elem(1, 0)
            result.receiver = seg.elem(2, 0)
        elif tag == "UNH":
            # UNH+REF+BAPLIE:D:00B:UN:SMDG20
            msg_type = seg.elem(1, 0)
            version = seg.elem(1, 1)
            release = seg.elem(1, 2)
            if msg_type == "BAPLIE":
                # Format mapping (yaygin SMDG versiyonlari)
                if version == "D" and release == "95B":
                    result.format = "BAPLIE_2_0"
                elif version == "D" and release == "00B":
                    result.format = "BAPLIE_2_2"
                elif version == "D" and release == "13B":
                    result.format = "BAPLIE_3_0"
                else:
                    result.format = f"BAPLIE_{version}_{release}"
            elif msg_type == "COARRI":
                result.format = "COARRI"
            elif msg_type == "MOVINS":
                result.format = "MOVINS"
            elif msg_type == "COPRAR":
                # COPRAR (Container Pre-Announcement) — Load/Discharge Order
                # Genelde slot bilgisi (LOC+147) icermez; acente bildirimi
                if version == "D" and release == "95B":
                    result.format = "COPRAR_D95B"
                elif version == "D" and release == "00B":
                    result.format = "COPRAR_D00B"
                elif version == "D" and release == "13B":
                    result.format = "COPRAR_D13B"
                else:
                    result.format = f"COPRAR_{version}_{release}"
        elif tag == "TDT":
            # TDT+20+VOY01+1+...+IMO_NO:11:103::VESSEL_NAME
            # COPRAR ornegi: TDT+20+616W+1++MAE:172:20+++V7A4670:103::ELISABETH P.
            #   element 7 = "V7A4670:103::ELISABETH P." (call_sign:103::vessel_name)
            result.voyage_no = seg.elem(1, 0)
            for idx in range(4, min(12, len(seg.elements))):
                comps = seg.elements[idx]
                if not comps or len(comps) < 2:
                    continue
                qual = comps[1] if len(comps) >= 2 else ""
                # IMO numarasi (qualifier 11)
                if qual == "11":
                    try:
                        result.vessel_imo = int(comps[0])
                    except (ValueError, TypeError):
                        pass
                    if len(comps) >= 5:
                        result.vessel_name = comps[4] or None
                # Call sign (qualifier 103) — vessel name 4. component
                elif qual == "103":
                    if len(comps) >= 4 and comps[3]:
                        result.vessel_name = comps[3]
                    elif len(comps) >= 5 and comps[4]:
                        result.vessel_name = comps[4]
        elif tag == "LOC":
            # Header LOC: 5=POL, 61=POD (BAPLIE), 9=POL, 11=POD (COPRAR)
            qual = seg.elem(0, 0)
            if current is None:
                if qual == "5" or qual == "9":
                    result.pol = seg.elem(1, 0)
                elif qual == "61" or qual == "11":
                    result.pod = seg.elem(1, 0)
            else:
                # Container LOC: 147=stowage, 9=POL, 11=POD
                if qual == "147":
                    code = seg.elem(1, 0)
                    if code:
                        current.slot_kodu = code
                        b, r, t = _parse_slot_kodu(code)
                        current.bay = b
                        current.row = r
                        current.tier = t
                        current.deck_ustu = (t is not None and t >= 60)
                elif qual == "9":
                    current.pol = seg.elem(1, 0)
                elif qual == "11":
                    current.pod = seg.elem(1, 0)
                elif qual == "7":
                    # COPRAR: place of delivery
                    current.place_of_delivery = seg.elem(1, 0)

        # Container record start
        elif tag == "EQD":
            # Onceki container'i listeye ekle
            if current is not None:
                result.konteynerler.append(current)
            # EQD+CN+CONT_NO+ISO_TIP:6346:5
            cont_no = seg.elem(1, 0).strip()
            iso_tip = seg.elem(2, 0)
            current = BaplieContainer(
                konteyner_no=cont_no,
                iso_tip=iso_tip if iso_tip else None,
            )
            # ISO tip'ten boy çıkar (22XX = 20', 42XX/4XXX = 40', L2XX = 45')
            if iso_tip:
                if iso_tip.startswith("2"):
                    current.boy_ft = 20
                elif iso_tip.startswith("4"):
                    current.boy_ft = 40
                elif iso_tip.startswith("L"):
                    current.boy_ft = 45
                # OOG tespit: iso_tip son hane 'P' platform veya '8'/'9' iceren ozel
                if len(iso_tip) >= 4 and iso_tip[3] in ("P", "U"):
                    current.is_oog = True
            # Status: full/empty (element 3 veya 5)
            status = seg.elem(5, 0) if len(seg.elements) > 5 else ""
            if status == "5":
                current.is_full = True
            elif status == "4":
                current.is_full = False

        elif tag == "MEA":
            # BAPLIE:  MEA+VGM++KGM:24500
            # COPRAR:  MEA+AAE+G+KGM:26720  (AAE qualifier + G attribute = gross)
            if current is None:
                continue
            qual = seg.elem(0, 0)
            sub_attr = seg.elem(1, 0)  # G/AET/N/...
            unit = seg.elem(2, 0)
            value = seg.elem(2, 1)
            is_weight = (
                qual in ("VGM", "AET", "WT", "G")  # BAPLIE qualifier
                or (qual == "AAE" and sub_attr in ("G", "AET", "WT", "VGM"))  # COPRAR
            )
            if is_weight and unit == "KGM" and value:
                try:
                    current.weight_kg = float(value)
                except ValueError:
                    pass

        elif tag == "DGS":
            # DGS+IMD+CLASS+UN_NO
            if current is None:
                continue
            current.is_dg = True
            cls = seg.elem(1, 0)
            un = seg.elem(2, 0)
            if cls:
                current.imdg_class = cls
            if un:
                current.un_no = un

        elif tag == "TMP":
            # TMP — reefer setting
            if current is None:
                continue
            current.is_reefer = True

        elif tag == "NAD":
            # NAD+CF+OPERATOR (carrier) — current container icin operator
            if current is None:
                continue
            qual = seg.elem(0, 0)
            if qual == "CF":
                current.operator_kod = seg.elem(1, 0)

        elif tag == "FTX":
            if current is None:
                continue
            # FTX+AAY+++text
            text_val = seg.elem(3, 0)
            if text_val:
                if current.ftx_notlar:
                    current.ftx_notlar += " | " + text_val
                else:
                    current.ftx_notlar = text_val

        elif tag == "RFF":
            # RFF+BN:BOOKING_NO — COPRAR booking number (container'a bagli)
            if current is None:
                continue
            qual = seg.elem(0, 0)
            ref_no = seg.elem(0, 1)
            if qual == "BN" and ref_no:
                current.booking_no = ref_no

        elif tag in ("UNT", "UNZ"):
            # End of message
            pass

    # Son container'i ekle
    if current is not None:
        result.konteynerler.append(current)

    return result


def _parse_slot_kodu(code: str) -> tuple[Optional[int], Optional[int], Optional[int]]:
    """Slot kodunu parse et: 'bbbrrtt' -> (bay, row, tier).

    Tipik formatlar:
        '0050286' -> bay=5, row=02, tier=86
        '0010204' -> bay=1, row=02, tier=04
    Daha kisa formatlar 7 haneye padle.
    """
    if not code:
        return None, None, None

    # Bazen LOC+147 daha az hane verir, sifir-pad
    code = re.sub(r"\D", "", code)  # sadece rakamlar
    if not code:
        return None, None, None
    code = code.zfill(7)
    if len(code) > 7:
        # 7 haneden uzunsa son 7'yi al
        code = code[-7:]

    try:
        bay = int(code[:3])
        row = int(code[3:5])
        tier = int(code[5:7])
        return bay, row, tier
    except ValueError:
        return None, None, None


def compute_hash(text: str) -> str:
    """SHA256 hex digest."""
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()
