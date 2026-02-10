"""EventStore: SQLite-backed event storage with WAL mode."""

from __future__ import annotations

import sqlite3
from importlib.resources import files
from pathlib import Path
from typing import Iterator

from life_predictor.constants import DB_PATH
from life_predictor.store.models import CounterpartyStats, Event


class EventStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        schema_path = files("life_predictor.store").joinpath("schema.sql")
        sql = schema_path.read_text()
        self._conn.executescript(sql)

    def insert(self, event: Event) -> int:
        cur = self._conn.execute(
            """INSERT OR IGNORE INTO events
               (source, source_id, ts, direction, counterparty_id,
                display_name, thread_id, is_group, text_hash, text)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event.source,
                event.source_id,
                event.ts,
                event.direction,
                event.counterparty_id,
                event.display_name,
                event.thread_id,
                int(event.is_group),
                event.text_hash,
                event.text,
            ),
        )
        self._conn.commit()
        return cur.lastrowid or 0

    def batch_insert(self, events: list[Event]) -> int:
        inserted = 0
        for batch_start in range(0, len(events), 500):
            batch = events[batch_start : batch_start + 500]
            cur = self._conn.executemany(
                """INSERT OR IGNORE INTO events
                   (source, source_id, ts, direction, counterparty_id,
                    display_name, thread_id, is_group, text_hash, text)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        e.source,
                        e.source_id,
                        e.ts,
                        e.direction,
                        e.counterparty_id,
                        e.display_name,
                        e.thread_id,
                        int(e.is_group),
                        e.text_hash,
                        e.text,
                    )
                    for e in batch
                ],
            )
            inserted += cur.rowcount
            self._conn.commit()
        return inserted

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM events").fetchone()
        return row[0]

    def query_response_pairs(
        self, counterparty_id: str | None = None
    ) -> list[tuple[Event, Event]]:
        """Find outbound->inbound response pairs for a counterparty (or all)."""
        where = ""
        params: tuple = ()
        if counterparty_id:
            where = "WHERE counterparty_id = ?"
            params = (counterparty_id,)

        rows = self._conn.execute(
            f"""SELECT * FROM events {where}
                ORDER BY counterparty_id, ts""",
            params,
        ).fetchall()

        pairs = []
        prev: dict | None = None
        for row in rows:
            cur = dict(row)
            if (
                prev
                and prev["counterparty_id"] == cur["counterparty_id"]
                and prev["direction"] == "outbound"
                and cur["direction"] == "inbound"
            ):
                pairs.append(
                    (Event(**_row_to_dict(prev)), Event(**_row_to_dict(cur)))
                )
            prev = cur
        return pairs

    def get_counterparty_stats(self, counterparty_id: str) -> CounterpartyStats:
        row = self._conn.execute(
            """SELECT
                counterparty_id,
                MAX(display_name) as display_name,
                COUNT(*) as total_messages,
                SUM(CASE WHEN direction='inbound' THEN 1 ELSE 0 END) as total_inbound,
                SUM(CASE WHEN direction='outbound' THEN 1 ELSE 0 END) as total_outbound,
                MAX(ts) as last_message_ts
               FROM events WHERE counterparty_id = ?
               GROUP BY counterparty_id""",
            (counterparty_id,),
        ).fetchone()
        if not row:
            return CounterpartyStats(counterparty_id=counterparty_id)
        d = dict(row)
        # Get last direction
        last = self._conn.execute(
            "SELECT direction FROM events WHERE counterparty_id = ? ORDER BY ts DESC LIMIT 1",
            (counterparty_id,),
        ).fetchone()
        d["last_direction"] = last["direction"] if last else None
        return CounterpartyStats(**d)

    def get_active_counterparties(self, since_ts: float) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT counterparty_id FROM events WHERE ts > ?",
            (since_ts,),
        ).fetchall()
        return [r["counterparty_id"] for r in rows]

    def iter_events(
        self, counterparty_id: str | None = None, since_ts: float | None = None
    ) -> Iterator[Event]:
        clauses = []
        params: list = []
        if counterparty_id:
            clauses.append("counterparty_id = ?")
            params.append(counterparty_id)
        if since_ts is not None:
            clauses.append("ts > ?")
            params.append(since_ts)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        for row in self._conn.execute(
            f"SELECT * FROM events {where} ORDER BY ts", params
        ):
            yield Event(**_row_to_dict(dict(row)))

    def get_recent_thread(self, counterparty_id: str, limit: int = 10) -> list[Event]:
        rows = self._conn.execute(
            """SELECT * FROM events WHERE counterparty_id = ?
               ORDER BY ts DESC LIMIT ?""",
            (counterparty_id, limit),
        ).fetchall()
        return [Event(**_row_to_dict(dict(r))) for r in reversed(rows)]

    def close(self) -> None:
        self._conn.close()


def _row_to_dict(row: dict) -> dict:
    """Convert a sqlite Row dict to an Event-compatible dict."""
    row["is_group"] = bool(row.get("is_group", 0))
    return row
