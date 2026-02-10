"""Pydantic models for the event store."""

from __future__ import annotations

from pydantic import BaseModel


class Event(BaseModel):
    id: int | None = None
    source: str
    source_id: str
    ts: float
    direction: str  # "inbound" or "outbound"
    counterparty_id: str
    display_name: str | None = None
    thread_id: str | None = None
    is_group: bool = False
    text_hash: str | None = None
    text: str | None = None


class CounterpartyStats(BaseModel):
    counterparty_id: str
    display_name: str | None = None
    total_messages: int = 0
    total_inbound: int = 0
    total_outbound: int = 0
    avg_response_time: float | None = None
    last_message_ts: float | None = None
    last_direction: str | None = None


class Prediction(BaseModel):
    counterparty_id: str
    display_name: str | None = None
    p_within_1h: float = 0.0
    p_within_6h: float = 0.0
    p_within_24h: float = 0.0
    likely_within_seconds: float = 0.0  # 80% confidence CDF threshold
    likely_within: str = ""  # human-readable, e.g. "~25 min"
    likely_windows: list[str] = []
    current_bin: int = 0
    last_contact_ts: float | None = None
    direction_of_last: str | None = None
    candidate_messages: list[str] = []
    updated_at: float | None = None
