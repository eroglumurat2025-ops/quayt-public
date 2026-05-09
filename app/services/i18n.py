"""
Quayt — Multi-language support (Faz 21.4 + 24)

Babel/gettext tabanli profesyonel i18n.

Diller (4):
  tr — Turkce (default, kaynak dil)
  en — English (pazartesi demo icin tam ceviri)
  fr — Francais (altyapi hazir, ceviri sonra)
  zh — 中文 / Simplified Chinese (altyapi hazir, ceviri sonra)

Klasor yapisi:
  app/locale/<lang>/LC_MESSAGES/messages.po (kaynak metin + ceviri)
  app/locale/<lang>/LC_MESSAGES/messages.mo (compiled — derlenir)

Komutlar:
  pybabel extract -F babel.cfg -o app/locale/messages.pot .
  pybabel init    -i app/locale/messages.pot -d app/locale -l en
  pybabel update  -i app/locale/messages.pot -d app/locale
  pybabel compile -d app/locale

Kullanim:
  Python:    from app.services.i18n import t; t("Kaydet", lang="en")
  Jinja2:    {{ _("Kaydet") }}     # otomatik current lang
  Cookie:    quayt_lang=en (1 yil)

Aktif diller (UI dropdown'da gosterilir):
  Sadece 'tr' ve 'en' aktif (kullaniciya secim olarak sunulur).
  'fr' ve 'zh' altyapida hazir ama henuz cevrilmedi — UI'da "(coming soon)".
"""
from __future__ import annotations

import gettext as gettext_module
import os
from contextvars import ContextVar
from pathlib import Path
from typing import Optional


# Locale dosyalarinin oldugu dizin (app/locale/)
LOCALE_DIR = Path(__file__).resolve().parent.parent / "locale"

DEFAULT_LANG = "tr"
SUPPORTED_LANGS = ("tr", "en", "fr", "zh")
# UI'da kullaniciya secim olarak gosterilen diller (ceviri tamamlanmis):
ACTIVE_LANGS = ("tr", "en")
# Hazir olmayan diller — dropdown'da gozukur ama "(yakinda)" tag'i ile:
COMING_SOON_LANGS = ("fr", "zh")

# Aktif dil — middleware her request basinda set eder, t() / _() bunu kullanir
_current_lang: ContextVar[str] = ContextVar("_current_lang", default=DEFAULT_LANG)

# Translation cache — uygulama ayaga kalkarken yuklenir, runtime'da kullanilir
_translations_cache: dict[str, gettext_module.NullTranslations] = {}


def _load_translation(lang: str) -> gettext_module.NullTranslations:
    """Bir dil icin .mo dosyasini yukle (cache'li)."""
    if lang in _translations_cache:
        return _translations_cache[lang]

    if lang == DEFAULT_LANG:
        # tr kaynak dil — .mo gerekmez, identity translation
        trans = gettext_module.NullTranslations()
    else:
        try:
            trans = gettext_module.translation(
                domain="messages",
                localedir=str(LOCALE_DIR),
                languages=[lang],
                fallback=True,
            )
        except Exception:
            trans = gettext_module.NullTranslations()

    _translations_cache[lang] = trans
    return trans


def get_current_lang() -> str:
    """Aktif dil — middleware ContextVar'a koymus olur."""
    return _current_lang.get()


def set_current_lang(lang: str) -> None:
    """Bir request boyunca aktif dili degistir."""
    if lang in SUPPORTED_LANGS:
        _current_lang.set(lang)
    else:
        _current_lang.set(DEFAULT_LANG)


def t(message: str, lang: Optional[str] = None, **kwargs) -> str:
    """
    Cevirilmis metni dondur. lang verilmezse current_lang.

    Kullanim:
        t("common.save")                  # current_lang
        t("common.save", lang="en")       # zorla EN
        t("hub.greeting", ad="Murat")     # {placeholder} format

    NOT: Faz 24'te JSON sozluk tabanli (frontend ile ortak).
    Babel/gettext .mo dosyasi olmadiginda fallback olarak JSON'dan okur.
    """
    actual_lang = lang or get_current_lang()

    # 1. Once Babel/gettext (compiled .mo varsa, hizli)
    trans = _load_translation(actual_lang)
    translated = trans.gettext(message)

    # 2. Eger .mo yoksa veya key yoksa, JSON sozlukten oku
    if translated == message:  # Babel hit etmedi
        json_dict = _get_json_dict(actual_lang)
        if message in json_dict:
            translated = json_dict[message]
        else:
            # Default lang fallback
            if actual_lang != DEFAULT_LANG:
                json_default = _get_json_dict(DEFAULT_LANG)
                if message in json_default:
                    translated = json_default[message]

    if kwargs:
        try:
            return translated.format(**kwargs)
        except (KeyError, ValueError):
            return translated
    return translated


# JSON sozluk cache (lazy)
_json_dict_cache: dict[str, dict[str, str]] = {}


def _get_json_dict(lang: str) -> dict[str, str]:
    """JSON sozlukten ceviriyi cek (cache'li). _meta key'i kaldirilir."""
    if lang in _json_dict_cache:
        return _json_dict_cache[lang]
    import json as _json
    fp = Path(__file__).resolve().parent.parent / "static" / "i18n" / f"{lang}.json"
    try:
        with open(fp, "r", encoding="utf-8") as f:
            data = _json.load(f)
        # _meta key'i kaldir
        clean = {k: v for k, v in data.items() if k != "_meta" and isinstance(v, str)}
        _json_dict_cache[lang] = clean
        return clean
    except (OSError, _json.JSONDecodeError):
        _json_dict_cache[lang] = {}
        return {}


# Jinja2 i18n extension icin alias
gettext = t


def ngettext(singular: str, plural: str, n: int, lang: Optional[str] = None) -> str:
    """Cogul forma destekli ceviri.

    Kullanim:
        ngettext("{n} mesaj", "{n} mesaj", count).format(n=count)
    """
    actual_lang = lang or get_current_lang()
    trans = _load_translation(actual_lang)
    return trans.ngettext(singular, plural, n)


def all_languages() -> list[dict]:
    """Mevcut dil listesi — UI dropdown icin.

    "active" alani: kullaniciya gosterilecek (cevirisi tamamlandi mi).
    "ready" alani: secilebilir mi.
    """
    return [
        {
            "code": "tr",
            "name": "Türkçe",
            "name_en": "Turkish",
            "flag": "🇹🇷",
            "rtl": False,
            "active": True,
            "ready": True,
        },
        {
            "code": "en",
            "name": "English",
            "name_en": "English",
            "flag": "🇬🇧",
            "rtl": False,
            "active": True,
            "ready": True,
        },
        {
            "code": "fr",
            "name": "Français",
            "name_en": "French",
            "flag": "🇫🇷",
            "rtl": False,
            "active": False,
            "ready": False,
        },
        {
            "code": "zh",
            "name": "中文",
            "name_en": "Chinese (Simplified)",
            "flag": "🇨🇳",
            "rtl": False,
            "active": False,
            "ready": False,
        },
    ]


def is_rtl(lang: Optional[str] = None) -> bool:
    """RTL dil mi (saga-sola yazim)? Mevcut dillerimiz LTR."""
    actual_lang = lang or get_current_lang()
    rtl_langs = {"ar", "he", "fa", "ur"}
    return actual_lang in rtl_langs


def get_translations(lang: Optional[str] = None) -> dict[str, str]:
    """
    Backward compat — eski i18n API'sinden cagiriliyor (saas_admin).

    JSON sozluk dosyasini oku ve dict olarak don. _meta key'i kaldirilir.
    """
    import json as _json
    actual_lang = lang or get_current_lang()
    if actual_lang not in SUPPORTED_LANGS:
        actual_lang = DEFAULT_LANG
    fp = Path(__file__).resolve().parent.parent / "static" / "i18n" / f"{actual_lang}.json"
    try:
        with open(fp, "r", encoding="utf-8") as f:
            data = _json.load(f)
        if "_meta" in data:
            data = {k: v for k, v in data.items() if k != "_meta"}
        return data
    except (OSError, _json.JSONDecodeError):
        return {}


def detect_lang_from_request(request) -> str:
    """Request'ten dil tespit et:
    1. Query param ?lang=en
    2. Cookie quayt_lang=en
    3. Accept-Language header
    4. Default tr
    """
    # 1. Query param
    qp = request.query_params.get("lang")
    if qp and qp in SUPPORTED_LANGS:
        return qp

    # 2. Cookie
    cookie_lang = request.cookies.get("quayt_lang")
    if cookie_lang and cookie_lang in SUPPORTED_LANGS:
        return cookie_lang

    # 3. Accept-Language header
    accept = request.headers.get("Accept-Language", "")
    if accept:
        # "en-US,en;q=0.9,tr;q=0.8" -> ["en-US", "en", "tr"]
        for part in accept.split(","):
            code = part.split(";")[0].strip().lower()
            base = code.split("-")[0]  # "en-US" -> "en"
            if base in SUPPORTED_LANGS:
                # FR/ZH henuz hazir degil ama tespit edersek altyapi hazir
                return base

    # 4. Default
    return DEFAULT_LANG


# Module load — preload tum dilleri (4 kucuk .mo dosyasi, sorun degil)
def _preload():
    """Uygulama ayaga kalkarken cevirileri preload et."""
    for lang in SUPPORTED_LANGS:
        _load_translation(lang)


# Lazy preload — ilk t() cagrisinda yuklenir, ama startup'ta da onerilir
