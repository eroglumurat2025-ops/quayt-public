"""
Rapor üretici — PDF (ReportLab) + Excel (openpyxl)
Türkçe karakter: DejaVuSans (Linux) / Calibri-Arial (Windows)
PDF: A4 Yatay (Landscape)
"""
import os
from datetime import datetime
from config import Config


def _font_yukle():
    """Türkçe destekli font kaydet. (normal, bold) döndür."""
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import glob as _glob

        reg = pdfmetrics.getRegisteredFontNames

        if 'TRFont' not in reg():
            bulunan = False
            # Linux DejaVu
            for p in _glob.glob('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
                pdfmetrics.registerFont(TTFont('TRFont', p))
                bulunan = True; break
            # Windows
            if not bulunan:
                windir = os.environ.get('WINDIR', os.path.join('C:', os.sep, 'Windows'))
                for fn in ('calibri.ttf','arial.ttf','tahoma.ttf','verdana.ttf'):
                    p = os.path.join(windir, 'Fonts', fn)
                    if os.path.exists(p):
                        pdfmetrics.registerFont(TTFont('TRFont', p)); break

        if 'TRFontBold' not in reg():
            for p in _glob.glob('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
                pdfmetrics.registerFont(TTFont('TRFontBold', p)); break
            if 'TRFontBold' not in reg():
                windir = os.environ.get('WINDIR', os.path.join('C:', os.sep, 'Windows'))
                for fn in ('calibrib.ttf','arialbd.ttf','tahomabd.ttf','verdanab.ttf'):
                    p = os.path.join(windir, 'Fonts', fn)
                    if os.path.exists(p):
                        pdfmetrics.registerFont(TTFont('TRFontBold', p)); break

        r = reg()
        F  = 'TRFont'     if 'TRFont'     in r else 'Helvetica'
        FB = 'TRFontBold' if 'TRFontBold' in r else 'Helvetica-Bold'
        return F, FB
    except Exception:
        return 'Helvetica', 'Helvetica-Bold'


def _fmt(n):
    try:    return f"{float(n):,.2f}"
    except (ValueError, TypeError): return "0,00"


# ── PDF Hesap Raporu (A4 Yatay) ─────────────────────────────────────────────

def pdf_hesap_raporu(hesap, kalemler, dosya_yolu):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                    Paragraph, Spacer, HRFlowable)
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_RIGHT

    os.makedirs(os.path.dirname(dosya_yolu), exist_ok=True)
    F, FB = _font_yukle()
    MAVI = colors.HexColor('#185FA5')
    GRI  = colors.HexColor('#F8F8F6')
    ss   = getSampleStyleSheet()

    def s(ad, **kw):
        kw.setdefault('fontName', F)
        return ParagraphStyle(ad, parent=ss['Normal'], **kw)

    doc = SimpleDocTemplate(dosya_yolu, pagesize=landscape(A4),
                            topMargin=1.2*cm, bottomMargin=1.2*cm,
                            leftMargin=1.5*cm, rightMargin=1.5*cm)
    hikaye = []

    # Başlık — QR kod ile birlikte 2 sütunlu düzen
    from reportlab.platypus import Image
    qr_cell = ''
    try:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from qr_uret import qr_dosya_yolu, qr_uret
        qr_dosya = qr_dosya_yolu(hesap.get('ref_no',''))
        # QR yoksa oluştur
        if not os.path.exists(qr_dosya):
            qr_uret(dict(hesap))
        if os.path.exists(qr_dosya):
            qr_cell = Image(qr_dosya, width=2.5*cm, height=2.5*cm)
    except Exception as e:
        qr_cell = ''

    baslik_sol = [
        [Paragraph(Config.LIMAN_ADI,
            s('bas', fontSize=15, fontName=FB, textColor=MAVI, spaceAfter=2))],
        [Paragraph(
            f"Hizmet Hesap Raporu  ·  {Config.GENELGE}  ·  {Config.TARIFE_YILI}",
            s('alt', fontSize=9, textColor=colors.grey))],
        [Paragraph(f"Referans: <b>{hesap.get('ref_no','')}</b>",
            s('ref', fontSize=11, textColor=MAVI, spaceBefore=4))],
    ]
    baslik_tablo = Table([[
        Table(baslik_sol, colWidths=[18*cm]),
        qr_cell if qr_cell else ''
    ]], colWidths=[18*cm, 4*cm])
    baslik_tablo.setStyle(TableStyle([
        ('VALIGN', (0,0),(-1,-1), 'TOP'),
        ('ALIGN',  (1,0),(1,0), 'RIGHT'),
    ]))
    hikaye.append(baslik_tablo)
    hikaye.append(HRFlowable(width='100%', thickness=2, color=MAVI, spaceAfter=8))

    # Bilgi tablosu
    grt = hesap.get('gemi_grt') or '—'
    nrt = hesap.get('gemi_nrt') or '—'
    bilgi = [
        ['Referans No:',  hesap.get('ref_no',''),      'Tarih:',     str(hesap.get('olusturma',''))[:16]],
        ['Müşteri:',      hesap.get('musteri') or '—', 'Kullanıcı:', hesap.get('kullanici_adi','—')],
        ['Gemi Adı:',     hesap.get('gemi_adi') or '—','Sefer No:',  hesap.get('sefer_no') or '—'],
        ['Geliş / Gidiş:',f"{hesap.get('gemi_gelis','—')} → {hesap.get('gemi_gidis','—')}",
                          'GRT / NRT:', f"{grt} / {nrt}"],
        ['Açıklama:',     hesap.get('aciklama') or '—','Durum:',     hesap.get('durum','').title()],
        ['KDV:',          f"%{int(hesap.get('kdv_pct',0))}",
                          'Kur:',       f"1 USD = {hesap.get('kur_usd_tl',38.5)} TL"],
    ]
    bt = Table(bilgi, colWidths=[3*cm, 9*cm, 2.5*cm, 8*cm])
    bt.setStyle(TableStyle([
        ('FONTNAME',  (0,0),(-1,-1), F),
        ('FONTNAME',  (1,0),(1,-1), FB),
        ('FONTSIZE',  (0,0),(-1,-1), 8.5),
        ('TEXTCOLOR', (0,0),(0,-1), colors.grey),
        ('TEXTCOLOR', (2,0),(2,-1), colors.grey),
        ('BACKGROUND',(0,0),(-1,-1), GRI),
        ('GRID',      (0,0),(-1,-1), 0.3, colors.lightgrey),
        ('ROWPADDING',(0,0),(-1,-1), 4),
    ]))
    hikaye.append(bt)
    hikaye.append(Spacer(1, 8))

    # Kalemler
    hikaye.append(Paragraph('Hizmet Kalemleri',
        s('bol', fontSize=9, fontName=FB, textColor=MAVI, spaceBefore=4, spaceAfter=4)))

    thead = [['#', 'Hizmet Açıklaması', 'Tip', 'Miktar', 'Birim ($)', 'Tutar ($)', 'Tutar (TL)']]
    trows = []
    for i, k in enumerate(kalemler, 1):
        acik_text = k.get('aciklama') or k.get('hizmet_adi','')
        kont_no = k.get('konteyner_no')
        if kont_no:
            acik_text += f"<br/><font size=7 color='#185FA5'>📦 {kont_no}"
            if k.get('bl_no'):
                acik_text += f" · BL: {k['bl_no']}"
            if k.get('seal_no'):
                acik_text += f" · Seal: {k['seal_no']}"
            acik_text += "</font>"
        acik = Paragraph(acik_text, s('ak', fontSize=8))
        trows.append([
            str(i), acik,
            k.get('kont_tip') or '—',
            f"{float(k.get('miktar',0)):.2f} {k.get('miktar_birim','adet')}",
            _fmt(k.get('birim_fiyat',0)),
            _fmt(k.get('tutar_usd',0)),
            _fmt(k.get('tutar_tl',0)),
        ])

    kt = Table(thead+trows,
               colWidths=[0.8*cm, 10*cm, 1.5*cm, 3.2*cm, 2.8*cm, 3*cm, 3.2*cm],
               repeatRows=1)
    kt.setStyle(TableStyle([
        ('BACKGROUND',    (0,0),(-1,0), MAVI),
        ('TEXTCOLOR',     (0,0),(-1,0), colors.white),
        ('FONTNAME',      (0,0),(-1,0), FB),
        ('FONTNAME',      (0,1),(-1,-1), F),
        ('FONTSIZE',      (0,0),(-1,-1), 8),
        ('ALIGN',         (3,0),(-1,-1), 'RIGHT'),
        ('ALIGN',         (0,0),(0,-1), 'CENTER'),
        ('ROWPADDING',    (0,0),(-1,-1), 4),
        ('GRID',          (0,0),(-1,-1), 0.3, colors.lightgrey),
        ('ROWBACKGROUNDS',(0,1),(-1,-1), [colors.white, GRI]),
        ('VALIGN',        (0,0),(-1,-1), 'MIDDLE'),
    ]))
    hikaye.append(kt)
    hikaye.append(Spacer(1, 8))

    # Özet
    kdv_pct = float(hesap.get('kdv_pct',0))
    ara     = float(hesap.get('toplam_usd',0))
    kdv     = float(hesap.get('kdv_usd',0))
    genel   = float(hesap.get('genel_toplam_usd',0))
    genel_tl= float(hesap.get('genel_toplam_tl',0))
    kur     = float(hesap.get('kur_usd_tl',38.5))

    ozrows = [['Ara Toplam', f"$ {_fmt(ara)}", f"₺ {_fmt(ara*kur)}"]]
    if kdv_pct > 0:
        ozrows.append([f"KDV (%{kdv_pct:.0f})", f"$ {_fmt(kdv)}", f"₺ {_fmt(kdv*kur)}"])
    ozrows.append(['GENEL TOPLAM', f"$ {_fmt(genel)}", f"₺ {_fmt(genel_tl)}"])
    ozrows.append([f"Kur: 1 USD = {kur} TL  |  EUR/USD: {hesap.get('kur_eur_usd',1.08)}", '', ''])

    ot = Table(ozrows, colWidths=[7*cm, 4.5*cm, 5.5*cm], hAlign='RIGHT')
    ot.setStyle(TableStyle([
        ('FONTNAME',  (0,0),(-1,-1), F),
        ('FONTNAME',  (0,-2),(-1,-2), FB),
        ('FONTSIZE',  (0,0),(-1,-2), 9),
        ('FONTSIZE',  (0,-2),(-1,-2), 11),
        ('FONTSIZE',  (0,-1),(-1,-1), 7),
        ('TEXTCOLOR', (0,-2),(-1,-2), MAVI),
        ('TEXTCOLOR', (0,-1),(-1,-1), colors.grey),
        ('ALIGN',     (1,0),(2,-1), 'RIGHT'),
        ('LINEABOVE', (0,-2),(-1,-2), 1.5, MAVI),
        ('GRID',      (0,0),(-1,-3), 0.3, colors.lightgrey),
        ('ROWPADDING',(0,0),(-1,-1), 4),
    ]))
    hikaye.append(ot)

    hikaye.append(Spacer(1, 10))
    hikaye.append(HRFlowable(width='100%', thickness=0.5, color=colors.lightgrey))
    hikaye.append(Paragraph(
        f"Rapor: {datetime.now().strftime('%d.%m.%Y %H:%M')}  ·  PortTrack  ·  {Config.LIMAN_ADI}",
        s('ft', fontSize=6.5, textColor=colors.grey)))

    doc.build(hikaye)
    return dosya_yolu


# ── PDF Gün Sonu Raporu (A4 Yatay) ──────────────────────────────────────────

def pdf_gun_sonu_raporu(tarih, hesaplar, kullanici_ozeti, dosya_yolu):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                    Paragraph, Spacer, HRFlowable)
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    os.makedirs(os.path.dirname(dosya_yolu), exist_ok=True)
    F, FB = _font_yukle()
    MAVI = colors.HexColor('#185FA5')
    GRI  = colors.HexColor('#F8F8F6')
    ss   = getSampleStyleSheet()

    def s(ad, **kw):
        kw.setdefault('fontName', F)
        return ParagraphStyle(ad, parent=ss['Normal'], **kw)

    doc = SimpleDocTemplate(dosya_yolu, pagesize=landscape(A4),
                            topMargin=1.2*cm, bottomMargin=1.2*cm,
                            leftMargin=1.5*cm, rightMargin=1.5*cm)
    hikaye = []

    hikaye.append(Paragraph(Config.LIMAN_ADI,
        s('b', fontSize=15, fontName=FB, textColor=MAVI, spaceAfter=2)))
    hikaye.append(Paragraph(f"Gün Sonu Raporu  —  {tarih}",
        s('a', fontSize=10, textColor=colors.grey)))
    hikaye.append(HRFlowable(width='100%', thickness=2, color=MAVI, spaceAfter=10))

    # Kullanıcı özeti
    hikaye.append(Paragraph('Kullanıcı Bazlı Özet',
        s('k', fontSize=10, fontName=FB, textColor=MAVI, spaceAfter=4)))

    khead = [['Kullanıcı', 'Hesap Sayısı', 'Toplam (USD)', 'Toplam (TL)']]
    krows = [[u['ad_soyad'], str(u['hesap_sayisi']),
               f"$ {_fmt(u['toplam_usd'])}", f"₺ {_fmt(u['toplam_tl'])}"]
              for u in kullanici_ozeti]
    gt_usd = sum(float(u['toplam_usd']) for u in kullanici_ozeti)
    gt_tl  = sum(float(u['toplam_tl'])  for u in kullanici_ozeti)
    krows.append(['TOPLAM', str(sum(u['hesap_sayisi'] for u in kullanici_ozeti)),
                  f"$ {_fmt(gt_usd)}", f"₺ {_fmt(gt_tl)}"])

    ktbl = Table(khead+krows, colWidths=[8*cm, 4*cm, 5*cm, 6*cm])
    ktbl.setStyle(TableStyle([
        ('BACKGROUND',    (0,0),(-1,0), MAVI),
        ('TEXTCOLOR',     (0,0),(-1,0), colors.white),
        ('FONTNAME',      (0,0),(-1,0), FB),
        ('FONTNAME',      (0,1),(-1,-2), F),
        ('FONTNAME',      (0,-1),(-1,-1), FB),
        ('TEXTCOLOR',     (0,-1),(-1,-1), MAVI),
        ('FONTSIZE',      (0,0),(-1,-1), 9),
        ('ALIGN',         (1,0),(-1,-1), 'RIGHT'),
        ('ROWPADDING',    (0,0),(-1,-1), 4),
        ('GRID',          (0,0),(-1,-1), 0.3, colors.lightgrey),
        ('ROWBACKGROUNDS',(0,1),(-1,-2), [colors.white, GRI]),
        ('LINEABOVE',     (0,-1),(-1,-1), 1, MAVI),
    ]))
    hikaye.append(ktbl)
    hikaye.append(Spacer(1, 14))

    # Hesap listesi
    hikaye.append(Paragraph('Hesap Listesi',
        s('h', fontSize=10, fontName=FB, textColor=MAVI, spaceAfter=4)))

    hhead = [['Ref No','Kullanıcı','Müşteri','Gemi / Sefer',
               'Tarih','Saat','Durum','Toplam (USD)','Toplam (TL)']]
    hrows = []
    for h in hesaplar:
        gs = (h.get('gemi_adi') or '')
        if h.get('sefer_no'): gs += f" / {h['sefer_no']}"
        hrows.append([
            h.get('ref_no',''), h.get('kullanici_adi','—'),
            h.get('musteri') or '—', gs or '—',
            str(h.get('olusturma',''))[:10],
            str(h.get('olusturma',''))[11:16],
            h.get('durum','').title(),
            f"$ {_fmt(h.get('genel_toplam_usd',0))}",
            f"₺ {_fmt(h.get('genel_toplam_tl',0))}",
        ])

    htbl = Table(hhead+hrows,
                 colWidths=[3.2*cm,3.5*cm,3.5*cm,4.5*cm,
                             2.5*cm,1.5*cm,2.3*cm,3.5*cm,3.5*cm],
                 repeatRows=1)
    htbl.setStyle(TableStyle([
        ('BACKGROUND',    (0,0),(-1,0), MAVI),
        ('TEXTCOLOR',     (0,0),(-1,0), colors.white),
        ('FONTNAME',      (0,0),(-1,0), FB),
        ('FONTNAME',      (0,1),(-1,-1), F),
        ('FONTSIZE',      (0,0),(-1,-1), 7.5),
        ('ALIGN',         (7,0),(-1,-1), 'RIGHT'),
        ('ROWPADDING',    (0,0),(-1,-1), 3),
        ('GRID',          (0,0),(-1,-1), 0.3, colors.lightgrey),
        ('ROWBACKGROUNDS',(0,1),(-1,-1), [colors.white, GRI]),
    ]))
    hikaye.append(htbl)

    hikaye.append(Spacer(1, 10))
    hikaye.append(HRFlowable(width='100%', thickness=0.5, color=colors.lightgrey))
    hikaye.append(Paragraph(
        f"Rapor: {datetime.now().strftime('%d.%m.%Y %H:%M')}  ·  PortTrack  ·  {Config.LIMAN_ADI}",
        s('ft', fontSize=6.5, textColor=colors.grey)))

    doc.build(hikaye)
    return dosya_yolu


# ── Excel Hesap Raporu ───────────────────────────────────────────────────────

def excel_hesap_raporu(hesap, kalemler, dosya_yolu):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    os.makedirs(os.path.dirname(dosya_yolu), exist_ok=True)
    wb = Workbook(); ws = wb.active; ws.title = "Hesap Detayı"
    MAVI="185FA5"; GRI="F8F8F6"

    def mavi_d(): return PatternFill("solid", fgColor=MAVI)
    def gri_d():  return PatternFill("solid", fgColor=GRI)
    def b():
        s=Side(style='thin',color='DDDDDD')
        return Border(left=s,right=s,top=s,bottom=s)
    def f(bold=False,color="000000",size=9):
        return Font(bold=bold,color=color,name='Calibri',size=size)

    ws.merge_cells('A1:G1')
    ws['A1'] = Config.LIMAN_ADI
    ws['A1'].font = f(True,MAVI,14); ws['A1'].alignment=Alignment(horizontal='center')
    ws.merge_cells('A2:G2')
    ws['A2'] = f"Hizmet Hesap Raporu  ·  {Config.GENELGE}  ·  {Config.TARIFE_YILI}"
    ws['A2'].font = f(False,"888888",9); ws['A2'].alignment=Alignment(horizontal='center')

    # QR kod ekle - sağ üst köşe
    try:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from qr_uret import qr_dosya_yolu, qr_uret as _qr_uret
        from openpyxl.drawing.image import Image as XLImage
        qr_dosya = qr_dosya_yolu(hesap.get('ref_no',''))
        if not os.path.exists(qr_dosya):
            _qr_uret(dict(hesap))
        if os.path.exists(qr_dosya):
            img = XLImage(qr_dosya)
            img.width = 90
            img.height = 90
            ws.add_image(img, 'H1')
    except Exception as e:
        pass

    grt=hesap.get('gemi_grt') or '—'; nrt=hesap.get('gemi_nrt') or '—'
    bilgi=[
        ('Referans No:', hesap.get('ref_no',''),        'Tarih:',     str(hesap.get('olusturma',''))[:16]),
        ('Müşteri:',     hesap.get('musteri') or '—',   'Kullanıcı:', hesap.get('kullanici_adi','—')),
        ('Gemi Adı:',    hesap.get('gemi_adi') or '—',  'Sefer No:',  hesap.get('sefer_no') or '—'),
        ('Geliş→Gidiş:', f"{hesap.get('gemi_gelis','—')} → {hesap.get('gemi_gidis','—')}",
                                                         'GRT/NRT:',   f"{grt}/{nrt}"),
        ('Açıklama:',    hesap.get('aciklama') or '—',  'Durum:',     hesap.get('durum','').title()),
        ('KDV:',         f"%{int(hesap.get('kdv_pct',0))}", 'Kur:', f"1 USD={hesap.get('kur_usd_tl',38.5)} TL"),
    ]
    for r,(l1,v1,l2,v2) in enumerate(bilgi,4):
        for c,val in enumerate([l1,v1,l2,v2],1):
            h=ws.cell(row=r,column=c,value=val)
            h.fill=gri_d(); h.border=b()
            h.font=f(c==2,"888888" if c in(1,3) else "000000")

    bas=11
    for c,lbl in enumerate(['#','Hizmet Açıklaması','Tip','Miktar','Birim ($)','Tutar ($)','Tutar (TL)'],1):
        h=ws.cell(row=bas,column=c,value=lbl)
        h.fill=mavi_d(); h.font=f(True,"FFFFFF"); h.border=b()
        h.alignment=Alignment(horizontal='center')

    for i,k in enumerate(kalemler,1):
        r=bas+i
        acik_text = k.get('aciklama') or k.get('hizmet_adi','')
        kont_no = k.get('konteyner_no')
        if kont_no:
            acik_text += f"\n📦 {kont_no}"
            if k.get('bl_no'): acik_text += f" · BL: {k['bl_no']}"
            if k.get('seal_no'): acik_text += f" · Seal: {k['seal_no']}"
        for c,val in enumerate([
            i, acik_text,
            k.get('kont_tip') or '—',
            f"{float(k.get('miktar',0)):.2f} {k.get('miktar_birim','adet')}",
            float(k.get('birim_fiyat',0)),
            float(k.get('tutar_usd',0)),
            float(k.get('tutar_tl',0)),
        ],1):
            h=ws.cell(row=r,column=c,value=val)
            h.fill=gri_d() if i%2==0 else PatternFill()
            h.border=b(); h.font=f()
            if c in(5,6,7):
                h.number_format='#,##0.00'
                h.alignment=Alignment(horizontal='right')
            if c==2: h.alignment=Alignment(wrap_text=True)

    oz_r=bas+len(kalemler)+2
    kdv_pct=float(hesap.get('kdv_pct',0))
    ozet=[('Ara Toplam (USD)', float(hesap.get('toplam_usd',0)))]
    if kdv_pct>0: ozet.append((f"KDV (%{kdv_pct:.0f})", float(hesap.get('kdv_usd',0))))
    ozet.append(('GENEL TOPLAM (USD)', float(hesap.get('genel_toplam_usd',0))))
    ozet.append(('GENEL TOPLAM (TL)',  float(hesap.get('genel_toplam_tl',0))))
    for i,(lbl,val) in enumerate(ozet):
        t=i>=len(ozet)-2
        ws.cell(row=oz_r+i,column=5,value=lbl).font=f(t,MAVI if t else "000000")
        h=ws.cell(row=oz_r+i,column=6,value=val)
        h.number_format='#,##0.00'; h.alignment=Alignment(horizontal='right')
        h.font=f(t,MAVI if t else "000000")

    for i,w in enumerate([5,42,6,16,14,16,18],1):
        ws.column_dimensions[get_column_letter(i)].width=w

    wb.save(dosya_yolu)
    return dosya_yolu


# ── Excel Gün Sonu Raporu ────────────────────────────────────────────────────

def excel_gun_sonu_raporu(tarih, hesaplar, kullanici_ozeti, dosya_yolu):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    os.makedirs(os.path.dirname(dosya_yolu), exist_ok=True)
    wb=Workbook(); MAVI="185FA5"; GRI="F8F8F6"

    def mavi_d(): return PatternFill("solid",fgColor=MAVI)
    def gri_d():  return PatternFill("solid",fgColor=GRI)
    def b():
        s=Side(style='thin',color='DDDDDD')
        return Border(left=s,right=s,top=s,bottom=s)

    # Sayfa 1: Kullanıcı Özeti
    ws1=wb.active; ws1.title="Kullanıcı Özeti"
    ws1.merge_cells('A1:D1')
    ws1['A1']=f"Gün Sonu Raporu  —  {tarih}  ·  {Config.LIMAN_ADI}"
    ws1['A1'].font=Font(bold=True,size=13,color=MAVI,name='Calibri')
    ws1['A1'].alignment=Alignment(horizontal='center')

    for c,b_ in enumerate(['Kullanıcı','Hesap Sayısı','Toplam (USD)','Toplam (TL)'],1):
        h=ws1.cell(row=3,column=c,value=b_)
        h.fill=mavi_d(); h.font=Font(color="FFFFFF",bold=True,name='Calibri')
        h.border=b(); h.alignment=Alignment(horizontal='center')

    for i,u in enumerate(kullanici_ozeti,1):
        r=3+i
        for c,val in enumerate([u['ad_soyad'],u['hesap_sayisi'],
                                  float(u['toplam_usd']),float(u['toplam_tl'])],1):
            h=ws1.cell(row=r,column=c,value=val)
            h.fill=gri_d() if i%2==0 else PatternFill()
            h.border=b(); h.font=Font(name='Calibri')
            if c in(3,4): h.number_format='#,##0.00'; h.alignment=Alignment(horizontal='right')

    gt_r=3+len(kullanici_ozeti)+1
    ws1.cell(row=gt_r,column=1,value='TOPLAM').font=Font(bold=True,color=MAVI,name='Calibri')
    ws1.cell(row=gt_r,column=2,value=sum(u['hesap_sayisi'] for u in kullanici_ozeti)).font=Font(bold=True,name='Calibri')
    for c,val in [(3,sum(float(u['toplam_usd']) for u in kullanici_ozeti)),
                   (4,sum(float(u['toplam_tl'])  for u in kullanici_ozeti))]:
        h=ws1.cell(row=gt_r,column=c,value=val)
        h.font=Font(bold=True,color=MAVI,name='Calibri')
        h.number_format='#,##0.00'; h.alignment=Alignment(horizontal='right')

    for col,w in zip('ABCD',[28,15,18,18]):
        ws1.column_dimensions[col].width=w

    # Sayfa 2: Hesap Listesi
    ws2=wb.create_sheet("Hesap Listesi")
    bas2=['Ref No','Kullanıcı','Müşteri','Gemi Adı','Sefer No',
           'Tarih','Saat','Durum','Toplam USD','Toplam TL']
    for c,b_ in enumerate(bas2,1):
        h=ws2.cell(row=1,column=c,value=b_)
        h.fill=mavi_d(); h.font=Font(color="FFFFFF",bold=True,name='Calibri')
        h.border=b(); h.alignment=Alignment(horizontal='center')

    for i,h in enumerate(hesaplar,1):
        r=1+i
        for c,val in enumerate([
            h.get('ref_no',''), h.get('kullanici_adi','—'),
            h.get('musteri') or '—', h.get('gemi_adi') or '—',
            h.get('sefer_no') or '—', str(h.get('olusturma',''))[:10],
            str(h.get('olusturma',''))[11:16], h.get('durum','').title(),
            float(h.get('genel_toplam_usd',0)), float(h.get('genel_toplam_tl',0)),
        ],1):
            hu=ws2.cell(row=r,column=c,value=val)
            hu.fill=gri_d() if i%2==0 else PatternFill()
            hu.border=b(); hu.font=Font(size=9,name='Calibri')
            if c in(9,10): hu.number_format='#,##0.00'; hu.alignment=Alignment(horizontal='right')

    for col,w in zip('ABCDEFGHIJ',[14,16,18,18,14,12,8,12,16,16]):
        ws2.column_dimensions[col].width=w

    wb.save(dosya_yolu)
    return dosya_yolu


# ─────────────────────────────────────────────────────────────────────────────
# Vezne Raporları
# ─────────────────────────────────────────────────────────────────────────────
def pdf_vezne_raporu(odemeler, tarih1, tarih2, ozet, yontem_ozet, kullanici_ozet, dosya_yolu):
    """Vezne/tahsilat raporu PDF"""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                    Paragraph, Spacer, HRFlowable, PageBreak)
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    os.makedirs(os.path.dirname(dosya_yolu), exist_ok=True)
    F, FB = _font_yukle()
    MAVI = colors.HexColor('#185FA5')
    YESIL = colors.HexColor('#27500A')
    GRI  = colors.HexColor('#F8F8F6')
    ss   = getSampleStyleSheet()

    def s(ad, **kw):
        kw.setdefault('fontName', F)
        return ParagraphStyle(ad, parent=ss['Normal'], **kw)

    doc = SimpleDocTemplate(dosya_yolu, pagesize=landscape(A4),
                            topMargin=1.2*cm, bottomMargin=1.2*cm,
                            leftMargin=1.5*cm, rightMargin=1.5*cm)
    hikaye = []

    # Başlık
    hikaye.append(Paragraph(Config.LIMAN_ADI,
        s('bas', fontSize=15, fontName=FB, textColor=MAVI, spaceAfter=2)))
    hikaye.append(Paragraph(
        f"Vezne Tahsilat Raporu  ·  {tarih1} → {tarih2}",
        s('alt', fontSize=11, textColor=colors.grey, spaceAfter=4)))
    hikaye.append(HRFlowable(width='100%', thickness=2, color=MAVI, spaceAfter=10))

    # Genel Özet
    hikaye.append(Paragraph("Genel Özet", s('h', fontSize=13, fontName=FB, textColor=MAVI, spaceAfter=6)))
    ozet_tbl = [
        ['İşlem Sayısı:', str(len(odemeler)),
         'Toplam USD:', f"$ {ozet.get('toplam_usd',0):,.2f}"],
        ['Tarih Aralığı:', f"{tarih1} → {tarih2}",
         'Toplam TL:', f"₺ {ozet.get('toplam_tl',0):,.0f}"],
    ]
    t = Table(ozet_tbl, colWidths=[4*cm, 7*cm, 4*cm, 7*cm])
    t.setStyle(TableStyle([
        ('FONTNAME', (0,0),(-1,-1), F),
        ('FONTSIZE', (0,0),(-1,-1), 10),
        ('FONTNAME', (0,0),(0,-1), FB),
        ('FONTNAME', (2,0),(2,-1), FB),
        ('BACKGROUND', (0,0),(-1,-1), GRI),
        ('BOX', (0,0),(-1,-1), 0.5, colors.grey),
        ('INNERGRID', (0,0),(-1,-1), 0.25, colors.grey),
        ('VALIGN', (0,0),(-1,-1), 'MIDDLE'),
        ('LEFTPADDING', (0,0),(-1,-1), 6),
        ('TOPPADDING', (0,0),(-1,-1), 5),
        ('BOTTOMPADDING', (0,0),(-1,-1), 5),
    ]))
    hikaye.append(t)
    hikaye.append(Spacer(1, 12))

    # Yöntem bazlı özet
    if yontem_ozet:
        hikaye.append(Paragraph("Ödeme Yöntemi Bazlı Özet",
            s('h', fontSize=13, fontName=FB, textColor=MAVI, spaceAfter=6)))
        ym_tbl = [['Yöntem', 'İşlem', 'Toplam (USD)', 'Toplam (TL)']]
        YONTEM_ADLARI = {'nakit':'Nakit','havale':'Havale/EFT','kart':'Kredi Kartı','cek':'Çek','mahsup':'Mahsup'}
        for y, d in sorted(yontem_ozet.items(), key=lambda x: -x[1]['usd']):
            ym_tbl.append([
                YONTEM_ADLARI.get(y, y),
                str(d['sayi']),
                f"$ {d['usd']:,.2f}",
                f"₺ {d['tl']:,.0f}",
            ])
        t = Table(ym_tbl, colWidths=[5*cm, 3*cm, 5*cm, 5*cm])
        t.setStyle(TableStyle([
            ('FONTNAME', (0,0),(-1,-1), F),
            ('FONTSIZE', (0,0),(-1,-1), 10),
            ('BACKGROUND', (0,0),(-1,0), MAVI),
            ('TEXTCOLOR', (0,0),(-1,0), colors.white),
            ('FONTNAME', (0,0),(-1,0), FB),
            ('GRID', (0,0),(-1,-1), 0.5, colors.grey),
            ('ALIGN', (1,0),(-1,-1), 'RIGHT'),
            ('VALIGN', (0,0),(-1,-1), 'MIDDLE'),
            ('LEFTPADDING', (0,0),(-1,-1), 6),
            ('TOPPADDING', (0,0),(-1,-1), 5),
            ('BOTTOMPADDING', (0,0),(-1,-1), 5),
        ]))
        hikaye.append(t)
        hikaye.append(Spacer(1, 12))

    # Kullanıcı bazlı özet
    if kullanici_ozet:
        hikaye.append(Paragraph("Kullanıcı Bazlı Özet",
            s('h', fontSize=13, fontName=FB, textColor=MAVI, spaceAfter=6)))
        ku_tbl = [['Kullanıcı', 'İşlem', 'Toplam (USD)', 'Toplam (TL)']]
        for k, d in sorted(kullanici_ozet.items(), key=lambda x: -x[1]['usd']):
            ku_tbl.append([k, str(d['sayi']),
                f"$ {d['usd']:,.2f}", f"₺ {d['tl']:,.0f}"])
        t = Table(ku_tbl, colWidths=[6*cm, 3*cm, 5*cm, 5*cm])
        t.setStyle(TableStyle([
            ('FONTNAME', (0,0),(-1,-1), F),
            ('FONTSIZE', (0,0),(-1,-1), 10),
            ('BACKGROUND', (0,0),(-1,0), MAVI),
            ('TEXTCOLOR', (0,0),(-1,0), colors.white),
            ('FONTNAME', (0,0),(-1,0), FB),
            ('GRID', (0,0),(-1,-1), 0.5, colors.grey),
            ('ALIGN', (1,0),(-1,-1), 'RIGHT'),
            ('VALIGN', (0,0),(-1,-1), 'MIDDLE'),
            ('LEFTPADDING', (0,0),(-1,-1), 6),
            ('TOPPADDING', (0,0),(-1,-1), 5),
            ('BOTTOMPADDING', (0,0),(-1,-1), 5),
        ]))
        hikaye.append(t)
        hikaye.append(Spacer(1, 12))

    # Detay liste
    if odemeler:
        hikaye.append(PageBreak())
        hikaye.append(Paragraph("Tüm Tahsilatlar — Detay",
            s('h', fontSize=13, fontName=FB, textColor=MAVI, spaceAfter=6)))
        YONTEM_ADLARI = {'nakit':'Nakit','havale':'Havale','kart':'Kart','cek':'Çek','mahsup':'Mahsup'}
        TIP_ADLARI = {'tam':'Tam','kismi':'Kısmi','avans':'Avans'}

        det = [['Makbuz', 'Tarih / Saat', 'Ref No', 'Müşteri',
                'Tip', 'Yöntem', 'USD', 'TL', 'Kullanıcı']]
        for o in odemeler:
            det.append([
                o.get('makbuz_no',''),
                (o.get('olusturma','') or '')[:16],
                o.get('ref_no','') or '—',
                (o.get('musteri','') or '—')[:25],
                TIP_ADLARI.get(o.get('odeme_tipi',''), o.get('odeme_tipi','')),
                YONTEM_ADLARI.get(o.get('odeme_yontemi',''), o.get('odeme_yontemi','')),
                f"$ {o.get('tutar_usd',0) or 0:,.2f}",
                f"₺ {o.get('tutar_tl',0) or 0:,.0f}",
                (o.get('kullanici_adi','') or '')[:15],
            ])
        t = Table(det, colWidths=[2.6*cm, 3*cm, 3*cm, 4.5*cm, 1.5*cm, 1.8*cm, 2.6*cm, 2.6*cm, 3*cm])
        t.setStyle(TableStyle([
            ('FONTNAME', (0,0),(-1,-1), F),
            ('FONTSIZE', (0,0),(-1,-1), 8),
            ('BACKGROUND', (0,0),(-1,0), MAVI),
            ('TEXTCOLOR', (0,0),(-1,0), colors.white),
            ('FONTNAME', (0,0),(-1,0), FB),
            ('GRID', (0,0),(-1,-1), 0.3, colors.grey),
            ('ALIGN', (6,1),(7,-1), 'RIGHT'),
            ('VALIGN', (0,0),(-1,-1), 'MIDDLE'),
            ('LEFTPADDING', (0,0),(-1,-1), 4),
            ('TOPPADDING', (0,0),(-1,-1), 3),
            ('BOTTOMPADDING', (0,0),(-1,-1), 3),
            ('ROWBACKGROUNDS', (0,1),(-1,-1), [colors.white, GRI]),
        ]))
        hikaye.append(t)

    # İmza alanı
    hikaye.append(Spacer(1, 30))
    imza_tbl = [['', '', ''],
                ['Hazırlayan', 'Kontrol', 'Onay'],
                ['_____________', '_____________', '_____________']]
    t = Table(imza_tbl, colWidths=[8*cm, 8*cm, 8*cm])
    t.setStyle(TableStyle([
        ('FONTNAME', (0,0),(-1,-1), F),
        ('FONTSIZE', (0,0),(-1,-1), 10),
        ('ALIGN', (0,0),(-1,-1), 'CENTER'),
    ]))
    hikaye.append(t)

    doc.build(hikaye)
    return dosya_yolu


def excel_vezne_raporu(odemeler, tarih1, tarih2, ozet, yontem_ozet, kullanici_ozet, dosya_yolu):
    """Vezne/tahsilat raporu Excel"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    os.makedirs(os.path.dirname(dosya_yolu), exist_ok=True)
    wb = Workbook()

    MAVI = "185FA5"; YESIL = "27500A"; GRI = "F8F8F6"
    mavi_f = PatternFill("solid", fgColor=MAVI)
    gri_f = PatternFill("solid", fgColor=GRI)
    yesil_f = PatternFill("solid", fgColor="EAF3DE")
    sd = Side(style='thin', color='DDDDDD')
    brd = Border(left=sd, right=sd, top=sd, bottom=sd)

    def f(bold=False, color="000000", size=10):
        return Font(bold=bold, color=color, name='Calibri', size=size)

    YONTEM_ADLARI = {'nakit':'Nakit','havale':'Havale/EFT','kart':'Kredi Kartı','cek':'Çek','mahsup':'Mahsup'}
    TIP_ADLARI = {'tam':'Tam','kismi':'Kısmi','avans':'Avans'}

    # ─── Sheet 1: Özet ───
    ws = wb.active
    ws.title = "Özet"

    ws.merge_cells('A1:E1')
    ws['A1'] = Config.LIMAN_ADI
    ws['A1'].font = f(True, MAVI, 14); ws['A1'].alignment = Alignment(horizontal='center')

    ws.merge_cells('A2:E2')
    ws['A2'] = f"Vezne Tahsilat Raporu  ·  {tarih1} → {tarih2}"
    ws['A2'].font = f(False, "888888", 10); ws['A2'].alignment = Alignment(horizontal='center')

    # Genel özet
    ws['A4'] = 'Genel Özet'; ws['A4'].font = f(True, MAVI, 12)

    ozet_satir = [
        ('İşlem Sayısı:', len(odemeler)),
        ('Toplam USD:', f"$ {ozet.get('toplam_usd',0):,.2f}"),
        ('Toplam TL:', f"₺ {ozet.get('toplam_tl',0):,.0f}"),
    ]
    for i, (lbl, val) in enumerate(ozet_satir, 5):
        ws[f'A{i}'] = lbl; ws[f'A{i}'].font = f(True); ws[f'A{i}'].fill = gri_f; ws[f'A{i}'].border = brd
        ws[f'B{i}'] = val; ws[f'B{i}'].border = brd

    # Yöntem özet
    r = 10
    ws[f'A{r}'] = 'Ödeme Yöntemi Bazlı'; ws[f'A{r}'].font = f(True, MAVI, 12); r += 1

    headers = ['Yöntem', 'İşlem', 'Toplam USD', 'Toplam TL']
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row=r, column=c, value=h)
        cell.font = f(True, "FFFFFF"); cell.fill = mavi_f; cell.border = brd
        cell.alignment = Alignment(horizontal='center')
    r += 1

    for y, d in sorted(yontem_ozet.items(), key=lambda x: -x[1]['usd']):
        ws.cell(row=r, column=1, value=YONTEM_ADLARI.get(y, y)).border = brd
        ws.cell(row=r, column=2, value=d['sayi']).border = brd
        ws.cell(row=r, column=3, value=d['usd']).number_format = '#,##0.00'
        ws.cell(row=r, column=3).border = brd
        ws.cell(row=r, column=4, value=d['tl']).number_format = '#,##0'
        ws.cell(row=r, column=4).border = brd
        r += 1

    # Kullanıcı özet
    r += 2
    ws[f'A{r}'] = 'Kullanıcı Bazlı'; ws[f'A{r}'].font = f(True, MAVI, 12); r += 1

    for c, h in enumerate(['Kullanıcı', 'İşlem', 'Toplam USD', 'Toplam TL'], 1):
        cell = ws.cell(row=r, column=c, value=h)
        cell.font = f(True, "FFFFFF"); cell.fill = mavi_f; cell.border = brd
        cell.alignment = Alignment(horizontal='center')
    r += 1

    for k, d in sorted(kullanici_ozet.items(), key=lambda x: -x[1]['usd']):
        ws.cell(row=r, column=1, value=k).border = brd
        ws.cell(row=r, column=2, value=d['sayi']).border = brd
        ws.cell(row=r, column=3, value=d['usd']).number_format = '#,##0.00'
        ws.cell(row=r, column=3).border = brd
        ws.cell(row=r, column=4, value=d['tl']).number_format = '#,##0'
        ws.cell(row=r, column=4).border = brd
        r += 1

    for col, w in zip('ABCDE', [25, 15, 18, 18, 15]):
        ws.column_dimensions[col].width = w

    # ─── Sheet 2: Detay ───
    ws2 = wb.create_sheet("Tüm Tahsilatlar")
    headers = ['Makbuz No', 'Tarih/Saat', 'Ref No', 'Müşteri', 'Tip',
               'Yöntem', 'Tutar (USD)', 'Tutar (TL)', 'Kullanıcı', 'Açıklama']
    for c, h in enumerate(headers, 1):
        cell = ws2.cell(row=1, column=c, value=h)
        cell.font = f(True, "FFFFFF"); cell.fill = mavi_f; cell.border = brd
        cell.alignment = Alignment(horizontal='center')

    for i, o in enumerate(odemeler, 2):
        ws2.cell(row=i, column=1, value=o.get('makbuz_no','')).font = f(False, "000000", 9)
        ws2.cell(row=i, column=2, value=(o.get('olusturma','') or '')[:16])
        ws2.cell(row=i, column=3, value=o.get('ref_no','') or '—')
        ws2.cell(row=i, column=4, value=o.get('musteri','') or '—')
        ws2.cell(row=i, column=5, value=TIP_ADLARI.get(o.get('odeme_tipi',''), o.get('odeme_tipi','')))
        ws2.cell(row=i, column=6, value=YONTEM_ADLARI.get(o.get('odeme_yontemi',''), o.get('odeme_yontemi','')))
        c7 = ws2.cell(row=i, column=7, value=o.get('tutar_usd', 0) or 0)
        c7.number_format = '$ #,##0.00'
        c8 = ws2.cell(row=i, column=8, value=o.get('tutar_tl', 0) or 0)
        c8.number_format = '₺ #,##0'
        ws2.cell(row=i, column=9, value=o.get('kullanici_adi',''))
        ws2.cell(row=i, column=10, value=o.get('aciklama','') or '')

        for c in range(1, 11):
            ws2.cell(row=i, column=c).border = brd
            ws2.cell(row=i, column=c).font = f(False, "000000", 9)

    # Toplam satırı
    if odemeler:
        tr = len(odemeler) + 2
        ws2.cell(row=tr, column=1, value='TOPLAM').font = f(True, MAVI, 11)
        ws2.cell(row=tr, column=1).fill = yesil_f
        ws2.cell(row=tr, column=7, value=f"=SUM(G2:G{tr-1})").number_format = '$ #,##0.00'
        ws2.cell(row=tr, column=7).font = f(True, MAVI, 11); ws2.cell(row=tr, column=7).fill = yesil_f
        ws2.cell(row=tr, column=8, value=f"=SUM(H2:H{tr-1})").number_format = '₺ #,##0'
        ws2.cell(row=tr, column=8).font = f(True, MAVI, 11); ws2.cell(row=tr, column=8).fill = yesil_f
        for c in range(1, 11):
            ws2.cell(row=tr, column=c).border = brd
            if not ws2.cell(row=tr, column=c).fill.fgColor.rgb or ws2.cell(row=tr, column=c).fill.fgColor.rgb == '00000000':
                ws2.cell(row=tr, column=c).fill = yesil_f

    for col, w in zip('ABCDEFGHIJ', [14, 18, 16, 30, 8, 12, 14, 14, 16, 25]):
        ws2.column_dimensions[col].width = w

    ws2.freeze_panes = 'A2'
    ws2.auto_filter.ref = f"A1:J{len(odemeler)+1}"

    wb.save(dosya_yolu)
    return dosya_yolu
