"""
Quayt - AI Config

Ortam değişkenleriyle AI adapter'leri yapılandırır.
Hiçbir API key yoksa tüm adapter'ler mock mode'da çalışır.
"""

import os


# ===== LLM (Anthropic Claude) =====
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5").strip()

# ===== AIS =====
AIS_PROVIDER = os.getenv("AIS_PROVIDER", "mock").strip()  # mock / aisstream / marinetraffic
AIS_API_KEY = os.getenv("AIS_API_KEY", "").strip()

# ===== OCR =====
OCR_PROVIDER = os.getenv("OCR_PROVIDER", "mock").strip()  # mock / tesseract / google_vision
OCR_LANG = os.getenv("OCR_LANG", "eng").strip()

# ===== Genel =====
AI_MOCK_DEFAULT = os.getenv("AI_MOCK_DEFAULT", "true").strip().lower() in ("true", "1", "yes")


def llm_status() -> dict:
    return {
        "provider": "anthropic" if ANTHROPIC_API_KEY else "mock",
        "model": ANTHROPIC_MODEL if ANTHROPIC_API_KEY else None,
        "ready": bool(ANTHROPIC_API_KEY),
    }


def ais_status() -> dict:
    return {
        "provider": AIS_PROVIDER,
        "ready": AIS_PROVIDER != "mock" and bool(AIS_API_KEY) or AIS_PROVIDER == "mock",
        "mock": AIS_PROVIDER == "mock",
    }


def ocr_status() -> dict:
    real_ready = False
    if OCR_PROVIDER == "tesseract":
        try:
            import pytesseract  # noqa: F401
            real_ready = True
        except ImportError:
            real_ready = False
    return {
        "provider": OCR_PROVIDER,
        "ready": real_ready or OCR_PROVIDER == "mock",
        "mock": OCR_PROVIDER == "mock",
        "lang": OCR_LANG,
    }
