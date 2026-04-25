"""Excel import/export endpoint'lerini services.py'ye ekler."""
path = 'app/routes/services.py'

with open(path, 'r', encoding='utf-8') as f:
    c = f.read()

# Import statement kontrol
if "import io" not in c:
    c = c.replace("from datetime import datetime", "import io\nfrom datetime import datetime", 1)

# UploadFile/File import kontrol
if "from fastapi import" in c and "UploadFile" not in c:
    c = c.replace(
        "from fastapi import",
        "from fastapi.responses import StreamingResponse\nfrom fastapi import",
        1
    )
    # UploadFile, File parametrelerini fastapi import'una ekle
    import re
    m = re.search(r"from fastapi import ([^\n]+)", c)
    if m and "UploadFile" not in m.group(1):
        existing = m.group(1).strip()
        new_line = f"from fastapi import {existing}, UploadFile, File"
        c = c.replace(m.group(0), new_line, 1)

# Endpoint code (sona ekle)
endpoint_code = '''


# ============================================================
# EXCEL IMPORT / EXPORT
# ============================================================

@router.get("/export-excel")
def export_services_excel(db: Session = Depends(get_db)):
    """Export all services and their rates to Excel."""
    import openpyxl
    
    wb = openpyxl.Workbook()
    
    # Sheet 1: Services
    ws1 = wb.active
    ws1.title = "Hizmetler"
    ws1.append([
        "hizmet_kodu", "kategori_kod", "hizmet_adi", "ax_kodu",
        "olcum_birimi", "kapsam", "kdv_orani", "aktif", "aciklama"
    ])
    
    services = db.query(Service).order_by(Service.hizmet_kodu).all()
    for s in services:
        cat = db.query(ServiceCategory).filter(ServiceCategory.id == s.category_id).first()
        ws1.append([
            s.hizmet_kodu,
            cat.kod if cat else "",
            s.hizmet_adi,
            s.ax_kodu or "",
            s.olcum_birimi,
            s.kapsam,
            s.kdv_orani,
            1 if s.aktif else 0,
            s.aciklama or "",
        ])
    
    # Sheet 2: Rates
    ws2 = wb.create_sheet("Tarifeler")
    ws2.append([
        "hizmet_kodu", "islem", "kont_tip", "kont_sinif", "durum",
        "gecerlilik_basla", "gecerlilik_bitti",
        "birim_fiyat_usd", "kademeli_json",
        "minimum_ucret_usd", "maksimum_ucret_usd", "aktif"
    ])
    
    import json as json_mod
    rates = db.query(ServiceRate).join(Service).order_by(Service.hizmet_kodu, ServiceRate.gecerlilik_basla).all()
    for r in rates:
        svc = db.query(Service).filter(Service.id == r.service_id).first()
        ws2.append([
            svc.hizmet_kodu if svc else "",
            r.islem or "",
            r.kont_tip or "",
            r.kont_sinif or "",
            r.durum or "",
            r.gecerlilik_basla.isoformat() if r.gecerlilik_basla else "",
            r.gecerlilik_bitti.isoformat() if r.gecerlilik_bitti else "",
            r.birim_fiyat_usd,
            json_mod.dumps(r.kademeli_json) if r.kademeli_json else "",
            r.minimum_ucret_usd or "",
            r.maksimum_ucret_usd or "",
            1 if r.aktif else 0,
        ])
    
    # Format header rows (bold)
    for ws in [ws1, ws2]:
        for cell in ws[1]:
            cell.font = openpyxl.styles.Font(bold=True)
    
    # Save to bytes
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    
    filename = f"quayt_tarifeler_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.post("/import-excel")
async def import_services_excel(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Import services and rates from Excel."""
    import openpyxl
    import json as json_mod
    from datetime import date as date_t
    
    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(400, "Sadece Excel dosyalari (.xlsx, .xls)")
    
    try:
        content = await file.read()
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    except Exception as e:
        raise HTTPException(400, f"Excel okuma hatasi: {str(e)}")
    
    services_added = 0
    services_updated = 0
    rates_added = 0
    rates_updated = 0
    errors = []
    
    # ----- Sheet 1: Services -----
    if "Hizmetler" in wb.sheetnames:
        ws = wb["Hizmetler"]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        for i, row in enumerate(rows, start=2):
            try:
                if not row[0]:  # boş satır
                    continue
                hizmet_kodu = str(row[0]).strip()
                kategori_kod = str(row[1]).strip() if row[1] else None
                hizmet_adi = str(row[2]).strip() if row[2] else ""
                ax_kodu = str(row[3]).strip() if row[3] else None
                olcum_birimi = str(row[4]).strip() if row[4] else "adet"
                kapsam = str(row[5]).strip() if row[5] else "her_ikisi"
                kdv_orani = float(row[6]) if row[6] is not None else 18.0
                aktif = bool(row[7]) if row[7] is not None else True
                aciklama = str(row[8]).strip() if row[8] else None
                
                cat = db.query(ServiceCategory).filter(ServiceCategory.kod == kategori_kod).first() if kategori_kod else None
                
                existing = db.query(Service).filter(Service.hizmet_kodu == hizmet_kodu).first()
                if existing:
                    existing.hizmet_adi = hizmet_adi
                    existing.ax_kodu = ax_kodu
                    existing.olcum_birimi = olcum_birimi
                    existing.kapsam = kapsam
                    existing.kdv_orani = kdv_orani
                    existing.aktif = aktif
                    existing.aciklama = aciklama
                    if cat:
                        existing.category_id = cat.id
                    services_updated += 1
                else:
                    if not cat:
                        errors.append(f"Hizmetler row {i}: kategori '{kategori_kod}' bulunamadi")
                        continue
                    new_svc = Service(
                        hizmet_kodu=hizmet_kodu,
                        hizmet_adi=hizmet_adi,
                        ax_kodu=ax_kodu,
                        category_id=cat.id,
                        olcum_birimi=olcum_birimi,
                        kapsam=kapsam,
                        kdv_orani=kdv_orani,
                        aktif=aktif,
                        aciklama=aciklama,
                        formul_tipi="adet_bazli",
                    )
                    db.add(new_svc)
                    services_added += 1
            except Exception as e:
                errors.append(f"Hizmetler row {i}: {str(e)}")
        db.commit()
    
    # ----- Sheet 2: Rates -----
    if "Tarifeler" in wb.sheetnames:
        ws = wb["Tarifeler"]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        for i, row in enumerate(rows, start=2):
            try:
                if not row[0]:
                    continue
                hizmet_kodu = str(row[0]).strip()
                svc = db.query(Service).filter(Service.hizmet_kodu == hizmet_kodu).first()
                if not svc:
                    errors.append(f"Tarifeler row {i}: hizmet '{hizmet_kodu}' yok")
                    continue
                
                islem = str(row[1]).strip() if row[1] else None
                kont_tip = str(row[2]).strip() if row[2] else None
                kont_sinif = str(row[3]).strip() if row[3] else None
                durum = str(row[4]).strip() if row[4] else None
                
                def _parse_date(v):
                    if not v:
                        return None
                    if isinstance(v, datetime):
                        return v.date()
                    if hasattr(v, 'year'):  # date
                        return v
                    s = str(v).strip()
                    if not s:
                        return None
                    return date_t.fromisoformat(s[:10])
                
                gecerlilik_basla = _parse_date(row[5])
                gecerlilik_bitti = _parse_date(row[6])
                birim_fiyat_usd = float(row[7]) if row[7] is not None else 0.0
                kademeli_json = json_mod.loads(row[8]) if row[8] and str(row[8]).strip().startswith('[') else None
                minimum_ucret_usd = float(row[9]) if row[9] not in (None, "") else None
                maksimum_ucret_usd = float(row[10]) if row[10] not in (None, "") else None
                aktif = bool(row[11]) if len(row) > 11 and row[11] is not None else True
                
                # Find existing rate (same combination)
                existing = db.query(ServiceRate).filter(
                    ServiceRate.service_id == svc.id,
                    ServiceRate.islem == islem,
                    ServiceRate.kont_tip == kont_tip,
                    ServiceRate.kont_sinif == kont_sinif,
                    ServiceRate.durum == durum,
                    ServiceRate.gecerlilik_basla == gecerlilik_basla,
                ).first()
                
                if existing:
                    existing.birim_fiyat_usd = birim_fiyat_usd
                    existing.kademeli_json = kademeli_json
                    existing.minimum_ucret_usd = minimum_ucret_usd
                    existing.maksimum_ucret_usd = maksimum_ucret_usd
                    existing.gecerlilik_bitti = gecerlilik_bitti
                    existing.aktif = aktif
                    rates_updated += 1
                else:
                    new_rate = ServiceRate(
                        service_id=svc.id,
                        yil=gecerlilik_basla.year if gecerlilik_basla else 2024,
                        islem=islem,
                        kont_tip=kont_tip,
                        kont_sinif=kont_sinif,
                        durum=durum,
                        gecerlilik_basla=gecerlilik_basla,
                        gecerlilik_bitti=gecerlilik_bitti,
                        birim_fiyat_usd=birim_fiyat_usd,
                        kademeli_json=kademeli_json,
                        minimum_ucret_usd=minimum_ucret_usd,
                        maksimum_ucret_usd=maksimum_ucret_usd,
                        aktif=aktif,
                    )
                    db.add(new_rate)
                    rates_added += 1
            except Exception as e:
                errors.append(f"Tarifeler row {i}: {str(e)}")
        db.commit()
    
    return {
        "services_added": services_added,
        "services_updated": services_updated,
        "rates_added": rates_added,
        "rates_updated": rates_updated,
        "errors": errors,
    }
'''

if "@router.get(\"/export-excel\")" not in c:
    c = c.rstrip() + "\n" + endpoint_code + "\n"
    print("[OK] Excel endpoints eklendi")
else:
    print("[SKIP] Excel endpoints zaten var")

with open(path, 'w', encoding='utf-8') as f:
    f.write(c)

print("Bitti")