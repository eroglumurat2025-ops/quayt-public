"""
Quayt — Kantar (Scale) Servisi

Provider abstraction. Kantarlar 3 ana akisla entegre edilebilir:

  1. WEBHOOK (push): Kantar yazilimi tartim sonucunu bizim API'ye POST eder
     -> /api/scale/webhook?provider=X
     Avantaj: real-time, kantar yazilimi tetikler

  2. PULL (poll): Periyodik olarak kantar API'sini sorgular
     -> cron her 30sn
     Avantaj: kantar yazilimi degisiklik gerektirmez

  3. MANUAL (mock fallback): Puantor el terminalinden elle girer
     Mevcut /api/weighing endpoint'i

Bu modul provider abstraction sunar. Hangi sagliyici kullanilacak SCALE_PROVIDER
env'iyle secilir (mock | webhook | tartim_saha | bilkar | ...).
"""
from app.services.scale.factory import get_scale_provider
from app.services.scale.base import ScaleProvider, ScaleReading, ScaleResult

__all__ = ["get_scale_provider", "ScaleProvider", "ScaleReading", "ScaleResult"]
