"""
Quayt — i18n endpoints (Faz 24)

Frontend dil değiştirici için API:
  GET  /api/i18n/languages       — desteklenen diller (UI dropdown için)
  GET  /api/i18n/translations/{lang} — JSON ceviri sozlugu
  POST /api/i18n/set-lang        — cookie'ye dil yaz (1 yil)
"""
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response, Request
from pydantic import BaseModel

from app.services.i18n import all_languages, SUPPORTED_LANGS, DEFAULT_LANG


router = APIRouter(prefix="/api/i18n", tags=["i18n"])

I18N_DIR = Path(__file__).resolve().parent.parent / "static" / "i18n"


@router.get("/languages")
def list_languages():
    """UI dropdown icin dil listesi — bayrak, isim, hazir mi."""
    return all_languages()


@router.get("/translations/{lang}")
def get_translations(lang: str):
    """Bir dil icin JSON sozluk. UI baslangicta yukler."""
    if lang not in SUPPORTED_LANGS:
        raise HTTPException(404, f"Desteklenmeyen dil: {lang}")
    fp = I18N_DIR / f"{lang}.json"
    if not fp.exists():
        raise HTTPException(404, f"Sozluk dosyasi yok: {lang}.json")
    try:
        with open(fp, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise HTTPException(500, f"Sozluk okunamadi: {e}")


class SetLangPayload(BaseModel):
    lang: str


@router.post("/set-lang")
def set_lang(payload: SetLangPayload, response: Response):
    """Cookie'ye dil tercihini yaz (1 yıl).

    Frontend dropdown bu endpoint'i cağırır → cookie set → sayfa yenilenir.
    """
    if payload.lang not in SUPPORTED_LANGS:
        raise HTTPException(400, "Desteklenmeyen dil")
    response.set_cookie(
        key="quayt_lang",
        value=payload.lang,
        max_age=365 * 24 * 60 * 60,  # 1 yıl
        httponly=False,  # JS okuyabilsin (UI feedback için)
        samesite="lax",
        path="/",
    )
    return {"ok": True, "lang": payload.lang}
