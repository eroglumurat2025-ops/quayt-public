"""
Quayt — Multi-language support (Faz 21.4)

Basit JSON-tabanli i18n. Production'da Babel/gettext'a gecilebilir.

Diller:
  tr — Turkce (default)
  en — Ingilizce
  ar — Arapca (Magrip pazari)
  ru — Rusca (Karadeniz pazari)
"""
from typing import Optional


# Cekirdek metinler — uygulamanin kritik UI'sinde gozukenler
TRANSLATIONS: dict[str, dict[str, str]] = {
    "tr": {
        "hello": "Merhaba",
        "login": "Giris",
        "logout": "Cikis",
        "dashboard": "Pano",
        "vessels": "Gemiler",
        "containers": "Konteynerler",
        "save": "Kaydet",
        "cancel": "Iptal",
        "delete": "Sil",
        "edit": "Duzenle",
        "search": "Ara",
        "loading": "Yukleniyor",
        "error_generic": "Bir hata olustu",
        "auth_required": "Giris gerekli",
        "permission_denied": "Yetki yok",
        "maintenance_mode": "Sistem bakimda",
        "update_available": "Guncelleme var",
    },
    "en": {
        "hello": "Hello",
        "login": "Login",
        "logout": "Logout",
        "dashboard": "Dashboard",
        "vessels": "Vessels",
        "containers": "Containers",
        "save": "Save",
        "cancel": "Cancel",
        "delete": "Delete",
        "edit": "Edit",
        "search": "Search",
        "loading": "Loading",
        "error_generic": "An error occurred",
        "auth_required": "Login required",
        "permission_denied": "Permission denied",
        "maintenance_mode": "System is under maintenance",
        "update_available": "Update available",
    },
    "ar": {
        "hello": "مرحبا",
        "login": "تسجيل الدخول",
        "logout": "تسجيل الخروج",
        "dashboard": "لوحة التحكم",
        "vessels": "السفن",
        "containers": "الحاويات",
        "save": "حفظ",
        "cancel": "إلغاء",
        "delete": "حذف",
        "edit": "تحرير",
        "search": "بحث",
        "loading": "جار التحميل",
        "error_generic": "حدث خطأ",
        "auth_required": "تسجيل الدخول مطلوب",
        "permission_denied": "غير مصرح",
        "maintenance_mode": "النظام تحت الصيانة",
        "update_available": "تحديث متاح",
    },
    "ru": {
        "hello": "Привет",
        "login": "Вход",
        "logout": "Выход",
        "dashboard": "Панель",
        "vessels": "Суда",
        "containers": "Контейнеры",
        "save": "Сохранить",
        "cancel": "Отмена",
        "delete": "Удалить",
        "edit": "Редактировать",
        "search": "Поиск",
        "loading": "Загрузка",
        "error_generic": "Произошла ошибка",
        "auth_required": "Требуется вход",
        "permission_denied": "Нет доступа",
        "maintenance_mode": "Система на обслуживании",
        "update_available": "Доступно обновление",
    },
}

DEFAULT_LANG = "tr"


def t(key: str, lang: Optional[str] = None) -> str:
    """Cevirilmis metni dondur. Bulunamazsa key kendisi doner."""
    lang = (lang or DEFAULT_LANG).lower()
    if lang not in TRANSLATIONS:
        lang = DEFAULT_LANG
    return TRANSLATIONS[lang].get(key, key)


def all_languages() -> list[dict]:
    """Mevcut dil listesi — UI dropdown icin."""
    return [
        {"code": "tr", "name": "Turkce", "rtl": False},
        {"code": "en", "name": "English", "rtl": False},
        {"code": "ar", "name": "Arabic", "rtl": True},
        {"code": "ru", "name": "Russian", "rtl": False},
    ]


def get_translations(lang: Optional[str] = None) -> dict[str, str]:
    """Tum cevirileri dondur (frontend yukleme icin)."""
    lang = (lang or DEFAULT_LANG).lower()
    if lang not in TRANSLATIONS:
        lang = DEFAULT_LANG
    return TRANSLATIONS[lang]
