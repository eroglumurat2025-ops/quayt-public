import zipfile
import os
import shutil
import glob
import traceback

try:
    hedef = os.path.dirname(os.path.abspath(__file__))
    
    print("=" * 50)
    print("  PortTrack Guncelleme")
    print("=" * 50)
    print(f"\n  Klasor: {hedef}\n")

    eslesen = sorted(glob.glob(os.path.join(hedef, 'porttrack_v*.zip')), reverse=True)
    
    if not eslesen:
        print("  [HATA] porttrack_v*.zip bulunamadi!")
        print("\n  Zip dosyasini su klasore kopyalayin:")
        print(f"  {hedef}")
    else:
        zip_dosya = eslesen[0]
        print(f"  ZIP: {os.path.basename(zip_dosya)}")
        input("  Enter'a basin...")

        KORU = {'porttrack.db','.secret_key','raporlar',
                'guncelle.bat','GUNCELLE.py','guncelle_yardimci.py','hata_kontrol.bat'}
        sayi = 0

        with zipfile.ZipFile(zip_dosya, 'r') as zf:
            for item in zf.infolist():
                ad = item.filename.replace('\\','/')
                p = ad.split('/')
                if len(p)<2 or p[0]!='porttrack': continue
                rel = '/'.join(p[1:])
                if not rel: continue
                if rel.split('/')[0] in KORU: continue
                yol = os.path.join(hedef, rel.replace('/',os.sep))
                if ad.endswith('/'):
                    os.makedirs(yol, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(yol), exist_ok=True)
                    with zf.open(item) as s, open(yol,'wb') as d:
                        shutil.copyfileobj(s,d)
                    sayi += 1

        print(f"\n  [OK] {sayi} dosya guncellendi")
        print("  [OK] Veriler korundu")
        print("\n  Simdi basla.bat'i calistirin.")

except Exception:
    traceback.print_exc()

input("\nEnter'a basin...")
