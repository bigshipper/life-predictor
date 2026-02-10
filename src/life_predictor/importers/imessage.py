"""iMessage importer: reads from ~/Library/Messages/chat.db (read-only)."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from life_predictor.config import Config
from life_predictor.constants import APPLE_EPOCH_OFFSET, IMESSAGE_DM_STYLE, IMESSAGE_GROUP_STYLE
from life_predictor.importers.base import BaseImporter
from life_predictor.privacy.redactor import redact_for_storage
from life_predictor.store.database import EventStore
from life_predictor.store.models import Event

logger = logging.getLogger(__name__)

CHAT_DB_PATH = Path.home() / "Library" / "Messages" / "chat.db"

# Query to extract messages with handle and chat info
MESSAGES_QUERY = """
SELECT
    m.ROWID as rowid,
    m.text as text,
    m.date as date,
    m.is_from_me as is_from_me,
    m.handle_id as handle_id,
    h.id as handle_identifier,
    c.chat_identifier as chat_identifier,
    c.style as chat_style,
    c.display_name as chat_display_name
FROM message m
LEFT JOIN handle h ON m.handle_id = h.ROWID
LEFT JOIN chat_message_join cmj ON m.ROWID = cmj.message_id
LEFT JOIN chat c ON cmj.chat_id = c.ROWID
WHERE m.text IS NOT NULL
  AND m.text != ''
  AND m.item_type = 0
  AND m.associated_message_type = 0
  AND m.ROWID > ?
ORDER BY m.ROWID
"""


def apple_ts_to_unix(apple_date: int) -> float:
    """Convert Apple nanosecond timestamp to Unix timestamp."""
    return apple_date / 1e9 + APPLE_EPOCH_OFFSET


class IMessageImporter(BaseImporter):
    source_name = "imessage"

    def __init__(
        self,
        store: EventStore,
        config: Config | None = None,
        chat_db_path: Path | None = None,
        **kwargs,
    ):
        super().__init__(store, **kwargs)
        self.chat_db_path = chat_db_path or CHAT_DB_PATH
        self.config = config
        self.opt_in_text = config.privacy.store_full_text if config else False

    def _open_db(self) -> sqlite3.Connection:
        """Open chat.db as read-only."""
        uri = f"file:{self.chat_db_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def check_access(self) -> bool:
        """Check if we can read chat.db (Full Disk Access required)."""
        try:
            conn = self._open_db()
            conn.execute("SELECT COUNT(*) FROM message")
            conn.close()
            return True
        except (sqlite3.OperationalError, PermissionError):
            return False

    def fetch_events(self, cursor: int | str | None = None) -> list[Event]:
        cursor_val = int(cursor) if cursor is not None else 0

        try:
            conn = self._open_db()
        except sqlite3.OperationalError as e:
            logger.error(
                "Cannot open chat.db. Ensure Full Disk Access is granted: %s", e
            )
            raise SystemExit(
                "Error: Cannot read iMessage database.\n"
                "Grant Full Disk Access to Terminal in:\n"
                "  System Settings > Privacy & Security > Full Disk Access"
            ) from e

        rows = conn.execute(MESSAGES_QUERY, (cursor_val,)).fetchall()
        conn.close()

        events = []
        for row in rows:
            text = row["text"]
            if not text or not text.strip():
                continue

            stored_text, text_hash = redact_for_storage(text, self.opt_in_text)

            direction = "outbound" if row["is_from_me"] else "inbound"
            chat_style = row["chat_style"]
            is_group = chat_style == IMESSAGE_GROUP_STYLE

            # Determine counterparty_id
            if is_group:
                counterparty_id = row["chat_identifier"] or "unknown_group"
            else:
                counterparty_id = row["handle_identifier"] or "unknown"

            display_name = row["chat_display_name"] if is_group else None
            thread_id = row["chat_identifier"]
            ts = apple_ts_to_unix(row["date"])

            events.append(
                Event(
                    source="imessage",
                    source_id=str(row["rowid"]),
                    ts=ts,
                    direction=direction,
                    counterparty_id=counterparty_id,
                    display_name=display_name,
                    thread_id=thread_id,
                    is_group=is_group,
                    text_hash=text_hash,
                    text=stored_text,
                )
            )

        logger.info("Fetched %d iMessage events (cursor > %d)", len(events), cursor_val)
        return events
