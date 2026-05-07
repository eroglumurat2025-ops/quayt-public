"""
Quayt — Maintenance Mode (Faz 16)

Bakim modu sirasinda kullanici trafigi 503 + maintenance.html sayfasina
yonlendirilir. Health check'ler istisna (load balancer icin).

Dosya tabanli — multi-instance scale icin shared volume veya Redis flag'e
yukseltilir (Faz 22.9).

Kullanim:
    from app.services.maintenance import (
        is_maintenance_active, enable_maintenance, disable_maintenance,
        get_maintenance_info,
    )

    enable_maintenance(reason="Yeni surum yukleniyor", eta_seconds=30)
    # ... deploy ...
    disable_maintenance()
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


# Bakim mod dosyasinin yeri (env ile override edilebilir)
MAINTENANCE_FILE = os.environ.get(
    "QUAYT_MAINTENANCE_FILE",
    "/var/lib/quayt/MAINTENANCE",
)


def _ensure_dir():
    """Bakim mod dosyasinin parent klasoru var mi?"""
    p = Path(MAINTENANCE_FILE).parent
    try:
        p.mkdir(parents=True, exist_ok=True)
    except (PermissionError, OSError):
        pass


def is_maintenance_active() -> bool:
    """Bakim modu aktif mi? (dosya var mi?)"""
    return os.path.isfile(MAINTENANCE_FILE)


def enable_maintenance(
    reason: str = "Sistem guncellemesi yapiliyor",
    eta_seconds: int = 30,
    triggered_by: Optional[str] = None,
) -> dict:
    """Bakim modunu ac. Mevcut tum aktif istekler tamamlanip yeni istekler
    503 alacak.

    Args:
        reason: kullaniciya gosterilecek mesaj
        eta_seconds: tahmini sure (saniye) — UI countdown icin
        triggered_by: islemi baslatan kullanici (audit)

    Returns:
        {start, reason, eta_seconds, triggered_by}
    """
    _ensure_dir()
    info = {
        "start": datetime.now(timezone.utc).isoformat(),
        "reason": reason,
        "eta_seconds": eta_seconds,
        "triggered_by": triggered_by,
    }
    with open(MAINTENANCE_FILE, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    return info


def disable_maintenance() -> bool:
    """Bakim modunu kapat. Dosya silinir.

    Returns:
        True: dosya vardi ve silindi.
        False: zaten yoktu.
    """
    try:
        os.remove(MAINTENANCE_FILE)
        return True
    except FileNotFoundError:
        return False


def get_maintenance_info() -> Optional[dict]:
    """Bakim modu aktifse JSON metadata'sini dondur, degilse None."""
    if not is_maintenance_active():
        return None
    try:
        with open(MAINTENANCE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Hesaplanan kalan sure
        if "start" in data and "eta_seconds" in data:
            try:
                start = datetime.fromisoformat(data["start"])
                elapsed = (datetime.now(timezone.utc) - start).total_seconds()
                data["elapsed_seconds"] = round(elapsed, 1)
                data["remaining_seconds"] = max(
                    0, data["eta_seconds"] - elapsed
                )
            except Exception:
                pass
        return data
    except Exception:
        # Dosya bozuk ise yine de aktif gibi davran
        return {"start": None, "reason": "Bakim modu aktif", "eta_seconds": 0}


def is_path_excluded(path: str) -> bool:
    """Belirli endpoint'ler bakim modunda da erisilebilir kalir:
      - /health* — load balancer + monitoring
      - /static/* — bakim sayfasinin css/js'i
      - /login + /api/auth/* — admin'in bakimi kapatabilmesi icin login lazim
      - /api/admin/system-update/* — admin'in bakimi yonetebilmesi icin
      - /admin/system-update — admin UI sayfasi
    """
    if path.startswith("/health"):
        return True
    if path.startswith("/static/"):
        return True
    if path == "/login":
        return True
    if path.startswith("/api/auth/"):
        return True
    if path.startswith("/api/admin/system-update"):
        return True
    if path == "/admin/system-update":
        return True
    if path == "/maintenance":  # bakim sayfasinin kendisi
        return True
    if path == "/sw.js":  # service worker
        return True
    if path == "/favicon.ico":
        return True
    return False
