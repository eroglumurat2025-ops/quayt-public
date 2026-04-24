"""
Manifesto Parser — Gümrük EDIFACT manifesto dosyalarını parse eder
TXT ve PDF formatlarını destekler.
Konteyner no, boyut, tip, ağırlık, seal no, yük cinsi çıkarır.
"""

import re
import os
import hashlib


def dosya_hash(filepath):
    """Dosyanın SHA256 hash'ini hesapla — duplicate kontrolü için"""
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()


# ── ISO 6346 Konteyner Boyut/Tip Kodları ────────────────────────────────────

BOYUT_KOD_MAP = {
    # 20'
    '220': ('20', 'gp'),
    '224': ('20', 'gp'),
    '228': ('20', 'gp'),
    '230': ('20', 'gp'),
    '250': ('20', 'gp'),
    '288': ('20', 'gp'),
    '290': ('20', 'gp'),
    '302': ('20', 'gp'),
    '355': ('20', 'gp'),
    '003': ('20', 'gp'),
    # 40' GP
    '400': ('40', 'gp'),
    '420': ('40', 'gp'),
    '422': ('40', 'gp'),
    '720': ('40', 'gp'),
    # 40' HC
    '450': ('40', 'hc'),
    '508': ('40', 'hc'),
    '510': ('40', 'hc'),
    '728': ('40', 'hc'),
    # 40' Reefer
    '632': ('40', 'rf'),
    '640': ('40', 'rf'),
    # 40' Reefer HC
    '644': ('40', 'rh'),
    '645': ('40', 'rh'),
    '647': ('40', 'rh'),
    '648': ('40', 'rh'),
    # 40' Open Top
    '660': ('40', 'ot'),
    '664': ('40', 'ot'),
    '666': ('40', 'ot'),
    # 40' Flat Rack
    '680': ('40', 'fr'),
    '690': ('40', 'fr'),
    '700': ('40', 'fr'),
    # 20' Reefer
    '232': ('20', 'rf'),
    '235': ('20', 'rf'),
    # 20' Open Top
    '260': ('20', 'ot'),
    '264': ('20', 'ot'),
    # 20' Flat Rack
    '280': ('20', 'fr'),
    # 20' Tank
    '350': ('20', 'tk'),
    # 45'
    '950': ('45', 'hc'),
    '960': ('45', 'hc'),
}


def _boyut_tip_coz(kod):
    """ISO boyut kodunu (20/40, gp/rf/hc/ot/fr/tk) olarak çöz"""
    if kod in BOYUT_KOD_MAP:
        return BOYUT_KOD_MAP[kod]

    # Bilinmeyen kod — ilk rakamdan tahmin et
    kod_str = str(kod)
    if kod_str.startswith('2') or kod_str.startswith('3'):
        return ('20', 'gp')
    elif kod_str.startswith('4') or kod_str.startswith('5') or \
         kod_str.startswith('6') or kod_str.startswith('7'):
        return ('40', 'gp')
    elif kod_str.startswith('9') or kod_str.startswith('L'):
        return ('45', 'hc')
    return ('20', 'gp')  # fallback


def _imo_kontrol(yuk_cinsi):
    """Yük cinsinden IMO tehlikeli madde olup olmadığını kontrol et"""
    if not yuk_cinsi:
        return False
    yuk = yuk_cinsi.upper()
    return bool(re.search(r'IMO\s+\d|UN\s*\d{4}|DANGEROUS|HAZARDOUS|FLAMMABLE|EXPLOSIVE|CORROSIVE|TOXIC', yuk))


# ── EDIFACT TXT Parser ──────────────────────────────────────────────────────

def parse_txt(filepath):
    """
    Gümrük EDIFACT formatındaki TXT manifesto dosyasını parse eder.
    Döner: {gemi_adi, sefer_no, tarih, bl_list: [{bl_no, boyut, tip, konteynerler: [...]}]}
    """
    # Encoding tespiti: önce iso-8859-9 (Türkçe), sonra latin-1 fallback
    for enc in ('iso-8859-9', 'cp1254', 'latin-1', 'utf-8'):
        try:
            with open(filepath, 'r', encoding=enc) as f:
                lines = [l.strip() for l in f.readlines()]
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    else:
        with open(filepath, 'r', encoding='latin-1', errors='replace') as f:
            lines = [l.strip() for l in f.readlines()]

    gemi_adi = ''
    sefer_no = ''
    tarih = ''
    acente = ''

    bl_list = []
    current_bl = None
    current_container = None

    for line in lines:
        parts = line.rstrip(';').split(';')
        tag = parts[0] if parts else ''

        # ── Header bilgileri ──
        if tag == 'TDT' and len(parts) >= 4:
            sefer_no = parts[2] if len(parts) > 2 else ''
            gemi_adi = parts[3] if len(parts) > 3 else ''

        if tag == 'DTM' and len(parts) >= 2 and not tarih:
            tarih = parts[1]

        if tag == 'NAD' and len(parts) >= 5 and parts[1] == 'AE':
            acente = parts[4] if len(parts) > 4 else ''

        # ── Yeni BL bloğu ──
        if tag == 'RFF' and len(parts) >= 4 and parts[1] == 'AAM':
            bl_no = parts[4] if len(parts) > 4 and parts[4] else parts[3]
            current_bl = {
                'bl_no':        bl_no,
                'sira':         parts[2],
                'boyut_kod':    '',
                'boyut':        '20',
                'tip':          'gp',
                'shipper':      '',
                'consignee':    '',
                'notify':       '',
                'konteynerler': [],
            }
            bl_list.append(current_bl)
            current_container = None

        # ── LOC — konteyner boyut/tip kodu ──
        if tag == 'LOC' and current_bl is not None and len(parts) >= 3:
            kod = parts[1]
            if kod not in ('9', '45', '51', '52', '53') and len(parts) > 2 and parts[2] == 'D':
                current_bl['boyut_kod'] = kod
                boyut, tip = _boyut_tip_coz(kod)
                current_bl['boyut'] = boyut
                current_bl['tip'] = tip

        # ── NAD — taraflar ──
        if tag == 'NAD' and current_bl is not None and len(parts) >= 3:
            rol = parts[1]
            if rol == 'AQ':
                current_bl['shipper'] = parts[2]
            elif rol == 'AT':
                current_bl['consignee'] = parts[2]
            elif rol == 'AC':
                current_bl['notify'] = parts[2]

        # ── GID — konteyner satır başlangıcı ──
        if tag == 'GID' and current_bl is not None and len(parts) >= 3:
            current_container = {
                'konteyner_no': '',
                'seal_no':      '',
                'agirlik_kg':   0.0,
                'yuk_cinsi':    '',
                'gtip':         '',
                'imo':          False,
                'kap_adet':     parts[2] if len(parts) > 2 else '',
                'kap_tip':      parts[3] if len(parts) > 3 else '',
            }
            current_bl['konteynerler'].append(current_container)

        # ── MEA — ağırlık ──
        if tag == 'MEA' and current_container is not None and len(parts) >= 3:
            try:
                current_container['agirlik_kg'] = float(parts[2])
            except (ValueError, IndexError):
                pass

        # ── PCI — konteyner no + seal ──
        if tag == 'PCI' and current_container is not None and len(parts) >= 2:
            current_container['konteyner_no'] = parts[1]
            if len(parts) > 2:
                current_container['seal_no'] = parts[2]

        # ── ETX — yük cinsi ──
        if tag == 'ETX' and current_container is not None and len(parts) >= 2:
            current_container['gtip'] = parts[1]
            if len(parts) > 2:
                current_container['yuk_cinsi'] = parts[2][:120]
            current_container['imo'] = _imo_kontrol(current_container.get('yuk_cinsi', ''))

    # Boş konteyner tespiti
    for bl in bl_list:
        for k in bl['konteynerler']:
            yuk = (k.get('yuk_cinsi') or '').upper()
            if 'EMPTY' in yuk or 'BOS' in yuk or 'BOŞ' in yuk:
                k['bos'] = True
            else:
                k['bos'] = False

    return {
        'gemi_adi':        gemi_adi.strip(),
        'sefer_no':        sefer_no.strip(),
        'tarih':           tarih.strip(),
        'acente':          acente.strip(),
        'bl_sayisi':       len(bl_list),
        'konteyner_sayisi': sum(len(bl['konteynerler']) for bl in bl_list),
        'bl_list':         bl_list,
    }


# ── Ana parse fonksiyonu ─────────────────────────────────────────────────────

def parse_manifesto(filepath):
    """
    Manifesto dosyasını parse eder. TXT ve PDF destekler.
    """
    ext = os.path.splitext(filepath)[1].lower()

    if ext == '.txt':
        return parse_txt(filepath)
    elif ext == '.pdf':
        # PDF desteği — ileride eklenecek
        # pdfplumber ile text çıkarıp parse_txt mantığı uygulanabilir
        raise ValueError('PDF manifesto desteği henüz eklenmedi. TXT formatında yükleyin.')
    else:
        raise ValueError(f'Desteklenmeyen dosya formatı: {ext}')
