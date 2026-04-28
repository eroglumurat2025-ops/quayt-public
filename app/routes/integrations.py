"""
Quayt - Integrations (Faz 2F)

3 entegrasyon:
  1. Baplie EDI (UN/EDIFACT) — konteyner stowage planı parse + generate
  2. Gümrük Adapter (BİLGE/GÜMSİS placeholder, mock mode)
  3. Vinç (CCS) Bridge placeholder

Her adapter mock + real mode pattern'inde tasarlandı; production'da
gerçek API/protokole bağlanır, geliştirmede mock yanıt üretir.
"""

import io
import random
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse, PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_admin, get_current_user
from app.database import get_db
from app.events import record_event
from app.models import Container, ContainerSlotAssignment, YardSlot, YardBlock


router = APIRouter(prefix="/api/integrations", tags=["integrations"])


# ============================================================
# 1. Baplie EDI (UN/EDIFACT)
# ============================================================
#
# Baplie format yapı taşları:
#   UNB+UNOA:1+sender+receiver+date+time+ref'   <- envelope
#   UNH+1+BAPLIE:D:95B:UN'                       <- message header
#   BGM+11+ref'                                  <- begin of message
#   DTM+...                                      <- date/time
#   LOC+147+0011001'                             <- konteyner pozisyonu (bay-row-tier)
#   EQD+CN+CCCU1234567+22G1+++4'                 <- equipment details
#   MEA+AAE+VGM+KGM:24000'                       <- agirlik
#   NAD+CF+...'                                  <- carrier
#   TDT+...'                                     <- transport
#   UNT+12+1'                                    <- message trailer
#   UNZ+1+ref'                                   <- envelope trailer
#
# Quayt minimal subset: LOC + EQD + MEA segmentlerini parse/üret.

class BaplieContainer(BaseModel):
    konteyner_no: str
    iso_kod: str
    pozisyon: str  # bay-row-tier (örn 0011002 = bay 001, row 10, tier 02)
    bay: int
    row: int
    tier: int
    agirlik_kg: Optional[float] = None
    operator: Optional[str] = None  # sender/operator code
    pol: Optional[str] = None
    pod: Optional[str] = None


class BaplieParseResult(BaseModel):
    versiyon: str
    sender: Optional[str]
    receiver: Optional[str]
    konteyner_sayisi: int
    konteynerler: list[BaplieContainer]
    notlar: list[str]


def _split_segments(content: str) -> list[str]:
    """
    Baplie segmentleri ' (apostrof) ile ayrılır. UNA segmenti varsa
    farklı separator olabilir ama biz basit case'i destekliyoruz.
    """
    # Whitespace temizle, UNA varsa atla
    content = content.replace("\r", "").replace("\n", "")
    if content.startswith("UNA"):
        content = content[9:]  # UNA bloğu 9 char
    # Apostrof ile böl, "?" escape karakteri (jeneralize basit)
    segments = []
    current = []
    i = 0
    while i < len(content):
        ch = content[i]
        if ch == "?" and i + 1 < len(content):
            current.append(content[i + 1])
            i += 2
            continue
        if ch == "'":
            seg = "".join(current).strip()
            if seg:
                segments.append(seg)
            current = []
        else:
            current.append(ch)
        i += 1
    if current:
        seg = "".join(current).strip()
        if seg:
            segments.append(seg)
    return segments


def _split_elements(seg: str, sep: str = "+") -> list[str]:
    return seg.split(sep)


def parse_baplie(content: str) -> BaplieParseResult:
    """Baplie EDIFACT içeriğini parse eder. Minimal subset."""
    segments = _split_segments(content)
    if not segments:
        raise ValueError("Bos icerik")

    versiyon = "BAPLIE"
    sender = None
    receiver = None
    notlar = []
    containers = []
    current = {}  # geçici: LOC -> EQD -> MEA için biriktir

    for seg in segments:
        elems = _split_elements(seg)
        tag = elems[0]

        if tag == "UNB" and len(elems) >= 3:
            # UNB+UNOA:1+sender+receiver+date+time+ref
            sender_part = elems[2].split(":")[0] if len(elems) > 2 else None
            receiver_part = elems[3].split(":")[0] if len(elems) > 3 else None
            sender = sender_part
            receiver = receiver_part

        elif tag == "UNH" and len(elems) >= 3:
            # UNH+1+BAPLIE:D:95B:UN -> versiyon
            ver_parts = elems[2].split(":")
            if len(ver_parts) >= 3:
                versiyon = f"{ver_parts[0]}:{ver_parts[1]}:{ver_parts[2]}"

        elif tag == "LOC" and len(elems) >= 3 and elems[1] == "147":
            # LOC+147+0011002 — yeni bir konteyner pozisyonu basliyor
            # Onceki current'i bitir
            if current.get("pozisyon"):
                containers.append(current)
            poz = elems[2]
            try:
                bay = int(poz[:3])
                row = int(poz[3:5])
                tier = int(poz[5:7])
            except (ValueError, IndexError):
                bay = row = tier = 0
                notlar.append(f"Pozisyon parse edilemedi: {poz}")
            current = {"pozisyon": poz, "bay": bay, "row": row, "tier": tier}

        elif tag == "EQD" and len(elems) >= 4 and current:
            # EQD+CN+CCCU1234567+22G1
            current["konteyner_no"] = elems[2]
            current["iso_kod"] = elems[3].split(":")[0] if elems[3] else ""

        elif tag == "MEA" and len(elems) >= 4 and current:
            # MEA+AAE+VGM+KGM:24000
            val = elems[3]
            parts = val.split(":")
            if len(parts) >= 2 and parts[0] == "KGM":
                try:
                    current["agirlik_kg"] = float(parts[1])
                except ValueError:
                    pass

        elif tag == "TDT" and len(elems) >= 6:
            # TDT+20+sefer+++operator
            if not current.get("operator") and len(elems) > 5:
                operator_part = elems[5].split(":")[0] if elems[5] else None
                current["operator"] = operator_part

        elif tag == "UNT":
            # mesaj sonu — son current'i ekle
            if current.get("pozisyon"):
                containers.append(current)
                current = {}

    # Akış sonunda kalan
    if current.get("pozisyon"):
        containers.append(current)

    return BaplieParseResult(
        versiyon=versiyon,
        sender=sender,
        receiver=receiver,
        konteyner_sayisi=len(containers),
        konteynerler=[
            BaplieContainer(
                konteyner_no=c.get("konteyner_no", ""),
                iso_kod=c.get("iso_kod", ""),
                pozisyon=c.get("pozisyon", ""),
                bay=c.get("bay", 0),
                row=c.get("row", 0),
                tier=c.get("tier", 0),
                agirlik_kg=c.get("agirlik_kg"),
                operator=c.get("operator"),
            )
            for c in containers if c.get("konteyner_no")
        ],
        notlar=notlar,
    )


def generate_baplie(
    containers: list[dict],
    *,
    sender: str = "QUAYT",
    receiver: str = "RECEIVER",
    msg_ref: str = None,
) -> str:
    """
    Yard'daki konteyner pozisyonlarından Baplie EDI üretir.
    container dict: {konteyner_no, iso_kod, bay, row, tier, agirlik_kg}
    """
    now = datetime.utcnow()
    if not msg_ref:
        msg_ref = f"QYT{now.strftime('%y%m%d%H%M')}"

    segs = []
    segs.append(f"UNB+UNOA:1+{sender}+{receiver}+{now.strftime('%y%m%d')}:{now.strftime('%H%M')}+{msg_ref}")
    segs.append(f"UNH+1+BAPLIE:D:95B:UN")
    segs.append(f"BGM+11+{msg_ref}+9")
    segs.append(f"DTM+137:{now.strftime('%Y%m%d%H%M')}:203")

    for c in containers:
        bay = int(c.get("bay", 0))
        row = int(c.get("row", 0))
        tier = int(c.get("tier", 0))
        poz = f"{bay:03d}{row:02d}{tier:02d}"
        segs.append(f"LOC+147+{poz}")
        konteyner_no = c.get("konteyner_no", "")
        iso = c.get("iso_kod") or "22G1"
        segs.append(f"EQD+CN+{konteyner_no}+{iso}+++4")
        if c.get("agirlik_kg"):
            segs.append(f"MEA+AAE+VGM+KGM:{int(c['agirlik_kg'])}")

    seg_count = len(segs) - 1  # UNB hariç
    segs.append(f"UNT+{seg_count}+1")
    segs.append(f"UNZ+1+{msg_ref}")

    return "'".join(segs) + "'"


# ============================================================
# Baplie endpoints
# ============================================================

@router.post("/baplie/parse")
async def baplie_parse(file: UploadFile = File(...)):
    """Baplie dosyası parse et — JSON yanıt."""
    content = (await file.read()).decode("utf-8", errors="replace")
    try:
        result = parse_baplie(content)
        return result.model_dump()
    except Exception as e:
        raise HTTPException(400, f"Parse hatasi: {str(e)}")


class BaplieImportRequest(BaseModel):
    icerik: str  # Baplie dosya icerigi (text)


@router.post("/baplie/import")
def baplie_import(
    payload: BaplieImportRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    """
    Baplie içeriğinden konteyner kayıt + yard ataması üret.
    Yard'daki bay-row-tier yi DEMO-A blok'a esler (basit demo).
    """
    try:
        result = parse_baplie(payload.icerik)
    except Exception as e:
        raise HTTPException(400, f"Parse hatasi: {str(e)}")

    olusturulan_kont = 0
    olusturulan_atama = 0
    notlar = list(result.notlar)

    block = db.query(YardBlock).filter(YardBlock.aktif == True).first()
    if not block:
        notlar.append("Yard blok yok — sadece konteyner sicili güncellendi.")

    for c in result.konteynerler:
        if not c.konteyner_no:
            continue
        existing = db.query(Container).filter(Container.konteyner_no == c.konteyner_no).first()
        if not existing:
            tip = c.iso_kod[:2] if len(c.iso_kod) >= 2 else "20"
            existing = Container(
                konteyner_no=c.konteyner_no,
                iso_kod=c.iso_kod or "22G1",
                tip=tip,
                sinif="gp",
                durum="dolu" if c.agirlik_kg and c.agirlik_kg > 5000 else "bos",
                rejim="ithal",
                net_agirlik_kg=c.agirlik_kg,
            )
            db.add(existing); db.flush()
            olusturulan_kont += 1

        if block:
            # Slot bul: bay -> sira, row -> kolon, tier -> yukseklik
            slot = db.query(YardSlot).filter(
                YardSlot.block_id == block.id,
                YardSlot.sira == max(1, c.bay % (block.max_sira or 1) or 1),
                YardSlot.kolon == max(1, c.row % (block.max_kolon or 1) or 1),
                YardSlot.kat == max(1, c.tier),
                YardSlot.aktif == True,
            ).first()
            if slot:
                # Slot bos mu?
                active = db.query(ContainerSlotAssignment).filter(
                    ContainerSlotAssignment.slot_id == slot.id,
                    ContainerSlotAssignment.gate_out_tarihi.is_(None),
                ).first()
                if not active:
                    db.add(ContainerSlotAssignment(
                        slot_id=slot.id,
                        container_id=existing.id,
                        gate_in_tarihi=datetime.utcnow(),
                        yerlestirme_kullanici=current_user.kullanici_adi,
                        aciklama=f"Baplie import: bay={c.bay} row={c.row} tier={c.tier}",
                    ))
                    olusturulan_atama += 1

    record_event(
        db, "edi.baplie_import",
        f"Baplie içe aktarıldı: {olusturulan_kont} konteyner, {olusturulan_atama} yard ataması",
        kullanici=current_user.kullanici_adi, seviye="success",
        detaylar={"versiyon": result.versiyon, "sender": result.sender,
                  "konteyner": olusturulan_kont, "atama": olusturulan_atama},
    )
    db.commit()

    return {
        "ok": True,
        "parse": result.model_dump(),
        "olusturulan_konteyner": olusturulan_kont,
        "olusturulan_atama": olusturulan_atama,
        "notlar": notlar,
    }


@router.get("/baplie/export")
def baplie_export(db: Session = Depends(get_db)):
    """Yard'daki aktif atamalardan Baplie EDI üret. Text/plain dön."""
    rows = (
        db.query(ContainerSlotAssignment, YardSlot, Container)
        .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
        .join(Container, ContainerSlotAssignment.container_id == Container.id)
        .filter(ContainerSlotAssignment.gate_out_tarihi.is_(None))
        .all()
    )
    containers = []
    for asg, slot, cont in rows:
        containers.append({
            "konteyner_no": cont.konteyner_no,
            "iso_kod": cont.iso_kod or "22G1",
            "bay": slot.sira,
            "row": slot.kolon,
            "tier": slot.kat,
            "agirlik_kg": cont.net_agirlik_kg,
        })

    edi = generate_baplie(containers, sender="QUAYT", receiver="EXTERN")
    filename = f"baplie_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.edi"

    return StreamingResponse(
        io.BytesIO(edi.encode("utf-8")),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/baplie/sample", response_class=PlainTextResponse)
def baplie_sample():
    """Test için örnek Baplie içeriği üret (kullanıcı verisi yoksa)."""
    sample_containers = [
        {"konteyner_no": "MAEU1234567", "iso_kod": "22G1", "bay": 1, "row": 1, "tier": 1, "agirlik_kg": 18500},
        {"konteyner_no": "MSCU2345678", "iso_kod": "42G1", "bay": 1, "row": 2, "tier": 1, "agirlik_kg": 24000},
        {"konteyner_no": "CMAU3456789", "iso_kod": "45G1", "bay": 2, "row": 1, "tier": 1, "agirlik_kg": 21000},
        {"konteyner_no": "HLXU4567890", "iso_kod": "22R1", "bay": 2, "row": 2, "tier": 1, "agirlik_kg": 19500},
        {"konteyner_no": "EVRU5678901", "iso_kod": "42G1", "bay": 3, "row": 1, "tier": 1, "agirlik_kg": 22500},
    ]
    return generate_baplie(sample_containers)


# ============================================================
# 2. Gümrük (Customs) Adapter — BİLGE/GÜMSİS placeholder
# ============================================================
#
# Türkiye'de gümrük entegrasyonu BİLGE (gümrük ofisi içi sistem) veya
# GÜMSİS dış interface ile yapılır. Quayt mock mode'da çalışıyor;
# production'da CustomsClient'i gerçek SOAP/REST API'ye bağlanır.

class CustomsInquireRequest(BaseModel):
    konteyner_no: str
    rejim: Optional[str] = None  # ithal/ihrac/transit


class CustomsInquireResponse(BaseModel):
    konteyner_no: str
    durum: str  # beklemede/tescil_edildi/cikis_izinli/red
    tescil_no: Optional[str]
    tescil_tarihi: Optional[str]
    gumruk_mudurlugu: Optional[str]
    aciklama: Optional[str]
    mock: bool


@router.post("/customs/inquire", response_model=CustomsInquireResponse)
def customs_inquire(
    payload: CustomsInquireRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Gümrük durumu sorgu (BİLGE/GÜMSİS). Mock mode rastgele yanıt üretir.
    Production'da CustomsClient gerçek API'ye gider.
    """
    # Mock yanıt
    rng = random.Random(payload.konteyner_no)
    durum = rng.choice(["beklemede", "tescil_edildi", "cikis_izinli", "tescil_edildi", "tescil_edildi"])
    tescil_no = None
    tescil_tarihi = None
    if durum != "beklemede":
        tescil_no = f"BLG{rng.randint(10000000, 99999999)}"
        tescil_tarihi = datetime.utcnow().strftime("%Y-%m-%d")

    record_event(
        db, "customs.inquire",
        f"Gümrük sorgu: {payload.konteyner_no} -> {durum}",
        kullanici=current_user.kullanici_adi, seviye="info",
        entity_tipi="container", detaylar={"konteyner_no": payload.konteyner_no, "durum": durum},
    )
    db.commit()

    return CustomsInquireResponse(
        konteyner_no=payload.konteyner_no,
        durum=durum,
        tescil_no=tescil_no,
        tescil_tarihi=tescil_tarihi,
        gumruk_mudurlugu="ALSANCAK Gümrük Müdürlüğü",
        aciklama=f"Mock yanıt — {durum}. Production'da BİLGE/GÜMSİS bağlanır.",
        mock=True,
    )


# ============================================================
# 3. Vinç (CCS) Bridge placeholder
# ============================================================
#
# Vinç kontrol sistemleri (Crane Control System, CCS) genelde TCP/IP
# protokolü veya WebSocket ile iletişim kurar. Quayt mock mode'da
# komutu kabul eder, gerçekleştiyse rastgele yanıt üretir.

class CraneCommand(BaseModel):
    vinc_kod: str  # RTG-1, RMG-2, vs
    komut: str  # pickup, drop, move
    konteyner_no: Optional[str] = None
    kaynak: Optional[str] = None  # bay-row-tier kaynak
    hedef: Optional[str] = None  # bay-row-tier hedef


class CraneCommandResponse(BaseModel):
    vinc_kod: str
    komut: str
    durum: str  # alindi/onaylandi/reddedildi
    is_no: Optional[str]
    aciklama: Optional[str]
    mock: bool


@router.post("/crane/command", response_model=CraneCommandResponse)
def crane_command(
    payload: CraneCommand,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Vinç komut gönder (mock). Production'da CCS bridge'e gider.
    """
    rng = random.Random()
    durum = rng.choice(["alindi", "alindi", "onaylandi", "reddedildi"])
    is_no = f"WO{datetime.utcnow().strftime('%Y%m%d%H%M%S')}{rng.randint(100,999)}"

    record_event(
        db, "crane.command",
        f"Vinç komut: {payload.vinc_kod} {payload.komut} -> {durum}",
        kullanici=current_user.kullanici_adi, seviye="info",
        detaylar={"vinc": payload.vinc_kod, "komut": payload.komut, "is_no": is_no},
    )
    db.commit()

    return CraneCommandResponse(
        vinc_kod=payload.vinc_kod,
        komut=payload.komut,
        durum=durum,
        is_no=is_no,
        aciklama=f"Mock yanıt — komut alındı. Production'da CCS bridge çalışır.",
        mock=True,
    )


# ============================================================
# Status / health
# ============================================================

@router.get("/status")
def integrations_status():
    """Tüm entegrasyon adapterlerinin sağlık durumu."""
    return {
        "baplie": {"durum": "aktif", "mod": "stdlib", "aciklama": "EDIFACT D95B subset"},
        "customs": {"durum": "mock", "mod": "stub", "aciklama": "BİLGE/GÜMSİS placeholder"},
        "crane": {"durum": "mock", "mod": "stub", "aciklama": "CCS bridge placeholder"},
    }
