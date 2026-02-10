"""Email importer: reads from macOS Mail.app SQLite or IMAP."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from life_predictor.config import Config
from life_predictor.importers.base import BaseImporter
from life_predictor.privacy.redactor import redact_for_storage
from life_predictor.store.database import EventStore
from life_predictor.store.models import Event

logger = logging.getLogger(__name__)

# macOS Mail.app stores its index here (versioned)
MAIL_DB_GLOBS = sorted(Path.home().glob("Library/Mail/V*/MailData/Envelope Index"))


def _find_mail_db() -> Path | None:
    candidates = sorted(Path.home().glob("Library/Mail/V*/MailData/Envelope Index"))
    return candidates[-1] if candidates else None


# Simplified query for Mail.app Envelope Index
MAIL_QUERY = """
SELECT
    m.ROWID as rowid,
    m.date_sent as date_sent,
    m.subject as subject,
    m.sender as sender,
    a.address as recipient_address,
    m.read as is_read
FROM messages m
LEFT JOIN addresses a ON m.ROWID = a.message_id AND a.type = 0
WHERE m.ROWID > ?
ORDER BY m.ROWID
"""


class EmailImporter(BaseImporter):
    source_name = "email"

    def __init__(
        self,
        store: EventStore,
        config: Config | None = None,
        **kwargs,
    ):
        super().__init__(store, **kwargs)
        self.config = config
        self.opt_in_text = config.privacy.store_full_text if config else False
        self.strategy = config.email.strategy if config else "mailapp"

    def fetch_events(self, cursor: int | str | None = None) -> list[Event]:
        if self.strategy == "mailapp":
            return self._fetch_mailapp(cursor)
        elif self.strategy == "imap":
            return self._fetch_imap(cursor)
        else:
            logger.error("Unknown email strategy: %s", self.strategy)
            return []

    def _fetch_mailapp(self, cursor: int | str | None = None) -> list[Event]:
        db_path = _find_mail_db()
        if not db_path:
            logger.warning("Mail.app database not found")
            return []

        cursor_val = int(cursor) if cursor is not None else 0

        try:
            uri = f"file:{db_path}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            conn.row_factory = sqlite3.Row
        except sqlite3.OperationalError as e:
            logger.error("Cannot open Mail.app database: %s", e)
            return []

        events = []
        try:
            rows = conn.execute(MAIL_QUERY, (cursor_val,)).fetchall()
        except sqlite3.OperationalError as e:
            logger.error("Mail.app query failed (schema mismatch?): %s", e)
            conn.close()
            return []

        # Determine "my" email addresses from sent messages
        my_addresses: set[str] = set()
        try:
            sent_rows = conn.execute(
                "SELECT DISTINCT sender FROM messages WHERE mailbox_id IN "
                "(SELECT ROWID FROM mailboxes WHERE type = 1) LIMIT 100"
            ).fetchall()
            for r in sent_rows:
                if r["sender"]:
                    my_addresses.add(r["sender"].lower())
        except sqlite3.OperationalError:
            pass
        conn.close()

        for row in rows:
            sender = (row["sender"] or "").strip()
            subject = row["subject"] or ""
            if not subject and not sender:
                continue

            # Determine direction
            is_from_me = sender.lower() in my_addresses if my_addresses else False
            direction = "outbound" if is_from_me else "inbound"

            counterparty = row["recipient_address"] if is_from_me else sender
            if not counterparty:
                counterparty = sender or "unknown"

            text = subject  # Use subject as proxy for email content
            stored_text, text_hash = redact_for_storage(text, self.opt_in_text)

            ts = float(row["date_sent"]) if row["date_sent"] else 0.0
            if ts == 0.0:
                continue

            events.append(
                Event(
                    source="email",
                    source_id=str(row["rowid"]),
                    ts=ts,
                    direction=direction,
                    counterparty_id=counterparty.lower(),
                    thread_id=None,
                    is_group=False,
                    text_hash=text_hash,
                    text=stored_text,
                )
            )

        logger.info("Fetched %d email events (cursor > %d)", len(events), cursor_val)
        return events

    def _fetch_imap(self, cursor: int | str | None = None) -> list[Event]:
        """Fetch emails via IMAP (optional, requires config)."""
        import email
        import imaplib

        if not self.config or not self.config.email.imap_host:
            logger.warning("IMAP not configured")
            return []

        try:
            mail = imaplib.IMAP4_SSL(self.config.email.imap_host)
            mail.login(self.config.email.imap_user, self.config.email.imap_token)
            mail.select("INBOX", readonly=True)

            # Search for recent messages
            _, msg_ids = mail.search(None, "ALL")
            if not msg_ids[0]:
                mail.logout()
                return []

            ids = msg_ids[0].split()
            # Only process messages after cursor
            cursor_val = int(cursor) if cursor is not None else 0
            ids_to_process = [i for i in ids if int(i) > cursor_val]

            events = []
            for msg_id in ids_to_process[-1000:]:  # Limit batch size
                _, data = mail.fetch(msg_id, "(RFC822)")
                if not data or not data[0]:
                    continue
                raw = data[0][1]
                msg = email.message_from_bytes(raw)

                sender = msg.get("From", "")
                subject = msg.get("Subject", "")
                date_str = msg.get("Date", "")

                if not subject:
                    continue

                # Parse date
                from email.utils import parsedate_to_datetime

                try:
                    dt = parsedate_to_datetime(date_str)
                    ts = dt.timestamp()
                except (TypeError, ValueError):
                    continue

                stored_text, text_hash = redact_for_storage(subject, self.opt_in_text)

                events.append(
                    Event(
                        source="email",
                        source_id=msg_id.decode() if isinstance(msg_id, bytes) else str(msg_id),
                        ts=ts,
                        direction="inbound",  # INBOX = inbound
                        counterparty_id=sender.lower(),
                        thread_id=msg.get("In-Reply-To"),
                        is_group=False,
                        text_hash=text_hash,
                        text=stored_text,
                    )
                )

            mail.logout()
            logger.info("Fetched %d IMAP email events", len(events))
            return events

        except Exception:
            logger.exception("IMAP fetch failed")
            return []
