"""Test setup: separate database (freightdesk_test), deterministic rules-based AI, simulated notifications.

Environment variables are set BEFORE the app is imported, so settings pick them up.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:54329/freightdesk_test")
os.environ["AI_PROVIDER"] = "rules"           # tests must not depend on a running LLM
os.environ["NOTIFICATIONS_MODE"] = "simulated"
os.environ["SLACK_WEBHOOK_URL"] = ""
os.environ["API_KEY"] = "test-key"
os.environ["N8N_WEBHOOK_BASE"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.seed import SCENARIOS, reset_and_seed  # noqa: E402

API_HEADERS = {"X-API-Key": "test-key"}


@pytest.fixture
def seeded():
    """Fresh, identical demo data for every test that touches the database."""
    return reset_and_seed()


@pytest.fixture
def client(seeded):
    from app.main import app
    with TestClient(app) as c:
        c.headers.update(API_HEADERS)
        yield c


@pytest.fixture
def scenario():
    return SCENARIOS


def pytest_sessionfinish(session, exitstatus):
    db.close_pool()
