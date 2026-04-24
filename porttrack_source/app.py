"""
PortTrack — İzmir Alsancak Liman Hizmetleri Hesaplama Sistemi
Flask uygulaması — ana dosya
"""
import os, json
from datetime import datetime, date
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, send_file, abort)
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from database import get_db, init_db, yeni_ref_no
from tarife import hesapla_hesap, hesapla_kalem
import rapor as rpr

from datetime import timedelta
app = Flask(__name__)
app.secret_key = Config.SECRET_KEY
app.permanent_session_lifetime = timedelta(hours=8)  # Oturum maks 8 saat
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB upload limiti
app.config['TEMPLATES_AUTO_RELOAD'] = True  # Template cache kapalı
app.config['SESSION_COOKIE_HTTPONLY'] = True  # JS erişemesin (XSS koruması)
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # CSRF azaltma

# ─────────────────────────────────────────────────────────────────────────────
# Brute-force koruması — IP bazlı
# ─────────────────────────────────────────────────────────────────────────────
_giris_denemeler = {}  # {ip: [(zaman, basarili_mi), ...]}

def brute_force_kontrol(ip):
    """IP için giriş izin var mı? (True=izin, False=kilitli)"""
    from datetime import datetime
    simdi = datetime.now()
    # Son 15 dk içindeki başarısız denemeleri say
    if ip not in _giris_denemeler:
        return True, None
    # Eski kayıtları temizle (15 dk üstü)
    _giris_denemeler[ip] = [
        (t, ok) for t, ok in _giris_denemeler[ip]
        if (simdi - t).total_seconds() < 900  # 15 dk
    ]
    # Son başarılı varsa sayacı sıfırla
    basarisiz = [t for t, ok in _giris_denemeler[ip] if not ok]
    if len(basarisiz) >= 5:
        # Kilitleme: son başarısız + 15 dk
        kilit_sonu = basarisiz[-1] + timedelta(minutes=15)
        kalan = int((kilit_sonu - simdi).total_seconds())
        if kalan > 0:
            return False, kalan
    return True, None

def giris_deneme_kaydet(ip, basarili):
    """Giriş denemesini kaydet"""
    from datetime import datetime
    if ip not in _giris_denemeler:
        _giris_denemeler[ip] = []
    _giris_denemeler[ip].append((datetime.now(), basarili))
    # Başarılı giriş ise listeyi temizle
    if basarili:
        _giris_denemeler[ip] = []


# ─────────────────────────────────────────────────────────────────────────────
# İşlem Log'u — Denetim izi
# ─────────────────────────────────────────────────────────────────────────────
def log_kaydet(islem, hedef_tip=None, hedef_id=None, hedef_adi=None,
               eski_deger=None, yeni_deger=None):
    """İşlem log'u kaydet — session'daki kullanıcı ile."""
    try:
        ip = request.headers.get('CF-Connecting-IP') or request.remote_addr or '0.0.0.0'
        import json as _json
        eski_s = _json.dumps(eski_deger, ensure_ascii=False, default=str) if eski_deger else None
        yeni_s = _json.dumps(yeni_deger, ensure_ascii=False, default=str) if yeni_deger else None
        db = get_db()
        db.execute('''
            INSERT INTO islem_log
            (kullanici_id, kullanici_adi, islem, hedef_tip, hedef_id, hedef_adi,
             eski_deger, yeni_deger, ip)
            VALUES (?,?,?,?,?,?,?,?,?)
        ''', (
            session.get('kullanici_id'),
            session.get('kullanici_adi'),
            islem, hedef_tip, hedef_id, hedef_adi,
            eski_s, yeni_s, ip
        ))
        db.commit()
        db.close()
    except Exception as e:
        print(f"Log kayıt hatası: {e}")

# ─────────────────────────────────────────────────────────────────────────────
# Yardımcı: Oturum kontrolü
# ─────────────────────────────────────────────────────────────────────────────
def giris_gerekli(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'kullanici_id' not in session:
            flash('Lütfen giriş yapın.', 'warning')
            return redirect(url_for('giris'))
        return f(*args, **kwargs)
    return decorated

def admin_gerekli(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get('rol') != 'admin':
            flash('Bu sayfaya erişim yetkiniz yok.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated

# ─────────────────────────────────────────────────────────────────────────────
# Oturum yönetimi
# ─────────────────────────────────────────────────────────────────────────────
@app.before_request
def oturum_kontrol():
    """Her istekte oturumu kalıcı yap"""
    from flask import session as s
    if 'kullanici_id' in s:
        s.permanent = True  # her istekte yenile

# ─────────────────────────────────────────────────────────────────────────────
# Giriş / Çıkış
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/', methods=['GET', 'POST'])
@app.route('/giris', methods=['GET', 'POST'])
def giris():
    if 'kullanici_id' in session:
        return redirect(url_for('dashboard'))

    # IP adresi al (Cloudflare Tunnel arkasında çalışırken proxy header'ı)
    ip = request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For', '').split(',')[0].strip() or request.remote_addr or '0.0.0.0'

    if request.method == 'POST':
        # Brute-force kontrolü
        izin, kalan = brute_force_kontrol(ip)
        if not izin:
            dakika = kalan // 60
            saniye = kalan % 60
            flash(f'Çok fazla hatalı deneme. {dakika} dk {saniye} sn sonra tekrar deneyin.', 'danger')
            return render_template('giris.html')

        kadi = request.form.get('kullanici_adi', '').strip()
        sifre = request.form.get('sifre', '')
        db = get_db()
        k = db.execute(
            "SELECT * FROM kullanici WHERE kullanici_adi = ? AND aktif = 1", (kadi,)
        ).fetchone()
        db.close()
        if k and check_password_hash(k['sifre_hash'], sifre):
            giris_deneme_kaydet(ip, True)
            session.permanent = True
            session['kullanici_id'] = k['id']
            session['kullanici_adi'] = k['kullanici_adi']
            session['ad_soyad']     = k['ad_soyad']
            session['rol']          = k['rol']
            session['giris_ip']     = ip  # IP kayıt (değişikliğinde uyarı için)
            session['giris_zaman']  = datetime.now().isoformat()
            # Yetkileri yükle — admin ise tüm yetkiler, yoksa DB'den
            if k['rol'] == 'admin':
                session['yetkiler']  = 'panel,hesaplama,vezne,kontrol,arama,raporlar,musteriler,kullanicilar,tarife,silme'
            else:
                session['yetkiler']  = k['yetkiler'] or 'panel,hesaplama,arama'
            log_kaydet('giris_basarili', hedef_tip='kullanici', hedef_id=k['id'], hedef_adi=k['kullanici_adi'])  
       	    flash(f"Hoş geldiniz, {k['ad_soyad']}!", 'success')
            return redirect(url_for('dashboard'))
        giris_deneme_kaydet(ip, False)
        log_kaydet('giris_basarisiz', hedef_tip='kullanici', hedef_adi=kadi)
        # Kalan deneme sayısı
        basarisiz = len([t for t, ok in _giris_denemeler.get(ip, []) if not ok])
        kalan_deneme = max(0, 5 - basarisiz)
        if kalan_deneme <= 2:
            flash(f'Kullanıcı adı veya şifre hatalı. Kalan deneme: {kalan_deneme}', 'danger')
        else:
            flash('Kullanıcı adı veya şifre hatalı.', 'danger')
    return render_template('giris.html')
@app.route('/cikis')
def cikis():
    log_kaydet('cikis', 'kullanici', session.get('kullanici_id'), session.get('kullanici_adi'))	    
    session.clear()
    flash('Başarıyla çıkış yapıldı.', 'info')
    return redirect(url_for('giris'))


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/log')
@admin_gerekli
def log_sayfa():
    db = get_db()
    kayitlar = db.execute(
        "SELECT * FROM islem_log ORDER BY olusturma DESC, id DESC LIMIT 500"
    ).fetchall()
    toplam_sayi = db.execute("SELECT COUNT(*) FROM islem_log").fetchone()[0]
    bugun_sayi = db.execute("SELECT COUNT(*) FROM islem_log WHERE date(olusturma) = date('now','localtime')").fetchone()[0]
    islem_tipleri = [r[0] for r in db.execute("SELECT DISTINCT islem FROM islem_log ORDER BY islem").fetchall()]
    db.close()
    return render_template('log.html', loglar=kayitlar, toplam_sayi=toplam_sayi, bugun_sayi=bugun_sayi, islem_tipleri=islem_tipleri, f_islem='', f_kullanici='', f_tarih1='', f_tarih2='')

@app.route('/dashboard')
@giris_gerekli
def dashboard():
    db = get_db()
    bugun = date.today().isoformat()
    ay_basi = date.today().replace(day=1).isoformat()

    # Son 10 hesap
    hesaplar = db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h
        JOIN kullanici k ON h.kullanici_id = k.id
        ORDER BY h.olusturma DESC LIMIT 10
    ''').fetchall()

    # Bugünkü istatistikler
    istat = db.execute('''
        SELECT COUNT(*) as sayi,
               COALESCE(SUM(genel_toplam_usd),0) as toplam_usd,
               COALESCE(SUM(genel_toplam_tl),0)  as toplam_tl
        FROM hesap
        WHERE date(olusturma) = ?
    ''', (bugun,)).fetchone()

    # Bu ay istatistikleri
    ay_istat = db.execute('''
        SELECT COUNT(*) as sayi,
               COALESCE(SUM(genel_toplam_usd),0) as toplam_usd,
               COALESCE(SUM(genel_toplam_tl),0)  as toplam_tl
        FROM hesap
        WHERE date(olusturma) >= ?
    ''', (ay_basi,)).fetchone()

    # Toplam istatistikler
    genel_istat = db.execute('''
        SELECT COUNT(*) as sayi,
               COALESCE(SUM(genel_toplam_usd),0) as toplam_usd,
               COUNT(DISTINCT musteri) as musteri_sayisi,
               COUNT(DISTINCT gemi_adi) as gemi_sayisi
        FROM hesap
    ''').fetchone()

    # En çok işlem gören gemiler (bu ay)
    gemiler = db.execute('''
        SELECT gemi_adi, sefer_no, COUNT(*) as hesap_sayisi,
               COALESCE(SUM(genel_toplam_usd),0) as toplam_usd
        FROM hesap
        WHERE gemi_adi IS NOT NULL AND gemi_adi != '' AND date(olusturma) >= ?
        GROUP BY gemi_adi, sefer_no
        ORDER BY hesap_sayisi DESC LIMIT 5
    ''', (ay_basi,)).fetchall()

    # Ardiye takip: sahada bekleyen konteynerler (son çıkış tarihi bugünden sonra veya çıkışı yok)
    ardiye_bekleyen = db.execute('''
        SELECT kg.konteyner_no, kg.bl_no, kg.giris_tarihi, kg.cikis_tarihi,
               kg.tutar_usd, kg.hizmet_kodu,
               h.ref_no, h.musteri, h.gemi_adi,
               julianday('now','localtime') - julianday(kg.giris_tarihi) as gun_sayisi
        FROM konteyner_gecmis kg
        JOIN hesap h ON kg.hesap_id = h.id
        WHERE kg.hizmet_kodu = 'kont_ardiye'
          AND kg.cikis_tarihi >= ?
        ORDER BY kg.giris_tarihi ASC
        LIMIT 50
    ''', (bugun,)).fetchall()

    # Yüklü manifesto sayısı
    manifesto_sayisi = db.execute('SELECT COUNT(*) as c FROM manifesto').fetchone()['c']

    db.close()
    return render_template('dashboard.html',
                           hesaplar=hesaplar, istat=istat,
                           ay_istat=ay_istat, genel_istat=genel_istat,
                           gemiler=gemiler, ardiye_bekleyen=ardiye_bekleyen,
                           manifesto_sayisi=manifesto_sayisi, bugun=bugun)


# ─────────────────────────────────────────────────────────────────────────────
# Hesaplama
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/hesaplama')
@giris_gerekli
def hesaplama():
    return render_template('hesaplama.html')


@app.route('/api/hesapla', methods=['POST'])
@giris_gerekli
def api_hesapla():
    """Anlık hesaplama — kaydetmeden sadece sonuç döner"""
    try:
        veri = request.get_json()
        kalemler = veri.get('kalemler', [])
        kdv_pct  = float(veri.get('kdv_pct', 0))
        kur_usd  = float(veri.get('kur_usd_tl', 38.5))
        kur_eur  = float(veri.get('kur_eur_usd', 1.08))
        sonuc = hesapla_hesap(kalemler, kdv_pct, kur_usd, kur_eur)
        return jsonify({'ok': True, 'sonuc': sonuc})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400


@app.route('/api/kaydet', methods=['POST'])
@giris_gerekli
def api_kaydet():
    """Hesabı veritabanına kaydet, ref_no döndür"""
    db = None
    try:
        veri = request.get_json()
        kalemler = veri.get('kalemler', [])
        kdv_pct  = float(veri.get('kdv_pct', 0))
        kur_usd  = float(veri.get('kur_usd_tl', 38.5))
        kur_eur  = float(veri.get('kur_eur_usd', 1.08))
        musteri  = veri.get('musteri', '').strip()
        aciklama = veri.get('aciklama', '').strip()
        durum    = veri.get('durum', 'tamamlandi')

        sonuc = hesapla_hesap(kalemler, kdv_pct, kur_usd, kur_eur)
        ref_no = yeni_ref_no(session['kullanici_adi'])

        db = get_db()
        gemi_grt   = int(veri.get('gemi_grt') or 0) or None
        gemi_nrt   = int(veri.get('gemi_nrt') or 0) or None
        musteri_id = veri.get('musteri_id') or None
        db.execute('''
            INSERT INTO hesap
            (ref_no, kullanici_id, musteri, musteri_id, gemi_adi, sefer_no,
             gemi_gelis, gemi_gidis, gemi_grt, gemi_nrt, aciklama, durum,
             kdv_pct, kur_usd_tl, kur_eur_usd,
             toplam_usd, kdv_usd, genel_toplam_usd, genel_toplam_tl)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (ref_no, session['kullanici_id'], musteri, musteri_id,
              veri.get('gemi_adi','').strip(), veri.get('sefer_no','').strip(),
              veri.get('gemi_gelis','').strip(), veri.get('gemi_gidis','').strip(),
              gemi_grt, gemi_nrt, aciklama, durum,
              kdv_pct, kur_usd, kur_eur,
              sonuc['toplam_usd'], sonuc['kdv_usd'],
              sonuc['genel_toplam_usd'], sonuc['genel_toplam_tl']))

        hesap_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]

        for i, (k, s) in enumerate(zip(kalemler, sonuc['kalem_sonuclari']), 1):
            db.execute('''
                INSERT INTO hesap_kalem
                (hesap_id, sira, kategori, hizmet_kodu, hizmet_adi,
                 kont_tip, durum, rejim,
                 miktar, miktar_birim, giris_tarihi, cikis_tarihi,
                 gun_sayisi, muafiyet_gun, ucretli_gun,
                 birim_fiyat, tutar_usd, tutar_tl, aciklama,
                 konteyner_no, bl_no, seal_no, agirlik_kg, yuk_cinsi)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                hesap_id, i,
                k.get('kategori', ''), k.get('kod', ''), s.get('aciklama', ''),
                k.get('kont_tip'), k.get('durum'), k.get('rejim'),
                float(k.get('miktar', 1)), k.get('miktar_birim', 'adet'),
                k.get('giris_tarihi'), k.get('cikis_tarihi'),
                s.get('gun_sayisi'), s.get('muafiyet_gun', 0), s.get('ucretli_gun'),
                float(s.get('birim_fiyat', 0)),
                float(s.get('tutar_usd', 0)),
                float(s.get('tutar_tl', 0)),
                s.get('aciklama', ''),
                k.get('konteyner_no'), k.get('bl_no'), k.get('seal_no'),
                float(k.get('agirlik_kg', 0) or 0),
                k.get('yuk_cinsi', ''),
            ))

        # Konteyner geçmişi kaydet — sadece ardiye ve takip gerektiren hizmetler
        GECMIS_HIZMETLER = {'kont_ardiye','ton_ardiye','reefer_elektrik','muayene','xray',
                            'ic_dolum','ic_bosalt','reefer_ic','kont_shift_dolu','kont_shift_bos','kont_limbo'}
        for i, (k, s) in enumerate(zip(kalemler, sonuc['kalem_sonuclari']), 1):
            kont_no_raw = k.get('konteyner_no', '')
            hizmet_kodu = k.get('kod', '')
            if kont_no_raw and hizmet_kodu in GECMIS_HIZMETLER:
                # Virgülle ayrılmış konteyner numaralarını ayrı ayrı kaydet
                kont_nolar = [kn.strip().upper() for kn in kont_no_raw.split(',') if kn.strip()]
                miktar = len(kont_nolar) if kont_nolar else 1
                tutar_per_kont = float(s.get('tutar_usd', 0)) / max(miktar, 1)
                for kn in kont_nolar:
                    db.execute('''
                        INSERT INTO konteyner_gecmis
                        (konteyner_no, hesap_id, bl_no, hizmet_kodu,
                         giris_tarihi, cikis_tarihi, tutar_usd, manifesto_id)
                        VALUES (?,?,?,?,?,?,?,?)
                    ''', (
                        kn, hesap_id, k.get('bl_no'),
                        k.get('kod'), k.get('giris_tarihi'), k.get('cikis_tarihi'),
                        round(tutar_per_kont, 2),
                        k.get('manifesto_id'),
                    ))

        db.commit()

        # QR kod oluştur
        try:
            from qr_uret import qr_uret
            hesap_dict = dict(db.execute("SELECT * FROM hesap WHERE id=?", (hesap_id,)).fetchone())
            qr_uret(hesap_dict)
        except Exception as qe:
            print(f"QR oluşturma hatası (kritik değil): {qe}")
        
        # Log
        log_kaydet('hesap_kaydet', 'hesap', hesap_id, ref_no,
                   yeni_deger={'musteri': musteri, 'gemi': veri.get('gemi_adi', ''),
                               'tutar_usd': sonuc.get('genel_toplam_usd', 0)})

        return jsonify({'ok': True, 'ref_no': ref_no, 'hesap_id': hesap_id})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400
    finally:
        if db:
            db.close()


@app.route('/api/hesap/<int:hesap_id>/kalemler')
@giris_gerekli
def api_hesap_kalemler(hesap_id):
    """Düzenleme için hesap + kalemlerini JSON döndür"""
    db = get_db()
    h = db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h JOIN kullanici k ON h.kullanici_id = k.id
        WHERE h.id = ?
    ''', (hesap_id,)).fetchone()
    if not h:
        db.close()
        return jsonify({'ok': False, 'hata': 'Hesap bulunamadı'}), 404
    if session.get('rol') != 'admin' and h['kullanici_id'] != session['kullanici_id']:
        db.close()
        return jsonify({'ok': False, 'hata': 'Yetki yok'}), 403

    kalemler = [dict(r) for r in db.execute(
        "SELECT * FROM hesap_kalem WHERE hesap_id = ? ORDER BY sira", (hesap_id,)
    ).fetchall()]
    db.close()

    return jsonify({
        'ok': True,
        'hesap': dict(h),
        'kalemler': kalemler
    })


@app.route('/api/guncelle', methods=['POST'])
@giris_gerekli
def api_guncelle():
    """Mevcut hesabı güncelle — aynı ref_no ile kaydet"""
    db = None
    try:
        veri = request.get_json()
        hesap_id_raw = veri.get('hesap_id')
        if not hesap_id_raw:
            return jsonify({'ok': False, 'hata': 'Hesap ID belirtilmedi — önce kaydedin'}), 400
        hesap_id = int(hesap_id_raw)

        db = get_db()
        h = db.execute("SELECT * FROM hesap WHERE id = ?", (hesap_id,)).fetchone()
        if not h:
            return jsonify({'ok': False, 'hata': 'Hesap bulunamadı'}), 404
        if session.get('rol') != 'admin' and h['kullanici_id'] != session['kullanici_id']:
            return jsonify({'ok': False, 'hata': 'Yetki yok'}), 403

        kalemler = veri.get('kalemler', [])
        kdv_pct  = float(veri.get('kdv_pct', 0))
        kur_usd  = float(veri.get('kur_usd_tl', 38.5))
        kur_eur  = float(veri.get('kur_eur_usd', 1.08))
        musteri  = veri.get('musteri', '').strip()
        aciklama = veri.get('aciklama', '').strip()
        durum    = veri.get('durum', 'tamamlandi')

        sonuc = hesapla_hesap(kalemler, kdv_pct, kur_usd, kur_eur)

        gemi_grt   = int(veri.get('gemi_grt') or 0) or None
        gemi_nrt   = int(veri.get('gemi_nrt') or 0) or None
        musteri_id = veri.get('musteri_id') or None

        # Hesap bilgilerini güncelle
        db.execute('''
            UPDATE hesap SET
                musteri=?, musteri_id=?, gemi_adi=?, sefer_no=?,
                gemi_gelis=?, gemi_gidis=?, gemi_grt=?, gemi_nrt=?,
                aciklama=?, durum=?,
                kdv_pct=?, kur_usd_tl=?, kur_eur_usd=?,
                toplam_usd=?, kdv_usd=?, genel_toplam_usd=?, genel_toplam_tl=?,
                guncelleme=datetime('now','localtime')
            WHERE id=?
        ''', (musteri, musteri_id,
              veri.get('gemi_adi','').strip(), veri.get('sefer_no','').strip(),
              veri.get('gemi_gelis','').strip(), veri.get('gemi_gidis','').strip(),
              gemi_grt, gemi_nrt, aciklama, durum,
              kdv_pct, kur_usd, kur_eur,
              sonuc['toplam_usd'], sonuc['kdv_usd'],
              sonuc['genel_toplam_usd'], sonuc['genel_toplam_tl'],
              hesap_id))

        # Eski kalemleri sil, yenilerini yaz
        db.execute("DELETE FROM hesap_kalem WHERE hesap_id = ?", (hesap_id,))

        for i, (k, s) in enumerate(zip(kalemler, sonuc['kalem_sonuclari']), 1):
            db.execute('''
                INSERT INTO hesap_kalem
                (hesap_id, sira, kategori, hizmet_kodu, hizmet_adi,
                 kont_tip, durum, rejim,
                 miktar, miktar_birim, giris_tarihi, cikis_tarihi,
                 gun_sayisi, muafiyet_gun, ucretli_gun,
                 birim_fiyat, tutar_usd, tutar_tl, aciklama,
                 konteyner_no, bl_no, seal_no, agirlik_kg, yuk_cinsi)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                hesap_id, i,
                k.get('kategori', ''), k.get('kod', ''), s.get('aciklama', ''),
                k.get('kont_tip'), k.get('durum'), k.get('rejim'),
                float(k.get('miktar', 1)), k.get('miktar_birim', 'adet'),
                k.get('giris_tarihi'), k.get('cikis_tarihi'),
                s.get('gun_sayisi'), s.get('muafiyet_gun', 0), s.get('ucretli_gun'),
                float(s.get('birim_fiyat', 0)),
                float(s.get('tutar_usd', 0)),
                float(s.get('tutar_tl', 0)),
                s.get('aciklama', ''),
                k.get('konteyner_no'), k.get('bl_no'), k.get('seal_no'),
                float(k.get('agirlik_kg', 0) or 0),
                k.get('yuk_cinsi', ''),
            ))

        # Eski konteyner geçmişini temizle ve yeniden yaz
        GECMIS_HIZMETLER2 = {'kont_ardiye','ton_ardiye','reefer_elektrik','muayene','xray',
                             'ic_dolum','ic_bosalt','reefer_ic','kont_shift_dolu','kont_shift_bos','kont_limbo'}
        db.execute("DELETE FROM konteyner_gecmis WHERE hesap_id = ?", (hesap_id,))
        for i, (k, s) in enumerate(zip(kalemler, sonuc['kalem_sonuclari']), 1):
            kont_no_raw = k.get('konteyner_no', '')
            hizmet_kodu = k.get('kod', '')
            if kont_no_raw and hizmet_kodu in GECMIS_HIZMETLER2:
                kont_nolar = [kn.strip().upper() for kn in kont_no_raw.split(',') if kn.strip()]
                miktar = len(kont_nolar) if kont_nolar else 1
                tutar_per_kont = float(s.get('tutar_usd', 0)) / max(miktar, 1)
                for kn in kont_nolar:
                    db.execute('''
                        INSERT INTO konteyner_gecmis
                        (konteyner_no, hesap_id, bl_no, hizmet_kodu,
                         giris_tarihi, cikis_tarihi, tutar_usd, manifesto_id)
                        VALUES (?,?,?,?,?,?,?,?)
                    ''', (
                        kn, hesap_id, k.get('bl_no'),
                        k.get('kod'), k.get('giris_tarihi'), k.get('cikis_tarihi'),
                        round(tutar_per_kont, 2),
                        k.get('manifesto_id'),
                    ))

        db.commit()

        # QR kod yenile
        try:
            from qr_uret import qr_uret
            hesap_dict = dict(db.execute("SELECT * FROM hesap WHERE id=?", (hesap_id,)).fetchone())
            qr_uret(hesap_dict)
        except Exception as qe:
            print(f"QR güncelleme hatası (kritik değil): {qe}")
        log_kaydet('hesap_guncelle', 'hesap', hesap_id, h['ref_no'],
                   yeni_deger={'musteri': musteri, 'gemi': veri.get('gemi_adi', ''),
                               'tutar_usd': sonuc.get('genel_toplam_usd', 0)})
        return jsonify({'ok': True, 'ref_no': h['ref_no'], 'hesap_id': hesap_id})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400
    finally:
        if db:
            db.close()


@app.route('/api/hesap/<int:hesap_id>/sil', methods=['POST'])
@giris_gerekli
def api_hesap_sil(hesap_id):
    """Hesap ve ilişkili kayıtları sil"""
    # Admin her zaman silebilir, diğerleri silme yetkisi gerektirir
    if session.get('rol') != 'admin':
        yetkiler = session.get('yetkiler', '')
        if 'silme' not in yetkiler:
            return jsonify({'ok': False, 'hata': 'Silme yetkiniz yok'}), 403
    db = None
    try:
        db = get_db()
        h = db.execute("SELECT ref_no FROM hesap WHERE id = ?", (hesap_id,)).fetchone()
        if not h:
            return jsonify({'ok': False, 'hata': 'Hesap bulunamadı'}), 404

        ref_no = h['ref_no']

        # QR dosyasını sil
        try:
            from qr_uret import qr_dosya_yolu
            qr_dosya = qr_dosya_yolu(ref_no)
            if os.path.exists(qr_dosya):
                os.remove(qr_dosya)
        except Exception:
            pass

        db.execute("DELETE FROM konteyner_gecmis WHERE hesap_id = ?", (hesap_id,))
        db.execute("DELETE FROM hesap_kalem WHERE hesap_id = ?", (hesap_id,))
        db.execute("DELETE FROM hesap WHERE id = ?", (hesap_id,))
        db.commit()

        # Log
        log_kaydet('hesap_sil', 'hesap', hesap_id, ref_no)

        return jsonify({'ok': True, 'ref_no': ref_no})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400
    finally:
        if db:
            db.close()


@app.route('/api/manifesto/<int:mid>/sil', methods=['POST'])
@giris_gerekli
def api_manifesto_sil(mid):
    """Manifesto kaydını sil — silme yetkisi gerekli"""
    yetkiler = session.get('yetkiler', '')
    if session.get('rol') != 'admin' and 'silme' not in yetkiler:
        return jsonify({'ok': False, 'hata': 'Silme yetkiniz yok'}), 403
    db = None
    try:
        db = get_db()
        m = db.execute("SELECT dosya_adi FROM manifesto WHERE id = ?", (mid,)).fetchone()
        if not m:
            return jsonify({'ok': False, 'hata': 'Manifesto bulunamadı'}), 404

        dosya_adi = m['dosya_adi']

        # Manifesto dosyasını sil
        dosya_yolu = os.path.join(MANIFESTO_KLASOR, dosya_adi)
        if os.path.exists(dosya_yolu):
            os.remove(dosya_yolu)

        # DB kaydını sil
        db.execute("DELETE FROM manifesto WHERE id = ?", (mid,))
        db.commit()
        log_kaydet('manifesto_sil', 'manifesto', mid, dosya_adi)
        return jsonify({'ok': True, 'dosya': dosya_adi})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400
    finally:
        if db:
            db.close()


# ─────────────────────────────────────────────────────────────────────────────
# Arama & Listeleme
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/arama')
@giris_gerekli
def arama():
    return render_template('arama.html')


@app.route('/api/ara')
@giris_gerekli
def api_ara():
    q       = request.args.get('q', '').strip()
    tarih1  = request.args.get('tarih1', '')
    tarih2  = request.args.get('tarih2', '')
    kuid    = request.args.get('kullanici_id', '')
    gemi    = request.args.get('gemi', '').strip()
    musteri = request.args.get('musteri', '').strip()
    durum   = request.args.get('durum', '').strip()

    sql = '''
        SELECT DISTINCT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h
        JOIN kullanici k ON h.kullanici_id = k.id
        WHERE 1=1
    '''
    params = []
    joins = ''

    # BL veya konteyner no ile arama — hesap_kalem tablosuna join
    if q and (len(q) >= 4):
        joins = " LEFT JOIN hesap_kalem hk ON hk.hesap_id = h.id"
        sql = sql.replace('FROM hesap h', f'FROM hesap h {joins}')
        sql += " AND (h.ref_no LIKE ? OR h.musteri LIKE ? OR h.gemi_adi LIKE ? OR h.sefer_no LIKE ? OR h.aciklama LIKE ? OR hk.konteyner_no LIKE ? OR hk.bl_no LIKE ?)"
        params += [f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%']
    elif q:
        sql += " AND (h.ref_no LIKE ? OR h.musteri LIKE ? OR h.gemi_adi LIKE ? OR h.sefer_no LIKE ? OR h.aciklama LIKE ?)"
        params += [f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%']

    if gemi:
        sql += " AND h.gemi_adi LIKE ?"
        params.append(f'%{gemi}%')
    if musteri:
        sql += " AND h.musteri LIKE ?"
        params.append(f'%{musteri}%')
    if durum:
        sql += " AND h.durum = ?"
        params.append(durum)
    if tarih1:
        sql += " AND date(h.olusturma) >= ?"
        params.append(tarih1)
    if tarih2:
        sql += " AND date(h.olusturma) <= ?"
        params.append(tarih2)
    if kuid:
        sql += " AND h.kullanici_id = ?"
        params.append(kuid)
    if session.get('rol') != 'admin':
        sql += " AND h.kullanici_id = ?"
        params.append(session['kullanici_id'])

    sql += " ORDER BY h.olusturma DESC LIMIT 200"

    db = get_db()
    hesaplar = [dict(r) for r in db.execute(sql, params).fetchall()]

    # Toplam özet
    toplam_usd = sum(h.get('genel_toplam_usd', 0) or 0 for h in hesaplar)
    toplam_tl = sum(h.get('genel_toplam_tl', 0) or 0 for h in hesaplar)

    # Benzersiz gemi ve müşteri listeleri (filtre dropdown için)
    gemiler = [r[0] for r in db.execute(
        "SELECT DISTINCT gemi_adi FROM hesap WHERE gemi_adi IS NOT NULL AND gemi_adi != '' ORDER BY gemi_adi"
    ).fetchall()]
    musteriler = [r[0] for r in db.execute(
        "SELECT DISTINCT musteri FROM hesap WHERE musteri IS NOT NULL AND musteri != '' ORDER BY musteri"
    ).fetchall()]

    db.close()
    return jsonify({
        'ok': True, 'hesaplar': hesaplar,
        'toplam_usd': toplam_usd, 'toplam_tl': toplam_tl,
        'gemiler': gemiler, 'musteriler': musteriler,
    })


@app.route('/hesap/<int:hesap_id>')
@giris_gerekli
def hesap_detay(hesap_id):
    db = get_db()
    h = db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h JOIN kullanici k ON h.kullanici_id = k.id
        WHERE h.id = ?
    ''', (hesap_id,)).fetchone()

    if not h:
        db.close()
        abort(404)
    # Admin değilse kendi hesabı değilse erişim yok
    if session.get('rol') != 'admin' and h['kullanici_id'] != session['kullanici_id']:
        db.close()
        abort(403)

    kalemler = db.execute(
        "SELECT * FROM hesap_kalem WHERE hesap_id = ? ORDER BY sira", (hesap_id,)
    ).fetchall()
    db.close()

    # QR kod base64 oluştur
    qr_img = None
    try:
        from qr_uret import qr_base64
        qr_img = qr_base64(dict(h))
    except Exception as qe:
        print(f"QR gösterim hatası: {qe}")

    return render_template('hesap_detay.html', hesap=h, kalemler=kalemler, qr_img=qr_img)


# ─────────────────────────────────────────────────────────────────────────────
# Düzenleme
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/hesap/<int:hesap_id>/duzenle', methods=['GET', 'POST'])
@giris_gerekli
def hesap_duzenle(hesap_id):
    db = get_db()
    h = db.execute("SELECT * FROM hesap WHERE id = ?", (hesap_id,)).fetchone()
    if not h:
        db.close()
        abort(404)
    if session.get('rol') != 'admin' and h['kullanici_id'] != session['kullanici_id']:
        db.close()
        abort(403)

    if request.method == 'POST':
        musteri    = request.form.get('musteri', '').strip()
        gemi_adi   = request.form.get('gemi_adi', '').strip()
        sefer_no   = request.form.get('sefer_no', '').strip()
        gemi_gelis = request.form.get('gemi_gelis', '').strip()
        gemi_gidis = request.form.get('gemi_gidis', '').strip()
        aciklama   = request.form.get('aciklama', '').strip()
        durum      = request.form.get('durum', 'tamamlandi')
        gemi_grt = int(request.form.get('gemi_grt') or 0) or None
        gemi_nrt = int(request.form.get('gemi_nrt') or 0) or None
        db.execute('''
            UPDATE hesap SET musteri=?, gemi_adi=?, sefer_no=?,
            gemi_gelis=?, gemi_gidis=?, gemi_grt=?, gemi_nrt=?,
            aciklama=?, durum=?,
            guncelleme=datetime('now','localtime') WHERE id=?
        ''', (musteri, gemi_adi, sefer_no, gemi_gelis, gemi_gidis,
              gemi_grt, gemi_nrt, aciklama, durum, hesap_id))
        db.commit()
        db.close()
        flash(f"Hesap {h['ref_no']} güncellendi.", 'success')
        return redirect(url_for('hesap_detay', hesap_id=hesap_id))

    kalemler = db.execute(
        "SELECT * FROM hesap_kalem WHERE hesap_id = ? ORDER BY sira", (hesap_id,)
    ).fetchall()
    db.close()
    return render_template('hesap_duzenle.html', hesap=h, kalemler=kalemler)


# ─────────────────────────────────────────────────────────────────────────────
# Vezne / Tahsilat Modülü
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/vezne')
@giris_gerekli
def vezne():
    """Vezne ekranı — QR okutma ve tahsilat"""
    return render_template('vezne.html')


@app.route('/api/vezne/hesap_bul')
@giris_gerekli
def api_vezne_hesap_bul():
    """Ref no veya QR içeriği ile hesabı bul"""
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify({'ok': False, 'hata': 'Arama değeri gerekli'}), 400

    # QR içeriğinden ref_no çıkar (JSON ise)
    ref_no = q
    if q.startswith('{'):
        try:
            import json as _json
            d = _json.loads(q)
            if d.get('sys') == 'porttrack':
                ref_no = d.get('ref', '')
        except Exception:
            ref_no = q

    db = get_db()
    h = db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h JOIN kullanici k ON h.kullanici_id = k.id
        WHERE h.ref_no = ? OR h.id = ?
    ''', (ref_no, ref_no if ref_no.isdigit() else 0)).fetchone()

    if not h:
        db.close()
        return jsonify({'ok': False, 'hata': f'Hesap bulunamadı: {ref_no}'}), 404

    # Ödeme geçmişini al
    odemeler = [dict(r) for r in db.execute('''
        SELECT o.*, k.ad_soyad as kullanici_adi
        FROM odeme o JOIN kullanici k ON o.kullanici_id = k.id
        WHERE o.hesap_id = ?
        ORDER BY o.olusturma DESC
    ''', (h['id'],)).fetchall()]

    # Toplam ödenen ve kalan tutar
    odenen_usd = sum(o.get('tutar_usd', 0) or 0 for o in odemeler)
    odenen_tl = sum(o.get('tutar_tl', 0) or 0 for o in odemeler)
    kalan_usd = round((h['genel_toplam_usd'] or 0) - odenen_usd, 2)
    kalan_tl = round((h['genel_toplam_tl'] or 0) - odenen_tl, 2)

    db.close()
    return jsonify({
        'ok': True,
        'hesap': dict(h),
        'odemeler': odemeler,
        'odenen_usd': odenen_usd,
        'odenen_tl': odenen_tl,
        'kalan_usd': kalan_usd,
        'kalan_tl': kalan_tl,
    })


@app.route('/api/vezne/odeme', methods=['POST'])
@giris_gerekli
def api_vezne_odeme():
    """Yeni ödeme kaydet"""
    db = None
    try:
        veri = request.get_json()
        hesap_id = veri.get('hesap_id')
        odeme_tipi = veri.get('odeme_tipi', 'tam')  # tam, kismi, avans
        odeme_yontemi = veri.get('odeme_yontemi', 'nakit')  # nakit, havale, kart, cek, mahsup
        tutar_usd = float(veri.get('tutar_usd', 0) or 0)
        tutar_tl = float(veri.get('tutar_tl', 0) or 0)
        kur_usd_tl = float(veri.get('kur_usd_tl', 38.5))
        para_birimi = veri.get('para_birimi', 'USD')
        aciklama = veri.get('aciklama', '').strip()
        musteri = veri.get('musteri', '').strip()

        if tutar_usd <= 0 and tutar_tl <= 0:
            return jsonify({'ok': False, 'hata': 'Tutar girmelisiniz'}), 400

        # Avans değilse hesap_id zorunlu
        ref_no = ''
        if odeme_tipi != 'avans':
            if not hesap_id:
                return jsonify({'ok': False, 'hata': 'Hesap seçmelisiniz'}), 400
            db = get_db()
            h = db.execute("SELECT ref_no, musteri FROM hesap WHERE id = ?", (hesap_id,)).fetchone()
            if not h:
                return jsonify({'ok': False, 'hata': 'Hesap bulunamadı'}), 404
            ref_no = h['ref_no']
            if not musteri:
                musteri = h['musteri'] or ''
        else:
            db = get_db()

        # USD/TL dönüşümü — sadece birini girmişse diğerini hesapla
        if tutar_usd > 0 and tutar_tl <= 0:
            tutar_tl = round(tutar_usd * kur_usd_tl, 2)
        elif tutar_tl > 0 and tutar_usd <= 0:
            tutar_usd = round(tutar_tl / kur_usd_tl, 2)

        # Makbuz no — yıl + sıra
        yil = date.today().year
        son = db.execute(
            "SELECT COUNT(*) as c FROM odeme WHERE strftime('%Y', olusturma) = ?", (str(yil),)
        ).fetchone()
        makbuz_no = f"MKB-{yil}-{(son['c'] or 0) + 1:05d}"

        cur = db.execute('''
            INSERT INTO odeme
            (hesap_id, ref_no, odeme_tipi, odeme_yontemi, tutar_usd, tutar_tl,
             kur_usd_tl, para_birimi, makbuz_no, aciklama, musteri, kullanici_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (hesap_id or None, ref_no, odeme_tipi, odeme_yontemi,
              tutar_usd, tutar_tl, kur_usd_tl, para_birimi,
              makbuz_no, aciklama, musteri, session['kullanici_id']))
        odeme_id = cur.lastrowid
        db.commit()

        # Log
        log_kaydet('odeme_al', 'odeme', odeme_id, makbuz_no,
                   yeni_deger={'tutar_usd': tutar_usd, 'tutar_tl': tutar_tl,
                               'yontem': odeme_yontemi, 'tip': odeme_tipi,
                               'ref_no': ref_no})

        return jsonify({'ok': True, 'odeme_id': odeme_id, 'makbuz_no': makbuz_no})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400
    finally:
        if db:
            db.close()


@app.route('/api/vezne/odemeler')
@giris_gerekli
def api_vezne_odemeler():
    """Gün/aralık bazında ödeme listesi"""
    tarih1 = request.args.get('tarih1', date.today().isoformat())
    tarih2 = request.args.get('tarih2', tarih1)

    db = get_db()
    rows = db.execute('''
        SELECT o.*, k.ad_soyad as kullanici_adi, h.gemi_adi
        FROM odeme o
        JOIN kullanici k ON o.kullanici_id = k.id
        LEFT JOIN hesap h ON o.hesap_id = h.id
        WHERE date(o.olusturma) >= ? AND date(o.olusturma) <= ?
        ORDER BY o.olusturma DESC
    ''', (tarih1, tarih2)).fetchall()
    odemeler = [dict(r) for r in rows]

    # Özet
    toplam_usd = sum(o.get('tutar_usd', 0) or 0 for o in odemeler)
    toplam_tl = sum(o.get('tutar_tl', 0) or 0 for o in odemeler)

    # Yöntem bazında özet
    yontem_ozet = {}
    for o in odemeler:
        y = o['odeme_yontemi']
        if y not in yontem_ozet:
            yontem_ozet[y] = {'sayi': 0, 'usd': 0, 'tl': 0}
        yontem_ozet[y]['sayi'] += 1
        yontem_ozet[y]['usd'] += o.get('tutar_usd', 0) or 0
        yontem_ozet[y]['tl'] += o.get('tutar_tl', 0) or 0

    db.close()
    return jsonify({
        'ok': True,
        'odemeler': odemeler,
        'toplam_usd': toplam_usd,
        'toplam_tl': toplam_tl,
        'yontem_ozet': yontem_ozet,
    })


@app.route('/api/vezne/odeme/<int:oid>/sil', methods=['POST'])
@giris_gerekli
def api_vezne_odeme_sil(oid):
    """Ödeme kaydını sil — sadece admin"""
    if session.get('rol') != 'admin':
        yetkiler = session.get('yetkiler', '')
        if 'silme' not in yetkiler:
            return jsonify({'ok': False, 'hata': 'Silme yetkiniz yok'}), 403
    db = get_db()
    # Silmeden önce veriyi al (log için)
    o = db.execute("SELECT * FROM odeme WHERE id = ?", (oid,)).fetchone()
    eski = dict(o) if o else None
    db.execute("DELETE FROM odeme WHERE id = ?", (oid,))
    db.commit()
    db.close()
    # Log
    log_kaydet('odeme_sil', 'odeme', oid,
               (eski.get('makbuz_no') if eski else str(oid)),
               eski_deger=eski)
    return jsonify({'ok': True})


# ─────────────────────────────────────────────────────────────────────────────
# Yük Teslim / Mobil Kontrol
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/kontrol')
@giris_gerekli
def kontrol():
    """Mobil yük teslim kontrol ekranı — QR okutup ödeme durumu sor"""
    return render_template('kontrol.html')


@app.route('/api/kontrol/sorgula', methods=['POST'])
@giris_gerekli
def api_kontrol_sorgula():
    """Ref no veya QR içeriği ile ödeme durumunu sorgula"""
    veri = request.get_json()
    q = (veri.get('q', '') or '').strip()
    if not q:
        return jsonify({'ok': False, 'hata': 'Değer gerekli'}), 400

    # QR içeriği (JSON) ise ref_no çıkar
    ref_no = q
    if q.startswith('{'):
        try:
            import json as _json
            d = _json.loads(q)
            if d.get('sys') == 'porttrack':
                ref_no = d.get('ref', '')
        except Exception:
            ref_no = q

    db = get_db()
    h = db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h JOIN kullanici k ON h.kullanici_id = k.id
        WHERE h.ref_no = ?
    ''', (ref_no,)).fetchone()

    if not h:
        db.close()
        return jsonify({'ok': False, 'hata': f'Hesap bulunamadı: {ref_no}'}), 404

    odemeler = [dict(r) for r in db.execute('''
        SELECT o.*, k.ad_soyad as kullanici_adi
        FROM odeme o JOIN kullanici k ON o.kullanici_id = k.id
        WHERE o.hesap_id = ?
        ORDER BY o.olusturma DESC
    ''', (h['id'],)).fetchall()]

    # Konteyner listesi
    konteynerler = [dict(r) for r in db.execute('''
        SELECT DISTINCT konteyner_no, bl_no FROM konteyner_gecmis
        WHERE hesap_id = ? AND konteyner_no IS NOT NULL AND konteyner_no != ''
        ORDER BY konteyner_no
    ''', (h['id'],)).fetchall()]

    # Ardiye kalemleri kontrol — çıkış tarihi geçmişse uyarı + ek tutar
    ardiye_kalemleri = [dict(r) for r in db.execute('''
        SELECT * FROM hesap_kalem
        WHERE hesap_id = ? AND (
            lower(kategori) LIKE '%ardiye%' OR
            lower(hizmet_kodu) LIKE '%ardiye%' OR
            lower(hizmet_adi) LIKE '%ardiye%'
        )
        ORDER BY sira
    ''', (h['id'],)).fetchall()]

    db.close()

    # Ardiye aşım hesabı
    from datetime import date as _date, datetime as _datetime
    bugun = _date.today()
    ardiye_asimlari = []
    ek_ardiye_usd = 0

    for ak in ardiye_kalemleri:
        cikis_str = (ak.get('cikis_tarihi') or '').strip()
        if not cikis_str:
            continue
        try:
            cikis_dt = _datetime.strptime(cikis_str[:10], '%Y-%m-%d').date()
        except Exception:
            continue

        if bugun > cikis_dt:
            asim_gun = (bugun - cikis_dt).days
            # Günlük birim: toplam tutar / ücretli gün
            ucretli_gun = ak.get('ucretli_gun') or ak.get('gun_sayisi') or 1
            toplam_tutar = ak.get('tutar_usd', 0) or 0
            gunluk = toplam_tutar / ucretli_gun if ucretli_gun > 0 else 0
            ek_tutar = round(gunluk * asim_gun, 2)
            ek_ardiye_usd += ek_tutar
            ardiye_asimlari.append({
                'hizmet_adi': ak.get('hizmet_adi', ''),
                'cikis_tarihi': cikis_str[:10],
                'asim_gun': asim_gun,
                'gunluk_usd': round(gunluk, 2),
                'ek_tutar_usd': ek_tutar,
                'konteyner_no': ak.get('aciklama', ''),
            })

    odenen_usd = sum(o.get('tutar_usd', 0) or 0 for o in odemeler)
    odenen_tl = sum(o.get('tutar_tl', 0) or 0 for o in odemeler)
    toplam_usd = h['genel_toplam_usd'] or 0
    kalan_usd = round(toplam_usd - odenen_usd, 2)

    # Ödeme durumu — ardiye aşımı da varsa farklı durum
    if ardiye_asimlari and ek_ardiye_usd > 0:
        # Ardiye süresi dolmuş — ek ödeme gerekli
        if kalan_usd <= 0.01:
            durum = 'ardiye_asim'
            durum_metin = f'⏰ ARDİYE AŞIMI — Ek ödeme gerekli: ${ek_ardiye_usd:.2f}'
        else:
            durum = 'odenmedi'
            durum_metin = f'ÖDENMEMİŞ + ARDİYE AŞIMI — Toplam gerekli: ${(kalan_usd + ek_ardiye_usd):.2f}'
    elif kalan_usd <= 0.01:
        durum = 'odendi'
        durum_metin = 'ÖDENMİŞ — Yük Teslim Edilebilir'
    elif odenen_usd > 0:
        durum = 'kismi'
        durum_metin = f'KISMI ÖDEME — Kalan: ${kalan_usd:.2f}'
    else:
        durum = 'odenmedi'
        durum_metin = 'ÖDENMEMİŞ — Yük Teslim Edilemez'

    return jsonify({
        'ok': True,
        'durum': durum,
        'durum_metin': durum_metin,
        'hesap': dict(h),
        'odenen_usd': odenen_usd,
        'odenen_tl': odenen_tl,
        'kalan_usd': kalan_usd,
        'konteynerler': konteynerler,
        'odeme_sayisi': len(odemeler),
        'son_odeme': odemeler[0] if odemeler else None,
        'ardiye_asimlari': ardiye_asimlari,
        'ek_ardiye_usd': round(ek_ardiye_usd, 2),
    })


# ─────────────────────────────────────────────────────────────────────────────
# Raporlar
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/raporlar')
@giris_gerekli
def raporlar():
    return render_template('raporlar.html')


@app.route('/rapor/gun_sonu', methods=['POST'])
@giris_gerekli
def rapor_gun_sonu():
    tarih  = request.form.get('tarih', date.today().isoformat())
    format = request.form.get('format', 'pdf')

    db = get_db()
    hesaplar = [dict(r) for r in db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h JOIN kullanici k ON h.kullanici_id = k.id
        WHERE date(h.olusturma) = ?
        ORDER BY h.olusturma
    ''', (tarih,)).fetchall()]

    kullanici_ozeti = [dict(r) for r in db.execute('''
        SELECT k.ad_soyad, COUNT(h.id) as hesap_sayisi,
               COALESCE(SUM(h.genel_toplam_usd),0) as toplam_usd,
               COALESCE(SUM(h.genel_toplam_tl),0)  as toplam_tl
        FROM kullanici k
        LEFT JOIN hesap h ON k.id = h.kullanici_id AND date(h.olusturma) = ?
        WHERE k.aktif = 1
        GROUP BY k.id
        HAVING hesap_sayisi > 0
        ORDER BY toplam_usd DESC
    ''', (tarih,)).fetchall()]
    db.close()

    zaman = datetime.now().strftime('%Y%m%d_%H%M%S')
    if format == 'excel':
        dosya = os.path.join(Config.RAPOR_KLASOR, f"gun_sonu_{tarih}_{zaman}.xlsx")
        rpr.excel_gun_sonu_raporu(tarih, hesaplar, kullanici_ozeti, dosya)
        return send_file(dosya, as_attachment=True,
                         download_name=f"GunSonuRaporu_{tarih}.xlsx")
    else:
        dosya = os.path.join(Config.RAPOR_KLASOR, f"gun_sonu_{tarih}_{zaman}.pdf")
        rpr.pdf_gun_sonu_raporu(tarih, hesaplar, kullanici_ozeti, dosya)
        return send_file(dosya, as_attachment=True,
                         download_name=f"GunSonuRaporu_{tarih}.pdf")


@app.route('/rapor/vezne', methods=['POST'])
@giris_gerekli
def rapor_vezne():
    """Vezne tahsilat raporu — PDF veya Excel"""
    tarih1 = request.form.get('tarih1', date.today().isoformat())
    tarih2 = request.form.get('tarih2', tarih1)
    format = request.form.get('format', 'pdf')

    db = get_db()
    rows = db.execute('''
        SELECT o.*, k.ad_soyad as kullanici_adi, h.gemi_adi
        FROM odeme o
        JOIN kullanici k ON o.kullanici_id = k.id
        LEFT JOIN hesap h ON o.hesap_id = h.id
        WHERE date(o.olusturma) >= ? AND date(o.olusturma) <= ?
        ORDER BY o.olusturma
    ''', (tarih1, tarih2)).fetchall()
    odemeler = [dict(r) for r in rows]
    db.close()

    # Özetler
    toplam_usd = sum(o.get('tutar_usd', 0) or 0 for o in odemeler)
    toplam_tl = sum(o.get('tutar_tl', 0) or 0 for o in odemeler)
    ozet = {'toplam_usd': toplam_usd, 'toplam_tl': toplam_tl}

    # Yöntem bazlı
    yontem_ozet = {}
    for o in odemeler:
        y = o['odeme_yontemi']
        if y not in yontem_ozet:
            yontem_ozet[y] = {'sayi': 0, 'usd': 0, 'tl': 0}
        yontem_ozet[y]['sayi'] += 1
        yontem_ozet[y]['usd'] += o.get('tutar_usd', 0) or 0
        yontem_ozet[y]['tl'] += o.get('tutar_tl', 0) or 0

    # Kullanıcı bazlı
    kullanici_ozet = {}
    for o in odemeler:
        k = o.get('kullanici_adi', '—')
        if k not in kullanici_ozet:
            kullanici_ozet[k] = {'sayi': 0, 'usd': 0, 'tl': 0}
        kullanici_ozet[k]['sayi'] += 1
        kullanici_ozet[k]['usd'] += o.get('tutar_usd', 0) or 0
        kullanici_ozet[k]['tl'] += o.get('tutar_tl', 0) or 0

    zaman = datetime.now().strftime('%Y%m%d_%H%M%S')
    dosya_adi = f"vezne_{tarih1}_{tarih2}"
    if format == 'excel':
        dosya = os.path.join(Config.RAPOR_KLASOR, f"{dosya_adi}_{zaman}.xlsx")
        rpr.excel_vezne_raporu(odemeler, tarih1, tarih2, ozet, yontem_ozet, kullanici_ozet, dosya)
        return send_file(dosya, as_attachment=True,
                         download_name=f"VezneRaporu_{tarih1}_{tarih2}.xlsx")
    else:
        dosya = os.path.join(Config.RAPOR_KLASOR, f"{dosya_adi}_{zaman}.pdf")
        rpr.pdf_vezne_raporu(odemeler, tarih1, tarih2, ozet, yontem_ozet, kullanici_ozet, dosya)
        return send_file(dosya, as_attachment=True,
                         download_name=f"VezneRaporu_{tarih1}_{tarih2}.pdf")


@app.route('/rapor/hesap/<int:hesap_id>/<format>')
@giris_gerekli
def rapor_hesap(hesap_id, format):
    db = get_db()
    h = db.execute('''
        SELECT h.*, k.ad_soyad as kullanici_adi
        FROM hesap h JOIN kullanici k ON h.kullanici_id = k.id
        WHERE h.id = ?
    ''', (hesap_id,)).fetchone()
    if not h:
        db.close()
        abort(404)

    kalemler = [dict(r) for r in db.execute(
        "SELECT * FROM hesap_kalem WHERE hesap_id = ? ORDER BY sira", (hesap_id,)
    ).fetchall()]
    db.close()

    h = dict(h)
    zaman = datetime.now().strftime('%Y%m%d_%H%M%S')
    ref = h['ref_no'].replace('-', '')

    if format == 'excel':
        dosya = os.path.join(Config.RAPOR_KLASOR, f"hesap_{ref}_{zaman}.xlsx")
        rpr.excel_hesap_raporu(h, kalemler, dosya)
        return send_file(dosya, as_attachment=True,
                         download_name=f"Hesap_{h['ref_no']}.xlsx")
    else:
        dosya = os.path.join(Config.RAPOR_KLASOR, f"hesap_{ref}_{zaman}.pdf")
        rpr.pdf_hesap_raporu(h, kalemler, dosya)
        return send_file(dosya, as_attachment=True,
                         download_name=f"Hesap_{h['ref_no']}.pdf")


# ─────────────────────────────────────────────────────────────────────────────
# Kullanıcı Yönetimi (sadece admin)
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/kullanicilar')
@giris_gerekli
@admin_gerekli
def kullanicilar():
    db = get_db()
    liste = db.execute('''
        SELECT k.*, COUNT(h.id) as hesap_sayisi
        FROM kullanici k
        LEFT JOIN hesap h ON k.id = h.kullanici_id
        GROUP BY k.id
        ORDER BY k.ad_soyad
    ''').fetchall()
    db.close()
    return render_template('kullanicilar.html', kullanicilar=liste)


@app.route('/kullanici/ekle', methods=['GET', 'POST'])
@giris_gerekli
@admin_gerekli
def kullanici_ekle():
    if request.method == 'POST':
        ad_soyad = request.form.get('ad_soyad', '').strip()
        kadi     = request.form.get('kullanici_adi', '').strip()
        sifre    = request.form.get('sifre', '')
        rol      = request.form.get('rol', 'kullanici')
        sifre2 = request.form.get('sifre2', '')
        if not ad_soyad or not kadi or not sifre:
            flash('Tüm alanları doldurun.', 'warning')
        elif sifre != sifre2:
            flash('Şifreler eşleşmiyor!', 'warning')
        elif len(sifre) < 6:
            flash('Şifre en az 6 karakter olmalı.', 'warning')
        else:
            try:
                # Yetkileri topla
                yetki_listesi = []
                for y in ['panel','hesaplama','vezne','kontrol','arama','raporlar','musteriler','kullanicilar','tarife','silme']:
                    if request.form.get(f'yetki_{y}'): yetki_listesi.append(y)
                yetkiler = ','.join(yetki_listesi) if rol != 'admin' else 'panel,hesaplama,vezne,kontrol,arama,raporlar,musteriler,kullanicilar,tarife,silme'

                db = get_db()
                db.execute('''
                    INSERT INTO kullanici (ad_soyad, kullanici_adi, sifre_hash, rol, yetkiler)
                    VALUES (?,?,?,?,?)
                ''', (ad_soyad, kadi, generate_password_hash(sifre), rol, yetkiler))
                db.commit()
                db.close()
                flash(f"Kullanıcı '{kadi}' eklendi.", 'success')
                return redirect(url_for('kullanicilar'))
            except Exception as e:
                flash(f"Hata: {e}", 'danger')
    return render_template('kullanici_form.html', islem='ekle')


@app.route('/kullanici/<int:kid>/duzenle', methods=['GET', 'POST'])
@giris_gerekli
@admin_gerekli
def kullanici_duzenle(kid):
    db = get_db()
    k = db.execute("SELECT * FROM kullanici WHERE id=?", (kid,)).fetchone()
    if not k:
        abort(404)
    if request.method == 'POST':
        ad_soyad = request.form.get('ad_soyad', '').strip()
        rol      = request.form.get('rol', 'kullanici')
        aktif    = 1 if request.form.get('aktif') else 0
        sifre    = request.form.get('sifre', '').strip()

        # Yetkileri topla
        yetki_listesi = []
        for y in ['panel','hesaplama','vezne','kontrol','arama','raporlar','musteriler','kullanicilar','tarife','silme']:
            if request.form.get(f'yetki_{y}'): yetki_listesi.append(y)
        yetkiler = ','.join(yetki_listesi) if rol != 'admin' else 'panel,hesaplama,vezne,kontrol,arama,raporlar,musteriler,kullanicilar,tarife,silme'

        if sifre:
            db.execute("UPDATE kullanici SET ad_soyad=?,rol=?,aktif=?,sifre_hash=?,yetkiler=? WHERE id=?",
                       (ad_soyad, rol, aktif, generate_password_hash(sifre), yetkiler, kid))
        else:
            db.execute("UPDATE kullanici SET ad_soyad=?,rol=?,aktif=?,yetkiler=? WHERE id=?",
                       (ad_soyad, rol, aktif, yetkiler, kid))
        db.commit()
        db.close()
        flash('Kullanıcı güncellendi.', 'success')
        return redirect(url_for('kullanicilar'))
    db.close()
    return render_template('kullanici_form.html', islem='duzenle', kullanici=k)


@app.route('/profil', methods=['GET', 'POST'])
@giris_gerekli
def profil():
    """Kendi şifresini değiştir"""
    if request.method == 'POST':
        eski  = request.form.get('eski_sifre', '')
        yeni  = request.form.get('yeni_sifre', '')
        yeni2 = request.form.get('yeni_sifre2', '')
        db = get_db()
        k = db.execute("SELECT * FROM kullanici WHERE id=?", (session['kullanici_id'],)).fetchone()
        if not check_password_hash(k['sifre_hash'], eski):
            flash('Mevcut şifre hatalı.', 'danger')
        elif yeni != yeni2:
            flash('Yeni şifreler eşleşmiyor.', 'warning')
        elif len(yeni) < 6:
            flash('Şifre en az 6 karakter olmalı.', 'warning')
        else:
            db.execute("UPDATE kullanici SET sifre_hash=? WHERE id=?",
                       (generate_password_hash(yeni), session['kullanici_id']))
            db.commit()
            flash('Şifreniz güncellendi.', 'success')
        db.close()
    return render_template('profil.html')



# ─────────────────────────────────────────────────────────────────────────────
# Tarife Yönetimi
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/tarife-yonetimi')
@giris_gerekli
@admin_gerekli
def tarife_yonetimi():
    from tarife_yonetici import tarife_bilgisi_listesi, _yukle
    tarifeler = tarife_bilgisi_listesi()
    aktif_yil = max(t['yil'] for t in tarifeler)
    return render_template('tarife_yonetim.html',
                           tarifeler=tarifeler, aktif_yil=aktif_yil)


@app.route('/api/tarife/<int:yil>')
@giris_gerekli
def api_tarife_getir(yil):
    """Tarife verilerini JSON olarak döndür"""
    from tarife_yonetici import tarife_yukle
    try:
        t = tarife_yukle(yil)
        # GK skala etiketleri
        gk_skala_veri = [
            {'etiket': '0 – 25.000 ton',          'fiyat': 6.0},
            {'etiket': '25.001 – 50.000 ton',      'fiyat': t.gk_skala(30000)},
            {'etiket': '50.001 – 75.000 ton',      'fiyat': t.gk_skala(60000)},
            {'etiket': '75.001 – 100.000 ton',     'fiyat': t.gk_skala(80000)},
            {'etiket': '100.001 – 125.000 ton',    'fiyat': t.gk_skala(110000)},
            {'etiket': '125.001 – 150.000 ton',    'fiyat': t.gk_skala(130000)},
            {'etiket': '150.001 ton ve üzeri',     'fiyat': t.gk_skala(200000)},
        ]
        veri = {
            'yil':    yil,
            'TANIM':  t.TANIM,
            'REEFER_ELEKTRIK': getattr(t, 'REEFER_ELEKTRIK', 50.0),
            'OOG_EK_ORAN':     getattr(t, 'OOG_EK_ORAN', 20.0),
            'ELLECLEME': {k: {'ad': v['ad'], 'birim': v['birim']}
                          for k, v in getattr(t, 'ELLECLEME', {}).items()},
            'KONTEYNER_YB': {
                k: v['birim'] for k,v in t.KONTEYNER_YB.items()
            },
            'ACENTE_CEKICI_BASLANGIC': getattr(t,'ACENTE_CEKICI_BASLANGIC',None),
            'ACENTE_CEKICI_dolu':  getattr(t,'ACENTE_CEKICI',{}).get('dolu_ve_40bos',0),
            'ACENTE_CEKICI_bos20': getattr(t,'ACENTE_CEKICI',{}).get('bos_20',0),
            'KONTEYNER_ARDIYE': t.KONTEYNER_ARDIYE,
            'KONTEYNER_ARDIYE_MUAFIYET': t.KONTEYNER_ARDIYE_MUAFIYET,
            'GK_YB_ESAS': t.GK_YB_ESAS,
            'GK_KABO':    t.GK_KABO,
            'GK_ARDIYE':  t.GK_ARDIYE,
            'GK_ARDIYE_MUAFIYET': t.GK_ARDIYE_MUAFIYET,
            'GK_SKALA':   gk_skala_veri,
            'DK_YB_ESAS': t.DK_YB_ESAS,
            'DK_KABO':    t.DK_KABO,
            'DK_ARDIYE':  t.DK_ARDIYE,
            'DK_ARDIYE_MUAFIYET': t.DK_ARDIYE_MUAFIYET,
            'PK_YB_ESAS': t.PK_YB_ESAS,
            'PK_ARDIYE':  t.PK_ARDIYE,
            'TERMINAL': {
                'ic_dolum':       {'20': t.TERMINAL['ic_dolum']['20'],       '40': t.TERMINAL['ic_dolum']['40']},
                'ic_bosalt':      {'20': t.TERMINAL['ic_bosalt']['20'],      '40': t.TERMINAL['ic_bosalt']['40']},
                'reefer_ic':      {'20': t.TERMINAL['reefer_ic']['20'],      '40': t.TERMINAL['reefer_ic']['40']},
                'muayene':        t.TERMINAL['muayene']['sabit'],
                'arac_muayene':   t.TERMINAL['arac_muayene']['sabit'],
                'xray':           t.TERMINAL['xray']['sabit'],
                'istif':          t.TERMINAL['istif']['sabit'],
                'emniyet':        t.TERMINAL['emniyet']['sabit'],
                'tir':            t.TERMINAL['tir']['sabit'],
                'izleme':         t.TERMINAL['izleme']['sabit'],
                'yikama_dolu':    t.TERMINAL['yikama_dolu']['sabit'],
                'yikama_bos':     t.TERMINAL['yikama_bos']['sabit'],
                'saglamlastirma': t.TERMINAL['saglamlastirma']['sabit'],
                'bos_bekleme':    t.TERMINAL['bos_bekleme']['sabit'],
            },
            'BARINMA':   t.BARINMA,
            'PALAMAR':   t.PALAMAR,
            'GEMI':      {k: v['sabit'] for k,v in t.GEMI.items()},
            'KONT_ATIK': t.KONT_ATIK,
            'ATIK':      {k: v['eur'] for k,v in t.ATIK.items()},
            'ISPS_YOLCU':  t.ISPS_YOLCU,
            'YOLCU_GIRIS': t.YOLCU_GIRIS,
            'YOLCU_CIKIS': t.YOLCU_CIKIS,
            'SHIFTING': {k: v['birim'] for k,v in getattr(t,'SHIFTING',{}).items()},
        }
        return jsonify(veri)
    except Exception as e:
        return jsonify({'hata': str(e)}), 400


@app.route('/api/tarife/kaydet', methods=['POST'])
@giris_gerekli
@admin_gerekli
def api_tarife_kaydet():
    """Yeni tarife dosyası oluştur"""
    try:
        v = request.get_json()
        yil       = int(v['yil'])
        genelge   = v['genelge']
        baslangic = v['baslangic']
        bitis     = v['bitis']

        # Skala fiyatları
        skala_fiyatlar = v.get('GK_SKALA_FIYATLAR',
                               [6.0, 5.5, 5.0, 4.5, 4.0, 3.5, 3.0])

        # Acente çekici
        ac_bas  = v.get('ACENTE_CEKICI_BASLANGIC')
        ac_dolu = float(v.get('ACENTE_CEKICI_dolu', 0))
        ac_bos  = float(v.get('ACENTE_CEKICI_bos20', 0))

        kont_yb_raw = v['KONTEYNER_YB']
        kont_ard_raw = v['KONTEYNER_ARDIYE']
        kont_muaf_raw = v['KONTEYNER_ARDIYE_MUAFIYET']
        term_raw = v['TERMINAL']
        shift_raw = v.get('SHIFTING', {})
        ellecleme = v.get('ELLECLEME', {})

        # Tüm değerleri sayıya çevir — dict gelebilir (api_tarife_getir dict döndürüyor)
        def _num(val, default=0):
            """Dict veya sayı → float"""
            if isinstance(val, dict):
                return float(val.get('birim', val.get('sabit', val.get('d1', default))))
            try: return float(val)
            except (TypeError, ValueError): return float(default)

        def _num_dict(d):
            """Dict'in tüm değerlerini sayıya çevir"""
            r = {}
            for k2, v2 in d.items():
                if isinstance(v2, dict):
                    # İç içe dict — d1/d2/esik gibi alt alanlar varsa koru
                    if any(sk in v2 for sk in ('d1','d2','esik')):
                        r[k2] = {sk: _num(sv) for sk, sv in v2.items()}
                    elif any(sk in v2 for sk in ('sabit','artim')):
                        r[k2] = {sk: _num(sv) for sk, sv in v2.items()}
                    elif '20' in v2 or '40' in v2:
                        r[k2] = {sk: _num(sv) for sk, sv in v2.items()}
                    elif 'ithal' in v2 or 'diger' in v2 or 'ticari' in v2:
                        r[k2] = {sk: _num(sv) for sk, sv in v2.items()}
                    elif 'kabotaj' in v2 or 'diger' in v2:
                        r[k2] = {sk2: (_num_dict(sv2) if isinstance(sv2, dict) else _num(sv2)) for sk2, sv2 in v2.items()}
                    else:
                        r[k2] = _num(v2)
                else:
                    r[k2] = _num(v2)
            return r

        kont_yb = _num_dict(kont_yb_raw)
        kont_ard = _num_dict(kont_ard_raw)
        kont_muaf = _num_dict(kont_muaf_raw)
        term = {}
        for tk, tv in term_raw.items():
            if isinstance(tv, dict):
                if '20' in tv or '40' in tv:
                    term[tk] = {sk: _num(sv) for sk, sv in tv.items()}
                else:
                    term[tk] = _num(tv)
            else:
                term[tk] = _num(tv)
        shift = {k2: _num(v2) for k2, v2 in shift_raw.items()}

        # SHIFTING default değerleri
        _kb = kont_yb.get("kont_bosalt_20", kont_yb.get("kont_bosalt", 85.0))
        _gk = _num(v.get("GK_YB_ESAS", 4.0))
        _dk = _num(v.get("DK_YB_ESAS", 4.0))

        # SHIFTING değerlerini sayıya çevir (dict gelebilir)
        def _shift_val(key, default):
            sv = shift.get(key, default)
            if isinstance(sv, dict): return float(sv.get('birim', default))
            return float(sv)

        # Ardiye RF/bos_rf default değerleri güvenli çek
        def _ard_rf(key, field, default):
            entry = kont_ard.get(key)
            if entry and isinstance(entry, dict):
                return _num(entry.get(field, default))
            return float(default)

        icerik = f'''"""
Alport İzmir Alsancak Liman Hizmetleri Tarifesi — {yil}
Kaynak: {genelge} Genelgesi ({baslangic} – {bitis})
"""

TANIM = {{
    'yil':       {yil},
    'genelge':   '{genelge}',
    'baslangic': '{baslangic}',
    'bitis':     '{bitis}',
    'liman':     'İzmir Alsancak Liman İşletmesi',
}}

# ── Konteyner Yükleme / Boşaltma ─────────────────────────────────────────────
KONTEYNER_YB = {{
    # Standart (GP/HC/TK)
    'kont_bosalt_20': {{'ad': "Dolu kont. boşaltma 20'",   'birim': {kont_yb.get("kont_bosalt_20", kont_yb.get("kont_bosalt", 85.0))}}},
    'kont_bosalt_40': {{'ad': "Dolu kont. boşaltma 40'",   'birim': {kont_yb.get("kont_bosalt_40", 110.0)}}},
    'kont_yukle_20':  {{'ad': "Dolu kont. yükleme 20'",    'birim': {kont_yb.get("kont_yukle_20",  kont_yb.get("kont_yukle",  70.0))}}},
    'kont_yukle_40':  {{'ad': "Dolu kont. yükleme 40'",    'birim': {kont_yb.get("kont_yukle_40",  90.0)}}},
    'kont_bos_yb_20': {{'ad': "Boş kont. yük/boş 20'",    'birim': {kont_yb.get("kont_bos_yb_20", kont_yb.get("kont_bos_yb", 32.0))}}},
    'kont_bos_yb_40': {{'ad': "Boş kont. yük/boş 40'",    'birim': {kont_yb.get("kont_bos_yb_40", 45.0)}}},
    'kont_tekrar_20': {{'ad': "Tekrar sevk 20'",            'birim': {kont_yb.get("kont_tekrar_20", kont_yb.get("kont_tekrar", 70.0))}}},
    'kont_tekrar_40': {{'ad': "Tekrar sevk 40'",            'birim': {kont_yb.get("kont_tekrar_40", 90.0)}}},
    # Reefer (RF/RH)
    'kont_bosalt_20rf': {{'ad': "Reefer boşaltma 20'",     'birim': {kont_yb.get("kont_bosalt_20rf", 110.0)}}},
    'kont_bosalt_40rf': {{'ad': "Reefer boşaltma 40'",     'birim': {kont_yb.get("kont_bosalt_40rf", 140.0)}}},
    'kont_yukle_20rf':  {{'ad': "Reefer yükleme 20'",      'birim': {kont_yb.get("kont_yukle_20rf",  95.0)}}},
    'kont_yukle_40rf':  {{'ad': "Reefer yükleme 40'",      'birim': {kont_yb.get("kont_yukle_40rf",  115.0)}}},
    'kont_bos_yb_rf':   {{'ad': "Boş reefer yük/boş",      'birim': {kont_yb.get("kont_bos_yb_rf",   50.0)}}},
    # OOG/OT/FR — standart baz (+ OOG_EK_ORAN % uygulanır)
    'kont_bosalt_20oog': {{'ad': "OOG boşaltma 20'",       'birim': {kont_yb.get("kont_bosalt_20", kont_yb.get("kont_bosalt", 85.0))}}},
    'kont_bosalt_40oog': {{'ad': "OOG boşaltma 40'",       'birim': {kont_yb.get("kont_bosalt_40", 110.0)}}},
    'kont_yukle_20oog':  {{'ad': "OOG yükleme 20'",        'birim': {kont_yb.get("kont_yukle_20",  kont_yb.get("kont_yukle", 70.0))}}},
    'kont_yukle_40oog':  {{'ad': "OOG yükleme 40'",        'birim': {kont_yb.get("kont_yukle_40",  90.0)}}},
    # Geriye uyumluluk
    'kont_bosalt': {{'ad': 'Dolu konteyner boşaltma (gemi→liman)', 'birim': {kont_yb.get("kont_bosalt_20", kont_yb.get("kont_bosalt", 85.0))}}},
    'kont_yukle':  {{'ad': 'Dolu konteyner yükleme (liman→gemi)',  'birim': {kont_yb.get("kont_yukle_20",  kont_yb.get("kont_yukle",  70.0))}}},
    'kont_bos_yb': {{'ad': 'Boş konteyner yükleme/boşaltma',       'birim': {kont_yb.get("kont_bos_yb_20", kont_yb.get("kont_bos_yb", 32.0))}}},
    'kont_tekrar': {{'ad': 'Tekrar sevk dolu konteyner',            'birim': {kont_yb.get("kont_tekrar_20", kont_yb.get("kont_tekrar", 70.0))}}},
}}

ACENTE_CEKICI_BASLANGIC = {repr(ac_bas)}
ACENTE_CEKICI = {{
    'dolu_ve_40bos': {ac_dolu},
    'bos_20':        {ac_bos},
}}

# ── Konteyner Ardiye ─────────────────────────────────────────────────────────
KONTEYNER_ARDIYE = {{
    '20_dolu': {{'d1': {kont_ard["20_dolu"]["d1"]},  'd2': {kont_ard["20_dolu"]["d2"]}, 'esik': {kont_ard["20_dolu"]["esik"]}}},
    '40_dolu': {{'d1': {kont_ard["40_dolu"]["d1"]}, 'd2': {kont_ard["40_dolu"]["d2"]}, 'esik': {kont_ard["40_dolu"]["esik"]}}},
    '20_bos':  {{'d1': {kont_ard["20_bos"]["d1"]},  'd2': {kont_ard["20_bos"]["d2"]},  'esik': 999}},
    '40_bos':  {{'d1': {kont_ard["40_bos"]["d1"]},  'd2': {kont_ard["40_bos"]["d2"]},  'esik': 999}},
    '20_dolu_rf': {{'d1': {_ard_rf("20_dolu_rf","d1",10.0)}, 'd2': {_ard_rf("20_dolu_rf","d2",15.0)}, 'esik': {kont_ard["20_dolu"]["esik"]}}},
    '40_dolu_rf': {{'d1': {_ard_rf("40_dolu_rf","d1",15.0)}, 'd2': {_ard_rf("40_dolu_rf","d2",22.0)}, 'esik': {kont_ard["40_dolu"]["esik"]}}},
    '20_bos_rf':  {{'d1': {_ard_rf("20_bos_rf","d1",6.0)}, 'd2': {_ard_rf("20_bos_rf","d1",6.0)}, 'esik': 999}},
    '40_bos_rf':  {{'d1': {_ard_rf("40_bos_rf","d1",9.0)}, 'd2': {_ard_rf("40_bos_rf","d1",9.0)}, 'esik': 999}},
}}

KONTEYNER_ARDIYE_MUAFIYET = {{
    'ithal':   {kont_muaf["ithal"]},
    'ihrac':   {kont_muaf["ihrac"]},
    'bos':     {kont_muaf["bos"]},
    'transit': {kont_muaf["transit"]},
    'vagon':   {kont_muaf["vagon"]},
}}

# ── Genel Kargo ──────────────────────────────────────────────────────────────
GK_YB_ESAS = {_num(v["GK_YB_ESAS"])}
GK_KABO    = {_num(v["GK_KABO"])}
GK_ARDIYE  = {{'ithal': {_num(v["GK_ARDIYE"]["ithal"])}, 'diger': {_num(v["GK_ARDIYE"]["diger"])}}}
GK_ARDIYE_MUAFIYET = {{'ithal': 0, 'diger': {_num(v["GK_ARDIYE_MUAFIYET"]["diger"])}}}

def gk_skala(ton):
    if ton <= 25000:   return {skala_fiyatlar[0]}
    if ton <= 50000:   return {skala_fiyatlar[1]}
    if ton <= 75000:   return {skala_fiyatlar[2]}
    if ton <= 100000:  return {skala_fiyatlar[3]}
    if ton <= 125000:  return {skala_fiyatlar[4]}
    if ton <= 150000:  return {skala_fiyatlar[5]}
    return {skala_fiyatlar[6]}

# ── Dökme Katı ───────────────────────────────────────────────────────────────
DK_YB_ESAS = {_num(v["DK_YB_ESAS"])}
DK_KABO    = {_num(v["DK_KABO"])}
DK_ARDIYE  = {{'ithal': {_num(v["DK_ARDIYE"]["ithal"])}, 'diger': {_num(v["DK_ARDIYE"]["diger"])}}}
DK_ARDIYE_MUAFIYET = {{'ithal': 0, 'diger': {_num(v["DK_ARDIYE_MUAFIYET"]["diger"])}}}

def dk_skala(ton, rejim='ithal'):
    ithal = rejim.lower() in ('ithal', 'ithalat')
    if ton <= 200000:  return {_num(v["DK_YB_ESAS"])}
    if ton <= 300000:  return 3.75 if ithal else 3.50
    if ton <= 400000:  return 3.50 if ithal else 3.25
    if ton <= 500000:  return 3.25 if ithal else 3.00
    return 3.00 if ithal else 2.75

# ── Proje Kargo ──────────────────────────────────────────────────────────────
PK_YB_ESAS = {_num(v["PK_YB_ESAS"])}
PK_ARDIYE  = {{'d1': {_num(v["PK_ARDIYE"]["d1"])}, 'd2': {_num(v["PK_ARDIYE"]["d2"])}, 'esik': {int(_num(v["PK_ARDIYE"]["esik"]))}}}

# ── Terminal ─────────────────────────────────────────────────────────────────
TERMINAL = {{
    'ic_dolum':       {{'ad': 'İç dolum (stuffing)',           '20': {term["ic_dolum"]["20"]},  '40': {term["ic_dolum"]["40"]}}},
    'ic_bosalt':      {{'ad': 'İç boşaltım (stripping)',       '20': {term["ic_bosalt"]["20"]}, '40': {term["ic_bosalt"]["40"]}}},
    'reefer_ic':      {{'ad': 'Reefer iç dolum/boşaltım',      '20': {term["reefer_ic"]["20"]}, '40': {term["reefer_ic"]["40"]}}},
    'muayene':        {{'ad': 'Konteyner muayenesi',            'sabit': {term["muayene"]}}},
    'arac_muayene':   {{'ad': 'Araç muayenesi',                 'sabit': {term["arac_muayene"]}}},
    'xray':           {{'ad': 'X-Ray harici kontrol',           'sabit': {term["xray"]}}},
    'istif':          {{'ad': 'İstif sağlama/çözme',            'sabit': {term["istif"]}}},
    'emniyet':        {{'ad': 'Emniyet kilidi takma/sökme',     'sabit': {term["emniyet"]}}},
    'tir':            {{'ad': 'TIR giriş/çıkış',                'sabit': {term["tir"]}}},
    'izleme':         {{'ad': 'Konteyner izleme',               'sabit': {term["izleme"]}}},
    'yikama_dolu':    {{'ad': 'Konteyner yıkama (dolu)',         'sabit': {term["yikama_dolu"]}}},
    'yikama_bos':     {{'ad': 'Konteyner yıkama (boş)',          'sabit': {term["yikama_bos"]}}},
    'saglamlastirma': {{'ad': 'Sağlamlaştırma',                 'sabit': {term["saglamlastirma"]}}},
    'bos_bekleme':    {{'ad': 'Boş bekleme',                    'sabit': {term["bos_bekleme"]}}},
}}

# ── Gemi ─────────────────────────────────────────────────────────────────────
BARINMA = {{'ticari': {_num(v["BARINMA"]["ticari"])}, 'askeri': {_num(v["BARINMA"]["askeri"])}}}

PALAMAR = {{
    'kabotaj': {{'sabit': {_num(v["PALAMAR"]["kabotaj"]["sabit"])}, 'artim': {_num(v["PALAMAR"]["kabotaj"]["artim"])}}},
    'diger':   {{'sabit': {_num(v["PALAMAR"]["diger"]["sabit"])},   'artim': {_num(v["PALAMAR"]["diger"]["artim"])}}},
}}

GEMI = {{
    'ambar_gemi':   {{'ad': 'Ambar kapağı aç/kapa (gemi üstü)', 'sabit': {_num(v["GEMI"]["ambar_gemi"])}}},
    'ambar_rihtim': {{'ad': 'Ambar kapağı rıhtıma indir/yükle', 'sabit': {_num(v["GEMI"]["ambar_rihtim"])}}},
}}

# ── Atık ─────────────────────────────────────────────────────────────────────
ATIK = {{
    'slop':    {{'ad': 'Atık — Slop',          'eur': {_num(v["ATIK"]["slop"])}}},
    'sintine': {{'ad': 'Atık — Sintine/yağ',   'eur': {_num(v["ATIK"]["sintine"])}}},
    'ekiv':    {{'ad': 'Atık — Marpol Ek-IV',  'eur': {_num(v["ATIK"]["ekiv"])}}},
    'ekv':     {{'ad': 'Atık — Marpol Ek-V',   'eur': {_num(v["ATIK"]["ekv"])}}},
}}
KONT_ATIK = {{'20': {_num(v["KONT_ATIK"]["20"])}, '40': {_num(v["KONT_ATIK"]["40"])}}}

# ── Yolcu / ISPS ─────────────────────────────────────────────────────────────
ISPS_YOLCU  = {_num(v["ISPS_YOLCU"])}
YOLCU_GIRIS = {_num(v["YOLCU_GIRIS"])}
YOLCU_CIKIS = {_num(v["YOLCU_CIKIS"])}

# ── Şifting ve Limbo ─────────────────────────────────────────────────────────
SHIFTING = {{
    'kont_shift_dolu':  {{'ad': 'Dolu konteyner şifting',  'birim': {_shift_val("kont_shift_dolu", _kb*0.5)}}},
    'kont_shift_bos':   {{'ad': 'Boş konteyner şifting',   'birim': {_shift_val("kont_shift_bos",  _kb*0.25)}}},
    'gk_shift':         {{'ad': 'Genel kargo şifting',     'birim': {_shift_val("gk_shift",  _gk*0.5)}}},
    'dk_shift':         {{'ad': 'Dökme katı şifting',      'birim': {_shift_val("dk_shift",  _dk*0.5)}}},
    'gk_limbo':         {{'ad': 'Genel kargo limbo',       'birim': {_shift_val("gk_limbo",  _gk*0.5)}}},
    'dk_limbo':         {{'ad': 'Dökme katı limbo',        'birim': {_shift_val("dk_limbo",  _dk*0.5)}}},
    'kont_limbo':       {{'ad': 'Konteyner limbo',         'birim': {_shift_val("kont_limbo", _kb*0.5)}}},
}}

# ── Reefer ve OOG Ek Ücretler ────────────────────────────────────────────────
REEFER_ELEKTRIK = {_num(v.get("REEFER_ELEKTRIK", 50.0))}  # $/baglanti
OOG_EK_ORAN    = {_num(v.get("OOG_EK_ORAN", 20.0))}       # % ek ucret

# ── Elleçleme ────────────────────────────────────────────────────────────────
ELLECLEME = {{
'''
        # Elleçleme satırlarını dinamik ekle
        for ek, ev in ellecleme.items():
            if isinstance(ev, dict):
                ad = ev.get('ad', ek).replace("'", "\\'")  # tek tırnağı escape et
                birim = _num(ev.get('birim', 0))
                icerik += f"    '{ek}': {{'ad': '{ad}', 'birim': {birim}}},\n"
        icerik += '}\n'

        import os
        dosya_adi = f'tarife_{yil}.py'
        dosya_yolu = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            'tarifeler', dosya_adi
        )

        with open(dosya_yolu, 'w', encoding='utf-8') as f:
            f.write(icerik)

        # Tarife yöneticisini yenile
        from tarife_yonetici import yenile
        yenile()

        return jsonify({'ok': True, 'dosya': dosya_adi, 'yil': yil})

    except Exception as e:
        import traceback
        return jsonify({'ok': False, 'hata': str(e), 'detay': traceback.format_exc()}), 400



# ─────────────────────────────────────────────────────────────────────────────
# Müşteri / Cari Yönetimi
# ─────────────────────────────────────────────────────────────────────────────

HIZMETLER = [
    # ── Konteyner Yükleme/Boşaltma ───────────────────────────────────────────
    {'kod':'kont_bosalt',    'ad':'Dolu kont. boşaltma',         'grup':'Konteyner YB',     'birim':'$/adet'},
    {'kod':'kont_yukle',     'ad':'Dolu kont. yükleme',          'grup':'Konteyner YB',     'birim':'$/adet'},
    {'kod':'kont_bos_yb',    'ad':'Boş kont. yükleme/boşaltma',  'grup':'Konteyner YB',     'birim':'$/adet'},
    {'kod':'kont_tekrar',    'ad':'Tekrar sevk dolu kont.',       'grup':'Konteyner YB',     'birim':'$/adet'},
    # ── Konteyner Ardiye ─────────────────────────────────────────────────────
    {'kod':'kont_ard_20d_1', 'ad':'Ardiye 20 dolu — 1. kademe','grup':'Konteyner Ardiye', 'birim':'$/gün'},
    {'kod':'kont_ard_20d_2', 'ad':'Ardiye 20 dolu — 2. kademe','grup':'Konteyner Ardiye', 'birim':'$/gün'},
    {'kod':'kont_ard_40d_1', 'ad':'Ardiye 40 dolu — 1. kademe','grup':'Konteyner Ardiye', 'birim':'$/gün'},
    {'kod':'kont_ard_40d_2', 'ad':'Ardiye 40 dolu — 2. kademe','grup':'Konteyner Ardiye', 'birim':'$/gün'},
    {'kod':'kont_ard_20b',   'ad':'Ardiye 20 boş',              'grup':'Konteyner Ardiye', 'birim':'$/gün'},
    {'kod':'kont_ard_40b',   'ad':'Ardiye 40 boş',              'grup':'Konteyner Ardiye', 'birim':'$/gün'},
    # ── Konteyner Ardiye Muafiyet ────────────────────────────────────────────
    {'kod':'muaf_ithal',     'ad':'Muafiyet — İthal',             'grup':'Ardiye Muafiyet',  'birim':'gün'},
    {'kod':'muaf_ihrac',     'ad':'Muafiyet — İhraç',             'grup':'Ardiye Muafiyet',  'birim':'gün'},
    {'kod':'muaf_bos',       'ad':'Muafiyet — Boş kont.',         'grup':'Ardiye Muafiyet',  'birim':'gün'},
    {'kod':'muaf_transit',   'ad':'Muafiyet — Transit',           'grup':'Ardiye Muafiyet',  'birim':'gün'},
    {'kod':'muaf_vagon',     'ad':'Muafiyet — Vagon',             'grup':'Ardiye Muafiyet',  'birim':'gün'},
    # ── Genel Kargo ──────────────────────────────────────────────────────────
    {'kod':'gk_yb',          'ad':'Genel kargo yük/boş',          'grup':'Genel Kargo',      'birim':'$/ton'},
    {'kod':'gk_kabo',        'ad':'Genel kargo kabotaj',          'grup':'Genel Kargo',      'birim':'$/ton'},
    {'kod':'gk_ard_ithal',   'ad':'GK ardiye — ithal',            'grup':'Genel Kargo',      'birim':'$/ton/gün'},
    {'kod':'gk_ard_diger',   'ad':'GK ardiye — ihraç/diğer',      'grup':'Genel Kargo',      'birim':'$/ton/gün'},
    {'kod':'gk_muaf_ihrac',  'ad':'GK ardiye muafiyet — ihraç',   'grup':'Genel Kargo',      'birim':'gün'},
    # ── Dökme Katı ───────────────────────────────────────────────────────────
    {'kod':'dk_yb',          'ad':'Dökme katı yük/boş',           'grup':'Dökme Katı',       'birim':'$/ton'},
    {'kod':'dk_kabo',        'ad':'Dökme katı kabotaj',           'grup':'Dökme Katı',       'birim':'$/ton'},
    {'kod':'dk_ard_ithal',   'ad':'DK ardiye — ithal',            'grup':'Dökme Katı',       'birim':'$/ton/gün'},
    {'kod':'dk_ard_diger',   'ad':'DK ardiye — ihraç/diğer',      'grup':'Dökme Katı',       'birim':'$/ton/gün'},
    {'kod':'dk_muaf_ihrac',  'ad':'DK ardiye muafiyet — ihraç',   'grup':'Dökme Katı',       'birim':'gün'},
    # ── Proje Kargo ──────────────────────────────────────────────────────────
    {'kod':'pk_yb',          'ad':'Proje kargo yük/boş',          'grup':'Proje Kargo',      'birim':'$/ton'},
    # ── Terminal ─────────────────────────────────────────────────────────────
    {'kod':'ic_dolum_20',    'ad':'İç dolum — 20 ayak',           'grup':'Terminal',         'birim':'$'},
    {'kod':'ic_dolum_40',    'ad':'İç dolum — 40 ayak',           'grup':'Terminal',         'birim':'$'},
    {'kod':'ic_bosalt_20',   'ad':'İç boşaltım — 20 ayak',        'grup':'Terminal',         'birim':'$'},
    {'kod':'ic_bosalt_40',   'ad':'İç boşaltım — 40 ayak',        'grup':'Terminal',         'birim':'$'},
    {'kod':'reefer_ic_20',   'ad':'Reefer iç dolum — 20 ayak',    'grup':'Terminal',         'birim':'$'},
    {'kod':'reefer_ic_40',   'ad':'Reefer iç dolum — 40 ayak',    'grup':'Terminal',         'birim':'$'},
    {'kod':'muayene',        'ad':'Konteyner muayenesi',           'grup':'Terminal',         'birim':'$'},
    {'kod':'arac_muayene',   'ad':'Araç muayenesi',                'grup':'Terminal',         'birim':'$'},
    {'kod':'xray',           'ad':'X-Ray',                         'grup':'Terminal',         'birim':'$'},
    {'kod':'istif',          'ad':'İstif sağlama/çözme',           'grup':'Terminal',         'birim':'$'},
    {'kod':'emniyet',        'ad':'Emniyet kilidi',                'grup':'Terminal',         'birim':'$'},
    {'kod':'tir',            'ad':'TIR giriş/çıkış',               'grup':'Terminal',         'birim':'$'},
    {'kod':'izleme',         'ad':'Konteyner izleme',              'grup':'Terminal',         'birim':'$'},
    {'kod':'yikama_dolu',    'ad':'Konteyner yıkama — dolu',       'grup':'Terminal',         'birim':'$'},
    {'kod':'yikama_bos',     'ad':'Konteyner yıkama — boş',        'grup':'Terminal',         'birim':'$'},
    {'kod':'saglamlastirma', 'ad':'Sağlamlaştırma',                'grup':'Terminal',         'birim':'$'},
    {'kod':'bos_bekleme',    'ad':'Boş bekleme',                   'grup':'Terminal',         'birim':'$/saat'},
    # ── Gemi ─────────────────────────────────────────────────────────────────
    {'kod':'barinma',        'ad':'Barınma — Ticari',              'grup':'Gemi',             'birim':'$/1000GT/gün'},
    {'kod':'barinma_askeri', 'ad':'Barınma — Askeri/Eğitim',       'grup':'Gemi',             'birim':'$/1000GT/gün'},
    {'kod':'palamar',        'ad':'Palamar — Diğer (sabit)',        'grup':'Gemi',             'birim':'$/sefer'},
    {'kod':'palamar_kabo',   'ad':'Palamar — Kabotaj (sabit)',      'grup':'Gemi',             'birim':'$/sefer'},
    {'kod':'fuzuli',         'ad':'Fuzuli işgal',                   'grup':'Gemi',             'birim':'$/1000GT/saat'},
    {'kod':'ambar_gemi',     'ad':'Ambar kapağı — gemi üstü',      'grup':'Gemi',             'birim':'$'},
    {'kod':'ambar_rihtim',   'ad':'Ambar kapağı — rıhtım',         'grup':'Gemi',             'birim':'$'},
    # ── Atık ─────────────────────────────────────────────────────────────────
    {'kod':'atik_slop',      'ad':'Atık — Slop',                   'grup':'Atık',             'birim':'€/m³'},
    {'kod':'atik_sintine',   'ad':'Atık — Sintine/yağ',            'grup':'Atık',             'birim':'€/m³'},
    {'kod':'atik_ekiv',      'ad':'Atık — Marpol Ek-IV',           'grup':'Atık',             'birim':'€/m³'},
    {'kod':'atik_ekv',       'ad':'Atık — Marpol Ek-V',            'grup':'Atık',             'birim':'€/m³'},
    {'kod':'kont_atik_20',   'ad':'Konteyner atık — 20 ayak',      'grup':'Atık',             'birim':'$/adet'},
    {'kod':'kont_atik_40',   'ad':'Konteyner atık — 40 ayak',      'grup':'Atık',             'birim':'$/adet'},
    # ── ISPS / Yolcu ─────────────────────────────────────────────────────────
    {'kod':'isps_yolcu',     'ad':'ISPS Yolcu',                    'grup':'ISPS/Yolcu',       'birim':'$/kişi'},
    {'kod':'yolcu_giris',    'ad':'Yolcu giriş (yurt dışından)',    'grup':'ISPS/Yolcu',       'birim':'$/kişi'},
    {'kod':'yolcu_cikis',    'ad':'Yolcu çıkış (yurt dışına)',      'grup':'ISPS/Yolcu',       'birim':'$/kişi'},
    # ── Şifting / Limbo ──────────────────────────────────────────────────────
    {'kod':'kont_shift_dolu','ad':'Dolu kont. şifting',            'grup':'Şifting/Limbo',    'birim':'$/adet'},
    {'kod':'kont_shift_bos', 'ad':'Boş kont. şifting',             'grup':'Şifting/Limbo',    'birim':'$/adet'},
    {'kod':'gk_shift',       'ad':'Genel kargo şifting',           'grup':'Şifting/Limbo',    'birim':'$/ton'},
    {'kod':'dk_shift',       'ad':'Dökme katı şifting',            'grup':'Şifting/Limbo',    'birim':'$/ton'},
    {'kod':'gk_limbo',       'ad':'Genel kargo limbo',             'grup':'Şifting/Limbo',    'birim':'$/ton'},
    {'kod':'dk_limbo',       'ad':'Dökme katı limbo',              'grup':'Şifting/Limbo',    'birim':'$/ton'},
    {'kod':'kont_limbo',     'ad':'Konteyner limbo',               'grup':'Şifting/Limbo',    'birim':'$/adet'},
]


def _standart_fiyat(kod):
    """2025 tarifesinden standart değeri döndür"""
    try:
        from tarife_yonetici import tarife_yukle
        t = tarife_yukle(2025)
        m = {
            'kont_bosalt':    t.KONTEYNER_YB['kont_bosalt']['birim'],
            'kont_yukle':     t.KONTEYNER_YB['kont_yukle']['birim'],
            'kont_bos_yb':    t.KONTEYNER_YB['kont_bos_yb']['birim'],
            'kont_tekrar':    t.KONTEYNER_YB['kont_tekrar']['birim'],
            'kont_ard_20d_1': t.KONTEYNER_ARDIYE['20_dolu']['d1'],
            'kont_ard_20d_2': t.KONTEYNER_ARDIYE['20_dolu']['d2'],
            'kont_ard_40d_1': t.KONTEYNER_ARDIYE['40_dolu']['d1'],
            'kont_ard_40d_2': t.KONTEYNER_ARDIYE['40_dolu']['d2'],
            'kont_ard_20b':   t.KONTEYNER_ARDIYE['20_bos']['d1'],
            'kont_ard_40b':   t.KONTEYNER_ARDIYE['40_bos']['d1'],
            'muaf_ithal':     t.KONTEYNER_ARDIYE_MUAFIYET['ithal'],
            'muaf_ihrac':     t.KONTEYNER_ARDIYE_MUAFIYET['ihrac'],
            'muaf_bos':       t.KONTEYNER_ARDIYE_MUAFIYET['bos'],
            'muaf_transit':   t.KONTEYNER_ARDIYE_MUAFIYET['transit'],
            'muaf_vagon':     t.KONTEYNER_ARDIYE_MUAFIYET.get('vagon', 3),
            'gk_yb':          t.GK_YB_ESAS,
            'gk_kabo':        t.GK_KABO,
            'gk_ard_ithal':   t.GK_ARDIYE['ithal'],
            'gk_ard_diger':   t.GK_ARDIYE['diger'],
            'gk_muaf_ihrac':  t.GK_ARDIYE_MUAFIYET.get('diger', 5),
            'dk_yb':          t.DK_YB_ESAS,
            'dk_kabo':        t.DK_KABO,
            'dk_ard_ithal':   t.DK_ARDIYE['ithal'],
            'dk_ard_diger':   t.DK_ARDIYE['diger'],
            'dk_muaf_ihrac':  t.DK_ARDIYE_MUAFIYET.get('diger', 10),
            'pk_yb':          t.PK_YB_ESAS,
            'ic_dolum_20':    t.TERMINAL['ic_dolum']['20'],
            'ic_dolum_40':    t.TERMINAL['ic_dolum']['40'],
            'ic_bosalt_20':   t.TERMINAL['ic_bosalt']['20'],
            'ic_bosalt_40':   t.TERMINAL['ic_bosalt']['40'],
            'reefer_ic_20':   t.TERMINAL['reefer_ic']['20'],
            'reefer_ic_40':   t.TERMINAL['reefer_ic']['40'],
            'muayene':        t.TERMINAL['muayene']['sabit'],
            'arac_muayene':   t.TERMINAL['arac_muayene']['sabit'],
            'xray':           t.TERMINAL['xray']['sabit'],
            'istif':          t.TERMINAL['istif']['sabit'],
            'emniyet':        t.TERMINAL['emniyet']['sabit'],
            'tir':            t.TERMINAL['tir']['sabit'],
            'izleme':         t.TERMINAL['izleme']['sabit'],
            'yikama_dolu':    t.TERMINAL['yikama_dolu']['sabit'],
            'yikama_bos':     t.TERMINAL['yikama_bos']['sabit'],
            'saglamlastirma': t.TERMINAL['saglamlastirma']['sabit'],
            'bos_bekleme':    t.TERMINAL['bos_bekleme']['sabit'],
            'barinma':        t.BARINMA['ticari'],
            'barinma_askeri': t.BARINMA['askeri'],
            'palamar':        t.PALAMAR['diger']['sabit'],
            'palamar_kabo':   t.PALAMAR['kabotaj']['sabit'],
            'ambar_gemi':     t.GEMI['ambar_gemi']['sabit'],
            'ambar_rihtim':   t.GEMI['ambar_rihtim']['sabit'],
            'atik_slop':      t.ATIK['slop']['eur'],
            'atik_sintine':   t.ATIK['sintine']['eur'],
            'atik_ekiv':      t.ATIK['ekiv']['eur'],
            'atik_ekv':       t.ATIK['ekv']['eur'],
            'kont_atik_20':   t.KONT_ATIK['20'],
            'kont_atik_40':   t.KONT_ATIK['40'],
            'isps_yolcu':     t.ISPS_YOLCU,
            'yolcu_giris':    t.YOLCU_GIRIS,
            'yolcu_cikis':    t.YOLCU_CIKIS,
            'kont_shift_dolu':t.SHIFTING['kont_shift_dolu']['birim'],
            'kont_shift_bos': t.SHIFTING['kont_shift_bos']['birim'],
            'gk_shift':       t.SHIFTING['gk_shift']['birim'],
            'dk_shift':       t.SHIFTING['dk_shift']['birim'],
            'gk_limbo':       t.SHIFTING['gk_limbo']['birim'],
            'dk_limbo':       t.SHIFTING['dk_limbo']['birim'],
            'kont_limbo':     t.SHIFTING['kont_limbo']['birim'],
        }
        return m.get(kod, 0)
    except Exception:
        return 0


@app.route('/musteriler')
@giris_gerekli
@admin_gerekli
def musteriler():
    db = get_db()
    liste = db.execute("""
        SELECT m.*, COUNT(mt.id) as tarife_sayisi
        FROM musteri m
        LEFT JOIN musteri_tarife mt ON m.id = mt.musteri_id
        GROUP BY m.id ORDER BY m.unvan
    """).fetchall()
    db.close()
    return render_template('musteriler.html', musteriler=liste)


@app.route('/musteri/ekle', methods=['GET','POST'])
@giris_gerekli
@admin_gerekli
def musteri_ekle():
    if request.method == 'POST':
        db = get_db()
        db.execute("""
            INSERT INTO musteri (unvan,vergi_no,vergi_dairesi,adres,telefon,eposta,yetkili,notlar)
            VALUES (?,?,?,?,?,?,?,?)
        """, (
            request.form.get('unvan','').strip(),
            request.form.get('vergi_no','').strip(),
            request.form.get('vergi_dairesi','').strip(),
            request.form.get('adres','').strip(),
            request.form.get('telefon','').strip(),
            request.form.get('eposta','').strip(),
            request.form.get('yetkili','').strip(),
            request.form.get('notlar','').strip(),
        ))
        db.commit()
        yeni_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.close()
        flash('Müşteri eklendi.', 'success')
        return redirect(url_for('musteri_tarife', mid=yeni_id))
    return render_template('musteri_form.html', islem='ekle', musteri=None)


@app.route('/musteri/<int:mid>/duzenle', methods=['GET','POST'])
@giris_gerekli
@admin_gerekli
def musteri_duzenle(mid):
    db = get_db()
    m = db.execute("SELECT * FROM musteri WHERE id=?", (mid,)).fetchone()
    if not m:
        db.close()
        flash('Müşteri bulunamadı.', 'danger')
        return redirect(url_for('musteriler'))
    if request.method == 'POST':
        db.execute("""
            UPDATE musteri SET unvan=?,vergi_no=?,vergi_dairesi=?,adres=?,
            telefon=?,eposta=?,yetkili=?,notlar=?,aktif=?,
            guncelleme=datetime('now','localtime') WHERE id=?
        """, (
            request.form.get('unvan','').strip(),
            request.form.get('vergi_no','').strip(),
            request.form.get('vergi_dairesi','').strip(),
            request.form.get('adres','').strip(),
            request.form.get('telefon','').strip(),
            request.form.get('eposta','').strip(),
            request.form.get('yetkili','').strip(),
            request.form.get('notlar','').strip(),
            1 if request.form.get('aktif') else 0,
            mid
        ))
        db.commit()
        db.close()
        flash('Müşteri güncellendi.', 'success')
        # Tarife ekranına yönlendir
        return redirect(url_for('musteri_tarife', mid=mid))
    db.close()
    return render_template('musteri_form.html', islem='duzenle', musteri=m)


@app.route('/musteri/<int:mid>/tarife', methods=['GET','POST'])
@giris_gerekli
@admin_gerekli
def musteri_tarife(mid):
    db = get_db()
    m = db.execute("SELECT * FROM musteri WHERE id=?", (mid,)).fetchone()
    if not m:
        db.close()
        return redirect(url_for('musteriler'))

    if request.method == 'POST':
        for h in HIZMETLER:
            kod       = h['kod']
            tur       = request.form.get(f'tur_{kod}', '')
            deger     = request.form.get(f'deger_{kod}', '')
            sil       = request.form.get(f'sil_{kod}')
            iptal_tar = request.form.get(f'iptal_{kod}', '').strip() or None

            if sil:
                db.execute(
                    "DELETE FROM musteri_tarife WHERE musteri_id=? AND hizmet_kodu=?",
                    (mid, kod))
            elif tur and deger:
                try:
                    deger_f = float(deger)
                    db.execute(
                        "INSERT INTO musteri_tarife "
                        "(musteri_id,hizmet_kodu,indirim_turu,deger,iptal_tarihi) "
                        "VALUES (?,?,?,?,?) "
                        "ON CONFLICT(musteri_id,hizmet_kodu) "
                        "DO UPDATE SET indirim_turu=excluded.indirim_turu,"
                        "deger=excluded.deger,iptal_tarihi=excluded.iptal_tarihi",
                        (mid, kod, tur, deger_f, iptal_tar))
                except ValueError:
                    pass
            elif iptal_tar:
                # Sadece iptal tarihi guncelle
                db.execute(
                    "UPDATE musteri_tarife SET iptal_tarihi=? "
                    "WHERE musteri_id=? AND hizmet_kodu=?",
                    (iptal_tar, mid, kod))
        db.commit()
        flash('Tarife kaydedildi.', 'success')

    # Mevcut tarifeleri al
    mevcut = db.execute(
        "SELECT * FROM musteri_tarife WHERE musteri_id=?", (mid,)
    ).fetchall()
    db.close()

    tarifeler = {r['hizmet_kodu']: r for r in mevcut}

    # Her hizmet için standart fiyatı getir
    hizmetler_data = []
    for h in HIZMETLER:
        standart = _standart_fiyat(h['kod'])
        hizmetler_data.append({
            'kod':      h['kod'],
            'ad':       h['ad'],
            'grup':     h['grup'],
            'birim':    h['birim'],
            'standart': standart,
        })

    # Kategoriye göre grupla — Python'da yap, Jinja2'ye hazır gönder
    from itertools import groupby as igrp
    kategoriler = []
    for kat, satirlar in igrp(hizmetler_data, key=lambda h: h['grup']):
        kategoriler.append({'kat': kat, 'satirlar': list(satirlar)})
    return render_template('musteri_tarife.html',
                           musteri=m, kategoriler=kategoriler,
                           tarifeler=tarifeler)


@app.route('/api/musteri/liste')
@giris_gerekli
def api_musteri_liste():
    """Hesaplama ekranı için müşteri listesi"""
    q = request.args.get('q', '').strip()
    db = get_db()
    if q:
        liste = db.execute(
            "SELECT id, unvan, yetkili, telefon FROM musteri WHERE aktif=1 AND unvan LIKE ? ORDER BY unvan LIMIT 20",
            (f'%{q}%',)
        ).fetchall()
    else:
        liste = db.execute(
            "SELECT id, unvan, yetkili, telefon FROM musteri WHERE aktif=1 ORDER BY unvan LIMIT 50"
        ).fetchall()
    db.close()
    return jsonify([dict(r) for r in liste])


@app.route('/api/musteri/<int:mid>/tarife')
@giris_gerekli
def api_musteri_tarife_getir(mid):
    """Seçilen müşterinin özel tarifelerini döndür"""
    db = get_db()
    tarifeler = db.execute(
        "SELECT hizmet_kodu, indirim_turu, deger FROM musteri_tarife WHERE musteri_id=?",
        (mid,)
    ).fetchall()
    musteri = db.execute("SELECT unvan FROM musteri WHERE id=?", (mid,)).fetchone()
    db.close()
    return jsonify({
        'musteri_id': mid,
        'unvan': musteri['unvan'] if musteri else '',
        'tarifeler': {r['hizmet_kodu']: {'tur': r['indirim_turu'], 'deger': r['deger']}
                      for r in tarifeler}
    })


# ─────────────────────────────────────────────────────────────────────────────
# API: Kullanıcı listesi (arama formu için)
# ─────────────────────────────────────────────────────────────────────────────

@app.route('/api/oneri')
@giris_gerekli
def api_oneri():
    """Kayıtlı müşteri ve gemi adlarını döndür (autocomplete için)"""
    tur = request.args.get('tur', 'musteri')  # musteri | gemi_adi
    q   = request.args.get('q', '').strip()

    # Güvenlik: sütun adını whitelist ile kısıtla
    izinli_alanlar = {'musteri': 'musteri', 'gemi_adi': 'gemi_adi'}
    alan = izinli_alanlar.get(tur, 'musteri')

    db = get_db()
    rows = db.execute(f"""
        SELECT DISTINCT {alan} as deger
        FROM hesap
        WHERE {alan} IS NOT NULL AND {alan} != ''
        AND {alan} LIKE ?
        ORDER BY {alan}
        LIMIT 20
    """, (f'%{q}%',)).fetchall()
    db.close()
    return jsonify([r['deger'] for r in rows])


@app.route('/api/kullanicilar')
@giris_gerekli
@admin_gerekli
def api_kullanicilar():
    db = get_db()
    liste = [dict(r) for r in db.execute(
        "SELECT id, ad_soyad, kullanici_adi FROM kullanici WHERE aktif=1 ORDER BY ad_soyad"
    ).fetchall()]
    db.close()
    return jsonify(liste)


# ─────────────────────────────────────────────────────────────────────────────
# Manifesto
# ─────────────────────────────────────────────────────────────────────────────

MANIFESTO_KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'manifestolar')
os.makedirs(MANIFESTO_KLASOR, exist_ok=True)


@app.route('/api/manifesto/yukle', methods=['POST'])
@giris_gerekli
def api_manifesto_yukle():
    """Manifesto dosyası yükle, parse et ve DB'ye kaydet"""
    from manifesto import parse_manifesto, dosya_hash
    try:
        dosya = request.files.get('dosya')
        if not dosya or not dosya.filename:
            return jsonify({'ok': False, 'hata': 'Dosya seçilmedi'}), 400

        # Dosyayı geçici kaydet
        guvenli_ad = dosya.filename.replace('..', '').replace('/', '').replace('\\', '')
        dosya_yolu = os.path.join(MANIFESTO_KLASOR, guvenli_ad)
        dosya.save(dosya_yolu)

        # Hash hesapla — duplicate kontrolü
        fhash = dosya_hash(dosya_yolu)

        db = get_db()
        mevcut = db.execute(
            "SELECT id, dosya_adi, gemi_adi, sefer_no FROM manifesto WHERE dosya_hash = ?",
            (fhash,)
        ).fetchone()

        if mevcut:
            db.close()
            os.remove(dosya_yolu)  # duplicate dosyayı sil
            return jsonify({
                'ok': False,
                'hata': f"Bu manifesto zaten yüklü: {mevcut['dosya_adi']} (ID: {mevcut['id']})",
                'mevcut_id': mevcut['id']
            }), 409

        # Parse et
        data = parse_manifesto(dosya_yolu)

        # DB'ye kaydet
        db.execute('''
            INSERT INTO manifesto
            (dosya_adi, dosya_hash, gemi_adi, sefer_no, acente, tarih,
             bl_sayisi, konteyner_sayisi, veri, yukleyen_id)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        ''', (
            guvenli_ad, fhash,
            data['gemi_adi'], data['sefer_no'], data.get('acente', ''),
            data['tarih'],
            data['bl_sayisi'], data['konteyner_sayisi'],
            json.dumps(data['bl_list'], ensure_ascii=False),
            session['kullanici_id']
        ))
        db.commit()
        manifesto_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.close()

        return jsonify({
            'ok':               True,
            'manifesto_id':     manifesto_id,
            'dosya':            guvenli_ad,
            'gemi_adi':         data['gemi_adi'],
            'sefer_no':         data['sefer_no'],
            'acente':           data.get('acente', ''),
            'tarih':            data['tarih'],
            'bl_sayisi':        data['bl_sayisi'],
            'konteyner_sayisi': data['konteyner_sayisi'],
            'bl_list':          data['bl_list'],
        })
    except Exception as e:
        import traceback
        return jsonify({'ok': False, 'hata': str(e), 'detay': traceback.format_exc()}), 400


@app.route('/api/manifesto/liste')
@giris_gerekli
def api_manifesto_liste():
    """Yüklü manifestoları listele — opsiyonel acente filtresi"""
    acente = request.args.get('acente', '').strip()
    db = get_db()
    if acente:
        liste = db.execute('''
            SELECT id, dosya_adi, gemi_adi, sefer_no, acente, tarih,
                   bl_sayisi, konteyner_sayisi, olusturma
            FROM manifesto WHERE acente LIKE ?
            ORDER BY olusturma DESC
        ''', (f'%{acente}%',)).fetchall()
    else:
        liste = db.execute('''
            SELECT id, dosya_adi, gemi_adi, sefer_no, acente, tarih,
                   bl_sayisi, konteyner_sayisi, olusturma
            FROM manifesto ORDER BY olusturma DESC
        ''').fetchall()
    db.close()
    return jsonify({'ok': True, 'manifestolar': [dict(r) for r in liste]})


@app.route('/api/manifesto/<int:mid>')
@giris_gerekli
def api_manifesto_getir(mid):
    """Kayıtlı manifestonun BL verilerini getir"""
    db = get_db()
    m = db.execute("SELECT * FROM manifesto WHERE id = ?", (mid,)).fetchone()
    if not m:
        db.close()
        return jsonify({'ok': False, 'hata': 'Manifesto bulunamadı'}), 404

    bl_list = json.loads(m['veri']) if m['veri'] else []
    db.close()

    return jsonify({
        'ok':               True,
        'manifesto_id':     m['id'],
        'dosya':            m['dosya_adi'],
        'gemi_adi':         m['gemi_adi'],
        'sefer_no':         m['sefer_no'],
        'acente':           m['acente'],
        'tarih':            m['tarih'],
        'bl_sayisi':        m['bl_sayisi'],
        'konteyner_sayisi': m['konteyner_sayisi'],
        'bl_list':          bl_list,
    })


@app.route('/api/manifesto/acenteler')
@giris_gerekli
def api_manifesto_acenteler():
    """Yüklü manifestolardaki benzersiz acente listesi"""
    db = get_db()
    rows = db.execute('''
        SELECT DISTINCT acente FROM manifesto
        WHERE acente IS NOT NULL AND acente != ''
        ORDER BY acente
    ''').fetchall()
    db.close()
    return jsonify({'ok': True, 'acenteler': [r['acente'] for r in rows]})


@app.route('/api/musteri/manifestodan', methods=['POST'])
@giris_gerekli
def api_musteri_manifestodan():
    """BL consignee bilgisinden müşteri carisi oluştur (varsa mevcut ID döndür)"""
    db = None
    try:
        veri = request.get_json()
        unvan = (veri.get('unvan') or '').strip()
        if not unvan:
            return jsonify({'ok': False, 'hata': 'Ünvan boş olamaz'}), 400

        # Ünvanı normalize et — büyük harf, fazla boşluk temizle
        unvan_temiz = ' '.join(unvan.split()).upper()

        db = get_db()
        # Mevcut müşteri var mı kontrol et (ünvana göre)
        mevcut = db.execute(
            "SELECT id, unvan FROM musteri WHERE UPPER(REPLACE(unvan,' ','')) = UPPER(REPLACE(?,' ',''))",
            (unvan_temiz,)
        ).fetchone()

        if mevcut:
            return jsonify({'ok': True, 'musteri_id': mevcut['id'], 'unvan': mevcut['unvan'], 'yeni': False})

        # Yeni müşteri oluştur
        vergi_no = (veri.get('vergi_no') or '').strip()
        adres = (veri.get('adres') or '').strip()

        db.execute('''
            INSERT INTO musteri (unvan, vergi_no, adres)
            VALUES (?, ?, ?)
        ''', (unvan_temiz, vergi_no, adres))
        db.commit()
        yeni_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]

        return jsonify({'ok': True, 'musteri_id': yeni_id, 'unvan': unvan_temiz, 'yeni': True})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 400
    finally:
        if db:
            db.close()


@app.route('/api/konteyner/gecmis')
@giris_gerekli
def api_konteyner_gecmis():
    """Bir konteynerin hesap geçmişini getir"""
    kont_no = request.args.get('konteyner_no', '').strip().upper()
    if not kont_no:
        return jsonify({'ok': False, 'hata': 'Konteyner no gerekli'}), 400

    db = get_db()
    rows = db.execute('''
        SELECT kg.*, h.ref_no, h.musteri, h.gemi_adi
        FROM konteyner_gecmis kg
        JOIN hesap h ON kg.hesap_id = h.id
        WHERE kg.konteyner_no = ?
        ORDER BY kg.olusturma DESC
    ''', (kont_no,)).fetchall()
    db.close()

    return jsonify({
        'ok': True,
        'konteyner_no': kont_no,
        'gecmis': [dict(r) for r in rows]
    })


@app.route('/api/konteyner/gecmis/toplu', methods=['POST'])
@giris_gerekli
def api_konteyner_gecmis_toplu():
    """Birden fazla konteynerin geçmişini tek istekte getir"""
    veri = request.get_json()
    kont_nolar = veri.get('konteyner_nolar', [])
    if not kont_nolar:
        return jsonify({'ok': True, 'gecmisler': {}})

    # Max 500 konteyner
    kont_nolar = [k.strip().upper() for k in kont_nolar[:500] if k.strip()]
    if not kont_nolar:
        return jsonify({'ok': True, 'gecmisler': {}})

    db = get_db()
    placeholders = ','.join(['?' for _ in kont_nolar])
    rows = db.execute(f'''
        SELECT kg.*, h.ref_no, h.musteri, h.gemi_adi
        FROM konteyner_gecmis kg
        JOIN hesap h ON kg.hesap_id = h.id
        WHERE kg.konteyner_no IN ({placeholders})
        ORDER BY kg.olusturma DESC
    ''', kont_nolar).fetchall()
    db.close()

    # Konteyner bazında grupla
    gecmisler = {}
    for r in rows:
        kn = r['konteyner_no']
        if kn not in gecmisler:
            gecmisler[kn] = []
        gecmisler[kn].append(dict(r))

    return jsonify({'ok': True, 'gecmisler': gecmisler})


# ─────────────────────────────────────────────────────────────────────────────
# Güncel Kur (TCMB)
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/api/kur/guncel')
@giris_gerekli
def api_kur_guncel():
    """Güncel TCMB kurunu getir"""
    try:
        from kur import guncel_kur
        k = guncel_kur()
        return jsonify({'ok': True, **k})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 500


@app.route('/api/kur/yenile', methods=['POST'])
@giris_gerekli
def api_kur_yenile():
    """Kur cache'ini temizle ve yeniden çek"""
    try:
        from kur import KUR_CACHE_DOSYA, guncel_kur
        if os.path.exists(KUR_CACHE_DOSYA):
            os.remove(KUR_CACHE_DOSYA)
        k = guncel_kur()
        return jsonify({'ok': True, **k})
    except Exception as e:
        return jsonify({'ok': False, 'hata': str(e)}), 500


# ─────────────────────────────────────────────────────────────────────────────
# Yedek Yönetimi (Admin)
# ─────────────────────────────────────────────────────────────────────────────
@app.route('/yedek')
@giris_gerekli
def yedek_sayfa():
    """Yedek yönetim ekranı — sadece admin"""
    if session.get('rol') != 'admin':
        abort(403)
    from yedek import yedek_listesi, son_dis_yedek_gun
    yedekler = yedek_listesi()
    dis_gun = son_dis_yedek_gun()
    toplam_boyut = sum(y['boyut_kb'] for y in yedekler)
    return render_template('yedek.html',
                           yedekler=yedekler,
                           dis_gun=dis_gun,
                           toplam_boyut_mb=round(toplam_boyut / 1024, 1))


@app.route('/api/yedek/al', methods=['POST'])
@giris_gerekli
def api_yedek_al():
    """Manuel yedek al"""
    if session.get('rol') != 'admin':
        return jsonify({'ok': False, 'hata': 'Yetki yok'}), 403
    from yedek import yedek_al
    dosya = yedek_al(zorla=True)
    if dosya:
        return jsonify({'ok': True, 'dosya': os.path.basename(dosya)})
    return jsonify({'ok': False, 'hata': 'Yedek alınamadı'}), 400


@app.route('/yedek/indir/<dosya>')
@giris_gerekli
def yedek_indir(dosya):
    """Belirli yedeği indir"""
    if session.get('rol') != 'admin':
        abort(403)
    from yedek import yedek_klasor
    guvenli = dosya.replace('/', '').replace('\\', '').replace('..', '')
    yol = os.path.join(yedek_klasor(), guvenli)
    if not os.path.exists(yol):
        abort(404)
    return send_file(yol, as_attachment=True, download_name=guvenli)


@app.route('/api/yedek/dis_isaretle', methods=['POST'])
@giris_gerekli
def api_yedek_dis():
    """Dış yedek alındığını işaretle"""
    if session.get('rol') != 'admin':
        return jsonify({'ok': False, 'hata': 'Yetki yok'}), 403
    from yedek import dis_yedek_kaydet
    dis_yedek_kaydet()
    return jsonify({'ok': True})


@app.route('/api/yedek/sil/<dosya>', methods=['POST'])
@giris_gerekli
def api_yedek_sil(dosya):
    """Belirli yedeği sil"""
    if session.get('rol') != 'admin':
        return jsonify({'ok': False, 'hata': 'Yetki yok'}), 403
    from yedek import yedek_klasor
    guvenli = dosya.replace('/', '').replace('\\', '').replace('..', '')
    yol = os.path.join(yedek_klasor(), guvenli)
    if os.path.exists(yol):
        try:
            os.remove(yol)
            return jsonify({'ok': True})
        except Exception as e:
            return jsonify({'ok': False, 'hata': str(e)}), 400
    return jsonify({'ok': False, 'hata': 'Dosya bulunamadı'}), 404


# ─────────────────────────────────────────────────────────────────────────────
# Başlat
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    # __pycache__ otomatik temizle — eski derlenmiş dosya sorununu önler
    import shutil
    for root, dirs, files in os.walk(os.path.dirname(os.path.abspath(__file__))):
        for d in dirs:
            if d == '__pycache__':
                shutil.rmtree(os.path.join(root, d), ignore_errors=True)

    init_db()

    # Otomatik yedek — son yedek 24 saatten eski ise al
    try:
        from yedek import yedek_al, son_dis_yedek_gun
        yedek_al(zorla=False)
        dis_gun = son_dis_yedek_gun()
        if dis_gun is None:
            print("  ⚠ Dış yedek hiç alınmamış — veritabanını Google Drive/USB'ye kopyalayın")
        elif dis_gun >= 7:
            print(f"  ⚠ Son dış yedekten bu yana {dis_gun} gün geçti — yeni dış yedek alın")
    except Exception as e:
        print(f"  ✗ Yedek modülü hatası: {e}")

    # Gerçek IP adresini bul
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = '127.0.0.1'

    print(f"\n{'='*55}")
    print(f"  PortTrack — {Config.LIMAN_ADI}")
    print(f"  Tarife: {Config.GENELGE} · {Config.TARIFE_YILI}")
    print(f"{'='*55}")
    print(f"  Bu bilgisayardan  : http://localhost:5000")
    print(f"  Agdaki diger PC   : http://{local_ip}:5000")
    print(f"  Varsayilan giris  : admin / admin123")
    print(f"{'='*55}\n")
    app.run(host='0.0.0.0', port=5000, debug=True)
