"""
Quayt - CLI Module
Komut satırı yönetim araçları.

Kullanım:
    python -m app.cli create_admin       -> İlk admin kullanıcı oluştur
    python -m app.cli list_users         -> Tüm kullanıcıları listele
    python -m app.cli reset_password     -> Bir kullanıcının parolasını sıfırla

Tasarım:
    - Komutlar interaktif (sorularak alınır), getpass ile parola gizli yazılır.
    - Hassas işlemler (parola sıfırlama, admin oluşturma) sadece CLI'dan yapılır,
      web arayüzünden ulaşılamaz (production güvenliği).
"""

import sys
import getpass

from app.database import SessionLocal, engine, Base
from app.models import User
from app.auth import hash_password


VALID_ROLES = ("admin", "operator", "muhasebe", "veznedar", "musteri")


def _ensure_tables():
    """User tablosu eksikse oluştur. init_db çağırmaktan basit."""
    Base.metadata.create_all(bind=engine)


def create_admin():
    """İlk admin kullanıcısını veya yeni bir admin'i oluşturur."""
    print("=" * 50)
    print("Quayt - Yeni Kullanici Olustur")
    print("=" * 50)

    _ensure_tables()
    db = SessionLocal()

    try:
        kullanici_adi = input("Kullanici adi: ").strip()
        if not kullanici_adi:
            print("HATA: Kullanici adi bos olamaz")
            return 1

        # Aynı kullanıcı adı var mı? (default tenant=1)
        existing = db.query(User).filter(
            User.tenant_id == 1,
            User.kullanici_adi == kullanici_adi,
        ).first()
        if existing:
            print(f"HATA: '{kullanici_adi}' zaten kayitli (id={existing.id}, rol={existing.rol})")
            return 1

        ad_soyad = input("Ad Soyad (opsiyonel): ").strip() or None
        eposta = input("E-posta (opsiyonel): ").strip() or None

        # E-posta unique kontrolü (eğer girildiyse)
        if eposta:
            existing_email = db.query(User).filter(
                User.tenant_id == 1,
                User.eposta == eposta,
            ).first()
            if existing_email:
                print(f"HATA: '{eposta}' zaten kayitli")
                return 1

        # Rol seçimi
        print(f"Roller: {', '.join(VALID_ROLES)}")
        rol = input("Rol [admin]: ").strip() or "admin"
        if rol not in VALID_ROLES:
            print(f"HATA: Gecersiz rol. Olmasi gereken: {VALID_ROLES}")
            return 1

        # Parola — getpass ile gizli yazılır
        parola = getpass.getpass("Parola (en az 8 karakter): ")
        if len(parola) < 8:
            print("HATA: Parola en az 8 karakter olmali")
            return 1
        parola_dogrulama = getpass.getpass("Parolayi tekrar girin: ")
        if parola != parola_dogrulama:
            print("HATA: Parolalar uyusmuyor")
            return 1

        # Kaydet
        user = User(
            tenant_id=1,
            kullanici_adi=kullanici_adi,
            eposta=eposta,
            ad_soyad=ad_soyad,
            rol=rol,
            parola_hash=hash_password(parola),
            aktif=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        print()
        print("BASARILI: Kullanici olusturuldu")
        print(f"  id           : {user.id}")
        print(f"  kullanici_adi: {user.kullanici_adi}")
        print(f"  rol          : {user.rol}")
        print(f"  aktif        : {user.aktif}")
        return 0

    finally:
        db.close()


def list_users():
    """Tüm kullanıcıları listele."""
    _ensure_tables()
    db = SessionLocal()
    try:
        users = db.query(User).filter(User.tenant_id == 1).order_by(User.id).all()
        if not users:
            print("Kayitli kullanici yok.")
            return 0

        print(f"{'id':<4} {'kullanici_adi':<20} {'rol':<10} {'aktif':<6} {'eposta':<30}")
        print("-" * 75)
        for u in users:
            aktif_str = "Evet" if u.aktif else "Hayir"
            print(f"{u.id:<4} {u.kullanici_adi:<20} {u.rol:<10} {aktif_str:<6} {u.eposta or '-':<30}")
        return 0
    finally:
        db.close()


def reset_password():
    """Bir kullanıcının parolasını sıfırla."""
    _ensure_tables()
    db = SessionLocal()
    try:
        kullanici_adi = input("Kullanici adi: ").strip()
        user = db.query(User).filter(
            User.tenant_id == 1,
            User.kullanici_adi == kullanici_adi,
        ).first()
        if not user:
            print(f"HATA: '{kullanici_adi}' bulunamadi")
            return 1

        parola = getpass.getpass("Yeni parola (en az 8 karakter): ")
        if len(parola) < 8:
            print("HATA: Parola en az 8 karakter olmali")
            return 1
        parola_dogrulama = getpass.getpass("Parolayi tekrar girin: ")
        if parola != parola_dogrulama:
            print("HATA: Parolalar uyusmuyor")
            return 1

        user.parola_hash = hash_password(parola)
        db.commit()
        print(f"BASARILI: '{kullanici_adi}' parolasi guncellendi")
        return 0
    finally:
        db.close()


def migrate_invoice_erp():
    """
    Faz 2A.3 migration: invoices tablosuna ERP entegrasyon alanlarini ekle.

    Idempotent (IF NOT EXISTS) — production'da git pull sonrasi calistirilir:
        docker exec quayt_app python -m app.cli migrate_invoice_erp
    """
    from sqlalchemy import text

    statements = [
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_durum VARCHAR(20) NOT NULL DEFAULT 'beklemede'",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_fatura_no VARCHAR(100)",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_gonderim_tarihi TIMESTAMP WITHOUT TIME ZONE",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_referans VARCHAR(100)",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_yanit TEXT",
        "CREATE INDEX IF NOT EXISTS ix_invoices_erp_durum ON invoices (erp_durum)",
    ]

    print("=" * 50)
    print("Migration: invoice ERP alanlari")
    print("=" * 50)
    with engine.begin() as conn:
        for s in statements:
            print(f"-> {s[:90]}{'...' if len(s) > 90 else ''}")
            conn.execute(text(s))
    print("Migration tamamlandi.")
    return 0


def migrate_yard_slot_extensions():
    """
    Faz 2B.1 esneklik genislemesi: yard_slots tablosuna slot_tipi ve
    genislik_birimi alanlari eklenir. Idempotent.

    Production'da:
        docker exec quayt_app python -m app.cli migrate_yard_slot_extensions
    """
    from sqlalchemy import text
    statements = [
        "ALTER TABLE yard_slots ADD COLUMN IF NOT EXISTS slot_tipi VARCHAR(20) NOT NULL DEFAULT 'genel'",
        "ALTER TABLE yard_slots ADD COLUMN IF NOT EXISTS genislik_birimi INTEGER NOT NULL DEFAULT 2",
        "CREATE INDEX IF NOT EXISTS ix_yard_slot_tipi ON yard_slots (slot_tipi)",
    ]
    print("=" * 50)
    print("Migration: yard_slots esneklik alanlari")
    print("=" * 50)
    with engine.begin() as conn:
        for s in statements:
            print(f"-> {s[:90]}{'...' if len(s) > 90 else ''}")
            conn.execute(text(s))
    print("Migration tamamlandi.")
    return 0


def migrate_user_customer_id():
    """Faz 2B.5: User'a customer_id alani ekle (musteri portali icin)."""
    from sqlalchemy import text
    statements = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS customer_id INTEGER",
        "CREATE INDEX IF NOT EXISTS ix_users_customer_id ON users (customer_id)",
    ]
    print("Migration: users.customer_id")
    with engine.begin() as conn:
        for s in statements:
            print(f"-> {s}")
            conn.execute(text(s))
    # FK constraint (idempotent)
    with engine.begin() as conn:
        res = conn.execute(text("SELECT 1 FROM pg_constraint WHERE conname='fk_users_customer'"))
        if not res.first():
            conn.execute(text(
                "ALTER TABLE users ADD CONSTRAINT fk_users_customer "
                "FOREIGN KEY (customer_id) REFERENCES customers(id)"
            ))
            print("-> FK constraint eklendi")
        else:
            print("-> FK constraint zaten var")
    print("Tamam.")
    return 0


def alembic_upgrade():
    """Alembic ile pending migrationlari uygula (alembic upgrade head)."""
    import subprocess
    print("[alembic] Pending migrations uygulaniyor...")
    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        capture_output=True, text=True,
    )
    print(result.stdout)
    if result.stderr:
        print(result.stderr)
    return result.returncode


def alembic_stamp_head():
    """
    Mevcut DB'yi 'baseline'a kadar uygulanmis' olarak isaretler.
    create_all ile olusturulmus mevcut deployment'larda bir kez calistirin.
    Sonrasinda yeni migrationlar alembic upgrade head ile uygulanir.
    """
    import subprocess
    print("[alembic] DB stamp head yapiliyor (mevcut semayi baseline say)...")
    result = subprocess.run(
        ["alembic", "stamp", "head"],
        capture_output=True, text=True,
    )
    print(result.stdout)
    if result.stderr:
        print(result.stderr)
    return result.returncode


def alembic_current():
    """Mevcut DB'nin Alembic revision'ini goster."""
    import subprocess
    result = subprocess.run(
        ["alembic", "current"],
        capture_output=True, text=True,
    )
    print(result.stdout or "(no current revision)")
    if result.stderr:
        print(result.stderr)
    return 0


def seed_demo():
    """Faz 15.5 — Staging icin demo veri. Production'da CALISTIRMA."""
    import os
    env = os.environ.get("ENVIRONMENT", "").lower()
    if env == "production":
        print("HATA: seed_demo production'da calistirilamaz.")
        print("ENVIRONMENT=staging veya development olmali.")
        return 1

    print("=" * 50)
    print("Quayt — Staging Demo Veri (Faz 15.5)")
    print("=" * 50)

    _ensure_tables()
    db = SessionLocal()
    try:
        from app.models import Customer, Vessel, Berth
        from datetime import datetime

        # 1. Demo admin (parola: demo1234)
        existing = db.query(User).filter(
            User.tenant_id == 1, User.kullanici_adi == "demo_admin"
        ).first()
        if not existing:
            user = User(
                tenant_id=1, kullanici_adi="demo_admin",
                ad_soyad="Demo Admin", eposta="demo@quayt.local",
                rol="admin", parola_hash=hash_password("demo1234"), aktif=True,
            )
            db.add(user)
            print("  + demo_admin (parola: demo1234)")

        # 2. Demo operator
        existing = db.query(User).filter(
            User.tenant_id == 1, User.kullanici_adi == "demo_op"
        ).first()
        if not existing:
            user = User(
                tenant_id=1, kullanici_adi="demo_op",
                ad_soyad="Demo Operator", eposta="op@quayt.local",
                rol="operator", parola_hash=hash_password("demo1234"), aktif=True,
            )
            db.add(user)
            print("  + demo_op (parola: demo1234)")

        # 3. Demo customers
        for unvan, tip, vergi_no in [
            ("Demo Acente A.S.", "acente", "1234567890"),
            ("Demo Tasimacilik Ltd.", "1_sahis", "9876543210"),
            ("Demo Ihracatci Ltd.", "3_sahis", "5555555555"),
        ]:
            existing = db.query(Customer).filter(
                Customer.tenant_id == 1, Customer.vergi_no == vergi_no
            ).first()
            if not existing:
                c = Customer(
                    tenant_id=1, unvan=unvan, tip=tip, vergi_no=vergi_no,
                    eposta=f"{vergi_no}@demo.local", aktif=True,
                )
                db.add(c)
                print(f"  + Customer: {unvan}")

        # 4. Demo vessels
        for ad, imo, mmsi in [
            ("DEMO STAR", "9876543", "271234567"),
            ("DEMO PEARL", "9876544", "271234568"),
            ("DEMO HORIZON", "9876545", "271234569"),
        ]:
            existing = db.query(Vessel).filter(Vessel.imo == imo).first()
            if not existing:
                v = Vessel(
                    ad=ad, imo=imo, mmsi=mmsi, gemi_tipi="container",
                    bayrak="TR", uzunluk_m=200.0, genislik_m=32.2,
                )
                db.add(v)
                print(f"  + Vessel: {ad}")

        # 5. Demo berths
        for kod, ad, uzunluk in [("R1", "Rihtim 1", 250), ("R2", "Rihtim 2", 200)]:
            existing = db.query(Berth).filter(
                Berth.tenant_id == 1, Berth.kod == kod,
            ).first()
            if not existing:
                b = Berth(
                    tenant_id=1, kod=kod, ad=ad,
                    uzunluk_m=uzunluk, derinlik_m=12.0, aktif=True,
                )
                db.add(b)
                print(f"  + Berth: {kod} - {ad}")

        db.commit()
        print()
        print("BASARILI: Demo veri yuklendi")
        print()
        print("Login: demo_admin / demo1234 (admin)")
        print("Login: demo_op / demo1234 (operator)")
        return 0
    except Exception as e:
        db.rollback()
        print(f"HATA: {e}")
        import traceback
        traceback.print_exc()
        return 1
    finally:
        db.close()


COMMANDS = {
    "create_admin": create_admin,
    "list_users": list_users,
    "reset_password": reset_password,
    "migrate_invoice_erp": migrate_invoice_erp,
    "migrate_yard_slot_extensions": migrate_yard_slot_extensions,
    "migrate_user_customer_id": migrate_user_customer_id,
    # Alembic
    "alembic_upgrade": alembic_upgrade,
    "alembic_stamp_head": alembic_stamp_head,
    "alembic_current": alembic_current,
    # Faz 15.5 — Staging seed
    "seed_demo": seed_demo,
    # Force deploy: admin kilitli kalmayasin diye reset
    "admin_reset_murat": lambda: _admin_reset_murat(),
}


def _admin_reset_murat():
    """MURAT user'ini reset et: kilit kaldir, 2FA sifirla, aktif=True.

    Force Deploy bunu cagirir — admin login olamiyor durumunda son cikis.
    Production'da admin manuel olarak parola degistirebilir, 2FA tekrar kurar.
    """
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.kullanici_adi == "MURAT").first()
        if not u:
            print("[reset] MURAT bulunamadi — DB bos veya farkli kullanici adi")
            print("[reset] Mevcut kullanicilar:")
            for usr in db.query(User).all():
                print(f"  - {usr.kullanici_adi} (rol={usr.rol} aktif={usr.aktif})")
            return 1
        u.totp_enabled = False
        u.totp_secret = None
        u.failed_login_count = 0
        u.locked_until = None
        u.aktif = True
        # token_version sifirla — login sonrasi token_version match olsun
        # (artirsa eski cookie'ler invalidate olur, ama yeni login token'i da
        # mismatch atar cunku login zamani tv okur, sonra middleware tv kontrol
        # eder, ikisi ayri commit transaction'da olabilir).
        u.token_version = 1
        db.commit()
        print(
            f"[reset] MURAT OK aktif={u.aktif} totp={u.totp_enabled} "
            f"failed={u.failed_login_count} locked={u.locked_until} tv={u.token_version}"
        )
        return 0
    finally:
        db.close()


def main():
    if len(sys.argv) < 2:
        print("Kullanim: python -m app.cli <komut>")
        print(f"Komutlar: {', '.join(COMMANDS.keys())}")
        return 1

    cmd = sys.argv[1]
    if cmd not in COMMANDS:
        print(f"HATA: Bilinmeyen komut '{cmd}'")
        print(f"Komutlar: {', '.join(COMMANDS.keys())}")
        return 1

    return COMMANDS[cmd]()


if __name__ == "__main__":
    sys.exit(main() or 0)
