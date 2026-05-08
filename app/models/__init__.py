"""
Quayt models package.
All SQLAlchemy models are defined here.
"""
from app.models.vessel import Vessel, VesselPosition, VesselSubscription, VesselEvent
from app.models.customer import Customer, CustomerTariff
from app.models.calculation import Calculation, CalculationItem, RefCounter
from app.models.tariff_rate import TariffYear, TariffRate, TariffChangeLog
from app.models.container import Manifesto, BL, Container, ContainerEvent
from app.models.service import ServiceCategory, Service, ServiceRate, ServiceChangeLog
from app.models.user import User
from app.models.payment import Payment, CashRegister
from app.models.invoice import Invoice, InvoiceItem
from app.models.yard import YardBlock, YardSlot, ContainerSlotAssignment
from app.models.gate import GateEvent
from app.models.berth import Berth, BerthAllocation
from app.models.equipment import Equipment, EquipmentEvent, WeighingRecord
from app.models.weighing import KantarFirma, WeighingTicket
from app.models.anchor_zone import AnchorZone
from app.models.container_interchange import ContainerInterchange
from app.models.event_log import EventLog
from app.models.arrival_request import ArrivalRequest
from app.models.cfs import CfsRequest, CfsContainer
from app.models.liquid import LiquidTank, LiquidOperation
from app.models.service_request import ServiceRequest, TallyRecord
from app.models.page_visit import PageVisit
from app.models.tenant import Tenant, DemoRequest
from app.models.email_log import EmailLog
from app.models.vessel_call import (
    VesselCall, VesselCallEvent, NoticeOfReadiness, StatementOfFacts,
    GEMI_TIPLERI, DURUM_GECISLERI,
)
from app.models.stowage import (
    BaplieFile, StowagePlan, StowageSlot, ContainerMove,
    CraneAssignment, VardiyaPostasi,
    BAPLIE_FORMATLARI, BAPLIE_YONLERI, PARSE_STATUSLARI,
    STOWAGE_PLAN_YONLERI, STOWAGE_SLOT_DURUMLARI,
    SLOT_YON_TIPLERI, MOVE_TIPLERI,
)
from app.models.vessel_service import (
    VesselService, HIZMET_TIPLERI, HIZMET_DURUMLARI, PARA_BIRIMLERI,
)
from app.models.work_order import WorkOrder, WORK_ORDER_DURUMLARI
from app.models.master_data import YukCinsi, PaketlemeTipi
from app.models.posta_bekleme import PostaBekleme
from app.models.load_list import LoadList
from app.models.outbox import OutboxMessage
from app.models.push_subscription import PushSubscription
from app.models.warehouse import ClosedWarehouse, WarehouseLot

__all__ = [
    # Vessels
    "Vessel", "VesselPosition", "VesselSubscription", "VesselEvent",
    # Customers
    "Customer", "CustomerTariff",
    # Calculations
    "Calculation", "CalculationItem", "RefCounter",
    # Tariffs (legacy)
    "TariffYear", "TariffRate", "TariffChangeLog",
    # Containers / Manifests
    "Manifesto", "BL", "Container", "ContainerEvent",
    # Services (new)
    "ServiceCategory", "Service", "ServiceRate", "ServiceChangeLog",
    # Users (auth)
    "User",
    # Payments (vezne)
    "Payment", "CashRegister",
    # Invoices
    "Invoice", "InvoiceItem",
    # Yard (Faz 2B.1)
    "YardBlock", "YardSlot", "ContainerSlotAssignment",
    # Gate (Faz 2B.2)
    "GateEvent",
    # Berth (Faz 2B.3)
    "Berth", "BerthAllocation",
    # Equipment + Weighing (Faz 2B.4)
    "Equipment", "EquipmentEvent", "WeighingRecord",
    # Kantar / VGM (Faz 3.x)
    "KantarFirma", "WeighingTicket",
    # AIS Tracking (Faz 3.y) — demir alani polygon
    "AnchorZone",
    # Konteyner Interchange (EIR) — Faz 3.z
    "ContainerInterchange",
    # Event Log (Faz 2B.6)
    "EventLog",
    # Faz 2C.1-5
    "ArrivalRequest", "CfsRequest", "CfsContainer",
    "LiquidTank", "LiquidOperation",
    "ServiceRequest", "TallyRecord",
    # Faz 2D
    "PageVisit",
    # Faz 4
    "Tenant", "DemoRequest",
    # Improvement sprint 2
    "EmailLog",
    # Faz 5 — Vessel Call (Sefer / Port Call)
    "VesselCall", "VesselCallEvent", "NoticeOfReadiness", "StatementOfFacts",
    "GEMI_TIPLERI", "DURUM_GECISLERI",
    # Faz 5.2 — Stowage / BAPLIE / Container Move
    "BaplieFile", "StowagePlan", "StowageSlot", "ContainerMove",
    "CraneAssignment", "VardiyaPostasi",
    "BAPLIE_FORMATLARI", "BAPLIE_YONLERI", "PARSE_STATUSLARI",
    "STOWAGE_PLAN_YONLERI", "STOWAGE_SLOT_DURUMLARI",
    "SLOT_YON_TIPLERI", "MOVE_TIPLERI",
    # Faz 6.f — Yardimci Hizmetler
    "VesselService", "HIZMET_TIPLERI", "HIZMET_DURUMLARI", "PARA_BIRIMLERI",
    # Faz 10 — Saha Is Emri (Work Order)
    "WorkOrder", "WORK_ORDER_DURUMLARI",
    # Sprint 16 — Master Data
    "YukCinsi", "PaketlemeTipi",
    # Sprint 16 Faz III — Posta Bekleme
    "PostaBekleme",
    # Sprint 16 Faz V — Load List (yuklenecek konteyner listesi, plan'dan bagimsiz)
    "LoadList",
    # Faz 18 — EDI/ERP outbox
    "OutboxMessage",
    # Faz 19 — PWA Web Push
    "PushSubscription",
    # Yarinki — Kapali Depo (closed warehouse + FIFO lot)
    "ClosedWarehouse", "WarehouseLot",
]