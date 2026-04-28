"""
Quayt - OCR Adapter (Faz 3)

Görsel tanıma:
  - Konteyner numarası (ISO 6346 format CCCU1234567)
  - Tır plaka (Türk: 34 ABC 123)
  - Mühür no (alfanümerik)

Provider:
  - mock: deterministic random (görüntü hash bazlı)
  - tesseract: pytesseract (lokal binary gerekir)
  - google_vision: Google Cloud Vision API (production)

Production setup:
  OCR_PROVIDER=tesseract
  + Dockerfile'a tesseract-ocr binary
"""

import hashlib
import io
import random
import re
from typing import Optional

from app.ai.config import OCR_PROVIDER, OCR_LANG


# ISO 6346 konteyner numarası: 4 owner code (uppercase) + 6 digit serial + 1 check digit
CONTAINER_REGEX = re.compile(r"\b([A-Z]{4})\s*(\d{6})\s*(\d)\b")
PLATE_REGEX = re.compile(r"\b(0[1-9]|[1-7][0-9]|8[01])\s*([A-Z]{1,3})\s*(\d{2,4})\b")


def _hash_image_bytes(data: bytes) -> int:
    """Görsel byte'larından deterministik seed."""
    h = hashlib.md5(data).hexdigest()
    return int(h[:8], 16)


def _mock_container_no(seed: int) -> str:
    rng = random.Random(seed)
    owners = ["MAEU", "MSCU", "CMAU", "HLXU", "EVRU", "TGHU", "TEMU"]
    owner = rng.choice(owners)
    serial = rng.randint(100000, 999999)
    check = rng.randint(0, 9)
    return f"{owner}{serial}{check}"


def _mock_plate(seed: int) -> str:
    rng = random.Random(seed)
    cities = ["34", "06", "35", "16", "07"]
    letters = "ABCDEFGHJKLMNPRSTUVYZ"
    return f"{rng.choice(cities)} {rng.choice(letters)}{rng.choice(letters)} {rng.randint(100, 999)}"


def _mock_seal(seed: int) -> str:
    rng = random.Random(seed)
    prefix = rng.choice(["SL", "TR", "MX", "CN"])
    return f"{prefix}{rng.randint(100000, 999999)}"


def _tesseract_ocr(image_bytes: bytes, lang: str = "eng") -> str:
    """Pytesseract ile metin çıkar."""
    import pytesseract
    from PIL import Image
    img = Image.open(io.BytesIO(image_bytes))
    return pytesseract.image_to_string(img, lang=lang)


def read_container(image_bytes: bytes) -> dict:
    """
    Görselden konteyner numarası çıkar.
    Returns: {konteyner_no, confidence, raw_text, mock}
    """
    if OCR_PROVIDER == "tesseract":
        try:
            raw = _tesseract_ocr(image_bytes, OCR_LANG)
            m = CONTAINER_REGEX.search(raw.upper())
            if m:
                kn = f"{m.group(1)}{m.group(2)}{m.group(3)}"
                return {"konteyner_no": kn, "confidence": 0.85,
                        "raw_text": raw[:200], "mock": False}
            return {"konteyner_no": None, "confidence": 0.0,
                    "raw_text": raw[:200], "mock": False,
                    "hata": "Konteyner pattern bulunamadi"}
        except ImportError:
            pass  # Mock fallback
        except Exception as e:
            return {"konteyner_no": None, "hata": str(e), "mock": False}

    # Mock
    seed = _hash_image_bytes(image_bytes) if image_bytes else 0
    return {
        "konteyner_no": _mock_container_no(seed),
        "confidence": 0.95,
        "raw_text": "[mock OCR — görsel byte hash bazlı deterministik yanıt]",
        "mock": True,
    }


def read_plate(image_bytes: bytes) -> dict:
    if OCR_PROVIDER == "tesseract":
        try:
            raw = _tesseract_ocr(image_bytes, OCR_LANG)
            m = PLATE_REGEX.search(raw.upper())
            if m:
                plate = f"{m.group(1)} {m.group(2)} {m.group(3)}"
                return {"plaka": plate, "confidence": 0.80, "raw_text": raw[:200], "mock": False}
            return {"plaka": None, "confidence": 0.0,
                    "raw_text": raw[:200], "mock": False,
                    "hata": "Plaka pattern bulunamadi"}
        except (ImportError, Exception):
            pass

    seed = _hash_image_bytes(image_bytes) if image_bytes else 0
    return {
        "plaka": _mock_plate(seed),
        "confidence": 0.92,
        "raw_text": "[mock OCR]",
        "mock": True,
    }


def read_seal(image_bytes: bytes) -> dict:
    if OCR_PROVIDER == "tesseract":
        try:
            raw = _tesseract_ocr(image_bytes, OCR_LANG)
            # Mühür: 6+ alfanümerik
            m = re.search(r"\b([A-Z]{2,4}\d{4,8})\b", raw.upper())
            if m:
                return {"muhur_no": m.group(1), "confidence": 0.75,
                        "raw_text": raw[:200], "mock": False}
        except Exception:
            pass

    seed = _hash_image_bytes(image_bytes) if image_bytes else 0
    return {
        "muhur_no": _mock_seal(seed),
        "confidence": 0.88,
        "raw_text": "[mock OCR]",
        "mock": True,
    }
