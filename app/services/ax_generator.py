"""
AX (Microsoft Dynamics) code generator for Quayt services.
Generates unique, meaningful codes like ALP-KYB-40G.

Code structure:
  ALP-{CATEGORY_CODE}-{SPECIFIC_CODE}[-{SEQ}]

Examples:
  Dolu 40' GP bosaltma       → ALP-KYB-40G
  Bos 20' bosaltma            → ALP-KYB-20B
  Reefer 40' yukleme          → ALP-KYB-40R
  Dolu ardiye 20'             → ALP-ARD-20D
  Konteyner muayene           → ALP-TER-MUY
  TIR giris                   → ALP-TER-TIR
  24h Gozetim                 → ALP-GUV-24H
"""

from typing import Optional
from sqlalchemy.orm import Session
import unicodedata
import re

from app.models import Service, ServiceCategory


# Sinif abbreviations
SINIF_KISA = {
    "gp": "G",      # General Purpose
    "hc": "G",      # High Cube (same price group as GP)
    "rf": "R",      # Reefer
    "rh": "R",      # Reefer HC (same as RF)
    "ot": "O",      # Open Top
    "fr": "F",      # Flat Rack
    "tk": "T",      # Tank
    "oog": "O",     # Out of Gauge (treated like OT/FR)
    "iso": "I",     # ISO special
    "bd": "B",      # Break-bulk dish
}

# Status abbreviations
DURUM_KISA = {
    "dolu": "D",
    "bos": "B",
}

# Islem abbreviations
ISLEM_KISA = {
    "bosalt": "YB",      # Yukleme/Bosaltma (general)
    "yukle": "YB",
    "tekrar": "YB",
    "bos_yb": "YB",
    "ardiye": "ARD",
    "shifting": "SHF",
    "muayene": "MUY",
    "tir": "TIR",
    "xray": "XRY",
    "istif": "IST",
    "emniyet": "EMN",
    "izleme": "IZL",
    "yikama": "YIK",
    "ic_dolum": "DOL",
    "ic_bosalt": "BOS",
    "reefer_ic": "REF",
    "bos_bekleme": "BEK",
    "gozetim": "GOZ",
    "kapi": "KAP",
}


def _slugify(text: str, max_len: int = 3) -> str:
    """
    Convert text to uppercase slug with only A-Z and 0-9.
    'Konteyner Muayene' → 'KOM'
    """
    if not text:
        return "X"
    
    # Remove Turkish diacritics
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c))
    
    # Replace Turkish chars
    tr_map = str.maketrans('çğıiöşüÇĞIİÖŞÜ', 'cgiiIosCGIIOSU')
    text = text.translate(tr_map)
    
    # Uppercase, only alphanumeric
    text = re.sub(r'[^A-Z0-9]', '', text.upper())
    
    # Take first word's first 3 chars
    return text[:max_len] if text else "X"


def _sinif_kod(sinif: Optional[str]) -> str:
    """Get single-char code for sinif."""
    if not sinif:
        return ""
    return SINIF_KISA.get(sinif.lower(), "X")


def _durum_kod(durum: Optional[str]) -> str:
    """Get single-char code for durum."""
    if not durum:
        return ""
    return DURUM_KISA.get(durum.lower(), "")


def generate_ax_kodu(
    db: Session,
    category_kod: str,
    hizmet_adi: str,
    kont_tip: Optional[str] = None,
    kont_sinif: Optional[str] = None,
    durum: Optional[str] = None,
    islem: Optional[str] = None,
) -> str:
    """
    Generate a unique AX code for a service.
    
    Format: ALP-{CAT}-{DETAIL}
    
    Detail logic:
      - If kont_tip + kont_sinif + durum all provided → "40GD" (40', GP, Dolu)
      - If kont_tip + kont_sinif → "40G"
      - If just kont_tip → "40"
      - If islem → abbreviation from ISLEM_KISA
      - Otherwise → first 3 letters of hizmet_adi
    
    If generated code exists, adds -01, -02 suffix.
    """
    parts = ["ALP", category_kod.upper()]
    
    # Build detail part
    detail = ""
    
    if kont_tip:
        detail += kont_tip  # "20", "40", "45"
        if kont_sinif:
            detail += _sinif_kod(kont_sinif)  # "G", "R", "O"
        if durum:
            detail += _durum_kod(durum)  # "D", "B"
    elif islem and islem.lower() in ISLEM_KISA:
        detail = ISLEM_KISA[islem.lower()]
    else:
        detail = _slugify(hizmet_adi)
    
    if not detail:
        detail = "XXX"
    
    parts.append(detail)
    base_code = "-".join(parts)
    
    # Uniqueness check
    existing = db.query(Service).filter(Service.ax_kodu == base_code).first()
    if not existing:
        return base_code
    
    # Try with suffix
    for i in range(1, 100):
        candidate = f"{base_code}-{i:02d}"
        if not db.query(Service).filter(Service.ax_kodu == candidate).first():
            return candidate
    
    raise ValueError(f"Could not generate unique AX code for {base_code}")


def regenerate_ax_kodu(db: Session, service: Service) -> str:
    """Regenerate AX code for an existing service (e.g., when category changes)."""
    category = db.query(ServiceCategory).filter(
        ServiceCategory.id == service.category_id
    ).first()
    if not category:
        raise ValueError(f"Category not found for service {service.id}")
    
    # Infer kont info from hizmet_kodu if structured
    # (Legacy codes like "kont_bosalt_40_gp" can be parsed)
    kont_tip = None
    kont_sinif = None
    durum = None
    
    parts = service.hizmet_kodu.split("_")
    if len(parts) >= 3:
        # Try to extract from service code pattern
        for p in parts:
            if p in ("20", "40", "45"):
                kont_tip = p
            elif p in ("gp", "hc", "rf", "rh", "oog", "ot", "fr", "tk"):
                kont_sinif = p
            elif p in ("dolu", "bos"):
                durum = p
    
    return generate_ax_kodu(
        db, category.kod, service.hizmet_adi,
        kont_tip=kont_tip, kont_sinif=kont_sinif, durum=durum,
    )