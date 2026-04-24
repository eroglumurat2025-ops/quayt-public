import sqlite3
import os
from config import Config

def get_db():
    conn = sqlite3.connect(Config.DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn

def init_db():
    """Veritabanı tablolarını oluştur"""
    os.makedirs(Config.RAPOR_KLASOR, exist_ok=True)
    conn = get_db()
    c = conn.cursor()

    # Kullanıcılar tablosu
    c.execute('''
        CREATE TABLE IF NOT EXISTS kullanici (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ad_soyad    TEXT NOT NULL,
            kullanici_adi TEXT NOT NULL UNIQUE,
            sifre_hash  TEXT NOT NULL,
            rol         TEXT NOT NULL DEFAULT 'kullanici',
            aktif       INTEGER NOT NULL DEFAULT 1,
            olusturma   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
    ''')

    # Hesaplar tablosu (her hesap bir işlemi temsil eder)
    c.execute('''
        CREATE TABLE IF NOT EXISTS hesap (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            ref_no          TEXT NOT NULL UNIQUE,
            kullanici_id    INTEGER NOT NULL,
            musteri         TEXT,
            gemi_adi        TEXT,
            sefer_no        TEXT,
            gemi_gelis      TEXT,
            gemi_gidis      TEXT,
            gemi_grt        INTEGER,
            gemi_nrt        INTEGER,
            aciklama        TEXT,
            durum           TEXT NOT NULL DEFAULT 'taslak',
            kdv_pct         REAL NOT NULL DEFAULT 0,
            kur_usd_tl      REAL NOT NULL DEFAULT 38.5,
            kur_eur_usd     REAL NOT NULL DEFAULT 1.08,
            toplam_usd      REAL NOT NULL DEFAULT 0,
            kdv_usd         REAL NOT NULL DEFAULT 0,
            genel_toplam_usd REAL NOT NULL DEFAULT 0,
            genel_toplam_tl REAL NOT NULL DEFAULT 0,
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            guncelleme      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (kullanici_id) REFERENCES kullanici(id)
        )
    ''')

    # Hesap kalemleri tablosu
    c.execute('''
        CREATE TABLE IF NOT EXISTS hesap_kalem (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            hesap_id        INTEGER NOT NULL,
            sira            INTEGER NOT NULL DEFAULT 1,
            kategori        TEXT NOT NULL,
            hizmet_kodu     TEXT NOT NULL,
            hizmet_adi      TEXT NOT NULL,
            kont_tip        TEXT,
            durum           TEXT,
            rejim           TEXT,
            miktar          REAL NOT NULL DEFAULT 1,
            miktar_birim    TEXT NOT NULL DEFAULT 'adet',
            giris_tarihi    TEXT,
            cikis_tarihi    TEXT,
            gun_sayisi      INTEGER,
            muafiyet_gun    INTEGER DEFAULT 0,
            ucretli_gun     INTEGER,
            birim_fiyat     REAL NOT NULL DEFAULT 0,
            tutar_usd       REAL NOT NULL DEFAULT 0,
            tutar_tl        REAL NOT NULL DEFAULT 0,
            aciklama        TEXT,
            FOREIGN KEY (hesap_id) REFERENCES hesap(id) ON DELETE CASCADE
        )
    ''')

    # Müşteri / Cari tablosu
    c.execute('''
        CREATE TABLE IF NOT EXISTS musteri (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            unvan           TEXT NOT NULL,
            vergi_no        TEXT,
            vergi_dairesi   TEXT,
            adres           TEXT,
            telefon         TEXT,
            eposta          TEXT,
            yetkili         TEXT,
            notlar          TEXT,
            aktif           INTEGER NOT NULL DEFAULT 1,
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            guncelleme      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
    ''')

    # Müşteriye özel tarife tablosu
    c.execute('''
        CREATE TABLE IF NOT EXISTS musteri_tarife (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            musteri_id      INTEGER NOT NULL,
            hizmet_kodu     TEXT NOT NULL,
            indirim_turu    TEXT NOT NULL DEFAULT 'sabit',  -- 'sabit' veya 'yuzde'
            deger           REAL NOT NULL DEFAULT 0,        -- sabit fiyat veya % indirim
            aciklama        TEXT,
            iptal_tarihi    TEXT,                           -- NULL = aktif, tarih = iptal edildi
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (musteri_id) REFERENCES musteri(id) ON DELETE CASCADE,
            UNIQUE (musteri_id, hizmet_kodu)
        )
    ''')

    # Referans numarası sayacı tablosu — kullanıcı bazlı
    c.execute('''
        CREATE TABLE IF NOT EXISTS ref_sayac (
            kullanici_adi TEXT PRIMARY KEY,
            sayac         INTEGER NOT NULL DEFAULT 0
        )
    ''')

    # Manifesto tablosu — yüklenen manifestolar
    c.execute('''
        CREATE TABLE IF NOT EXISTS manifesto (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            dosya_adi       TEXT NOT NULL,
            dosya_hash      TEXT NOT NULL UNIQUE,
            gemi_adi        TEXT,
            sefer_no        TEXT,
            acente          TEXT,
            tarih           TEXT,
            bl_sayisi       INTEGER DEFAULT 0,
            konteyner_sayisi INTEGER DEFAULT 0,
            veri            TEXT,
            yukleyen_id     INTEGER,
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (yukleyen_id) REFERENCES kullanici(id)
        )
    ''')

    # Konteyner hesap geçmişi — hangi konteynere ne zaman hesap yapıldı
    c.execute('''
        CREATE TABLE IF NOT EXISTS konteyner_gecmis (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            konteyner_no    TEXT NOT NULL,
            hesap_id        INTEGER NOT NULL,
            hesap_kalem_id  INTEGER,
            manifesto_id    INTEGER,
            bl_no           TEXT,
            hizmet_kodu     TEXT,
            giris_tarihi    TEXT,
            cikis_tarihi    TEXT,
            tutar_usd       REAL DEFAULT 0,
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (hesap_id) REFERENCES hesap(id) ON DELETE CASCADE,
            FOREIGN KEY (manifesto_id) REFERENCES manifesto(id)
        )
    ''')

    # İlk admin kullanıcı oluştur (yoksa)
    from werkzeug.security import generate_password_hash
    admin_sifre = generate_password_hash('admin123')
    c.execute('''
        INSERT OR IGNORE INTO kullanici (ad_soyad, kullanici_adi, sifre_hash, rol)
        VALUES (?, ?, ?, ?)
    ''', ('Sistem Yöneticisi', 'admin', admin_sifre, 'admin'))

    # ── musteri_tarife tablosuna iptal_tarihi ekle ──
    try:
        cols_mt = [r[1] for r in c.execute("PRAGMA table_info(musteri_tarife)").fetchall()]
        if 'iptal_tarihi' not in cols_mt:
            c.execute("ALTER TABLE musteri_tarife ADD COLUMN iptal_tarihi TEXT")
            print("  + Sütun eklendi: musteri_tarife.iptal_tarihi")
    except Exception:
        pass

    # ── ref_sayac tablosunu kullanıcı bazlı hale getir ──
    try:
        cols_sayac = [r[1] for r in c.execute("PRAGMA table_info(ref_sayac)").fetchall()]
        if 'id' in cols_sayac and 'kullanici_adi' not in cols_sayac:
            # Eski format → yeni formata geç
            c.execute("DROP TABLE ref_sayac")
            c.execute('''
                CREATE TABLE ref_sayac (
                    kullanici_adi TEXT PRIMARY KEY,
                    sayac         INTEGER NOT NULL DEFAULT 0
                )
            ''')
            print("  + ref_sayac tablosu kullanıcı bazlı hale getirildi")
    except Exception:
        pass

    # ── Mevcut veritabanını güncelle (yeni sütunlar) ──

    # kullanici tablosuna yetkiler sütunu ekle
    try:
        cols_k = [r[1] for r in c.execute("PRAGMA table_info(kullanici)").fetchall()]
        if 'yetkiler' not in cols_k:
            c.execute("ALTER TABLE kullanici ADD COLUMN yetkiler TEXT DEFAULT ''")
            # Admin kullanıcıya tüm yetkileri ver
            c.execute("UPDATE kullanici SET yetkiler = 'panel,hesaplama,vezne,kontrol,arama,raporlar,musteriler,kullanicilar,tarife,silme' WHERE rol = 'admin'")
            print("  + Sütun eklendi: kullanici.yetkiler")
    except Exception:
        pass

    # Ödeme tablosu — vezne modülü için
    c.execute('''
        CREATE TABLE IF NOT EXISTS odeme (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            hesap_id        INTEGER,
            ref_no          TEXT,
            odeme_tipi      TEXT NOT NULL DEFAULT 'tam',
            odeme_yontemi   TEXT NOT NULL,
            tutar_usd       REAL NOT NULL DEFAULT 0,
            tutar_tl        REAL NOT NULL DEFAULT 0,
            kur_usd_tl      REAL NOT NULL DEFAULT 38.5,
            para_birimi     TEXT NOT NULL DEFAULT 'USD',
            makbuz_no       TEXT,
            aciklama        TEXT,
            musteri         TEXT,
            kullanici_id    INTEGER NOT NULL,
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (hesap_id) REFERENCES hesap(id),
            FOREIGN KEY (kullanici_id) REFERENCES kullanici(id)
        )
    ''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_odeme_hesap ON odeme(hesap_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_odeme_refno ON odeme(ref_no)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_odeme_tarih ON odeme(olusturma)")

    # İşlem log tablosu — denetim izi
    c.execute('''
        CREATE TABLE IF NOT EXISTS islem_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            kullanici_id    INTEGER,
            kullanici_adi   TEXT,
            islem           TEXT NOT NULL,
            hedef_tip       TEXT,
            hedef_id        INTEGER,
            hedef_adi       TEXT,
            eski_deger      TEXT,
            yeni_deger      TEXT,
            ip              TEXT,
            olusturma       TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
    ''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_log_tarih ON islem_log(olusturma)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_log_kullanici ON islem_log(kullanici_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_log_islem ON islem_log(islem)")

    mevcut = [r[1] for r in c.execute("PRAGMA table_info(hesap)").fetchall()]
    yeni_sutunlar = [
        ("gemi_adi",   "TEXT"),
        ("sefer_no",   "TEXT"),
        ("gemi_gelis", "TEXT"),
        ("gemi_gidis", "TEXT"),
        ("gemi_grt",   "INTEGER"),
        ("gemi_nrt",   "INTEGER"),
        ("musteri_id", "INTEGER"),
    ]
    for sutun, tip in yeni_sutunlar:
        if sutun not in mevcut:
            c.execute(f"ALTER TABLE hesap ADD COLUMN {sutun} {tip}")
            print(f"  + Sütun eklendi: {sutun}")

    mevcut_kalem = [r[1] for r in c.execute("PRAGMA table_info(hesap_kalem)").fetchall()]
    kalem_sutunlar = [
        ("tarife_notu", "TEXT"),
        ("tarife_yili", "TEXT"),
        ("konteyner_no", "TEXT"),
        ("bl_no", "TEXT"),
        ("seal_no", "TEXT"),
        ("agirlik_kg", "REAL"),
        ("yuk_cinsi", "TEXT"),
    ]
    for sutun, tip in kalem_sutunlar:
        if sutun not in mevcut_kalem:
            c.execute(f"ALTER TABLE hesap_kalem ADD COLUMN {sutun} {tip}")
            print(f"  + Sütun eklendi: {sutun}")

    conn.commit()
    conn.close()
    print("✓ Veritabanı hazır")

def yeni_ref_no(kullanici_adi):
    """IZM-KULLANICI-001 formatında kullanıcıya özgü referans numarası üret"""
    conn = get_db()
    c = conn.cursor()
    # Kullanıcı için sayaç yoksa oluştur
    c.execute("INSERT OR IGNORE INTO ref_sayac (kullanici_adi, sayac) VALUES (?, 0)",
              (kullanici_adi,))
    c.execute("UPDATE ref_sayac SET sayac = sayac + 1 WHERE kullanici_adi = ?",
              (kullanici_adi,))
    conn.commit()
    c.execute("SELECT sayac FROM ref_sayac WHERE kullanici_adi = ?", (kullanici_adi,))
    sayac = c.fetchone()['sayac']
    conn.close()
    # Kullanıcı adını büyük harfe çevir, özel karakter temizle
    kod = kullanici_adi.upper().replace(' ', '_')[:10]
    return f"IZM-{kod}-{sayac:03d}"
