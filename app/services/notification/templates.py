"""
Notification Templates — Faz 14c

Email + SMS metinleri. Quayt'in 7 ana event'i icin sablonlar.

Format: {key} placeholder'lari context dict'inden cikarilir.

Templates:
  - request.received      Talep alindi (3.sahis odeme bekleniyor)
  - request.received_paid Talep alindi (acente, odeme onayli, CFS acildi)
  - payment.success       Online odeme alindi
  - payment.failed        Online odeme basarisiz
  - cfs.completed         CFS islemi tamamlandi
  - invoice.created       Fatura kesildi (3.sahis pesin makbuz)
  - invoice.acente_toplu  Acente sefer kalkisi toplu fatura
"""

from typing import Optional


# (subject, body_text, body_html) tuple
EMAIL_TEMPLATES: dict[str, tuple[str, str, str]] = {
    "request.received": (
        "Talebiniz alindi — {talep_no}",
        # text
        """Sayin {musteri_unvan},

Talebiniz alinmistir.

Talep No: {talep_no}
Kategori: {kategori}
Baslik: {baslik}

ODEME BEKLENIYOR. Bir sonraki ise gun saat 23:59'a kadar odeme yapilmazsa
talebiniz iptal edilir.

Online odeme: {portal_url}

Iyi calismalar,
Quayt
""",
        # html
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p>Talebiniz alinmistir.</p>
<table>
<tr><td><b>Talep No:</b></td><td>{talep_no}</td></tr>
<tr><td><b>Kategori:</b></td><td>{kategori}</td></tr>
<tr><td><b>Baslik:</b></td><td>{baslik}</td></tr>
</table>
<p style="background:#FEF3C7; padding:10px; border-radius:6px;">
<b>Odeme bekleniyor.</b> Bir sonraki ise gun 23:59'a kadar odeme yapilmazsa
talebiniz iptal edilir.<br>
<a href="{portal_url}">Online Ode</a></p>
<p>Iyi calismalar,<br><b>Quayt</b></p>""",
    ),
    "request.received_paid": (
        "Talebiniz alindi — {talep_no} (CFS: {cfs_no})",
        """Sayin {musteri_unvan},

Talebiniz alinmis ve operasyon programina dahil edilmistir.

Talep No: {talep_no}
CFS No: {cfs_no}
Planlanan: {planlanan_tarih}

Iyi calismalar,
Quayt""",
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p>Talebiniz alinmis ve operasyon programina dahil edilmistir.</p>
<ul><li><b>Talep No:</b> {talep_no}</li>
<li><b>CFS No:</b> {cfs_no}</li>
<li><b>Planlanan:</b> {planlanan_tarih}</li></ul>
<p>Iyi calismalar,<br><b>Quayt</b></p>""",
    ),
    "payment.success": (
        "Odemeniz alindi — {talep_no}",
        """Sayin {musteri_unvan},

Odemeniz basarili. Talebiniz operasyon programina alinmistir.

Talep No: {talep_no}
Tutar: {amount} TRY
Kart: {masked_card}
TXN: {transaction_id}
CFS No: {cfs_no}

Faturaniz hazir oldugunda email gonderilecektir.

Quayt""",
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p style="background:#D1FAE5; color:#065F46; padding:10px; border-radius:6px;">
✓ Odemeniz basarili. Talebiniz operasyon programina alindi.</p>
<table>
<tr><td><b>Talep No:</b></td><td>{talep_no}</td></tr>
<tr><td><b>Tutar:</b></td><td>{amount} TRY</td></tr>
<tr><td><b>Kart:</b></td><td>{masked_card}</td></tr>
<tr><td><b>TXN:</b></td><td><code>{transaction_id}</code></td></tr>
<tr><td><b>CFS No:</b></td><td>{cfs_no}</td></tr>
</table>
<p>Faturaniz hazir oldugunda email gonderilecektir.</p>
<p>Quayt</p>""",
    ),
    "payment.failed": (
        "Odeme basarisiz — {talep_no}",
        """Sayin {musteri_unvan},

Talep {talep_no} icin odemeniz alinamadi.
Sebep: {error_message}

Tekrar denemek icin: {portal_url}

Quayt""",
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p style="background:#FEE2E2; color:#991B1B; padding:10px; border-radius:6px;">
✗ Odeme alinamadi: <b>{talep_no}</b><br>
Sebep: {error_message}</p>
<p><a href="{portal_url}">Tekrar Dene</a></p>
<p>Quayt</p>""",
    ),
    "cfs.completed": (
        "Talebiniz tamamlandi — {talep_no}",
        """Sayin {musteri_unvan},

Talep {talep_no} (CFS: {cfs_no}) tamamlanmistir.
Detaylari portal'da goruntuleyebilirsiniz.

{portal_url}

Quayt""",
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p style="background:#EDE9FE; color:#5B21B6; padding:10px; border-radius:6px;">
✓ Talep <b>{talep_no}</b> (CFS: {cfs_no}) tamamlandi.</p>
<p><a href="{portal_url}">Detayi Goruntule</a></p>
<p>Quayt</p>""",
    ),
    "invoice.created": (
        "Faturaniz hazir — {fatura_no}",
        """Sayin {musteri_unvan},

Faturaniz hazirlanmistir.

Fatura No: {fatura_no}
Tutar: {tutar_tl} TRY ({tutar_usd} USD)
Tarih: {tarih}

PDF'i indirebilirsiniz: {pdf_url}

Quayt""",
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p>Faturaniz hazirlanmistir.</p>
<table>
<tr><td><b>Fatura No:</b></td><td>{fatura_no}</td></tr>
<tr><td><b>Tutar:</b></td><td>{tutar_tl} TRY ({tutar_usd} USD)</td></tr>
<tr><td><b>Tarih:</b></td><td>{tarih}</td></tr>
</table>
<p><a href="{pdf_url}">PDF Indir</a></p>
<p>Quayt</p>""",
    ),
    "invoice.acente_toplu": (
        "Sefer toplu fatura — {gemi_adi} {sefer_no}",
        """Sayin {musteri_unvan},

{gemi_adi} sefer {sefer_no} icin toplu fatura kesilmistir.

Fatura No: {fatura_no}
Kalem Sayisi: {kalem_sayisi}
Tutar: {tutar_tl} TRY

PDF: {pdf_url}

Quayt""",
        """<p>Sayin <b>{musteri_unvan}</b>,</p>
<p>{gemi_adi} sefer <b>{sefer_no}</b> icin toplu fatura kesilmistir.</p>
<table>
<tr><td><b>Fatura No:</b></td><td>{fatura_no}</td></tr>
<tr><td><b>Kalem:</b></td><td>{kalem_sayisi}</td></tr>
<tr><td><b>Tutar:</b></td><td>{tutar_tl} TRY</td></tr>
</table>
<p><a href="{pdf_url}">PDF Indir</a></p>
<p>Quayt</p>""",
    ),
}


# SMS metinleri — 160 karakter sinirli, kisa
SMS_TEMPLATES: dict[str, str] = {
    "request.received": (
        "Quayt: Talep {talep_no} alindi. Odeme bekleniyor. Bugun 23:59'a kadar odeme yapilmazsa iptal."
    ),
    "request.received_paid": (
        "Quayt: Talep {talep_no} programa alindi. CFS: {cfs_no}"
    ),
    "payment.success": (
        "Quayt: Odeme alindi! {talep_no}, {amount} TRY. CFS: {cfs_no}"
    ),
    "payment.failed": (
        "Quayt: Odeme basarisiz {talep_no}. Tekrar denemek icin: tos.quayt.io/portal"
    ),
    "cfs.completed": (
        "Quayt: Talep {talep_no} tamamlandi. Detay: tos.quayt.io/portal"
    ),
    "invoice.created": (
        "Quayt: Faturaniz hazir. {fatura_no} {tutar_tl} TRY. tos.quayt.io/portal"
    ),
}


def render_email(template_key: str, context: dict) -> Optional[tuple[str, str, str]]:
    """Email template render -> (subject, body_text, body_html). Bos veya bilinmeyen
    template -> None."""
    tpl = EMAIL_TEMPLATES.get(template_key)
    if not tpl:
        return None
    subject, body_text, body_html = tpl
    safe_ctx = {**context}
    # Default
    safe_ctx.setdefault("portal_url", "https://tos.quayt.io/portal")
    try:
        return (
            subject.format(**safe_ctx),
            body_text.format(**safe_ctx),
            body_html.format(**safe_ctx),
        )
    except KeyError as e:
        # Eksik anahtar — sablon hatasi
        return None


def render_sms(template_key: str, context: dict) -> Optional[str]:
    """SMS template render. 160 karakter sinirli."""
    tpl = SMS_TEMPLATES.get(template_key)
    if not tpl:
        return None
    try:
        out = tpl.format(**context)
        return out[:160]  # SMS hard limit
    except KeyError:
        return None
