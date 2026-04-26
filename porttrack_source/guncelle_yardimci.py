"""
PortTrack Güncelleme Yardımcısı
Kullanim: python guncelle_yardimci.py porttrack_vX.X.zip
"""
import zipfile
import os
import shutil
import sys

def guncelle(zip_dosya, hedef):
    KORU = {'porttrack.db', '.secret_key', 'raporlar',
            'guncelle.bat', 'guncelle_yardimci.py', 'hata_kontrol.bat'}

    if not os.path.exists(zip_dosya):
        print(f"\n[HATA] ZIP bulunamadi: {zip_dosya}")
        print("\nYapmaniz gereken:")
        print("  porttrack_v*.zip dosyasini su klasore kopyalayin:")
        print(f"  {hedef}")
        input("\nCikmak icin Enter'a basin...")
        return False

    print(f"\n  ZIP: {os.path.basename(zip_dosya)}")
    print(f"  Hedef: {hedef}")
    print("\n  Guncelleniyor...")

    degistirilen = 0
    try:
        with zipfile.ZipFile(zip_dosya, 'r') as zf:
            for item in zf.infolist():
                # porttrack/ kok klasorunu atla
                parts = item.filename.replace('\\', '/').split('/')
                if len(parts) < 2 or parts[0] != 'porttrack':
                    continue
                relatif = '/'.join(parts[1:])
                if not relatif:
                    continue
                kok = relatif.split('/')[0]
                if kok in KORU:
                    print(f"  [KORU] {relatif}")
                    continue
                hedef_yol = os.path.join(hedef, relatif.replace('/', os.sep))
                if item.filename.endswith('/'):
                    os.makedirs(hedef_yol, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(hedef_yol), exist_ok=True)
                    with zf.open(item) as src, open(hedef_yol, 'wb') as dst:
                        shutil.copyfileobj(src, dst)
                    degistirilen += 1

        print(f"\n  [OK] {degistirilen} dosya guncellendi")
        print("  [OK] Veriler korundu (porttrack.db dokunulmadi)")
        print("\n================================================")
        print("  Guncelleme tamamlandi!")
        print("  Simdi basla.bat ile uygulamayi baslatin.")
        print("================================================")
        input("\nCikmak icin Enter'a basin...")
        return True

    except Exception as e:
        print(f"\n[HATA] {e}")
        import traceback
        traceback.print_exc()
        input("\nHata mesajini fotograflayip gonderin. Enter'a basin...")
        return False


if __name__ == '__main__':
    # Bu script nerede calisiyorsa orasi hedef klasor
    hedef = os.path.dirname(os.path.abspath(__file__))

    # ZIP dosyasini bul
    zip_dosya = None
    if len(sys.argv) > 1:
        zip_dosya = sys.argv[1]
    else:
        # Ayni klasordeki porttrack_v*.zip'i bul
        import glob
        eslesen = sorted(glob.glob(os.path.join(hedef, 'porttrack_v*.zip')), reverse=True)
        if eslesen:
            zip_dosya = eslesen[0]

    if not zip_dosya:
        print("\n[HATA] porttrack_v*.zip bulunamadi!")
        print(f"\nSu klasore kopyalayin: {hedef}")
        input("\nEnter'a basin...")
        sys.exit(1)

    guncelle(zip_dosya, hedef)
