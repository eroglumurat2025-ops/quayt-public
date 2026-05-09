"""
Faz 21 — SaaS plan tier + i18n testleri.
"""
import pytest

from app.services.plan_tier import (
    PLAN_FEATURES, PLAN_PRICING, can_use, get_limit,
    get_tenant_plan, all_plans_info,
)
from app.services.i18n import t, all_languages, get_translations, DEFAULT_LANG


# ============ Plan tier ============


def test_all_plans_defined():
    assert "free" in PLAN_FEATURES
    assert "pro" in PLAN_FEATURES
    assert "enterprise" in PLAN_FEATURES


def test_plan_features_consistent():
    """Tum planlar ayni feature set'i tanimlamali."""
    free_keys = set(PLAN_FEATURES["free"].keys())
    pro_keys = set(PLAN_FEATURES["pro"].keys())
    ent_keys = set(PLAN_FEATURES["enterprise"].keys())
    assert free_keys == pro_keys == ent_keys


def test_pro_has_more_than_free():
    """Pro free'den fazlasini icermeli."""
    assert PLAN_FEATURES["pro"]["ai_predictions"] is True
    assert PLAN_FEATURES["free"]["ai_predictions"] is False
    assert PLAN_FEATURES["pro"]["max_users"] > PLAN_FEATURES["free"]["max_users"]


def test_enterprise_has_white_label():
    """Sadece enterprise white-label kullanabilir."""
    assert PLAN_FEATURES["enterprise"]["white_label"] is True
    assert PLAN_FEATURES["pro"]["white_label"] is False
    assert PLAN_FEATURES["free"]["white_label"] is False


def test_can_use_default_free(db):
    """Tenant_id=1 default 'free' plan."""
    # Test tenant 1 var olmasa bile fallback free
    result = can_use(db, tenant_id=999999, feature="ai_predictions")
    assert result is False  # free plan


def test_get_limit_unlimited():
    """Pro plan max_records -1 (unlimited)."""
    assert PLAN_FEATURES["pro"]["max_records"] == -1


def test_pricing_defined():
    assert "free" in PLAN_PRICING
    assert "pro" in PLAN_PRICING
    assert PLAN_PRICING["free"]["monthly_try"] == 0
    assert PLAN_PRICING["pro"]["monthly_try"] > 0


def test_all_plans_info_returns_complete():
    info = all_plans_info()
    for plan in ["free", "pro", "enterprise"]:
        assert plan in info
        assert "features" in info[plan]
        assert "pricing" in info[plan]


# ============ i18n ============


def test_t_default_language():
    """t() default Turkce — Faz 24: Babel/JSON tabanli yeni i18n."""
    # Yeni key formati: "common.save" -> "Kaydet"
    assert t("common.save", lang="tr") == "Kaydet"
    assert t("auth.login", lang="tr") == "Giriş"


def test_t_english():
    assert t("common.save", lang="en") == "Save"
    assert t("auth.login", lang="en") == "Login"


def test_t_unknown_key_returns_self():
    """Bilinmeyen key kendisini doner (Babel fallback)."""
    assert t("nonexistent_key_xyz") == "nonexistent_key_xyz"


def test_all_languages_list():
    """Faz 24: 4 dil (tr, en, fr, zh)."""
    langs = all_languages()
    codes = [l["code"] for l in langs]
    assert "tr" in codes
    assert "en" in codes
    assert "fr" in codes
    assert "zh" in codes
    # Hepsi LTR
    for l in langs:
        assert l["rtl"] is False


def test_get_translations_returns_dict():
    """JSON sozluk dosyasini okur."""
    tr_trans = get_translations("tr")
    en_trans = get_translations("en")
    # Yeni key formatlari
    assert "common.save" in tr_trans
    assert "common.save" in en_trans
    assert tr_trans["common.save"] != en_trans["common.save"]
    assert tr_trans["common.save"] == "Kaydet"
    assert en_trans["common.save"] == "Save"
