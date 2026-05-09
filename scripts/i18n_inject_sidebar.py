"""
Sidebar sb-label span'larina otomatik data-i18n attribute'u ekle.
data-key="/cfs" → data-i18n="module.cfs"

Tek seferlik script — base.html'i guncel ler.
"""
import re
from pathlib import Path


# Path → i18n key map (TR labels → key)
PATH_TO_KEY = {
    "/cfs": "module.cfs",
    "/work-orders": "module.work_orders",
    "/el-terminali": "module.el_terminali",
    "/el-terminali-v2": "module.el_terminali_v2",
    "/vardiya-yonetimi": "module.shift_mgmt",
    "/gate": "module.gate",
    "/demir-yolu": "module.rail_gate",
    "/tartim": "module.weighing",
    "/yard": "module.yard",
    "/depolar": "module.warehouses",
    "/containers": "module.containers",
    "/vessel-calls": "module.vessel_calls",
    "/manifests": "module.manifests",
    "/arrival": "module.arrival",
    "/berth": "module.berth",
    "/equipment": "module.equipment",
    "/liquid": "module.liquid",
    "/vessels": "module.vessels",
    "/services": "module.services",
    "/customers": "module.customers",
    "/vezne": "module.cashier",
    "/calculations": "module.calculations",
    "/tarife/acente-fatura": "module.agency_invoice",
    "/cari": "module.cari",
    "/raporlar": "module.reports_summary",
    "/konteyner-sorgu": "module.container_query",
    "/reports": "module.reports_old",
    "/raporlar/sektor": "module.sector_reports",
    "/integrations": "module.integrations",
    "/admin/outbox": "module.outbox",
    "/ai": "module.ai_assistant",
    "/ai-dashboard": "module.ai_dashboard",
    "/admin/saas": "module.saas_admin",
    "/admin/compliance": "module.compliance",
    "/admin/system-update": "module.system_update",
    "/admin/anonim-aktivite": "module.anonymous_audit",
    "/portal": "module.customer_portal",
}


def inject(html: str) -> str:
    # Pattern: <a href="..." class="sb-link" data-key="X" data-label="Y">
    #          ...<span class="sb-label">TEXT</span>...
    # Span'a data-i18n="<key>" ekle
    pattern = re.compile(
        r'(<a[^>]+data-key="([^"]+)"[^>]*>.*?<span class="sb-label")([^>]*)(>)',
        re.DOTALL,
    )

    def repl(m):
        a_part = m.group(1)
        path = m.group(2)
        existing_attrs = m.group(3)
        closing = m.group(4)
        # Eger zaten data-i18n varsa atla
        if "data-i18n=" in existing_attrs:
            return m.group(0)
        key = PATH_TO_KEY.get(path)
        if not key:
            return m.group(0)
        return f'{a_part}{existing_attrs} data-i18n="{key}"{closing}'

    return pattern.sub(repl, html)


def main():
    fp = Path(__file__).resolve().parent.parent / "app" / "templates" / "base.html"
    content = fp.read_text(encoding="utf-8")
    new_content = inject(content)
    if content != new_content:
        fp.write_text(new_content, encoding="utf-8")
        # Count changes
        before = content.count("data-i18n=")
        after = new_content.count("data-i18n=")
        print(f"OK — data-i18n attribute eklendi. {before} -> {after}")
    else:
        print("Degisiklik yok (zaten guncel veya pattern eslemedi)")


if __name__ == "__main__":
    main()
