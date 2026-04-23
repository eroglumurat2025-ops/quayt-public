"""
Alport İzmir Alsancak Liman Hizmetleri Tarifesi — 2024
Kaynak: L/2023-3 Genelgesi (2024-01-01 – 2024-12-31)
"""

TANIM = {
    'yil':       2024,
    'genelge':   'L/2023-3',
    'baslangic': '2024-01-01',
    'bitis':     '2024-12-31',
    'liman':     'İzmir Alsancak Liman İşletmesi',
}

# ── Konteyner Yükleme / Boşaltma ─────────────────────────────────────────────
KONTEYNER_YB = {
    # Standart (GP/HC/TK)
    'kont_bosalt_20': {'ad': "Dolu kont. boşaltma 20'",   'birim': 100.0},
    'kont_bosalt_40': {'ad': "Dolu kont. boşaltma 40'",   'birim': 110.0},
    'kont_yukle_20':  {'ad': "Dolu kont. yükleme 20'",    'birim': 65.0},
    'kont_yukle_40':  {'ad': "Dolu kont. yükleme 40'",    'birim': 90.0},
    'kont_bos_yb_20': {'ad': "Boş kont. yük/boş 20'",    'birim': 30.0},
    'kont_bos_yb_40': {'ad': "Boş kont. yük/boş 40'",    'birim': 45.0},
    'kont_tekrar_20': {'ad': "Tekrar sevk 20'",            'birim': 65.0},
    'kont_tekrar_40': {'ad': "Tekrar sevk 40'",            'birim': 90.0},
    # Reefer (RF/RH)
    'kont_bosalt_20rf': {'ad': "Reefer boşaltma 20'",     'birim': 110.0},
    'kont_bosalt_40rf': {'ad': "Reefer boşaltma 40'",     'birim': 140.0},
    'kont_yukle_20rf':  {'ad': "Reefer yükleme 20'",      'birim': 95.0},
    'kont_yukle_40rf':  {'ad': "Reefer yükleme 40'",      'birim': 115.0},
    'kont_bos_yb_rf':   {'ad': "Boş reefer yük/boş",      'birim': 50.0},
    # OOG/OT/FR — standart baz (+ OOG_EK_ORAN % uygulanır)
    'kont_bosalt_20oog': {'ad': "OOG boşaltma 20'",       'birim': 100.0},
    'kont_bosalt_40oog': {'ad': "OOG boşaltma 40'",       'birim': 110.0},
    'kont_yukle_20oog':  {'ad': "OOG yükleme 20'",        'birim': 65.0},
    'kont_yukle_40oog':  {'ad': "OOG yükleme 40'",        'birim': 90.0},
    # Geriye uyumluluk
    'kont_bosalt': {'ad': 'Dolu konteyner boşaltma (gemi→liman)', 'birim': 100.0},
    'kont_yukle':  {'ad': 'Dolu konteyner yükleme (liman→gemi)',  'birim': 65.0},
    'kont_bos_yb': {'ad': 'Boş konteyner yükleme/boşaltma',       'birim': 30.0},
    'kont_tekrar': {'ad': 'Tekrar sevk dolu konteyner',            'birim': 65.0},
}

ACENTE_CEKICI_BASLANGIC = '2025-10-01'
ACENTE_CEKICI = {
    'dolu_ve_40bos': 6.0,
    'bos_20':        3.0,
}

# ── Konteyner Ardiye ─────────────────────────────────────────────────────────
KONTEYNER_ARDIYE = {
    '20_dolu': {'d1': 6.0,  'd2': 10.0, 'esik': 15.0},
    '40_dolu': {'d1': 10.0, 'd2': 15.0, 'esik': 15.0},
    '20_bos':  {'d1': 4.0,  'd2': 4.0,  'esik': 999},
    '40_bos':  {'d1': 6.0,  'd2': 6.0,  'esik': 999},
    '20_dolu_rf': {'d1': 10.0, 'd2': 15.0, 'esik': 15.0},
    '40_dolu_rf': {'d1': 15.0, 'd2': 22.0, 'esik': 15.0},
    '20_bos_rf':  {'d1': 6.0, 'd2': 6.0, 'esik': 999},
    '40_bos_rf':  {'d1': 9.0, 'd2': 9.0, 'esik': 999},
}

KONTEYNER_ARDIYE_MUAFIYET = {
    'ithal':   0.0,
    'ihrac':   6.0,
    'bos':     15.0,
    'transit': 21.0,
    'vagon':   3.0,
}

# ── Genel Kargo ──────────────────────────────────────────────────────────────
GK_YB_ESAS = 6.0
GK_KABO    = 3.0
GK_ARDIYE  = {'ithal': 0.5, 'diger': 0.3}
GK_ARDIYE_MUAFIYET = {'ithal': 0, 'diger': 5.0}

def gk_skala(ton):
    if ton <= 25000:   return 6
    if ton <= 50000:   return 5.5
    if ton <= 75000:   return 5
    if ton <= 100000:  return 4.5
    if ton <= 125000:  return 4
    if ton <= 150000:  return 3.5
    return 3

# ── Dökme Katı ───────────────────────────────────────────────────────────────
DK_YB_ESAS = 4.0
DK_KABO    = 2.5
DK_ARDIYE  = {'ithal': 1.0, 'diger': 0.25}
DK_ARDIYE_MUAFIYET = {'ithal': 0, 'diger': 10.0}

def dk_skala(ton, rejim='ithal'):
    ithal = rejim.lower() in ('ithal', 'ithalat')
    if ton <= 200000:  return 4.0
    if ton <= 300000:  return 3.75 if ithal else 3.50
    if ton <= 400000:  return 3.50 if ithal else 3.25
    if ton <= 500000:  return 3.25 if ithal else 3.00
    return 3.00 if ithal else 2.75

# ── Proje Kargo ──────────────────────────────────────────────────────────────
PK_YB_ESAS = 8.0
PK_ARDIYE  = {'d1': 3.0, 'd2': 4.0, 'esik': 15}

# ── Terminal ─────────────────────────────────────────────────────────────────
TERMINAL = {
    'ic_dolum':       {'ad': 'İç dolum (stuffing)',           '20': 70.0,  '40': 140.0},
    'ic_bosalt':      {'ad': 'İç boşaltım (stripping)',       '20': 100.0, '40': 170.0},
    'reefer_ic':      {'ad': 'Reefer iç dolum/boşaltım',      '20': 140.0, '40': 210.0},
    'muayene':        {'ad': 'Konteyner muayenesi',            'sabit': 8.0},
    'arac_muayene':   {'ad': 'Araç muayenesi',                 'sabit': 4.0},
    'xray':           {'ad': 'X-Ray harici kontrol',           'sabit': 10.0},
    'istif':          {'ad': 'İstif sağlama/çözme',            'sabit': 5.5},
    'emniyet':        {'ad': 'Emniyet kilidi takma/sökme',     'sabit': 5.5},
    'tir':            {'ad': 'TIR giriş/çıkış',                'sabit': 25.0},
    'izleme':         {'ad': 'Konteyner izleme',               'sabit': 20.0},
    'yikama_dolu':    {'ad': 'Konteyner yıkama (dolu)',         'sabit': 50.0},
    'yikama_bos':     {'ad': 'Konteyner yıkama (boş)',          'sabit': 20.0},
    'saglamlastirma': {'ad': 'Sağlamlaştırma',                 'sabit': 20.0},
    'bos_bekleme':    {'ad': 'Boş bekleme',                    'sabit': 30.0},
}

# ── Gemi ─────────────────────────────────────────────────────────────────────
BARINMA = {'ticari': 60.0, 'askeri': 100.0}

PALAMAR = {
    'kabotaj': {'sabit': 11.0, 'artim': 6.0},
    'diger':   {'sabit': 22.0,   'artim': 11.0},
}

GEMI = {
    'ambar_gemi':   {'ad': 'Ambar kapağı aç/kapa (gemi üstü)', 'sabit': 30.0},
    'ambar_rihtim': {'ad': 'Ambar kapağı rıhtıma indir/yükle', 'sabit': 60.0},
}

# ── Atık ─────────────────────────────────────────────────────────────────────
ATIK = {
    'slop':    {'ad': 'Atık — Slop',          'eur': 1.5},
    'sintine': {'ad': 'Atık — Sintine/yağ',   'eur': 35.0},
    'ekiv':    {'ad': 'Atık — Marpol Ek-IV',  'eur': 15.0},
    'ekv':     {'ad': 'Atık — Marpol Ek-V',   'eur': 25.0},
}
KONT_ATIK = {'20': 4.0, '40': 8.0}

# ── Yolcu / ISPS ─────────────────────────────────────────────────────────────
ISPS_YOLCU  = 1.0
YOLCU_GIRIS = 1.0
YOLCU_CIKIS = 5.0

# ── Şifting ve Limbo ─────────────────────────────────────────────────────────
SHIFTING = {
    'kont_shift_dolu':  {'ad': 'Dolu konteyner şifting',  'birim': 40.0},
    'kont_shift_bos':   {'ad': 'Boş konteyner şifting',   'birim': 20.0},
    'gk_shift':         {'ad': 'Genel kargo şifting',     'birim': 3.0},
    'dk_shift':         {'ad': 'Dökme katı şifting',      'birim': 2.0},
    'gk_limbo':         {'ad': 'Genel kargo limbo',       'birim': 3.0},
    'dk_limbo':         {'ad': 'Dökme katı limbo',        'birim': 2.0},
    'kont_limbo':       {'ad': 'Konteyner limbo',         'birim': 40.0},
}

# ── Reefer ve OOG Ek Ücretler ────────────────────────────────────────────────
REEFER_ELEKTRIK = 45.0  # $/baglanti
OOG_EK_ORAN    = 20.0       # % ek ucret

# ── Elleçleme ────────────────────────────────────────────────────────────────
ELLECLEME = {
    'el_ind_20': {'ad': 'Elleçleme İndirme 20\' (GP/HC)', 'birim': 30.0},
    'el_ind_40': {'ad': 'Elleçleme İndirme 40\' (GP/HC)', 'birim': 20.0},
    'el_ind_20rf': {'ad': 'Elleçleme İndirme 20\' (Reefer)', 'birim': 20.0},
    'el_ind_40rf': {'ad': 'Elleçleme İndirme 40\' (Reefer)', 'birim': 20.0},
    'el_ind_20oog': {'ad': 'Elleçleme İndirme 20\' (OOG)', 'birim': 20.0},
    'el_ind_40oog': {'ad': 'Elleçleme İndirme 40\' (OOG)', 'birim': 20.0},
    'el_yuk_20': {'ad': 'Elleçleme Yükleme 20\' (GP/HC)', 'birim': 20.0},
    'el_yuk_40': {'ad': 'Elleçleme Yükleme 40\' (GP/HC)', 'birim': 20.0},
    'el_yuk_20rf': {'ad': 'Elleçleme Yükleme 20\' (Reefer)', 'birim': 20.0},
    'el_yuk_40rf': {'ad': 'Elleçleme Yükleme 40\' (Reefer)', 'birim': 20.0},
    'el_yuk_20oog': {'ad': 'Elleçleme Yükleme 20\' (OOG)', 'birim': 20.0},
    'el_yuk_40oog': {'ad': 'Elleçleme Yükleme 40\' (OOG)', 'birim': 20.0},
    'el_akt_20': {'ad': 'Elleçleme Aktarma 20\' (GP/HC)', 'birim': 20.0},
    'el_akt_40': {'ad': 'Elleçleme Aktarma 40\' (GP/HC)', 'birim': 20.0},
    'el_akt_20rf': {'ad': 'Elleçleme Aktarma 20\' (Reefer)', 'birim': 20.0},
    'el_akt_40rf': {'ad': 'Elleçleme Aktarma 40\' (Reefer)', 'birim': 20.0},
    'el_akt_20oog': {'ad': 'Elleçleme Aktarma 20\' (OOG)', 'birim': 20.0},
    'el_akt_40oog': {'ad': 'Elleçleme Aktarma 40\' (OOG)', 'birim': 20.0},
}
