"""Shared test fixtures."""

import subprocess
import sys
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"
TEST_CHAT_DB = FIXTURES_DIR / "chat.db"


@pytest.fixture(scope="session", autouse=True)
def create_test_db():
    """Create the synthetic test database once per test session."""
    if not TEST_CHAT_DB.exists():
        script = Path(__file__).parent.parent / "scripts" / "create_test_db.py"
        subprocess.run([sys.executable, str(script)], check=True)
    assert TEST_CHAT_DB.exists()


@pytest.fixture
def test_chat_db():
    return TEST_CHAT_DB


@pytest.fixture
def event_store(tmp_path_factory):
    """Create a temporary EventStore for testing."""
    from life_predictor.store.database import EventStore

    tmp = tmp_path_factory.mktemp("store")
    store = EventStore(db_path=tmp / "test_events.sqlite")
    yield store
    store.close()
