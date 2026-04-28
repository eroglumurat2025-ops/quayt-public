"""
Quayt - Tenant Context (Multi-tenant izolasyonu)

contextvars ile thread-safe tenant_id state yonetimi.

Akış:
  1. require_auth_middleware request.state.tenant_id'i set ediyor
  2. tenant_context_middleware contextvar'a yaziyor (request scope)
  3. SQLAlchemy event listener her sorguya tenant_id filtresi ekliyor
  4. Otomatik: tum SELECT sorgular tenant'a filtrelenir

Bypass:
  - Query.execution_options(skip_tenant_filter=True) ile tenant filtresi atlanabilir
    (admin cross-tenant raporlar icin)
  - Tenant context yoksa (CLI, migration, test setup) filter calismiyor
"""

from contextvars import ContextVar
from typing import Optional


# Default None — context yoksa filter calismaz (CLI, migration vs)
current_tenant_id: ContextVar[Optional[int]] = ContextVar(
    "current_tenant_id", default=None,
)


def get_current_tenant_id() -> Optional[int]:
    """Aktif request'in tenant_id'sini dondur. None ise filter atlanır."""
    return current_tenant_id.get()


def set_current_tenant_id(tenant_id: Optional[int]):
    """Test/CLI icin manuel set. Production'da middleware yapar."""
    return current_tenant_id.set(tenant_id)


def reset_current_tenant_id(token):
    """Set'in dondurdugu token ile reset."""
    current_tenant_id.reset(token)
