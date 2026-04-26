import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from database import get_db, init_db
from werkzeug.security import generate_password_hash

init_db()
db = get_db()

# Admin kullanicisini goster
k = db.execute("SELECT * FROM kullanici WHERE kullanici_adi='admin'").fetchone()
if k:
    print(f"Admin kullanici bulundu: {k['ad_soyad']} ({k['kullanici_adi']})")
    print(f"Aktif: {k['aktif']}")
else:
    print("Admin kullanici bulunamadi, olusturuluyor...")
    db.execute(
        "INSERT OR REPLACE INTO kullanici (ad_soyad, kullanici_adi, sifre_hash, rol) VALUES (?,?,?,?)",
        ("Sistem Yoneticisi", "admin", generate_password_hash("admin123"), "admin")
    )
    db.commit()
    print("Admin olusturuldu.")

# Sifreyi sifirla
db.execute("UPDATE kullanici SET sifre_hash=?, aktif=1 WHERE kullanici_adi='admin'",
           (generate_password_hash("admin123"),))
db.commit()
db.close()
print()
print("=" * 40)
print("Sifre sifirlandi!")
print("Kullanici adi : admin")
print("Sifre         : admin123")
print("=" * 40)
input("Devam etmek icin Enter'a basin...")
