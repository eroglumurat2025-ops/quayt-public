"""Excel endpoint'lerini /{service_id}'den ONCE'ye tasi."""
import re

path = 'app/routes/services.py'

with open(path, 'r', encoding='utf-8') as f:
    c = f.read()

# Excel endpoint blogunu bul (480. satirdan dosya sonuna kadar)
# "@router.get(\"/export-excel\")" satirindan baslayan blok
match_start = c.find('@router.get("/export-excel")')
if match_start == -1:
    print("[ERROR] export-excel bulunamadi")
    raise SystemExit

# Bu blok dosya sonuna kadar olsun (Excel endpointleri en sonda)
excel_block = c[match_start:].rstrip() + "\n"

# Eski yerlerini kaldir
c = c[:match_start].rstrip() + "\n"

# Excel block'u /{service_id}'den ONCE yerlestir
# "@router.get(\"/{service_id}\"," ifadesini bul
target = '@router.get("/{service_id}", response_model=ServiceResponse)'
if target not in c:
    print("[ERROR] /{service_id} endpoint bulunamadi")
    raise SystemExit

# Excel block'u target'tan once ekle
c = c.replace(target, excel_block + "\n\n" + target, 1)

with open(path, 'w', encoding='utf-8') as f:
    f.write(c)

print("[OK] Excel endpoints /{service_id}'den once tasindi")