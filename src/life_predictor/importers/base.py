"""Base class for all importers."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path

from life_predictor.constants import STATE_PATH
from life_predictor.store.database import EventStore
from life_predictor.store.models import Event


class BaseImporter(ABC):
    source_name: str = ""

    def __init__(self, store: EventStore, state_path: Path | None = None):
        self.store = store
        self.state_path = state_path or STATE_PATH
        self._state = self._load_state()

    def _load_state(self) -> dict:
        if self.state_path.exists():
            with open(self.state_path) as f:
                return json.load(f)
        return {}

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.state_path, "w") as f:
            json.dump(self._state, f, indent=2)

    def get_cursor(self) -> int | str | None:
        return self._state.get(f"{self.source_name}_cursor")

    def set_cursor(self, cursor: int | str) -> None:
        self._state[f"{self.source_name}_cursor"] = cursor
        self._save_state()

    @abstractmethod
    def fetch_events(self, cursor: int | str | None = None) -> list[Event]:
        """Fetch events from the source, starting after cursor."""

    def run(self) -> int:
        """Run a full or incremental import. Returns count of new events."""
        cursor = self.get_cursor()
        events = self.fetch_events(cursor)
        if not events:
            return 0
        inserted = self.store.batch_insert(events)
        # Update cursor to the max source_id imported
        max_cursor = max(int(e.source_id) for e in events)
        self.set_cursor(max_cursor)
        return inserted
