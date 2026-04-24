"""
Quayt - Web UI Routes
"""

from pathlib import Path
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.models import Customer, Calculation


BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

router = APIRouter(tags=["ui"])


# ============================================================
# DASHBOARD
# ============================================================

@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    customer_count = db.query(Customer).filter(Customer.aktif == True).count()
    calc_count = db.query(Calculation).count()
    draft_count = db.query(Calculation).filter(Calculation.durum == "taslak").count()

    finalized = db.query(Calculation).filter(Calculation.durum == "kesinlesmis").all()
    total_revenue_usd = sum(c.genel_toplam_usd for c in finalized)

    recent = db.query(Calculation).order_by(desc(Calculation.created_at)).limit(10).all()

    recent_calcs = []
    for c in recent:
        recent_calcs.append({
            "id": c.id,
            "ref_no": c.ref_no,
            "customer_unvan": c.customer.unvan if c.customer else None,
            "gemi_adi": c.gemi_adi,
            "durum": c.durum,
            "genel_toplam_usd": c.genel_toplam_usd,
            "created_at": c.created_at,
        })

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "stats": {
                "customer_count": customer_count,
                "calc_count": calc_count,
                "draft_count": draft_count,
                "total_revenue": total_revenue_usd,
            },
            "recent_calcs": recent_calcs,
        }
    )


# ============================================================
# CUSTOMERS
# ============================================================

@router.get("/customers", response_class=HTMLResponse)
def customers_list(request: Request, db: Session = Depends(get_db)):
    customers = db.query(Customer).order_by(Customer.unvan).all()
    return templates.TemplateResponse(
        request=request,
        name="customers.html",
        context={"customers": customers}
    )


# ============================================================
# CALCULATIONS
# ============================================================

@router.get("/calculations", response_class=HTMLResponse)
def calculations_list(request: Request, db: Session = Depends(get_db)):
    calcs = db.query(Calculation).order_by(desc(Calculation.created_at)).all()
    
    calc_list = []
    for c in calcs:
        calc_list.append({
            "id": c.id,
            "ref_no": c.ref_no,
            "customer_unvan": c.customer.unvan if c.customer else None,
            "gemi_adi": c.gemi_adi,
            "durum": c.durum,
            "genel_toplam_usd": c.genel_toplam_usd,
            "created_at": c.created_at,
        })
    
    return templates.TemplateResponse(
        request=request,
        name="calculations.html",
        context={"calculations": calc_list}
    )