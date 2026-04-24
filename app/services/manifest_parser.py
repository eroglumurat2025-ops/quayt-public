"""
Manifest Parser - Adapted from PortTrack for Quayt.
Parses Turkish Customs EDIFACT manifest files (TXT, PDF).
"""

import re
import os
import hashlib
from typing import Optional


def dosya_hash(filepath: str) -> str:
    """Calculate SHA256 hash of file for duplicate detection."""
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()


def bytes_hash(data: bytes) -> str:
    """Calculate SHA256 hash of bytes."""
    return hashlib.sha256(data).hexdigest()


# ISO 6346 Container Size/Type Codes
BOYUT_KOD_MAP = {
    # 20'
    '220': ('20', 'gp'), '224': ('20', 'gp'), '228': ('20', 'gp'),
    '230': ('20', 'gp'), '250': ('20', 'gp'), '288': ('20', 'gp'),
    '290': ('20', 'gp'), '302': ('20', 'gp'), '355': ('20', 'gp'),
    '003': ('20', 'gp'),
    # 40' GP
    '400': ('40', 'gp'), '420': ('40', 'gp'), '422': ('40', 'gp'),
    '720': ('40', 'gp'),
    # 40' HC
    '450': ('40', 'hc'), '508': ('40', 'hc'), '510': ('40', 'hc'),
    '728': ('40', 'hc'),
    # 40' Reefer
    '632': ('40', 'rf'), '640': ('40', 'rf'),
    # 40' Reefer HC
    '644': ('40', 'rh'), '645': ('40', 'rh'),
    '647': ('40', 'rh'), '648': ('40', 'rh'),
    # 40' Open Top
    '660': ('40', 'ot'), '664': ('40', 'ot'), '666': ('40', 'ot'),
    # 40' Flat Rack
    '680': ('40', 'fr'), '690': ('40', 'fr'), '700': ('40', 'fr'),
    # 20' Reefer
    '232': ('20', 'rf'), '235': ('20', 'rf'),
    # 20' Open Top
    '260': ('20', 'ot'), '264': ('20', 'ot'),
    # 20' Flat Rack
    '280': ('20', 'fr'),
    # 20' Tank
    '350': ('20', 'tk'),
    # 45'
    '950': ('45', 'hc'), '960': ('45', 'hc'),
}


def _boyut_tip_coz(kod: str) -> tuple:
    if kod in BOYUT_KOD_MAP:
        return BOYUT_KOD_MAP[kod]
    kod_str = str(kod)
    if kod_str.startswith('2') or kod_str.startswith('3'):
        return ('20', 'gp')
    elif kod_str.startswith(('4', '5', '6', '7')):
        return ('40', 'gp')
    elif kod_str.startswith('9') or kod_str.startswith('L'):
        return ('45', 'hc')
    return ('20', 'gp')


def _imo_kontrol(yuk_cinsi: str) -> bool:
    if not yuk_cinsi:
        return False
    yuk = yuk_cinsi.upper()
    return bool(re.search(
        r'IMO\s+\d|UN\s*\d{4}|DANGEROUS|HAZARDOUS|FLAMMABLE|EXPLOSIVE|CORROSIVE|TOXIC',
        yuk
    ))


def parse_edifact_txt(filepath: str) -> dict:
    lines = None
    for enc in ('iso-8859-9', 'cp1254', 'latin-1', 'utf-8'):
        try:
            with open(filepath, 'r', encoding=enc) as f:
                lines = [l.strip() for l in f.readlines()]
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    if lines is None:
        with open(filepath, 'r', encoding='latin-1', errors='replace') as f:
            lines = [l.strip() for l in f.readlines()]
    return parse_edifact_lines(lines)


def parse_edifact_lines(lines: list) -> dict:
    """
    Parse EDIFACT lines into structured manifest data.
    """
    manifesto_no = ''
    gemi_adi = ''
    sefer_no = ''
    imo_no = ''
    tarih = ''
    acente = ''
    acente_vkn = ''
    pol = ''
    pod = ''
    
    bl_list = []
    current_bl = None
    current_container = None
    
    for line in lines:
        parts = line.rstrip(';').split(';')
        tag = parts[0] if parts else ''
        
        # HDE — Header Entity (manifesto number)
        # Format: HDE;PORT_CODE;***;YEAR/NUMBER;SIRA;
        if tag == 'HDE' and len(parts) >= 4:
            manifesto_no = parts[3] if len(parts) > 3 else ''
        
        # DTM — Date
        if tag == 'DTM' and len(parts) >= 2 and not tarih:
            tarih = parts[1]
        
        # NAD — Name and Address
        if tag == 'NAD' and len(parts) >= 5:
            rol = parts[1]
            if rol == 'AE':
                acente_vkn = parts[3] if len(parts) > 3 else ''
                acente = parts[4] if len(parts) > 4 else ''
            elif rol == 'AQ' and current_bl is not None:
                current_bl['shipper'] = parts[2] if len(parts) > 2 else ''
            elif rol == 'AT' and current_bl is not None:
                current_bl['consignee'] = parts[2] if len(parts) > 2 else ''
            elif rol == 'AC' and current_bl is not None:
                current_bl['notify'] = parts[2] if len(parts) > 2 else ''
        
        # TDT — Transport Details
        if tag == 'TDT' and len(parts) >= 5:
            imo_no = parts[2] if len(parts) > 2 else ''
            gemi_adi = parts[3] if len(parts) > 3 else ''
            sefer_no = parts[4] if len(parts) > 4 else ''
        
        # LOC — Location
        if tag == 'LOC' and len(parts) >= 3:
            loc_kod = parts[1]
            if loc_kod == '9':
                pol = parts[2] if len(parts) > 2 else ''
            elif loc_kod == '45':
                pod = parts[2] if len(parts) > 2 else ''
            elif loc_kod == '220' and current_bl is not None and len(parts) > 2 and parts[2] == 'D':
                current_bl['boyut_kod'] = '220'
                tip, sinif = _boyut_tip_coz('220')
                current_bl['tip'] = tip
                current_bl['sinif'] = sinif
            elif current_bl is not None and len(parts) > 2 and parts[2] == 'D':
                current_bl['boyut_kod'] = loc_kod
                tip, sinif = _boyut_tip_coz(loc_kod)
                current_bl['tip'] = tip
                current_bl['sinif'] = sinif
        
        # RFF — Reference (BL start)
        if tag == 'RFF' and len(parts) >= 4 and parts[1] == 'AAM':
            bl_no = parts[4] if len(parts) > 4 and parts[4] else parts[3]
            current_bl = {
                'bl_no': bl_no,
                'sira': parts[2] if len(parts) > 2 else '',
                'boyut_kod': '',
                'tip': '20',
                'sinif': 'gp',
                'shipper': '',
                'consignee': '',
                'notify': '',
                'konteynerler': [],
            }
            bl_list.append(current_bl)
            current_container = None
        
        # GID — Goods Info
        if tag == 'GID' and current_bl is not None and len(parts) >= 3:
            current_container = {
                'konteyner_no': '',
                'muhur_no': '',
                'agirlik_kg': 0.0,
                'yuk_cinsi': '',
                'gtip': '',
                'imo': False,
                'bos': False,
                'kap_adet': parts[2] if len(parts) > 2 else '',
                'kap_tip': parts[3] if len(parts) > 3 else '',
            }
            current_bl['konteynerler'].append(current_container)
        
        # MEA — Weight
        if tag == 'MEA' and current_container is not None and len(parts) >= 3:
            try:
                current_container['agirlik_kg'] = float(parts[2])
            except (ValueError, IndexError):
                pass
        
        # PCI — Container no + seal
        if tag == 'PCI' and current_container is not None and len(parts) >= 2:
            current_container['konteyner_no'] = parts[1]
            if len(parts) > 2:
                current_container['muhur_no'] = parts[2]
        
        # ETX — Cargo description
        if tag == 'ETX' and current_container is not None and len(parts) >= 2:
            current_container['gtip'] = parts[1]
            if len(parts) > 2:
                current_container['yuk_cinsi'] = parts[2][:500]
            current_container['imo'] = _imo_kontrol(current_container['yuk_cinsi'])
    
    # Empty container detection
    for bl in bl_list:
        for k in bl['konteynerler']:
            yuk = (k.get('yuk_cinsi') or '').upper()
            if 'EMPTY' in yuk or 'BOS' in yuk or 'BOŞ' in yuk:
                k['bos'] = True
    
    return {
        'manifesto_no': manifesto_no.strip(),
        'gemi_adi': gemi_adi.strip(),
        'sefer_no': sefer_no.strip(),
        'imo_no': imo_no.strip(),
        'tarih': tarih.strip(),
        'acente': acente.strip(),
        'acente_vkn': acente_vkn.strip(),
        'pol': pol.strip(),
        'pod': pod.strip(),
        'bl_sayisi': len(bl_list),
        'konteyner_sayisi': sum(len(bl['konteynerler']) for bl in bl_list),
        'bl_list': bl_list,
    }


def parse_manifest_bytes(data: bytes, dosya_adi: str = '') -> dict:
    ext = os.path.splitext(dosya_adi)[1].lower() if dosya_adi else '.txt'
    
    if ext in ('.txt', '.edi', ''):
        text = None
        for enc in ('iso-8859-9', 'cp1254', 'latin-1', 'utf-8'):
            try:
                text = data.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        if text is None:
            text = data.decode('latin-1', errors='replace')
        lines = [l.strip() for l in text.split('\n')]
        return parse_edifact_lines(lines)
    elif ext == '.pdf':
        raise NotImplementedError("PDF parser henuz eklenmedi")
    elif ext in ('.xlsx', '.xls'):
        raise NotImplementedError("Excel parser henuz eklenmedi")
    else:
        raise ValueError(f"Desteklenmeyen format: {ext}")


def parse_manifest_file(filepath: str) -> dict:
    ext = os.path.splitext(filepath)[1].lower()
    if ext in ('.txt', '.edi', ''):
        return parse_edifact_txt(filepath)
    elif ext == '.pdf':
        raise NotImplementedError("PDF parser henuz eklenmedi")
    elif ext in ('.xlsx', '.xls'):
        raise NotImplementedError("Excel parser henuz eklenmedi")
    else:
        raise ValueError(f"Desteklenmeyen format: {ext}")