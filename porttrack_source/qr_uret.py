"""
QR Kod Üretimi — PortTrack hesapları için benzersiz QR kod oluşturur.
Gerekli: pip install qrcode pillow
"""

import qrcode
import json
import os
import io
import base64
from datetime import datetime


QR_KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'qr')
os.makedirs(QR_KLASOR, exist_ok=True)


def qr_veri_olustur(hesap):
    """QR kod içeriğini JSON olarak hazırla"""
    return json.dumps({
        'sys': 'porttrack',
        'ref': hesap.get('ref_no', ''),
        'id': hesap.get('id', 0),
        'usd': round(hesap.get('genel_toplam_usd', 0) or 0, 2),
        'tl': round(hesap.get('genel_toplam_tl', 0) or 0, 0),
        'mus': (hesap.get('musteri', '') or '')[:40],
        'gemi': (hesap.get('gemi_adi', '') or '')[:20],
        'tarih': (hesap.get('olusturma', '') or '')[:10],
    }, ensure_ascii=False)


def qr_dosya_yolu(ref_no):
    """QR kod dosya yolunu döndür"""
    guvenliad = ref_no.replace('/', '_').replace('\\', '_')
    return os.path.join(QR_KLASOR, f'{guvenliad}.png')


def qr_uret(hesap):
    """QR kodu oluştur ve dosyaya kaydet. Dosya yolunu döndürür."""
    ref_no = hesap.get('ref_no', '')
    if not ref_no:
        return None

    veri = qr_veri_olustur(hesap)

    qr = qrcode.QRCode(
        version=None,  # otomatik boyut
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(veri)
    qr.make(fit=True)

    img = qr.make_image(fill_color='black', back_color='white')

    dosya = qr_dosya_yolu(ref_no)
    img.save(dosya)
    return dosya


def qr_base64(hesap):
    """QR kodu base64 string olarak döndür (HTML img src için)"""
    ref_no = hesap.get('ref_no', '')
    if not ref_no:
        return None

    veri = qr_veri_olustur(hesap)

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(veri)
    qr.make(fit=True)

    img = qr.make_image(fill_color='black', back_color='white')

    buffer = io.BytesIO()
    img.save(buffer, format='PNG')
    buffer.seek(0)
    b64 = base64.b64encode(buffer.read()).decode('utf-8')
    return f'data:image/png;base64,{b64}'


def qr_varmi(ref_no):
    """QR kod dosyası var mı kontrol et"""
    return os.path.exists(qr_dosya_yolu(ref_no))
