"""
Quayt — Compliance Servisleri (Faz 17)

KVKK + ISO 27001 + ISPS Code uyumlulugu icin yardimci servisler.

İçerik:
  1. KVKK
     - Veri saklama suresi (retention) — eski kayitlari arsivle/sil
     - Kullanici verisi export (data portability)
     - Anonimleştirme (right to be forgotten)
  2. ISO 27001
     - Audit log retention (event_logs, page_visits)
     - Secret rotation reminder (env'de SECRET_ROTATION_DAYS)
  3. ISPS Code
     - Gemiye giris/cikis kayit log'u — vessel_call_events zaten kullaniyor
     - Personel/ziyaretci kayit (gelecek faz)
"""

import os
import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.models import (
    User, Customer, EventLog, PageVisit, EmailLog,
    GateEvent, ContainerEvent, Container,
)


# Veri saklama politikalari (gun cinsinden)
# KVKK madde 7'ye gore: amac sona erince 6 ay, mali kayitlar 10 yil
RETENTION_POLICY = {
    "page_visits":   180,      # 6 ay (operasyonel takip)
    "email_logs":    365,      # 1 yil (audit)
    "event_logs":    1825,     # 5 yil (operasyon audit)
    "gate_events":   3650,     # 10 yil (mali kayit + audit)
    "container_events": 3650,  # 10 yil
}


def cleanup_expired_records(db: Session, dry_run: bool = True) -> dict:
    """KVKK retention policy'ye gore sureleri dolan kayitlari sil.

    Args:
        db: SQLAlchemy session
        dry_run: True ise sadece sayim yapar, silmez

    Returns:
        {table: {would_delete, retention_days}}
    """
    now = datetime.now(timezone.utc)
    report = {}

    table_models = {
        "page_visits": (PageVisit, "zaman"),
        "email_logs": (EmailLog, "gonderim_zamani"),
        "event_logs": (EventLog, "zaman"),
        "gate_events": (GateEvent, "zaman"),
        "container_events": (ContainerEvent, "zaman"),
    }

    for table_name, days in RETENTION_POLICY.items():
        if table_name not in table_models:
            continue
        Model, time_col = table_models[table_name]
        cutoff = now - timedelta(days=days)
        col = getattr(Model, time_col)
        try:
            q = db.query(Model).filter(col < cutoff)
            count = q.count()
            report[table_name] = {
                "would_delete": count,
                "retention_days": days,
                "cutoff": cutoff.isoformat(),
            }
            if not dry_run and count > 0:
                # Batch delete to avoid huge transaction
                deleted = q.delete(synchronize_session=False)
                report[table_name]["deleted"] = deleted
                db.commit()
        except Exception as e:
            report[table_name] = {"error": str(e)}
            db.rollback()

    return report


def export_user_data(db: Session, user_id: int) -> dict:
    """KVKK Madde 11 — kullanici kendi verisini indirebilir.

    Tum kisisel verileri JSON olarak don.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return {"error": "Kullanici bulunamadi"}

    # User profil
    user_data = {
        "id": user.id,
        "kullanici_adi": user.kullanici_adi,
        "ad_soyad": user.ad_soyad,
        "eposta": user.eposta,
        "rol": user.rol,
        "aktif": user.aktif,
        "olusturulma": user.olusturulma.isoformat() if hasattr(user, "olusturulma") and user.olusturulma else None,
    }

    # Page visits (son 30 gun)
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    page_visits = db.query(PageVisit).filter(
        PageVisit.kullanici == user.kullanici_adi,
        PageVisit.zaman >= cutoff,
    ).order_by(PageVisit.zaman.desc()).limit(500).all()

    # Event logs (kullanici tarafindan)
    event_logs = db.query(EventLog).filter(
        EventLog.kullanici == user.kullanici_adi,
    ).order_by(EventLog.zaman.desc()).limit(500).all()

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "kvkk_note": "Bu rapor kisisel verilerinizi icerir (KVKK Md.11). Gizli tutunuz.",
        "user": user_data,
        "page_visits_last_30d": [
            {"path": p.path, "zaman": p.zaman.isoformat()}
            for p in page_visits
        ],
        "event_logs": [
            {
                "tip": e.tip, "mesaj": e.mesaj,
                "seviye": e.seviye, "zaman": e.zaman.isoformat(),
            }
            for e in event_logs
        ],
    }


def anonymize_user(
    db: Session, user_id: int, triggered_by: str,
) -> dict:
    """KVKK Madde 7 — Right to be Forgotten.

    Kullanicinin PII'sini anonim hale getirir. Kayitlar silinmez (audit
    icin gerekli) ama kisisel veri yerine 'ANON-{id}' yazilir.

    Args:
        user_id: Anonim hale getirilecek kullanici
        triggered_by: Bu islemi baslatan admin adi (audit)

    Returns:
        Sonuc raporu
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return {"error": "Kullanici bulunamadi"}

    if user.rol == "admin":
        return {"error": "Admin kullanici anonimlestirilemez. Once rolunu degistir."}

    if user.kullanici_adi.startswith("ANON-"):
        return {"error": "Kullanici zaten anonim"}

    original_username = user.kullanici_adi
    anon_id = f"ANON-{user.id}"

    # User PII -> anon
    user.kullanici_adi = anon_id
    user.ad_soyad = "Anonim Kullanici"
    user.eposta = f"{anon_id}@anonim.local"
    user.aktif = False
    user.parola_hash = "ANONYMIZED"

    # PageVisit ve EventLog'larda kullanici_adi guncelle (audit yine kalir
    # ama kim oldugu artik anonim)
    db.query(PageVisit).filter(
        PageVisit.kullanici == original_username
    ).update({"kullanici": anon_id}, synchronize_session=False)

    db.query(EventLog).filter(
        EventLog.kullanici == original_username
    ).update({"kullanici": anon_id}, synchronize_session=False)

    # Audit kaydi olustur (kim, ne zaman anonimlestirdi)
    audit = EventLog(
        tenant_id=user.tenant_id,
        tip="kvkk.user_anonymized",
        kullanici=triggered_by,
        seviye="info",
        mesaj=f"User #{user.id} anonimlestirildi (eski: {original_username[:3]}***)",
        zaman=datetime.now(timezone.utc),
    )
    db.add(audit)
    db.commit()

    return {
        "user_id": user.id,
        "anonymized_to": anon_id,
        "triggered_by": triggered_by,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def secret_rotation_status() -> dict:
    """ISO 27001 — Secret rotation reminder.

    .env'deki kritik secret'lar son ne zaman donduruldu? Eger
    SECRET_ROTATION_LAST env'i set edilmis ise sureyi kontrol eder.

    Hedef: 90 gun.
    """
    last_str = os.environ.get("SECRET_ROTATION_LAST")
    target_days = int(os.environ.get("SECRET_ROTATION_DAYS", "90"))

    if not last_str:
        return {
            "status": "unknown",
            "message": "SECRET_ROTATION_LAST env'i set edilmemis",
            "target_days": target_days,
        }

    try:
        last = datetime.fromisoformat(last_str.replace("Z", "+00:00"))
        age_days = (datetime.now(timezone.utc) - last).days
        return {
            "status": "ok" if age_days < target_days else "rotation_needed",
            "last_rotation": last_str,
            "age_days": age_days,
            "target_days": target_days,
            "days_until_rotation": max(0, target_days - age_days),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def isps_log_visitor(
    db: Session,
    visitor_name: str,
    visitor_id_no: str,
    purpose: str,
    company: Optional[str] = None,
    triggered_by: Optional[str] = None,
    tenant_id: int = 1,
) -> dict:
    """ISPS Code — Liman/gemi ziyaretci kaydi.

    EventLog'a 'isps.visitor' tipinde kayit yazar.
    Daha gelismis ziyaretci kart sistemi icin ayri tablo gelecek faz.
    """
    audit = EventLog(
        tenant_id=tenant_id,
        tip="isps.visitor_check_in",
        kullanici=triggered_by or "isps_system",
        seviye="info",
        mesaj=(
            f"ISPS — Ziyaretci giris: {visitor_name} "
            f"(ID: {visitor_id_no[:3]}***, sirket: {company or '-'}, "
            f"amac: {purpose})"
        ),
        zaman=datetime.now(timezone.utc),
    )
    db.add(audit)
    db.commit()
    return {
        "logged": True,
        "visitor_name": visitor_name,
        "purpose": purpose,
        "company": company,
        "timestamp": audit.zaman.isoformat() if audit.zaman else None,
    }
