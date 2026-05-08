"""
Quayt — Kontrollu Deploy Sistemi (Faz 16)

Akis:
  1. CI: test gecince production'a SSH ile bagli, sadece "stage" calistirir:
     - git fetch (yeni commit'leri al ama checkout YAPMA)
     - docker build -t quayt:next .
     - UPDATE_PENDING.json yazilir (yeni commit info)
     ! docker compose up -d ÇALIŞTIRILMAZ — eski versiyon devam eder.
  2. Admin login olur, header'da bildirim gorur.
  3. /admin/system-update sayfasinda detay + "Simdi uygula" butonu.
  4. Apply: backend apply-update.sh tetikler (background):
     - maintenance acilir
     - git checkout / docker compose up -d (yeni image)
     - alembic upgrade
     - health check
     - maintenance kapanir
     - UPDATE_PENDING.json silinir
  5. Kullanici 5-10 sn bakim ekrani gorur, sistem yeniden acilir.

Endpoints (admin only):
  GET  /api/admin/system-update              -> bekleyen guncelleme info
  POST /api/admin/system-update/apply        -> apply tetikle (background)
  GET  /api/admin/system-update/status       -> apply progresi
  GET  /api/admin/system-update/maintenance-status  -> public, bakim aktif mi
  POST /api/admin/system-update/maintenance-on   -> manuel bakim ac
  POST /api/admin/system-update/maintenance-off  -> manuel bakim kapa
"""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.auth import require_admin
from app.models import User
from app.services.maintenance import (
    is_maintenance_active, enable_maintenance, disable_maintenance,
    get_maintenance_info,
)


router = APIRouter(prefix="/api/admin/system-update", tags=["system-update"])


# Pending update dosyasinin yeri
PENDING_UPDATE_FILE = os.environ.get(
    "QUAYT_PENDING_UPDATE_FILE",
    "/var/lib/quayt/UPDATE_PENDING.json",
)
APPLY_STATUS_FILE = os.environ.get(
    "QUAYT_APPLY_STATUS_FILE",
    "/var/lib/quayt/APPLY_STATUS.json",
)
# Faz 16 — Apply trigger dosyasi
# Backend script'i direkt calistiramaz (container icinde docker compose yok).
# Trigger dosyasi yazar; host'taki apply-watcher.sh (cron) bunu izleyip
# apply-update.sh'i host tarafinda calistirir.
APPLY_TRIGGER_FILE = os.environ.get(
    "QUAYT_APPLY_TRIGGER_FILE",
    "/var/lib/quayt/APPLY_TRIGGER",
)


def _read_pending() -> Optional[dict]:
    """UPDATE_PENDING.json okunabilir mi?"""
    try:
        with open(PENDING_UPDATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _read_apply_status() -> Optional[dict]:
    try:
        with open(APPLY_STATUS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write_apply_status(status: str, message: str = "", **extra) -> None:
    """Apply progresi durumunu yaz (UI polling icin)."""
    Path(APPLY_STATUS_FILE).parent.mkdir(parents=True, exist_ok=True)
    data = {
        "status": status,  # idle / starting / applying / migrating / success / failed
        "message": message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **extra,
    }
    with open(APPLY_STATUS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ============ Public-ish (auth gerekli ama admin disinda kullanilir) ============


@router.get("/maintenance-status")
def maintenance_status_public():
    """Public (auth gerekmez, public_paths'te) — bakim modu aktif mi?

    Maintenance.html sayfasinin polling icin kullandigi endpoint.
    Bakim modu kalkinca redirect sinyali verir.
    """
    info = get_maintenance_info()
    return {
        "active": is_maintenance_active(),
        "info": info,
    }


# ============ Admin-only ============


@router.get("")
def get_pending_update(current_user: User = Depends(require_admin)):
    """Bekleyen guncelleme bilgisi.

    Returns:
        {
          "available": bool,
          "pending": {commit_sha, commit_message, commit_author,
                      commit_date, files_changed, has_migration},
          "current_commit": "...",
          "applying": bool (su an apply calisiyor mu),
        }
    """
    pending = _read_pending()
    apply_status = _read_apply_status() or {}
    applying = apply_status.get("status") in ("starting", "applying", "migrating")
    return {
        "available": pending is not None,
        "pending": pending,
        "applying": applying,
        "current_commit": _get_current_commit(),
    }


@router.get("/status")
def get_apply_status(current_user: User = Depends(require_admin)):
    """Apply progress durumu (UI polling icin)."""
    return _read_apply_status() or {"status": "idle"}


@router.post("/apply")
def apply_update(current_user: User = Depends(require_admin)):
    """Bekleyen guncellemeyi uygula.

    Akis:
      1. UPDATE_PENDING.json var mi kontrol
      2. APPLY_TRIGGER dosyasi yaz (host'taki cron watcher izler)
      3. Admin "uygulamaya baslandi" cevabi alir
      4. UI status polling ile takip eder

    NOT: Container icinde docker compose yok, host'taki apply-update.sh'i
    direkt calistiramayiz. Bu yuzden trigger dosyasi yazip host'ta
    apply-watcher.sh cron job'u bunu izlemesini sagliyoruz.
    """
    pending = _read_pending()
    if not pending:
        raise HTTPException(
            status_code=404,
            detail="Bekleyen guncelleme yok",
        )

    apply_status = _read_apply_status()
    if apply_status and apply_status.get("status") in ("starting", "applying", "migrating"):
        raise HTTPException(
            status_code=409,
            detail="Apply zaten calisyor",
        )

    # Status: starting
    _write_apply_status(
        "starting",
        message=f"Guncelleme baslatildi (commit {pending.get('commit_sha', '?')[:8]})",
        triggered_by=current_user.kullanici_adi,
    )

    # Trigger dosyasi yaz — host'taki apply-watcher.sh bunu izler
    try:
        Path(APPLY_TRIGGER_FILE).parent.mkdir(parents=True, exist_ok=True)
        with open(APPLY_TRIGGER_FILE, "w", encoding="utf-8") as f:
            f.write(json.dumps({
                "triggered_by": current_user.kullanici_adi,
                "triggered_at": datetime.now(timezone.utc).isoformat(),
                "target_commit": pending.get("commit_sha"),
            }))
    except Exception as e:
        _write_apply_status("failed", message=f"Trigger dosyasi yazilamadi: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Trigger dosyasi yazilamadi: {e}",
        )

    return {
        "started": True,
        "message": "Apply baslatildi — bakim modu yakinda aciliyor (max 30sn icinde host watcher tetiklenir)",
        "triggered_by": current_user.kullanici_adi,
    }


@router.post("/maintenance-on")
def manual_maintenance_on(
    reason: str = "Manuel bakim",
    eta_seconds: int = 60,
    current_user: User = Depends(require_admin),
):
    """Manuel bakim modu ac (apply olmadan)."""
    info = enable_maintenance(
        reason=reason,
        eta_seconds=eta_seconds,
        triggered_by=current_user.kullanici_adi,
    )
    return {"enabled": True, "info": info}


@router.post("/maintenance-off")
def manual_maintenance_off(current_user: User = Depends(require_admin)):
    """Manuel bakim modu kapa."""
    was_active = disable_maintenance()
    return {"disabled": was_active}


# ============ Yardimci ============


def _get_current_commit() -> Optional[str]:
    """Production'da calisan commit SHA'sini dondur (varsa).

    Sira:
      1. Env var (GITHUB_SHA / QUAYT_COMMIT_SHA)
      2. /var/lib/quayt/CURRENT_SHA (apply-update.sh / force-deploy yazar)
      3. git rev-parse HEAD (container'da git varsa)
    """
    # 1. Env var
    sha = os.environ.get("GITHUB_SHA") or os.environ.get("QUAYT_COMMIT_SHA")
    if sha:
        return sha
    # 2. Bind-mount edilen dosya (container'da git binary'si yok)
    try:
        sha_file = os.environ.get(
            "QUAYT_CURRENT_SHA_FILE",
            "/var/lib/quayt/CURRENT_SHA",
        )
        with open(sha_file, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content:
                return content
    except (FileNotFoundError, OSError):
        pass
    # 3. Fallback: git rev-parse HEAD
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5,
            cwd=os.environ.get("QUAYT_REPO_DIR", "/opt/quayt"),
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return None
