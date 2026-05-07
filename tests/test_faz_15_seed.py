"""
Faz 15.5 — seed_demo CLI testleri.
"""
import os
from unittest.mock import patch

from app.cli import seed_demo, COMMANDS


def test_seed_demo_in_commands():
    """COMMANDS sozlugune kaydedilmis olmali."""
    assert "seed_demo" in COMMANDS
    assert COMMANDS["seed_demo"] is seed_demo


def test_seed_demo_blocks_production():
    """Production environment'inda calismamali (guvenlik)."""
    with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
        result = seed_demo()
        # Production'da exit code 1 dondurmeli (CALISTIRMA)
        assert result == 1


def test_seed_demo_blocks_PRODUCTION_uppercase():
    """ENVIRONMENT=PRODUCTION da ayni — case insensitive."""
    with patch.dict(os.environ, {"ENVIRONMENT": "PRODUCTION"}):
        result = seed_demo()
        assert result == 1
