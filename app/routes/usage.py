"""
Quayt - Usage Analytics (Faz 2D)

Sayfa ziyaretlerini kaydeder ve sik kullanilan modulleri raporlar.
Sidebar'in 'Sik Kullanilan' bolumunu besler.
"""

from datetime import datetime, timedelta
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.auth import get_current_user_optional
from app.database import get_db
from app.models import PageVisit, User


router = APIRouter(prefix="/api/usage", tags=["usage"])


# Backend tarafinda path -> modul_ad cevirimi
PATH_LABELS = {
    "/": "Ana Menu",
    "/dashboard": "Dashboard",
    "/wallboard": "Wallboard",
    "/calculations": "Hesaplar",
    "/calculations/new": "Yeni Hesap",
    "/customers": "Musteriler",
    "/services": "Hizmetler",
    "/manifests": "Manifestolar",
    "/containers": "Konteynerler",
    "/yard": "Yard",
    "/reports": "Raporlar",
    "/integrations": "Entegrasyonlar",
    "/ai": "AI Asistan",
    "/ai/copilot": "AI Co-Pilot",
    "/bi": "BI Dashboard",
    "/yard/raporlar": "Yard Raporlari",
    "/gate": "Gate",
    "/berth": "Berth",
    "/equipment": "Ekipman",
    "/tartim": "Tartim",
    "/vezne": "Vezne",
    "/vessels": "Gemiler",
    "/portal": "Musteri Portali",
    "/arrival": "GYT (Yanasma)",
    "/cfs": "CFS",
    "/liquid": "Sivi Yuk",
    "/talepler": "Talepler",
    "/puantor": "Puantor",
}


class VisitIn(BaseModel):
    path: str = Field(..., max_length=120)


class VisitOut(BaseModel):
    path: str
    modul_ad: Optional[str]
    sayac: int


@router.post("/visit", status_code=201)
def log_visit(
    payload: VisitIn,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Frontend her sayfa yuklendiginde cagirir.
    Hizli, yan etkisiz (basarisiz olsa bile sayfa cokmesin).

    GUVENLIK: Anonim (login olmamis) kullanicidan gelen visit log'larini
    sadece public path'ler icin kabul eder. Bu sayede bot/scanner'lar
    auth-gerektiren path'leri ziyaret etmis gibi log dolduramaz.
    """
    user = get_current_user_optional(request, db)
    p = payload.path.split("?")[0].split("#")[0].strip()
    if not p:
        raise HTTPException(400, "Path bos olamaz")

    # Anonim ise sadece public path'i logla — auth-gerektiren path icin
    # log atilirsa false-positive 'guvenlik acigi' aliyoruz (gercekte
    # bot frontend JS'i calistirip log POST etmis olabilir, sayfayi
    # gormus degil). Backend filter ile dogrulasin.
    if not user:
        from app.main import is_public_path
        if not is_public_path(p):
            # Sessiz reddet — sayfa render'ini bozma, sadece log yazma
            return {"ok": False, "reason": "anonymous_non_public"}

    # /yard/raporlar gibi yollar pattern eslesmeyebilir; ana modulu cikar
    label = PATH_LABELS.get(p)
    if not label:
        # /calculations/123 -> /calculations
        head = "/" + p.strip("/").split("/")[0] if p != "/" else "/"
        label = PATH_LABELS.get(head, head)

    pv = PageVisit(
        path=p,
        modul_ad=label,
        kullanici=user.kullanici_adi if user else None,
        rol=user.rol if user else None,
    )
    db.add(pv)
    db.commit()
    return {"ok": True}


@router.get("/most-used", response_model=list[VisitOut])
def most_used(
    request: Request,
    limit: int = 8,
    days: int = 30,
    db: Session = Depends(get_db),
):
    """
    En cok ziyaret edilen modulleri dondur.
    Login olan kullaniciya ozel; yoksa global.
    Sadece "ana" modul sayfalari sayilir (detay sayfalari elenir).
    """
    user = get_current_user_optional(request, db)
    since = now_utc() - timedelta(days=days)

    # Sadece taninmis (PATH_LABELS) yollari getir, detay yollarini ele
    known_paths = list(PATH_LABELS.keys())

    q = db.query(
        PageVisit.path,
        PageVisit.modul_ad,
        func.count(PageVisit.id).label("sayac"),
    ).filter(
        PageVisit.zaman >= since,
        PageVisit.path.in_(known_paths),
        PageVisit.path != "/",  # ana menü sayfası hariç
    )

    if user:
        q = q.filter(PageVisit.kullanici == user.kullanici_adi)

    rows = (
        q.group_by(PageVisit.path, PageVisit.modul_ad)
        .order_by(desc("sayac"))
        .limit(limit)
        .all()
    )

    return [
        VisitOut(path=r.path, modul_ad=r.modul_ad, sayac=r.sayac)
        for r in rows
    ]


@router.post("/admin/clear-anonymous")
def clear_anonymous_visits(
    request: Request,
    days: int = 30,
    db: Session = Depends(get_db),
):
    """Anonim ziyaret kayitlarini sil — guvenlik denetimi sonrasi temizlik.

    Sadece admin. Default: son 30 gun. days=0 -> hepsi.
    Sebep: c74eb22 oncesi auth-gerekli path'lere de anonim log atilabiliyordu
    (false-positive). Filter aktif olduktan sonra eski kayitlari silebiliriz.
    """
    user = get_current_user_optional(request, db)
    if not user or user.rol != "admin":
        raise HTTPException(403, "Admin'e ozel.")

    q = db.query(PageVisit).filter(
        (PageVisit.kullanici.is_(None)) | (PageVisit.kullanici == "")
    )
    if days > 0:
        since = now_utc() - timedelta(days=days)
        q = q.filter(PageVisit.zaman >= since)

    count = q.count()
    q.delete(synchronize_session=False)
    db.commit()
    return {"silinen_kayit": count, "days_filter": days}


@router.get("/path-detay")
def path_detay(
    request: Request,
    kullanici: Optional[str] = None,
    days: int = 30,
    db: Session = Depends(get_db),
):
    """Bir kullanicinin ziyaret ettigi path'leri detayli listele.

    Admin'e ozel — anonim ziyaretleri veya supheli aktiviteyi incelemek icin.

    kullanici=None VEYA bos string -> anonim ziyaretler
    """
    user = get_current_user_optional(request, db)
    if not user or user.rol != "admin":
        raise HTTPException(403, "Admin'e ozel.")

    since = now_utc() - timedelta(days=days)
    q = db.query(
        PageVisit.path,
        PageVisit.modul_ad,
        func.count(PageVisit.id).label("sayac"),
        func.max(PageVisit.zaman).label("son"),
        func.min(PageVisit.zaman).label("ilk"),
    ).filter(PageVisit.zaman >= since)

    if kullanici and kullanici.strip():
        q = q.filter(PageVisit.kullanici == kullanici.strip())
        kullanici_label = kullanici.strip()
    else:
        # Anonim: kullanici NULL veya bos
        q = q.filter(
            (PageVisit.kullanici.is_(None)) | (PageVisit.kullanici == "")
        )
        kullanici_label = "(anonim)"

    rows = (
        q.group_by(PageVisit.path, PageVisit.modul_ad)
        .order_by(desc("sayac"))
        .all()
    )

    return {
        "kullanici": kullanici_label,
        "gun": days,
        "toplam_path": len(rows),
        "toplam_ziyaret": sum(r.sayac for r in rows),
        "paths": [
            {
                "path": r.path,
                "modul_ad": r.modul_ad,
                "sayac": r.sayac,
                "ilk": r.ilk.isoformat() if r.ilk else None,
                "son": r.son.isoformat() if r.son else None,
            }
            for r in rows
        ],
    }


@router.get("/summary")
def summary(
    request: Request,
    days: int = 7,
    db: Session = Depends(get_db),
):
    """Dashboard icin kompakt ozet."""
    since = now_utc() - timedelta(days=days)

    total = db.query(func.count(PageVisit.id)).filter(PageVisit.zaman >= since).scalar() or 0
    distinct_users = db.query(func.count(func.distinct(PageVisit.kullanici))).filter(
        PageVisit.zaman >= since,
    ).scalar() or 0
    distinct_paths = db.query(func.count(func.distinct(PageVisit.path))).filter(
        PageVisit.zaman >= since,
    ).scalar() or 0

    # Tepe 5 modul (global)
    top = (
        db.query(
            PageVisit.path,
            PageVisit.modul_ad,
            func.count(PageVisit.id).label("sayac"),
        )
        .filter(PageVisit.zaman >= since)
        .filter(PageVisit.path.in_(list(PATH_LABELS.keys())))
        .filter(PageVisit.path != "/")
        .group_by(PageVisit.path, PageVisit.modul_ad)
        .order_by(desc("sayac"))
        .limit(5)
        .all()
    )

    return {
        "gun": days,
        "toplam_ziyaret": total,
        "aktif_kullanici": distinct_users,
        "kullanilan_modul": distinct_paths,
        "tepe_modul": [
            {"path": r.path, "modul_ad": r.modul_ad, "sayac": r.sayac}
            for r in top
        ],
    }
