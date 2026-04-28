"""
Quayt - LLM Co-Pilot (Anthropic Claude tool-calling)

Kullanıcı doğal dilde sorar:
  "Bugün kaç konteyner gate'den girdi?"
  "MAEU1234567 nerede?"
  "Geçen hafta tahsilat raporu çıkar"

LLM tool-calling ile Quayt'ın iç sorgu fonksiyonlarını çağırır.

Mode:
  - real: ANTHROPIC_API_KEY varsa Claude API
  - mock: yoksa kural tabanlı basit yanıt (deterministic)

Prompt caching: system prompt cache_control ile cache'lenir,
yoğun kullanımda %90'a kadar maliyet düşer.
"""

import json
from datetime import datetime, timedelta
from app.utils.dt import now_utc
from typing import Any, Optional

from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.ai.config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL
from app.models import (
    Container, Calculation, Payment, Invoice,
    YardBlock, YardSlot, ContainerSlotAssignment,
    GateEvent, BerthAllocation, ArrivalRequest,
    CfsRequest, ServiceRequest, EventLog, Customer,
)


# ============================================================
# Tool definitions — LLM bunları kullanarak Quayt'ı sorgular
# ============================================================

QUAYT_TOOLS = [
    {
        "name": "get_container_status",
        "description": "Bir konteynerin sicil ve yard durumunu getirir. "
                       "Konteyner numarası verildiğinde tip, sınıf, durum, "
                       "yard pozisyonu ve son hareketleri döndürür.",
        "input_schema": {
            "type": "object",
            "properties": {
                "konteyner_no": {"type": "string", "description": "ISO 6346 format konteyner no, örn MAEU1234567"},
            },
            "required": ["konteyner_no"],
        },
    },
    {
        "name": "get_yard_summary",
        "description": "Yard'ın güncel doluluk özetini döner: blok bazlı slot/dolu/boş sayıları.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_gate_summary",
        "description": "Belirtilen tarih aralığında gate-in/gate-out hareket sayılarını döner.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tarih_basla": {"type": "string", "description": "YYYY-MM-DD; verilmezse bugün"},
                "tarih_bitti": {"type": "string", "description": "YYYY-MM-DD; verilmezse bugün"},
            },
        },
    },
    {
        "name": "get_finance_summary",
        "description": "Tarih aralığında tahsilat ve tahakkuk toplamları.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tarih_basla": {"type": "string", "description": "YYYY-MM-DD; verilmezse son 7 gün"},
                "tarih_bitti": {"type": "string"},
            },
        },
    },
    {
        "name": "get_active_vessels",
        "description": "Aktif veya bekleyen yanaşmaları döndürür (gemi adı, pier, ETA, durum).",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "max kayıt", "default": 10},
            },
        },
    },
    {
        "name": "get_open_requests",
        "description": "Açık talep, GYT ve CFS sayılarını döner.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "search_customers",
        "description": "Müşteri arar (unvan içerir).",
        "input_schema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Arama metni"},
            },
            "required": ["q"],
        },
    },
    {
        "name": "list_recent_events",
        "description": "Son sistem olaylarını döndürür (audit/timeline).",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "max kayıt", "default": 10},
            },
        },
    },
]


SYSTEM_PROMPT = """Sen Quayt liman yönetim sisteminin AI asistanısın. Türk limanlarında
çalışan bir Terminal Operating System (TOS). Kullanıcı operatör, vezne, muhasebe,
veya admin rolünde olabilir.

Görevlerin:
- Kullanıcının sorularını anlayıp uygun tool'ları çağırarak yanıtla
- Türkçe, kısa ve net yanıt ver
- Sayıları formatla (binlik ayraç, USD para)
- Birden fazla tool çağırman gerekebilir
- Cevaba emin değilsen tahmin etme, "veriyi bulamadım" de
- Liman terminolojisini doğru kullan: GYT, CFS, BL, gate-in, ardiye, demuraj, vs

Sistem modülleri: Hesaplar, Vezne, Tahakkuk, Yard, Gate, Berth, Manifest, GYT, CFS,
Sıvı, Talepler, Puantor, Raporlar, Müşteriler, Hizmetler.

Asla kullanıcının yetkisi olmayan bir aksiyon önerme — sen sadece bilgi sağlarsın."""


# ============================================================
# Tool executors
# ============================================================

def tool_get_container_status(db: Session, konteyner_no: str) -> dict:
    c = db.query(Container).filter(Container.konteyner_no == konteyner_no.upper()).first()
    if not c:
        return {"bulundu": False, "mesaj": f"{konteyner_no} sicilde yok"}
    # Yard pozisyonu
    asg = db.query(ContainerSlotAssignment).filter(
        ContainerSlotAssignment.container_id == c.id,
        ContainerSlotAssignment.gate_out_tarihi.is_(None),
    ).first()
    yard_pos = None
    if asg:
        slot = db.query(YardSlot).filter(YardSlot.id == asg.slot_id).first()
        if slot:
            block = db.query(YardBlock).filter(YardBlock.id == slot.block_id).first()
            yard_pos = f"{block.kod if block else '?'} sıra={slot.sira} kolon={slot.kolon} kat={slot.kat}"
    return {
        "bulundu": True,
        "konteyner_no": c.konteyner_no,
        "tip": c.tip,
        "sinif": c.sinif,
        "durum": c.durum,
        "rejim": c.rejim,
        "net_agirlik_kg": c.net_agirlik_kg,
        "muhur_no": c.muhur_no,
        "yard_pozisyonu": yard_pos,
        "yard_da_mi": yard_pos is not None,
    }


def tool_get_yard_summary(db: Session) -> dict:
    blocks = db.query(YardBlock).filter(YardBlock.aktif == True).all()
    rows = []
    total_slot = 0
    total_dolu = 0
    for b in blocks:
        sc = db.query(YardSlot).filter(YardSlot.block_id == b.id, YardSlot.aktif == True).count()
        dc = (
            db.query(ContainerSlotAssignment)
            .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
            .filter(YardSlot.block_id == b.id)
            .filter(ContainerSlotAssignment.gate_out_tarihi.is_(None))
            .count()
        )
        rows.append({
            "blok": b.kod, "ad": b.ad, "tip": b.tip,
            "slot": sc, "dolu": dc, "doluluk_pct": round(dc * 100 / sc, 1) if sc else 0,
        })
        total_slot += sc
        total_dolu += dc
    return {
        "blok_sayisi": len(blocks),
        "toplam_slot": total_slot,
        "dolu": total_dolu,
        "doluluk_pct": round(total_dolu * 100 / total_slot, 1) if total_slot else 0,
        "bloklar": rows,
    }


def _date_range(p: dict, default_days: int = 0) -> tuple[datetime, datetime]:
    today = now_utc().date()
    basla = p.get("tarih_basla")
    bitti = p.get("tarih_bitti")
    try:
        b1 = datetime.fromisoformat(basla).date() if basla else today - timedelta(days=default_days)
    except Exception:
        b1 = today - timedelta(days=default_days)
    try:
        b2 = datetime.fromisoformat(bitti).date() if bitti else today
    except Exception:
        b2 = today
    return datetime.combine(b1, datetime.min.time()), datetime.combine(b2, datetime.max.time())


def tool_get_gate_summary(db: Session, **kwargs) -> dict:
    basla, bitti = _date_range(kwargs, default_days=0)
    in_count = db.query(GateEvent).filter(
        GateEvent.zaman >= basla, GateEvent.zaman <= bitti, GateEvent.tip == "gate_in",
    ).count()
    out_count = db.query(GateEvent).filter(
        GateEvent.zaman >= basla, GateEvent.zaman <= bitti, GateEvent.tip == "gate_out",
    ).count()
    return {
        "tarih_basla": basla.date().isoformat(),
        "tarih_bitti": bitti.date().isoformat(),
        "gate_in": in_count, "gate_out": out_count, "toplam": in_count + out_count,
    }


def tool_get_finance_summary(db: Session, **kwargs) -> dict:
    basla, bitti = _date_range(kwargs, default_days=7)
    tahsilat = db.query(func.coalesce(func.sum(Payment.tutar_usd), 0)).filter(
        Payment.tahsilat_tarihi >= basla, Payment.tahsilat_tarihi <= bitti,
        Payment.durum == "tahsil_edildi",
    ).scalar() or 0
    tahakkuk = db.query(func.coalesce(func.sum(Invoice.genel_toplam_usd), 0)).filter(
        Invoice.created_at >= basla, Invoice.created_at <= bitti,
    ).scalar() or 0
    pay_count = db.query(Payment).filter(
        Payment.tahsilat_tarihi >= basla, Payment.tahsilat_tarihi <= bitti,
    ).count()
    inv_count = db.query(Invoice).filter(
        Invoice.created_at >= basla, Invoice.created_at <= bitti,
    ).count()
    return {
        "tarih_basla": basla.date().isoformat(),
        "tarih_bitti": bitti.date().isoformat(),
        "tahsilat_usd": float(tahsilat), "tahsilat_sayisi": pay_count,
        "tahakkuk_usd": float(tahakkuk), "tahakkuk_sayisi": inv_count,
    }


def tool_get_active_vessels(db: Session, limit: int = 10) -> dict:
    rows = (
        db.query(BerthAllocation)
        .filter(BerthAllocation.durum.in_(["yanasti", "yanaşti", "planli"]))
        .order_by(BerthAllocation.eta.asc().nullslast())
        .limit(limit).all()
    )
    return {
        "sayi": len(rows),
        "yanasmalar": [
            {
                "gemi": ba.vessel_name,
                "imo": ba.imo,
                "durum": ba.durum,
                "eta": ba.eta.isoformat() if ba.eta else None,
                "etd": ba.etd.isoformat() if ba.etd else None,
            }
            for ba in rows
        ],
    }


def tool_get_open_requests(db: Session) -> dict:
    return {
        "acik_gyt": db.query(ArrivalRequest).filter(
            ArrivalRequest.durum.in_(["acik", "onaylandi", "operasyonda"])
        ).count(),
        "acik_cfs": db.query(CfsRequest).filter(
            CfsRequest.durum.in_(["acik", "onaylandi", "operasyonda"])
        ).count(),
        "acik_talep": db.query(ServiceRequest).filter(
            ServiceRequest.durum.in_(["yeni", "atandi", "islemde"])
        ).count(),
    }


def tool_search_customers(db: Session, q: str) -> dict:
    rows = db.query(Customer).filter(
        Customer.unvan.ilike(f"%{q}%"), Customer.aktif == True,
    ).limit(20).all()
    return {
        "sonuc_sayisi": len(rows),
        "musteriler": [{"id": c.id, "unvan": c.unvan} for c in rows],
    }


def tool_list_recent_events(db: Session, limit: int = 10) -> dict:
    rows = db.query(EventLog).order_by(desc(EventLog.zaman)).limit(limit).all()
    return {
        "olaylar": [
            {
                "zaman": e.zaman.isoformat(),
                "tip": e.tip,
                "mesaj": e.mesaj,
                "seviye": e.seviye,
                "kullanici": e.kullanici,
            }
            for e in rows
        ],
    }


TOOL_EXECUTORS = {
    "get_container_status": tool_get_container_status,
    "get_yard_summary": tool_get_yard_summary,
    "get_gate_summary": tool_get_gate_summary,
    "get_finance_summary": tool_get_finance_summary,
    "get_active_vessels": tool_get_active_vessels,
    "get_open_requests": tool_get_open_requests,
    "search_customers": tool_search_customers,
    "list_recent_events": tool_list_recent_events,
}


def execute_tool(db: Session, tool_name: str, tool_input: dict) -> dict:
    fn = TOOL_EXECUTORS.get(tool_name)
    if not fn:
        return {"error": f"Unknown tool: {tool_name}"}
    try:
        return fn(db, **tool_input)
    except Exception as e:
        return {"error": str(e)}


# ============================================================
# Co-Pilot — main entry
# ============================================================

def chat_with_copilot(
    db: Session,
    user_message: str,
    history: Optional[list[dict]] = None,
    *,
    max_iterations: int = 5,
) -> dict:
    """
    Kullanıcı mesajını alır, LLM'e gönderir, tool-calling döngüsü işletir,
    sonucu döner.

    Returns:
        {
          "yanit": "...",
          "tool_calls": [{tool, input, output}, ...],
          "history": [...],  # güncellenmiş konuşma
          "mock": True/False,
        }
    """
    history = history or []

    if not ANTHROPIC_API_KEY:
        # Mock mode — basit kural tabanlı yanıt
        return _mock_copilot(db, user_message, history)

    try:
        from anthropic import Anthropic
        client = Anthropic(api_key=ANTHROPIC_API_KEY)
    except Exception as e:
        return _mock_copilot(db, user_message, history,
                             ek_not=f"Anthropic SDK hatasi: {e}")

    messages = list(history)
    messages.append({"role": "user", "content": user_message})

    tool_log = []
    final_text = None

    for iteration in range(max_iterations):
        try:
            response = client.messages.create(
                model=ANTHROPIC_MODEL,
                max_tokens=2048,
                system=[
                    {
                        "type": "text",
                        "text": SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=QUAYT_TOOLS,
                messages=messages,
            )
        except Exception as e:
            return {
                "yanit": f"LLM hatasi: {e}",
                "tool_calls": tool_log,
                "history": history,
                "mock": False,
                "error": str(e),
            }

        # Asistan yanıtını history'e ekle
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            # Final yanıt — text bloklarını birleştir
            text_parts = [b.text for b in response.content if b.type == "text"]
            final_text = "\n".join(text_parts).strip()
            break

        if response.stop_reason == "tool_use":
            # Tool çağrılarını işle
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    out = execute_tool(db, block.name, block.input)
                    tool_log.append({
                        "tool": block.name,
                        "input": block.input,
                        "output": out,
                    })
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(out, ensure_ascii=False, default=str),
                    })
            messages.append({"role": "user", "content": tool_results})
            # Loop'a devam et — LLM tool sonucuyla final yanıt üretsin
            continue

        # Beklenmedik stop reason
        text_parts = [b.text for b in response.content if b.type == "text"]
        final_text = "\n".join(text_parts).strip() or f"(stop_reason={response.stop_reason})"
        break

    if final_text is None:
        final_text = "Maksimum tool çağrı sayısı aşıldı. Lütfen daha spesifik bir soru sorun."

    return {
        "yanit": final_text,
        "tool_calls": tool_log,
        "history": messages,
        "mock": False,
    }


def _mock_copilot(db: Session, user_message: str, history: list, *, ek_not: str = "") -> dict:
    """Anthropic API key yoksa basit kural tabanlı yanıt."""
    msg = user_message.lower()
    yanit_parts = []
    tool_log = []

    # Konteyner sorgu pattern
    import re
    kont_match = re.search(r"\b([A-Z]{4}\d{7})\b", user_message.upper())
    if kont_match:
        kn = kont_match.group(1)
        out = tool_get_container_status(db, kn)
        tool_log.append({"tool": "get_container_status", "input": {"konteyner_no": kn}, "output": out})
        if out["bulundu"]:
            yard_str = out.get("yard_pozisyonu") or "yard'da değil"
            yanit_parts.append(
                f"Konteyner {kn}: {out['tip']} {out['sinif']} {out['durum']}, "
                f"yard pozisyonu: {yard_str}"
            )
        else:
            yanit_parts.append(f"Konteyner {kn} sicilde bulunamadı.")

    # Yard durum
    if any(k in msg for k in ["yard", "saha", "doluluk", "blok"]):
        out = tool_get_yard_summary(db)
        tool_log.append({"tool": "get_yard_summary", "input": {}, "output": out})
        yanit_parts.append(
            f"Yard: {out['blok_sayisi']} blok, {out['dolu']}/{out['toplam_slot']} slot dolu "
            f"(%{out['doluluk_pct']})."
        )

    # Gate
    if any(k in msg for k in ["gate", "kapı", "kapi", "giris", "cikis"]):
        out = tool_get_gate_summary(db)
        tool_log.append({"tool": "get_gate_summary", "input": {}, "output": out})
        yanit_parts.append(
            f"Bugün gate: {out['gate_in']} giriş, {out['gate_out']} çıkış (toplam {out['toplam']})."
        )

    # Finans
    if any(k in msg for k in ["tahsil", "ciro", "kasa", "tahakkuk", "fatura", "para"]):
        out = tool_get_finance_summary(db)
        tool_log.append({"tool": "get_finance_summary", "input": {}, "output": out})
        yanit_parts.append(
            f"Son 7 gün: ${out['tahsilat_usd']:.0f} tahsilat ({out['tahsilat_sayisi']} fiş), "
            f"${out['tahakkuk_usd']:.0f} tahakkuk ({out['tahakkuk_sayisi']} adet)."
        )

    # Yanaşma
    if any(k in msg for k in ["gemi", "yanaşma", "yanasma", "berth", "rıhtım", "rihtim"]):
        out = tool_get_active_vessels(db, limit=5)
        tool_log.append({"tool": "get_active_vessels", "input": {}, "output": out})
        if out["sayi"] > 0:
            tek = "; ".join(v["gemi"] + " (" + v["durum"] + ")" for v in out["yanasmalar"][:5])
            yanit_parts.append(f"Aktif/bekleyen yanaşmalar ({out['sayi']}): {tek}")
        else:
            yanit_parts.append("Şu an aktif veya bekleyen yanaşma yok.")

    # Talep
    if any(k in msg for k in ["talep", "gyt", "cfs"]):
        out = tool_get_open_requests(db)
        tool_log.append({"tool": "get_open_requests", "input": {}, "output": out})
        yanit_parts.append(
            f"Açık: {out['acik_gyt']} GYT, {out['acik_cfs']} CFS, {out['acik_talep']} servis talebi."
        )

    if not yanit_parts:
        yanit_parts.append(
            "Anthropic API key yapılandırılmadı (ANTHROPIC_API_KEY env). "
            "Mock mode: basit anahtar kelimelerle yanıt veriyorum. "
            "Deneyin: 'yard durumu', 'gate bugün', 'tahsilat', 'aktif gemiler', "
            "'açık talepler' veya bir konteyner numarası."
        )

    if ek_not:
        yanit_parts.append(f"\n_({ek_not})_")

    return {
        "yanit": "\n\n".join(yanit_parts),
        "tool_calls": tool_log,
        "history": history + [
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": "\n\n".join(yanit_parts)},
        ],
        "mock": True,
    }
