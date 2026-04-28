"""
Quayt - Email Notifications

Gonderim adapter'i:
  - mock (default): console + DB log, gercek mail yok
  - smtp: SMTPLIB ile gonderim
  - sendgrid: HTTP API (production)

Tetikleyiciler (templates):
  - demo_request_received: yeni demo isteği geldi (admin'e bildirim)
  - tenant_signup: yeni tenant + welcome (kullanıcıya hoş geldin)
  - trial_expiring: trial 5 günden az kaldı (kullanıcıya hatırlatma)
  - invoice_erp_failed: tahakkuk ERP'ye gönderilemedi (admin'e uyarı)
  - calculation_finalized: hesap kesinleştirildi (müşteriye bildirim)

Env config:
  EMAIL_PROVIDER=mock | smtp | sendgrid
  EMAIL_FROM=noreply@quayt.io
  EMAIL_FROM_NAME=Quayt
  EMAIL_ADMIN=admin@quayt.io
  SMTP_HOST=smtp.gmail.com
  SMTP_PORT=587
  SMTP_USER=...
  SMTP_PASSWORD=...
  SMTP_USE_TLS=true
  SENDGRID_API_KEY=...
"""

import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from sqlalchemy.orm import Session

from app.models import EmailLog
from app.utils.dt import now_utc


# ============================================================
# Config
# ============================================================

EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()
EMAIL_FROM = os.getenv("EMAIL_FROM", "noreply@quayt.io").strip()
EMAIL_FROM_NAME = os.getenv("EMAIL_FROM_NAME", "Quayt").strip()
EMAIL_ADMIN = os.getenv("EMAIL_ADMIN", "admin@quayt.io").strip()

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").strip().lower() == "true"

SENDGRID_API_KEY = os.getenv("SENDGRID_API_KEY", "").strip()


def email_status() -> dict:
    return {
        "provider": EMAIL_PROVIDER,
        "from": f"{EMAIL_FROM_NAME} <{EMAIL_FROM}>",
        "admin": EMAIL_ADMIN,
        "ready": (
            EMAIL_PROVIDER == "mock"
            or (EMAIL_PROVIDER == "smtp" and bool(SMTP_HOST))
            or (EMAIL_PROVIDER == "sendgrid" and bool(SENDGRID_API_KEY))
        ),
    }


# ============================================================
# Templates (kompakt — daha sonra Jinja2'ye taşınabilir)
# ============================================================

TEMPLATES = {
    "demo_request_received": {
        "konu": "Yeni demo isteği — {firma}",
        "metin": (
            "Yeni demo isteği geldi:\n\n"
            "Ad: {ad_soyad}\n"
            "Firma: {firma}\n"
            "E-posta: {eposta}\n"
            "Telefon: {telefon}\n"
            "Liman: {liman}\n\n"
            "Mesaj:\n{mesaj}\n\n"
            "Yanıtlamak için: https://tos.quayt.io/api/saas/leads"
        ),
    },
    "tenant_signup": {
        "konu": "Quayt'a hoş geldin — {tenant_ad}",
        "metin": (
            "Merhaba {ad_soyad},\n\n"
            "Quayt hesabın başarıyla oluşturuldu.\n\n"
            "Tenant: {tenant_ad}\n"
            "Slug: {slug}\n"
            "Trial bitiş: {trial_bitis}\n\n"
            "Giriş: https://tos.quayt.io/login\n"
            "Modül listesi: https://tos.quayt.io/\n\n"
            "30 gün boyunca tüm özellikler ücretsiz. Sorularınız için info@quayt.io.\n\n"
            "İyi çalışmalar,\nQuayt ekibi"
        ),
    },
    "trial_expiring": {
        "konu": "Quayt trial'ın {gun} gün içinde bitiyor",
        "metin": (
            "Merhaba,\n\n"
            "{tenant_ad} tenant'ının deneme süresi {gun} gün içinde sona eriyor.\n"
            "Bitiş tarihi: {trial_bitis}\n\n"
            "Aboneliği uzatmak veya planı yükseltmek için: info@quayt.io\n\n"
            "Quayt ekibi"
        ),
    },
    "invoice_erp_failed": {
        "konu": "Tahakkuk ERP gönderim hatası — {fatura_no}",
        "metin": (
            "Tahakkuk ERP'ye gönderilemedi.\n\n"
            "Tahakkuk: {fatura_no}\n"
            "Müşteri: {musteri}\n"
            "Tutar: ${tutar}\n"
            "Hata: {hata}\n\n"
            "Manuel kontrol gerekli: https://tos.quayt.io/calculations"
        ),
    },
    "calculation_finalized": {
        "konu": "Hesap kesinleştirildi — {ref_no}",
        "metin": (
            "Sayın {musteri},\n\n"
            "Aşağıdaki hesap kesinleştirildi:\n\n"
            "Ref No: {ref_no}\n"
            "Gemi: {gemi}\n"
            "Toplam: ${tutar}\n\n"
            "Tahakkuk için: info@quayt.io\n\n"
            "Quayt"
        ),
    },
}


# ============================================================
# Sender
# ============================================================

def send_email(
    db: Session,
    *,
    sablon: str,
    alici: str,
    context: dict,
    cc: Optional[str] = None,
    entity_tipi: Optional[str] = None,
    entity_id: Optional[int] = None,
) -> EmailLog:
    """
    E-posta gonder. Provider'a gore dispatch eder.
    Mock mode'da console + DB'ye yazar.
    """
    tpl = TEMPLATES.get(sablon)
    if not tpl:
        raise ValueError(f"Bilinmeyen email sablonu: {sablon}")

    # Defaults: eksik context anahtarlari icin "-"
    safe_ctx = {**{k: "-" for k in (
        "ad_soyad", "firma", "eposta", "telefon", "liman", "mesaj",
        "tenant_ad", "slug", "trial_bitis", "gun",
        "fatura_no", "musteri", "tutar", "hata",
        "ref_no", "gemi",
    )}, **{k: str(v) for k, v in context.items() if v is not None}}

    konu = tpl["konu"].format(**safe_ctx)
    icerik = tpl["metin"].format(**safe_ctx)

    log = EmailLog(
        alici=alici, cc=cc,
        konu=konu, icerik=icerik,
        sablon=sablon,
        durum="queued",
        entity_tipi=entity_tipi, entity_id=entity_id,
        provider=EMAIL_PROVIDER,
    )
    db.add(log)
    db.flush()

    try:
        if EMAIL_PROVIDER == "mock":
            print(f"[EMAIL MOCK] To: {alici} | {konu}")
            print(f"            Sablon: {sablon}")
            log.durum = "mock"
            log.gonderim_zamani = now_utc()

        elif EMAIL_PROVIDER == "smtp":
            _send_smtp(alici, cc, konu, icerik)
            log.durum = "sent"
            log.gonderim_zamani = now_utc()

        elif EMAIL_PROVIDER == "sendgrid":
            _send_sendgrid(alici, cc, konu, icerik)
            log.durum = "sent"
            log.gonderim_zamani = now_utc()

        else:
            log.durum = "failed"
            log.hata_mesaji = f"Bilinmeyen provider: {EMAIL_PROVIDER}"
    except Exception as e:
        log.durum = "failed"
        log.hata_mesaji = str(e)[:500]
        # Hata fırlatma — caller'ın akışını bozma; log'a kaydet yeterli
        print(f"[EMAIL ERROR] {sablon} -> {alici}: {e}")

    db.flush()
    return log


def _send_smtp(to: str, cc: Optional[str], subject: str, body: str):
    msg = MIMEMultipart()
    msg["From"] = f"{EMAIL_FROM_NAME} <{EMAIL_FROM}>"
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    recipients = [to] + ([cc] if cc else [])
    server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30)
    try:
        if SMTP_USE_TLS:
            server.starttls()
        if SMTP_USER and SMTP_PASSWORD:
            server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(EMAIL_FROM, recipients, msg.as_string())
    finally:
        server.quit()


def _send_sendgrid(to: str, cc: Optional[str], subject: str, body: str):
    """SendGrid HTTP API."""
    import httpx
    payload = {
        "personalizations": [{
            "to": [{"email": to}],
            **({"cc": [{"email": cc}]} if cc else {}),
            "subject": subject,
        }],
        "from": {"email": EMAIL_FROM, "name": EMAIL_FROM_NAME},
        "content": [{"type": "text/plain", "value": body}],
    }
    r = httpx.post(
        "https://api.sendgrid.com/v3/mail/send",
        headers={"Authorization": f"Bearer {SENDGRID_API_KEY}"},
        json=payload, timeout=15,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"SendGrid error: {r.status_code} {r.text[:200]}")
