"""
Quayt - Datetime utilities

Python 3.12+'da datetime.utcnow() deprecated. Bu modul drop-in replacement
saglar. Naive UTC dondurur — mevcut DB columnlar (DateTime without timezone)
ile uyumlu kalmasi icin.

Production'da timezone-aware'e gecmek istersen:
  1. Tum DateTime columnlari DateTime(timezone=True) yap
  2. Bu fonksiyonu .replace(tzinfo=None) olmadan dondur
  3. Migration: ALTER TABLE ... ALTER COLUMN x TYPE timestamptz
"""

from datetime import datetime, timezone


def now_utc() -> datetime:
    """Naive UTC datetime — drop-in replacement for the deprecated datetime.utcnow()."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# SQLAlchemy default=utcnow callable icin alias
utcnow = now_utc
