"""Rate limit testleri.

NOT: conftest.py RATE_LIMIT_ENABLED=false set ediyor, bu yüzden
testler default'ta limit'siz calisir. Bu test dosyasi sadece
rate_limit modulunun structural dogrulugunu kontrol eder.
"""

import os


def test_rate_limit_disabled_in_tests():
    """Test ortaminda rate limit kapali."""
    assert os.getenv("RATE_LIMIT_ENABLED") == "false"


def test_noop_limiter_no_op():
    """RATE_LIMIT_ENABLED=false iken NoOp limiter geri donuyor."""
    from app.rate_limit import limiter, _NoOpLimiter
    assert isinstance(limiter, _NoOpLimiter)


def test_noop_limiter_decorator_passthrough():
    """NoOp limiter decorator fonksiyonu degistirmeden gecirir."""
    from app.rate_limit import _NoOpLimiter

    fake = _NoOpLimiter()

    @fake.limit("5/minute")
    def my_fn(x):
        return x * 2

    # Decorator hicbir sey yapmamali
    assert my_fn(3) == 6


def test_login_endpoint_has_limit_decorator():
    """Login endpoint'inde @limiter.limit decorator var."""
    import inspect
    from app.routes.auth import login
    src = inspect.getsource(login)
    # Decorator metni
    assert "@limiter.limit" in src or "5/minute" in src


def test_sign_up_endpoint_has_limit_decorator():
    """Sign-up endpoint'inde @limiter.limit decorator var."""
    import inspect
    from app.routes.saas import sign_up
    src = inspect.getsource(sign_up)
    assert "@limiter.limit" in src or "3/hour" in src


def test_copilot_chat_has_limit_decorator():
    """Copilot chat'te rate limit var."""
    import inspect
    from app.routes.ai_router import copilot_chat
    src = inspect.getsource(copilot_chat)
    assert "@limiter.limit" in src or "30/minute" in src


def test_demo_request_has_limit_decorator():
    """Demo request'te rate limit var."""
    import inspect
    from app.routes.saas import create_demo_request
    src = inspect.getsource(create_demo_request)
    assert "@limiter.limit" in src or "5/hour" in src
