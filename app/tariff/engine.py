"""
Alport Liman Hizmetleri — Hesaplama Motoru
Tarife yöneticisi ile entegre çalışır.
Ardiye ve ton bazlı hizmetlerde tarih aralığı birden fazla
tarife dönemine denk gelirse her dönem ayrı hesaplanır.
"""

from datetime import date
from app.tariff.manager import tarife_bul, donem_bol, _str_to_date


def _islem_tarihi(kalem):
    return kalem.get('giris_tarihi') or kalem.get('islem_tarihi') or date.today().isoformat()


# ── Konteyner Ardiye — çok dönem ────────────────────────────────────────────

def _kont_ardiye_tek_donem(t, tip, durum, ucretli_gun, adet, kont_sinif='gp', gecen_gun=0):
    # Reefer için özel ardiye anahtarı
    rf_siniflar = ('rf', 'rh')
    etkin_tip = '40' if tip == '45' else tip
    if kont_sinif in rf_siniflar:
        tarife_key = f"{etkin_tip}_{durum}_rf"
        tarife = t.KONTEYNER_ARDIYE.get(tarife_key) or t.KONTEYNER_ARDIYE.get(f"{etkin_tip}_{durum}", t.KONTEYNER_ARDIYE['20_dolu'])
    else:
        tarife_key = f"{etkin_tip}_{durum}"
        tarife = t.KONTEYNER_ARDIYE.get(tarife_key, t.KONTEYNER_ARDIYE['20_dolu'])
    esik = tarife['esik']

    # Devam hesabı: önceki hesaplarda geçen günü eşikten düş
    kalan_esik = max(0, esik - gecen_gun)
    g1 = min(ucretli_gun, kalan_esik)
    g2 = max(0, ucretli_gun - kalan_esik)

    # Reefer ve OOG için ek ücret çarpanı
    oog_siniflar = ('oog', 'ot', 'fr')
    rf_siniflar  = ('rf', 'rh')
    ek_oran = 1.0
    ek_not  = ''
    devam_not = f' [Devam: +{gecen_gun}g]' if gecen_gun > 0 else ''
    if kont_sinif in oog_siniflar and hasattr(t, 'OOG_EK_ORAN'):
        ek_oran = 1 + float(t.OOG_EK_ORAN) / 100
        ek_not  = f" [OOG +%{t.OOG_EK_ORAN}]"
    elif kont_sinif in rf_siniflar and hasattr(t, 'OOG_EK_ORAN'):
        ek_oran = 1.0
        ek_not  = ' [Reefer]'

    d1 = round(tarife['d1'] * ek_oran, 4)
    d2 = round(tarife['d2'] * ek_oran, 4)
    tutar = (d1 * g1 + d2 * g2) * adet
    kademeler = []
    if g1 > 0:
        kademeler.append({'ad': f"1. Kademe (1–{esik}. gün){ek_not}{devam_not}", 'gun': g1,
                          'birim': d1, 'tutar': d1 * g1 * adet})
    if g2 > 0:
        kademeler.append({'ad': f"2. Kademe ({esik+1}. gün+){ek_not}{devam_not}", 'gun': g2,
                          'birim': d2, 'tutar': d2 * g2 * adet})
    return tutar, kademeler


def hesapla_kont_ardiye(kalem, kur_usd_tl):
    giris      = kalem.get('giris_tarihi')
    cikis      = kalem.get('cikis_tarihi')
    tip        = kalem.get('kont_tip', '20')
    durum      = kalem.get('durum', 'dolu')
    adet       = int(kalem.get('miktar', 1))
    kont_sinif = kalem.get('kont_sinif', 'gp')
    musteri_id = kalem.get('musteri_id')
    muafiyet_turu = kalem.get('muafiyet_turu', 'ithal')
    gecen_gun_toplam = int(kalem.get('gecen_gun_toplam', 0) or 0)  # önceki hesaplarda geçen gün

    g = _str_to_date(giris)
    c = _str_to_date(cikis)
    if not g or not c or c < g:
        return {'hata': 'Geçersiz tarih aralığı', 'tutar_usd': 0, 'tutar_tl': 0,
                'birim_fiyat': 0, 'kademeler': [], 'aciklama': '', 'tarife_notu': ''}

    toplam_gun = (c - g).days + 1
    donemler   = donem_bol(giris, cikis)
    if not donemler:
        return {'hata': 'Tarife dönemi bulunamadı', 'tutar_usd': 0, 'tutar_tl': 0,
                'birim_fiyat': 0, 'kademeler': [], 'aciklama': '', 'tarife_notu': ''}

    t_ilk    = donemler[0]['tarife']
    std_muaf  = t_ilk.KONTEYNER_ARDIYE_MUAFIYET.get(muafiyet_turu, 0)
    # Müşteri özel muafiyet günü var mı?
    _muaf_kod = f'muaf_{muafiyet_turu}'
    _islem_t  = kalem.get('giris_tarihi') or giris
    muaf_gun  = musteri_muafiyet_gun(musteri_id, _muaf_kod, std_muaf, _islem_t)

    # Devam hesabı: önceki hesaplarda muafiyet kullanılmışsa sıfırla
    if gecen_gun_toplam > 0:
        # Muafiyet zaten önceki hesapta kullanılmış — bu hesapta muafiyet yok
        muaf_gun = 0

    kalan_muaf = muaf_gun
    tum_kademeler = []
    toplam_tutar  = 0.0
    toplam_ucretli = 0

    for donem in donemler:
        donem_gun = donem['gun']
        t = donem['tarife']
        aralik = f"{donem['bas'].strftime('%d.%m')}–{donem['bit'].strftime('%d.%m')}"

        if kalan_muaf >= donem_gun:
            kalan_muaf -= donem_gun
            tum_kademeler.append({
                'ad': f"Muafiyet — {donem['yil']} ({aralik})",
                'gun': donem_gun, 'birim': 0, 'tutar': 0,
                'tarife_yil': donem['yil'],
            })
            continue

        ucretli = donem_gun - kalan_muaf
        kalan_muaf = 0
        toplam_ucretli += ucretli

        if durum == 'bos':
            etkin_tip_ard = '40' if tip == '45' else tip
            rf_siniflar_ard = ('rf', 'rh')
            if kont_sinif in rf_siniflar_ard:
                _ard_key = f"{etkin_tip_ard}_bos_rf"
                _ard = t.KONTEYNER_ARDIYE.get(_ard_key) or t.KONTEYNER_ARDIYE.get(f"{etkin_tip_ard}_bos", t.KONTEYNER_ARDIYE['20_bos'])
            else:
                _ard = t.KONTEYNER_ARDIYE.get(f"{etkin_tip_ard}_bos", t.KONTEYNER_ARDIYE['20_bos'])
            gnlk = _ard['d1']
            # OOG boş ardiye ek ücreti
            ek_oran = 1.0
            ek_not  = ''
            if kont_sinif in ('oog','ot','fr') and hasattr(t,'OOG_EK_ORAN'):
                ek_oran = 1 + float(t.OOG_EK_ORAN) / 100
                ek_not  = f" [OOG +%{t.OOG_EK_ORAN}]"
            gnlk = round(gnlk * ek_oran, 4)
            tutar = gnlk * ucretli * adet
            toplam_tutar += tutar
            tum_kademeler.append({
                'ad': f"Boş ardiye — {donem['yil']} tarifesi ({aralik}){ek_not}",
                'gun': ucretli, 'birim': gnlk, 'tutar': tutar,
                'tarife_yil': donem['yil'], 'genelge': t.TANIM['genelge'],
            })
        else:
            tutar, kademeler = _kont_ardiye_tek_donem(t, tip, durum, ucretli, adet, kont_sinif, gecen_gun_toplam)
            toplam_tutar += tutar
            for k in kademeler:
                k['tarife_yil'] = donem['yil']
                k['genelge']    = t.TANIM['genelge']
                k['ad']         = f"{k['ad']} — {donem['yil']} ({aralik})"
            tum_kademeler.extend(kademeler)

    if muaf_gun > 0:
        tum_kademeler.insert(0, {
            'ad': f"Ücretsiz süre (muafiyet) — {min(muaf_gun, toplam_gun)} gün",
            'gun': min(muaf_gun, toplam_gun), 'birim': 0, 'tutar': 0,
        })

    cok_donem = len(donemler) > 1
    tarife_notu = ' | '.join(sorted(set(f"{d['yil']} {d['tarife'].TANIM['genelge']}" for d in donemler)))

    return {
        'tutar_usd': toplam_tutar,
        'tutar_tl':  toplam_tutar * kur_usd_tl,
        'birim_fiyat': 0,
        'gun_sayisi':  toplam_gun,
        'ucretli_gun': toplam_ucretli,
        'muafiyet_gun': muaf_gun,
        'kademeler':   tum_kademeler,
        'aciklama':    f"Konteyner ardiyesi {tip}' {durum} ({kont_sinif.upper()}) — {toplam_gun}g toplam, {muaf_gun}g muaf, {toplam_ucretli}g ücretli"
                       + (f" [Devam: önceki {gecen_gun_toplam}g]" if gecen_gun_toplam > 0 else "")
                       + (" [Çok Dönem]" if cok_donem else ""),
        'tarife_notu': tarife_notu,
        'hata':        None,
    }


# ── Ton Ardiye (GK/DK) — çok dönem ─────────────────────────────────────────

def hesapla_ton_ardiye(kalem, kur_usd_tl, tur='gk'):
    giris      = kalem.get('giris_tarihi')
    cikis      = kalem.get('cikis_tarihi')
    ton        = float(kalem.get('miktar', 1))
    rejim      = kalem.get('rejim', 'ithal')
    musteri_id = kalem.get('musteri_id')
    ithal = rejim.lower() in ('ithal', 'ithalat')

    g = _str_to_date(giris)
    c = _str_to_date(cikis)
    if not g or not c or c < g:
        return {'hata': 'Geçersiz tarih', 'tutar_usd': 0, 'tutar_tl': 0,
                'birim_fiyat': 0, 'kademeler': [], 'aciklama': '', 'tarife_notu': ''}

    donemler   = donem_bol(giris, cikis)
    if not donemler:
        return {'hata': 'Tarife dönemi bulunamadı', 'tutar_usd': 0, 'tutar_tl': 0,
                'birim_fiyat': 0, 'kademeler': [], 'aciklama': '', 'tarife_notu': ''}

    t_ilk      = donemler[0]['tarife']
    muaf_tablo = t_ilk.GK_ARDIYE_MUAFIYET if tur == 'gk' else t_ilk.DK_ARDIYE_MUAFIYET
    std_gkdk_muaf = muaf_tablo['ithal'] if ithal else muaf_tablo['diger']
    # Müşteri özel muafiyet var mı?
    _gkdk_kod = ('gk' if tur=='gk' else 'dk') + ('_muaf_ithal' if ithal else '_muaf_ihrac')
    _gkdk_t   = kalem.get('giris_tarihi','')
    muaf_gun  = musteri_muafiyet_gun(musteri_id, _gkdk_kod, std_gkdk_muaf, _gkdk_t)
    kalan_muaf = muaf_gun

    toplam_tutar   = 0.0
    toplam_ucretli = 0
    toplam_gun     = (c - g).days + 1
    kademeler      = []

    for donem in donemler:
        t = donem['tarife']
        at    = t.GK_ARDIYE if tur == 'gk' else t.DK_ARDIYE
        birim = at['ithal'] if ithal else at['diger']
        aralik = f"{donem['bas'].strftime('%d.%m')}–{donem['bit'].strftime('%d.%m')}"

        donem_gun = donem['gun']
        if kalan_muaf >= donem_gun:
            kalan_muaf -= donem_gun
            continue
        ucretli = donem_gun - kalan_muaf
        kalan_muaf = 0
        toplam_ucretli += ucretli
        tutar = birim * ucretli * ton
        toplam_tutar += tutar
        kademeler.append({
            'ad':    f"{donem['yil']} tarifesi ({aralik}) — {birim} $/ton/gün",
            'gun':   ucretli, 'birim': birim, 'tutar': tutar,
            'tarife_yil': donem['yil'], 'genelge': t.TANIM['genelge'],
        })

    ad = 'Genel kargo ardiyesi' if tur == 'gk' else 'Dökme katı ardiyesi'
    return {
        'tutar_usd':   toplam_tutar,
        'tutar_tl':    toplam_tutar * kur_usd_tl,
        'birim_fiyat': toplam_tutar / max(toplam_ucretli * ton, 1),
        'gun_sayisi':  toplam_gun,
        'ucretli_gun': toplam_ucretli,
        'muafiyet_gun': muaf_gun,
        'kademeler':   kademeler,
        'aciklama':    f"{ad} — {rejim} — {ton:.1f} ton — {toplam_gun}g toplam, {toplam_ucretli}g ücretli",
        'tarife_notu': ' | '.join(sorted(set(str(d['yil']) for d in donemler))),
        'hata':        None,
    }


# ── Proje Kargo Ardiye — çok dönem ──────────────────────────────────────────

def hesapla_pk_ardiye(kalem, kur_usd_tl):
    giris = kalem.get('giris_tarihi')
    cikis = kalem.get('cikis_tarihi')
    ton   = float(kalem.get('miktar', 1))

    g = _str_to_date(giris)
    c = _str_to_date(cikis)
    if not g or not c or c < g:
        return {'hata': 'Geçersiz tarih', 'tutar_usd': 0, 'tutar_tl': 0,
                'birim_fiyat': 0, 'kademeler': [], 'aciklama': '', 'tarife_notu': ''}

    donemler = donem_bol(giris, cikis)
    if not donemler:
        return {'hata': 'Tarife dönemi bulunamadı', 'tutar_usd': 0, 'tutar_tl': 0,
                'birim_fiyat': 0, 'kademeler': [], 'aciklama': '', 'tarife_notu': ''}

    toplam_tutar = 0.0
    toplam_gun   = (c - g).days + 1
    kademeler    = []
    gecen_gun    = 0

    for donem in donemler:
        t = donem['tarife']
        pk = t.PK_ARDIYE
        esik = pk['esik']
        donem_gun = donem['gun']
        aralik = f"{donem['bas'].strftime('%d.%m')}–{donem['bit'].strftime('%d.%m')}"

        d1_gun = max(0, min(donem_gun, esik - gecen_gun))
        d2_gun = max(0, donem_gun - d1_gun)

        if d1_gun > 0:
            t1 = pk['d1'] * d1_gun * ton
            toplam_tutar += t1
            kademeler.append({
                'ad':    f"1. Kademe — {donem['yil']} ({aralik})",
                'gun':   d1_gun, 'birim': pk['d1'], 'tutar': t1,
                'tarife_yil': donem['yil'], 'genelge': t.TANIM['genelge'],
            })
        if d2_gun > 0:
            t2 = pk['d2'] * d2_gun * ton
            toplam_tutar += t2
            kademeler.append({
                'ad':    f"2. Kademe — {donem['yil']} ({aralik})",
                'gun':   d2_gun, 'birim': pk['d2'], 'tutar': t2,
                'tarife_yil': donem['yil'], 'genelge': t.TANIM['genelge'],
            })
        gecen_gun += donem_gun

    return {
        'tutar_usd':   toplam_tutar,
        'tutar_tl':    toplam_tutar * kur_usd_tl,
        'birim_fiyat': 0,
        'gun_sayisi':  toplam_gun,
        'ucretli_gun': toplam_gun,
        'muafiyet_gun': 0,
        'kademeler':   kademeler,
        'aciklama':    f"Proje kargo ardiyesi — {ton:.1f} ton — {toplam_gun} gün",
        'tarife_notu': ' | '.join(sorted(set(str(d['yil']) for d in donemler))),
        'hata':        None,
    }


# ── Ana hesaplama ────────────────────────────────────────────────────────────

def musteri_birim_fiyat(musteri_id, hizmet_kodu, standart_birim, islem_tarihi=None):
    """
    Müşteriye özel birim fiyat döndür.
    iptal_tarihi varsa ve islem_tarihi >= iptal_tarihi ise standart tarife uygula.
    """
    if not musteri_id:
        return standart_birim, None
    db = None
    try:
        from database import get_db
        from datetime import date
        db = get_db()
        row = db.execute(
            "SELECT * FROM musteri_tarife WHERE musteri_id=? AND hizmet_kodu=?",
            (musteri_id, hizmet_kodu)
        ).fetchone()
        if not row:
            return standart_birim, None
        # İptal tarihi kontrolü
        if row['iptal_tarihi']:
            islem_d = islem_tarihi or str(date.today())
            if str(islem_d) >= str(row['iptal_tarihi']):
                return standart_birim, f"Standart tarife ({row['iptal_tarihi']} itibaren iptal)"
        if row['indirim_turu'] == 'yuzde':
            yeni = standart_birim * (1 - float(row['deger']) / 100)
            return round(yeni, 4), f"Ozel tarife: %{row['deger']} indirim"
        else:
            return float(row['deger']), "Ozel tarife: sabit fiyat"
    except Exception:
        return standart_birim, None
    finally:
        if db:
            db.close()


def musteri_muafiyet_gun(musteri_id, muafiyet_kodu, standart_gun, islem_tarihi=None):
    """
    Müşteriye özel muafiyet gün sayısı döndür.
    muafiyet_kodu: muaf_ithal, muaf_ihrac, muaf_bos, muaf_transit,
                   gk_muaf_ihrac, dk_muaf_ihrac
    """
    gun, _ = musteri_birim_fiyat(musteri_id, muafiyet_kodu, standart_gun, islem_tarihi)
    return int(gun)


def hesapla_kalem(kalem, kur_usd_tl=38.5, kur_eur_usd=1.08):
    kod        = kalem.get('kod', '')
    tip        = kalem.get('kont_tip', '20')
    durum      = kalem.get('durum', 'dolu')
    rejim      = kalem.get('rejim', 'ithal')
    miktar     = float(kalem.get('miktar', 1))
    musteri_id = kalem.get('musteri_id')

    bos = {'tutar_usd': 0.0, 'tutar_tl': 0.0, 'birim_fiyat': 0.0,
           'gun_sayisi': None, 'ucretli_gun': None, 'muafiyet_gun': 0,
           'kademeler': [], 'aciklama': '', 'tarife_notu': '', 'hata': None}

    # Çok dönem gerektiren hizmetler
    if kod == 'kont_ardiye':
        return hesapla_kont_ardiye(kalem, kur_usd_tl)
    if kod == 'gk_ardiye':
        return hesapla_ton_ardiye(kalem, kur_usd_tl, 'gk')
    if kod == 'dk_ardiye':
        return hesapla_ton_ardiye(kalem, kur_usd_tl, 'dk')
    if kod == 'pk_ardiye':
        return hesapla_pk_ardiye(kalem, kur_usd_tl)

    # İşlem tarihine göre tarife seç
    islem_t = _islem_tarihi(kalem)
    yil, t  = tarife_bul(islem_t)
    sonuc   = dict(bos)
    sonuc['tarife_notu'] = f"{yil} · {t.TANIM['genelge']}"

    def ret(birim, tutar, aciklama):
        # Musteri ozel tarifesi kontrolu
        _islem_t = kalem.get('islem_tarihi')
        ozel_birim, ozel_not = musteri_birim_fiyat(musteri_id, kod, birim, _islem_t)
        if ozel_birim != birim and birim > 0:
            oran = ozel_birim / birim
            ozel_tutar = round(tutar * oran, 2)
            sonuc.update({
                'birim_fiyat': ozel_birim,
                'tutar_usd':   ozel_tutar,
                'tutar_tl':    round(ozel_tutar * kur_usd_tl, 2),
                'aciklama':    aciklama + f' [{ozel_not}]',
                'ozel_tarife': True,
            })
        else:
            sonuc.update({'birim_fiyat': birim, 'tutar_usd': tutar,
                          'tutar_tl': tutar * kur_usd_tl, 'aciklama': aciklama})
        return sonuc

    # Konteyner yük/boş — boyut (20/40/45) ve sınıfa (gp,hc,rf,rh,oog,ot,fr) göre fiyat
    if kod in ('kont_bosalt', 'kont_yukle', 'kont_bos_yb', 'kont_tekrar'):
        kont_sinif = kalem.get('kont_sinif', 'gp')
        # 45' → 40' tarifesi
        etkin_tip = '40' if tip == '45' else tip

        # Reefer sınıfı (rf, rh)
        rf_siniflar = ('rf', 'rh')
        # OOG sınıfları
        oog_siniflar = ('oog', 'ot', 'fr')

        # Tarife anahtarı seç
        if kont_sinif in rf_siniflar:
            # Reefer — özel tarife
            if kod == 'kont_bos_yb':
                tarife_key = 'kont_bos_yb_rf'
            elif kod == 'kont_bosalt':
                tarife_key = f'kont_bosalt_{etkin_tip}rf'
            elif kod == 'kont_yukle':
                tarife_key = f'kont_yukle_{etkin_tip}rf'
            else:
                tarife_key = f'kont_tekrar_{etkin_tip}'
        elif kont_sinif in oog_siniflar:
            # OOG — standart + ek oran
            if kod == 'kont_bos_yb':
                tarife_key = f'kont_bos_yb_{etkin_tip}'
            elif kod == 'kont_bosalt':
                tarife_key = f'kont_bosalt_{etkin_tip}oog'
            elif kod == 'kont_yukle':
                tarife_key = f'kont_yukle_{etkin_tip}oog'
            else:
                tarife_key = f'kont_tekrar_{etkin_tip}'
        else:
            # Standart GP / HC / TK
            if kod == 'kont_bos_yb':
                tarife_key = f'kont_bos_yb_{etkin_tip}'
            elif kod == 'kont_bosalt':
                tarife_key = f'kont_bosalt_{etkin_tip}'
            elif kod == 'kont_yukle':
                tarife_key = f'kont_yukle_{etkin_tip}'
            else:
                tarife_key = f'kont_tekrar_{etkin_tip}'

        # Tarife bul — bulamazsa geriye uyumlu ana koda bak
        info = (t.KONTEYNER_YB.get(tarife_key)
                or t.KONTEYNER_YB.get(kod)
                or t.KONTEYNER_YB.get(f'{kod}_{etkin_tip}'))
        if not info:
            sonuc['hata'] = f'Tarife bulunamadı: {tarife_key}'
            return sonuc
        birim = info['birim']

        # OOG ek ücreti uygula
        ek_not = ''
        if kont_sinif in oog_siniflar and hasattr(t, 'OOG_EK_ORAN'):
            oog_oran = float(t.OOG_EK_ORAN) / 100
            birim = round(birim * (1 + oog_oran), 4)
            ek_not = f' [OOG +%{t.OOG_EK_ORAN}]'

        # Acente çekici indirimi
        baslangic_ac = getattr(t, 'ACENTE_CEKICI_BASLANGIC', None)
        if kalem.get('acente') and baslangic_ac:
            if _str_to_date(islem_t) >= _str_to_date(baslangic_ac):
                ac = t.ACENTE_CEKICI
                indirim = ac['bos_20'] if (kod == 'kont_bos_yb' and etkin_tip == '20') else ac['dolu_ve_40bos']
                birim = max(0, birim - indirim)

        # IMO ek ücreti
        if kalem.get('imo'):
            birim = round(birim * 1.2, 4)
            ek_not += ' [IMO +%20]'

        sinif_etiket = kont_sinif.upper()
        aciklama = f"{info['ad']} — {int(miktar)} adet ({tip}' {sinif_etiket}){ek_not}"
        return ret(birim, birim * miktar, aciklama)

    # Konteyner Elleçleme (Terminal Handling)
    # el_ind / el_yuk / el_akt — kamyon↔istif, istif↔istif
    _el_kodlar = ('el_ind', 'el_yuk', 'el_akt')
    if hasattr(t, 'ELLECLEME') and (kod in t.ELLECLEME or kod in _el_kodlar):
        kont_sinif = kalem.get('kont_sinif', 'gp')
        etkin_tip  = '40' if tip == '45' else (tip or '20')

        # Sınıfa göre tarife anahtarı seç
        rf_siniflar  = ('rf', 'rh')
        oog_siniflar = ('oog', 'ot', 'fr')
        # Operasyon tipi: ind / yuk / akt
        if 'ind' in kod:   op = 'ind'
        elif 'yuk' in kod: op = 'yuk'
        else:              op = 'akt'

        if kont_sinif in rf_siniflar:
            tarife_key = f'el_{op}_{etkin_tip}rf'
        elif kont_sinif in oog_siniflar:
            tarife_key = f'el_{op}_{etkin_tip}oog'
        else:
            tarife_key = f'el_{op}_{etkin_tip}'

        info = t.ELLECLEME.get(tarife_key) or t.ELLECLEME.get(kod)
        if not info:
            sonuc['hata'] = f'Elleçleme tarifesi bulunamadı: {tarife_key}'
            return sonuc

        birim = info['birim']
        if birim == 0:
            sonuc['hata'] = f"Elleçleme fiyatı henüz girilmemiş ({tarife_key}) — Tarife yönetiminden ekleyin"
            return sonuc

        sinif_etiket = kont_sinif.upper()
        op_ad = {'ind':'Kamyon→İstif İndirme','yuk':'İstif→Kamyon Yükleme','akt':'İstif→İstif Aktarma'}[op]
        aciklama = f"{op_ad} {etkin_tip}' ({sinif_etiket}) — {int(miktar)} adet"
        return ret(birim, birim * miktar, aciklama)

    # Reefer elektrik bağlantısı
    if kod == 'reefer_elektrik':
        if not hasattr(t, 'REEFER_ELEKTRIK'):
            sonuc['hata'] = 'Reefer elektrik bu tarife için tanımlanmamış'
            return sonuc
        birim = float(t.REEFER_ELEKTRIK)
        return ret(birim, birim * miktar, f"Reefer elektrik bağlantısı — {int(miktar)} bağlantı")

    elif kod == 'gk_yb':
        b = t.gk_skala(miktar)
        return ret(b, b * miktar, f"Genel kargo yük/boş — {rejim} — {miktar:.1f} ton")

    elif kod == 'gk_kab':
        return ret(t.GK_KABO, t.GK_KABO * miktar, f"Genel kargo kabotaj — {miktar:.1f} ton")

    elif kod == 'dk_yb':
        b = t.dk_skala(miktar, rejim)
        return ret(b, b * miktar, f"Dökme katı yük/boş — {rejim} — {miktar:.1f} ton")

    elif kod == 'dk_kab':
        return ret(t.DK_KABO, t.DK_KABO * miktar, f"Dökme katı kabotaj — {miktar:.1f} ton")

    elif kod == 'pk_yb':
        return ret(t.PK_YB_ESAS, t.PK_YB_ESAS * miktar, f"Proje kargo yük/boş — {miktar:.1f} ton")

    elif kod in t.TERMINAL:
        info  = t.TERMINAL[kod]
        # Tip bazlı fiyat: ic_dolum, ic_bosalt, reefer_ic 20'/40' ayrı
        # Sabit fiyatlı hizmetler: muayene, xray, istif, emniyet vb.
        etkin_tip = '40' if tip == '45' else (tip or '20')
        if 'sabit' in info:
            birim = info['sabit']
        elif etkin_tip in info:
            birim = info[etkin_tip]
        else:
            birim = info.get('20', 0)  # fallback

        if kalem.get('imo') and kod != 'bos_bekleme':
            birim *= 1.2
        if kod == 'bos_bekleme':
            birim = info['sabit'] * float(kalem.get('saat', 1))

        tip_str = f" {etkin_tip}'" if etkin_tip and 'sabit' not in info else ''
        return ret(birim, birim * miktar, f"{info['ad']}{tip_str}")

    elif kod in t.GEMI:
        b = t.GEMI[kod]['sabit']
        return ret(b, b * miktar, t.GEMI[kod]['ad'])

    elif kod == 'barinma':
        gt = float(kalem.get('gt', 1000))
        # Giriş/çıkış tarihi varsa günü hesapla, yoksa manuel gün kullan
        giris_t = kalem.get('giris_tarihi')
        cikis_t = kalem.get('cikis_tarihi')
        if giris_t and cikis_t:
            gi = _str_to_date(giris_t)
            ci = _str_to_date(cikis_t)
            if gi and ci and ci >= gi:
                g = (ci - gi).days + 1  # giriş ve çıkış günleri dahil
            else:
                sonuc['hata'] = 'Geçersiz tarih: çıkış tarihi giriş tarihinden önce olamaz'
                return sonuc
        else:
            g = int(kalem.get('gun_barinma', 1))
        b  = t.BARINMA['askeri'] if kalem.get('askeri') else t.BARINMA['ticari']
        gt1000 = -(-int(gt) // 1000)
        sonuc['gun_sayisi'] = g
        return ret(b, b * gt1000 * g, f"Barınma — {int(gt)} GT — {g} gün ({b} $/1000GT/gün)")

    elif kod == 'fuzuli':
        gt  = float(kalem.get('gt', 1000))
        s   = float(kalem.get('saat', 1))
        b   = 10.0 if kalem.get('kabotaj') else 20.0
        gt1000 = -(-int(gt) // 1000)
        return ret(b, b * gt1000 * s, f"Fuzuli işgal — {int(gt)} GT — {s} saat")

    elif kod == 'palamar':
        gt = float(kalem.get('gt', 1000))
        # Gemi geliş+gidiş tarihleri varsa sefer=2 (bağlama+çözme), yoksa manuel
        giris_t = kalem.get('giris_tarihi')
        cikis_t = kalem.get('cikis_tarihi')
        if giris_t and cikis_t:
            gi = _str_to_date(giris_t)
            ci = _str_to_date(cikis_t)
            if gi and ci and ci >= gi:
                sf = 2  # geliş yanaşma + gidiş kalkma
            else:
                sonuc['hata'] = 'Geçersiz tarih: çıkış giriş tarihinden önce olamaz'
                return sonuc
        else:
            sf = int(kalem.get('sefer', 1))
        p      = t.PALAMAR['kabotaj'] if kalem.get('kabotaj') else t.PALAMAR['diger']
        gt1000 = max(0, -(-int(gt) // 1000) - 1)
        b      = p['sabit'] + p['artim'] * gt1000
        return ret(b, b * sf, f"Palamar — {int(gt)} GT — {sf} sefer (bağlama+çözme)")

    elif kod in ('kont_shift_dolu','kont_shift_bos','gk_shift','dk_shift',
                 'gk_limbo','dk_limbo','kont_limbo'):
        if not hasattr(t, 'SHIFTING'):
            sonuc['hata'] = f"Bu tarife için şifting/limbo tanımlı değil"
            return sonuc
        info  = t.SHIFTING.get(kod)
        if not info:
            sonuc['hata'] = f"Bilinmeyen şifting kodu: {kod}"
            return sonuc
        birim = info['birim']
        # Ton bazlı mı adet bazlı mı
        if kod in ('gk_shift','dk_shift','gk_limbo','dk_limbo'):
            tutar = birim * miktar  # miktar = ton
            return ret(birim, tutar, f"{info['ad']} — {miktar:.1f} ton")
        else:
            tutar = birim * miktar  # miktar = adet
            return ret(birim, tutar, f"{info['ad']} — {int(miktar)} adet")

    elif kod == 'kont_atik':
        b = t.KONT_ATIK.get(tip, 4.0)
        return ret(b, b * miktar, f"Konteyner atık alımı {tip}'")

    elif kod in ('atik_slop', 'atik_sintine', 'atik_ekiv', 'atik_ekv'):
        k_map = {'atik_slop': 'slop', 'atik_sintine': 'sintine',
                 'atik_ekiv': 'ekiv', 'atik_ekv': 'ekv'}
        info  = t.ATIK[k_map[kod]]
        b     = info['eur'] * kur_eur_usd
        m3    = float(kalem.get('m3', miktar))
        return ret(b, b * m3, f"{info['ad']} — {m3} m³")

    elif kod == 'isps_yolcu':
        return ret(t.ISPS_YOLCU, t.ISPS_YOLCU * miktar, 'ISPS — Yolcu')

    elif kod == 'yolcu_giris':
        return ret(t.YOLCU_GIRIS, t.YOLCU_GIRIS * miktar, 'Yolcu giriş (yurt dışından)')

    elif kod == 'yolcu_cikis':
        return ret(t.YOLCU_CIKIS, t.YOLCU_CIKIS * miktar, 'Yolcu çıkış (yurt dışına)')

    else:
        sonuc['hata'] = f"Bilinmeyen hizmet kodu: {kod}"
        return sonuc


def hesapla_hesap(kalemler, kdv_pct=0, kur_usd_tl=38.5, kur_eur_usd=1.08):
    sonuclar   = []
    toplam_usd = 0.0
    for k in kalemler:
        s = hesapla_kalem(k, kur_usd_tl, kur_eur_usd)
        sonuclar.append(s)
        if not s.get('hata'):
            toplam_usd += s['tutar_usd']
    kdv_usd         = toplam_usd * (kdv_pct / 100)
    genel_usd       = toplam_usd + kdv_usd
    return {
        'kalem_sonuclari':  sonuclar,
        'toplam_usd':       toplam_usd,
        'kdv_pct':          kdv_pct,
        'kdv_usd':          kdv_usd,
        'genel_toplam_usd': genel_usd,
        'genel_toplam_tl':  genel_usd * kur_usd_tl,
    }
# ============================================================
# QUAYT - Helper Functions
# Added for API use (beyond PortTrack's original engine)
# ============================================================

def kont_yb_hesapla(t, islem, kont_tip, kont_sinif, adet):
    """
    Konteyner yükleme/boşaltma/tekrar sevk hesabı.
    
    Args:
        t: tarife modülü
        islem: 'bosalt' / 'yukle' / 'tekrar' / 'bos_yb'
        kont_tip: '20' / '40' / '45'
        kont_sinif: 'gp' / 'hc' / 'rf' / 'rh' / 'ot' / 'fr' / 'tk' / 'oog'
        adet: konteyner adedi
    
    Returns:
        (tutar_usd, birim_fiyat, hizmet_adi, ek_bilgi)
    """
    # 45' -> 40' fiyatından hesapla (aynı tarife)
    etkin_tip = '40' if kont_tip == '45' else kont_tip
    
    # Reefer için özel anahtar
    rf_siniflar = ('rf', 'rh')
    oog_siniflar = ('oog', 'ot', 'fr')
    
    # Anahtar belirleme
    if kont_sinif in rf_siniflar:
        anahtar = f"kont_{islem}_{etkin_tip}rf"
    elif kont_sinif in oog_siniflar:
        anahtar = f"kont_{islem}_{etkin_tip}oog"
    else:
        anahtar = f"kont_{islem}_{etkin_tip}"
    
    # Tarife tablosundan fiyat al
    if anahtar in t.KONTEYNER_YB:
        tarife_kalem = t.KONTEYNER_YB[anahtar]
    else:
        # Fallback: genel anahtar
        fallback = f"kont_{islem}_{etkin_tip}"
        if fallback in t.KONTEYNER_YB:
            tarife_kalem = t.KONTEYNER_YB[fallback]
            anahtar = fallback
        else:
            raise ValueError(f"Tarife bulunamadi: {anahtar}")
    
    birim_fiyat = float(tarife_kalem['birim'])
    hizmet_adi = tarife_kalem['ad']
    ek_bilgi = ''
    
    # OOG ek ücret uygula (%20)
    if kont_sinif in oog_siniflar and hasattr(t, 'OOG_EK_ORAN'):
        oog_oran = float(t.OOG_EK_ORAN) / 100
        eski_fiyat = birim_fiyat
        birim_fiyat = round(birim_fiyat * (1 + oog_oran), 4)
        ek_bilgi = f"OOG +%{t.OOG_EK_ORAN} ({eski_fiyat} -> {birim_fiyat})"
    
    tutar = round(birim_fiyat * adet, 2)
    
    return tutar, birim_fiyat, hizmet_adi, ek_bilgi


def terminal_hizmet_hesapla(t, hizmet_kodu, kont_tip, adet):
    """
    Terminal hizmetleri (muayene, iç dolum, istif, TIR vs.) hesaplar.
    
    Args:
        t: tarife modülü
        hizmet_kodu: 'muayene', 'ic_dolum', 'istif', 'tir', 'xray' ...
        kont_tip: '20' / '40' (sabit fiyatlılar için None)
        adet: miktar
    
    Returns:
        (tutar, birim_fiyat, hizmet_adi)
    """
    if hizmet_kodu not in t.TERMINAL:
        raise ValueError(f"Terminal hizmeti bulunamadi: {hizmet_kodu}")
    
    tarife_kalem = t.TERMINAL[hizmet_kodu]
    hizmet_adi = tarife_kalem['ad']
    
    # Sabit fiyatlı mı yoksa tip bazlı mı?
    if 'sabit' in tarife_kalem:
        birim_fiyat = float(tarife_kalem['sabit'])
    elif kont_tip and str(kont_tip) in tarife_kalem:
        birim_fiyat = float(tarife_kalem[str(kont_tip)])
    else:
        raise ValueError(f"Konteyner tipi gerekli: {hizmet_kodu}")
    
    tutar = round(birim_fiyat * adet, 2)
    return tutar, birim_fiyat, hizmet_adi