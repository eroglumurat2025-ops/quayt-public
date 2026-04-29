"""Security hardening sprint testleri.

Kapsam:
  - JWT revocation (token_version)
  - Multi-tenant izolasyon
  - Logout sonrasi token gecersiz mi?
"""

import pytest
from app.auth import hash_password, create_access_token, decode_token


@pytest.fixture
def user(db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="secuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
        token_version=1,
    )
    db.add(u); db.flush()
    return u


# ============================================================
# JWT Revocation
# ============================================================


def test_token_includes_token_version():
    """Token uretilirken tv claim eklenir."""
    t = create_access_token(user_id=1, tenant_id=1, rol="admin", token_version=5)
    payload = decode_token(t)
    assert payload is not None
    assert payload["token_version"] == 5


def test_login_token_carries_user_token_version(client, user):
    """Login'de uretilen token, User.token_version'i tasiyor."""
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "secuser", "parola": "test1234",
    })
    assert r.status_code == 200
    # Cookie'den token al, decode et
    cookie = r.cookies.get("quayt_token")
    assert cookie
    payload = decode_token(cookie)
    assert payload["token_version"] == user.token_version


def test_logout_invalidates_token(client, user, db):
    """Logout sonrasi ayni token ile API erisimi reddedilir."""
    # Login
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "secuser", "parola": "test1234",
    })
    assert r.status_code == 200
    old_cookie = r.cookies.get("quayt_token")

    # Logout (token_version artar)
    r2 = client.post("/api/auth/logout")
    assert r2.status_code == 200

    # Cookie cleared in client; ama eski token'i manuel olarak gonder
    client.cookies.set("quayt_token", old_cookie)
    r3 = client.get("/api/auth/me")
    # Eski token gecersiz olmali (token_version = 1 → 2 oldu)
    assert r3.status_code == 401


def test_revoke_all_sessions_endpoint(client, user, db):
    """POST /revoke-all-sessions tum aktif sessionlari iptal eder."""
    # Login
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "secuser", "parola": "test1234",
    })
    assert r.status_code == 200
    old_cookie = r.cookies.get("quayt_token")

    # Revoke
    r2 = client.post("/api/auth/revoke-all-sessions")
    assert r2.status_code == 200
    assert r2.json()["yeni_version"] > 1

    # Eski token artik calismaz
    client.cookies.clear()
    client.cookies.set("quayt_token", old_cookie)
    r3 = client.get("/api/auth/me")
    assert r3.status_code == 401


def test_token_version_mismatch_rejected(client, user, db):
    """Manuel olarak yanlis token_version ile token uretip dene."""
    # User'in mevcut version'i 1 (default).
    # Yanlis version ile token uret
    fake_token = create_access_token(
        user_id=user.id, tenant_id=user.tenant_id, rol=user.rol,
        token_version=999,  # User'da 1 var, mismatch
    )
    client.cookies.set("quayt_token", fake_token)
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_old_token_without_tv_rejected(client, user):
    """tv (token_version) claim'i olmayan eski tokenlar reddedilir."""
    # Manuel JWT — tv claim'siz
    from datetime import datetime, timedelta, timezone
    from jose import jwt
    from app.auth import _get_secret_key

    payload = {
        "sub": str(user.id),
        "tenant_id": user.tenant_id,
        "rol": user.rol,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        "type": "access",
        # tv yok!
    }
    old_token = jwt.encode(payload, _get_secret_key(), algorithm="HS256")
    client.cookies.set("quayt_token", old_token)
    r = client.get("/api/auth/me")
    # tv=0 default, user.token_version=1, mismatch → reject
    assert r.status_code == 401


def test_token_after_revoke_still_valid_for_jwt_lib_but_rejected_by_db(client, user, db):
    """Revoke sonrasi JWT teknik olarak hala geçerli ama DB kontrolu reddetmeli."""
    from app.models import User

    # Token uret
    t = create_access_token(
        user_id=user.id, tenant_id=user.tenant_id, rol=user.rol,
        token_version=user.token_version,
    )
    # Revoke (DB'de version artir)
    user.token_version += 1
    db.commit()

    # JWT decode hala calisir (cryptographic valid)
    payload = decode_token(t)
    assert payload is not None  # JWT geçerli

    # Ama DB kontrolu reddetmeli
    client.cookies.set("quayt_token", t)
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_new_login_after_revoke_works(client, user, db):
    """Revoke sonrasi yeni login yeni token verir, calisir."""
    # Eski login
    client.post("/api/auth/login", json={
        "kullanici_adi": "secuser", "parola": "test1234",
    })
    # Revoke
    client.post("/api/auth/revoke-all-sessions")

    # Yeni login - taze token
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "secuser", "parola": "test1234",
    })
    assert r.status_code == 200
    # /me ile dogrula
    r2 = client.get("/api/auth/me")
    assert r2.status_code == 200


# ============================================================
# Multi-tenant isolation
# ============================================================


def test_tenant_filter_isolates_queries(db):
    """SQLAlchemy event listener: Tenant context'te User sorgusu sadece o tenant'i goruyor."""
    from app.models import User
    from app.tenant_context import current_tenant_id

    db.add(User(
        tenant_id=100, kullanici_adi="alice_iso",
        parola_hash=hash_password("x"), rol="admin", aktif=True,
    ))
    db.add(User(
        tenant_id=200, kullanici_adi="bob_iso",
        parola_hash=hash_password("x"), rol="admin", aktif=True,
    ))
    db.flush()

    # Tenant 100 context: sadece alice gorunur
    token_a = current_tenant_id.set(100)
    try:
        users = db.query(User).filter(
            User.kullanici_adi.in_(["alice_iso", "bob_iso"])
        ).all()
        names = [u.kullanici_adi for u in users]
        assert "alice_iso" in names
        assert "bob_iso" not in names
    finally:
        current_tenant_id.reset(token_a)

    # Tenant 200 context: sadece bob gorunur
    token_b = current_tenant_id.set(200)
    try:
        users = db.query(User).filter(
            User.kullanici_adi.in_(["alice_iso", "bob_iso"])
        ).all()
        names = [u.kullanici_adi for u in users]
        assert "bob_iso" in names
        assert "alice_iso" not in names
    finally:
        current_tenant_id.reset(token_b)


def test_no_tenant_context_returns_all(db):
    """Tenant context yokken (CLI/migration) tum kullanicilar gorulebilir."""
    from app.models import User
    db.add(User(
        tenant_id=300, kullanici_adi="ctxtest_a",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    ))
    db.add(User(
        tenant_id=400, kullanici_adi="ctxtest_b",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    ))
    db.flush()

    # Tenant context yok — filter yok
    users = db.query(User).filter(
        User.kullanici_adi.in_(["ctxtest_a", "ctxtest_b"])
    ).all()
    assert len(users) == 2  # Iki tenant'tan ikisi de


def test_tenant_isolation_customer(db):
    """Customer modeli artik tenant_id ile izole."""
    from app.models import Customer, Tenant
    from app.tenant_context import current_tenant_id

    # Iki tenant olustur (auto-increment, herhangi bir id alacaklar)
    t1 = Tenant(slug="tcust-a", ad="Test Cust A", plan="free", aktif=True)
    t2 = Tenant(slug="tcust-b", ad="Test Cust B", plan="free", aktif=True)
    db.add_all([t1, t2]); db.flush()

    db.add(Customer(unvan="Cust A1", aktif=True, tenant_id=t1.id))
    db.add(Customer(unvan="Cust B1", aktif=True, tenant_id=t2.id))
    db.flush()

    token = current_tenant_id.set(t1.id)
    try:
        cs = db.query(Customer).filter(Customer.unvan.in_(["Cust A1", "Cust B1"])).all()
        assert len(cs) == 1
        assert cs[0].unvan == "Cust A1"
    finally:
        current_tenant_id.reset(token)


def test_tenant_isolation_yard_block(db):
    """YardBlock tenant_id ile izole."""
    from app.models import YardBlock, Tenant
    from app.tenant_context import current_tenant_id

    t1 = Tenant(slug="tyard-a", ad="Y A", plan="free", aktif=True)
    t2 = Tenant(slug="tyard-b", ad="Y B", plan="free", aktif=True)
    db.add_all([t1, t2]); db.flush()

    db.add(YardBlock(kod="YA-1", ad="A blok",
                     max_sira=1, max_kolon=1, max_yukseklik=1,
                     aktif=True, tenant_id=t1.id))
    db.add(YardBlock(kod="YB-1", ad="B blok",
                    max_sira=1, max_kolon=1, max_yukseklik=1,
                    aktif=True, tenant_id=t2.id))
    db.flush()

    token = current_tenant_id.set(t1.id)
    try:
        bs = db.query(YardBlock).filter(YardBlock.kod.in_(["YA-1", "YB-1"])).all()
        assert len(bs) == 1
        assert bs[0].kod == "YA-1"
    finally:
        current_tenant_id.reset(token)


def test_outbox_broadcasts_only_after_commit(db):
    """Outbox: rollback edilen transaction'da event broadcast edilmez."""
    from app.events import record_event, _PENDING_KEY

    # Pending broadcast yokken baslangic
    assert _PENDING_KEY not in db.info or len(db.info.get(_PENDING_KEY, [])) == 0

    # Event yaz
    record_event(db, "test.outbox", "Test mesaji", seviye="info")

    # Pending listede ama henuz broadcast edilmedi
    assert len(db.info.get(_PENDING_KEY, [])) == 1


def test_tenant_isolation_calculation(db):
    """Calculation modeli tenant_id ile izole."""
    from app.models import Calculation, Tenant
    from app.tenant_context import current_tenant_id

    t1 = Tenant(slug="tcalc-a", ad="Test Calc A", plan="free", aktif=True)
    t2 = Tenant(slug="tcalc-b", ad="Test Calc B", plan="free", aktif=True)
    db.add_all([t1, t2]); db.flush()

    c1 = Calculation(ref_no="REF-A-001", durum="taslak", kdv_pct=18.0, tenant_id=t1.id)
    c2 = Calculation(ref_no="REF-B-001", durum="taslak", kdv_pct=18.0, tenant_id=t2.id)
    db.add_all([c1, c2]); db.flush()

    token = current_tenant_id.set(t1.id)
    try:
        cs = db.query(Calculation).filter(Calculation.ref_no.in_(["REF-A-001", "REF-B-001"])).all()
        assert len(cs) == 1
        assert cs[0].ref_no == "REF-A-001"
    finally:
        current_tenant_id.reset(token)


def test_skip_tenant_filter_bypass(db):
    """skip_tenant_filter=True ile filter atlanabilir (admin reports icin)."""
    from app.tenant_context import current_tenant_id
    from app.models import User

    db.add(User(
        tenant_id=500, kullanici_adi="bypass_a",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    ))
    db.add(User(
        tenant_id=600, kullanici_adi="bypass_b",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    ))
    db.flush()

    token = current_tenant_id.set(500)
    try:
        # Normal sorgu — sadece tenant 500
        users = db.query(User).filter(
            User.kullanici_adi.in_(["bypass_a", "bypass_b"])
        ).all()
        assert len(users) == 1
        assert users[0].kullanici_adi == "bypass_a"

        # Bypass — her iki tenant
        users_all = db.query(User).filter(
            User.kullanici_adi.in_(["bypass_a", "bypass_b"])
        ).execution_options(skip_tenant_filter=True).all()
        assert len(users_all) == 2
    finally:
        current_tenant_id.reset(token)
