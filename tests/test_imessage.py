"""Tests for iMessage importer."""

from pathlib import Path

from life_predictor.config import Config
from life_predictor.constants import APPLE_EPOCH_OFFSET
from life_predictor.importers.imessage import IMessageImporter, apple_ts_to_unix
from life_predictor.store.database import EventStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_apple_ts_conversion():
    # 2024-01-01 00:00:00 UTC
    unix_ts = 1704067200
    apple_ns = (unix_ts - APPLE_EPOCH_OFFSET) * int(1e9)
    result = apple_ts_to_unix(apple_ns)
    assert abs(result - unix_ts) < 1.0


def test_import_from_test_db(event_store: EventStore, test_chat_db: Path, tmp_path: Path):
    config = Config()
    importer = IMessageImporter(
        store=event_store,
        config=config,
        chat_db_path=test_chat_db,
        state_path=tmp_path / "state.json",
    )
    count = importer.run()
    assert count == 500
    assert event_store.count() == 500


def test_incremental_import(event_store: EventStore, test_chat_db: Path, tmp_path: Path):
    config = Config()
    state_path = tmp_path / "state.json"
    importer = IMessageImporter(
        store=event_store,
        config=config,
        chat_db_path=test_chat_db,
        state_path=state_path,
    )
    # First import
    count1 = importer.run()
    assert count1 == 500

    # Second import should get 0 new events
    count2 = importer.run()
    assert count2 == 0


def test_cursor_tracking(event_store: EventStore, test_chat_db: Path, tmp_path: Path):
    config = Config()
    state_path = tmp_path / "state.json"
    importer = IMessageImporter(
        store=event_store,
        config=config,
        chat_db_path=test_chat_db,
        state_path=state_path,
    )
    importer.run()
    cursor = importer.get_cursor()
    assert cursor == 500  # max ROWID


def test_events_have_correct_fields(event_store: EventStore, test_chat_db: Path, tmp_path: Path):
    config = Config()
    importer = IMessageImporter(
        store=event_store,
        config=config,
        chat_db_path=test_chat_db,
        state_path=tmp_path / "state.json",
    )
    importer.run()
    events = list(event_store.iter_events())
    assert len(events) == 500
    for e in events[:10]:
        assert e.source == "imessage"
        assert e.direction in ("inbound", "outbound")
        assert e.counterparty_id
        assert e.text_hash
        assert e.text is None  # default: no text storage
