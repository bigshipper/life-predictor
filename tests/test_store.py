"""Tests for EventStore."""

from life_predictor.store.database import EventStore
from life_predictor.store.models import Event


def test_insert_and_count(event_store: EventStore):
    event = Event(
        source="test",
        source_id="1",
        ts=1700000000.0,
        direction="inbound",
        counterparty_id="+14025551001",
        text_hash="abc123",
    )
    event_store.insert(event)
    assert event_store.count() == 1


def test_batch_insert(event_store: EventStore):
    events = [
        Event(
            source="test",
            source_id=str(i),
            ts=1700000000.0 + i,
            direction="inbound" if i % 2 else "outbound",
            counterparty_id="+14025551001",
            text_hash=f"hash{i}",
        )
        for i in range(10)
    ]
    count = event_store.batch_insert(events)
    assert count == 10
    assert event_store.count() == 10


def test_dedup(event_store: EventStore):
    event = Event(
        source="test",
        source_id="dup1",
        ts=1700000000.0,
        direction="inbound",
        counterparty_id="+14025551001",
        text_hash="abc",
    )
    event_store.insert(event)
    event_store.insert(event)  # duplicate
    assert event_store.count() == 1


def test_query_response_pairs(event_store: EventStore):
    events = [
        Event(source="test", source_id="1", ts=100.0, direction="outbound",
              counterparty_id="A", text_hash="h1"),
        Event(source="test", source_id="2", ts=200.0, direction="inbound",
              counterparty_id="A", text_hash="h2"),
        Event(source="test", source_id="3", ts=300.0, direction="outbound",
              counterparty_id="A", text_hash="h3"),
        Event(source="test", source_id="4", ts=400.0, direction="outbound",
              counterparty_id="A", text_hash="h4"),  # no reply
    ]
    event_store.batch_insert(events)
    pairs = event_store.query_response_pairs("A")
    assert len(pairs) == 1
    assert pairs[0][0].direction == "outbound"
    assert pairs[0][1].direction == "inbound"


def test_counterparty_stats(event_store: EventStore):
    events = [
        Event(source="test", source_id="1", ts=100.0, direction="outbound",
              counterparty_id="A", text_hash="h1"),
        Event(source="test", source_id="2", ts=200.0, direction="inbound",
              counterparty_id="A", text_hash="h2"),
    ]
    event_store.batch_insert(events)
    stats = event_store.get_counterparty_stats("A")
    assert stats.total_messages == 2
    assert stats.total_inbound == 1
    assert stats.total_outbound == 1
    assert stats.last_direction == "inbound"
