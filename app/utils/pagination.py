"""
Quayt - Pagination helper

Tum heavy list endpoint'lerinde standart pagination icin.

Kullanim:
    from app.utils.pagination import PageParams, paginate

    @router.get("/items", response_model=PaginatedResponse)
    def list_items(
        params: PageParams = Depends(),
        db: Session = Depends(get_db),
    ):
        q = db.query(Item).order_by(Item.id.desc())
        return paginate(q, params)
"""

from typing import Generic, TypeVar, Optional
from pydantic import BaseModel, Field
from sqlalchemy.orm import Query
from fastapi import Query as FQuery


T = TypeVar("T")


class PageParams:
    """FastAPI Depends() ile kullanilan pagination parametreleri."""

    def __init__(
        self,
        page: int = FQuery(1, ge=1, description="Sayfa numarasi (1-tabanli)"),
        page_size: int = FQuery(50, ge=1, le=500, description="Sayfa basina kayit (max 500)"),
    ):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    has_next: bool
    has_prev: bool


def paginate(query: Query, params: PageParams) -> dict:
    """
    SQLAlchemy query'i pagination ile dondurur.

    Returns:
        {
            "items": [...],   # mevcut sayfanin kayitlari
            "meta": PageMeta(...),
        }
    """
    total = query.count()
    items = query.offset(params.offset).limit(params.limit).all()
    total_pages = max(1, (total + params.page_size - 1) // params.page_size)
    return {
        "items": items,
        "meta": PageMeta(
            page=params.page,
            page_size=params.page_size,
            total=total,
            total_pages=total_pages,
            has_next=params.page < total_pages,
            has_prev=params.page > 1,
        ).model_dump(),
    }
