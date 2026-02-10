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


def _find_mail_db() -> Path | None:
    candidates = sorted(Path.home().glob("Library/Mail/V*/MailData/Envelope Index"))
    return candidates[-1] if candidates else None


# Mail.app V10 schema: sender/subject are FK integers into addresses/subjects tables.
# Mailbox URL contains "Sent" for outbound messages.
MAIL_QUERY = """
SELECT
    m.ROWID as rowid,
    m.date_sent as date_sent,
    s.subject as subject_text,
    sender_addr.address as sender_address,
    m.mailbox as mailbox_id,
    mb.url as mailbox_url,
    m.conversation_id as conversation_id
FROM messages m
LEFT JOIN subjects s ON m.subject = s.ROWID
LEFT JOIN addresses sender_addr ON m.sender = sender_addr.ROWID
LEFT JOIN mailboxes mb ON m.mailbox = mb.ROWID
WHERE m.ROWID > ?
  AND m.deleted = 0
ORDER BY m.ROWID
"""

# Get recipient address for outbound messages
RECIPIENT_QUERY = """
SELECT a.address
FROM recipients r
JOIN addresses a ON r.address = a.ROWID
WHERE r.message = ? AND r.type = 0
LIMIT 1
"""

# Detect "my" addresses: high-frequency senders (100+) who also appear as recipients.
# This reliably identifies your own email addresses even with Gmail's "All Mail" layout,
# filtering out newsletters (which send a lot but never appear as recipients).
MY_ADDRESSES_QUERY = """
SELECT a.address
FROM messages m
JOIN addresses a ON m.sender = a.ROWID
WHERE a.ROWID IN (SELECT DISTINCT r.address FROM recipients r)
GROUP BY a.address
HAVING COUNT(*) >= 100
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

        # Discover "my" email addresses from Sent mailboxes
        my_addresses: set[str] = set()
        try:
            for row in conn.execute(MY_ADDRESSES_QUERY).fetchall():
                if row["address"]:
                    my_addresses.add(row["address"].lower())
        except sqlite3.OperationalError as e:
            logger.warning("Could not detect sent addresses: %s", e)

        logger.info("Detected %d 'my' email addresses", len(my_addresses))

        # Fetch messages
        try:
            rows = conn.execute(MAIL_QUERY, (cursor_val,)).fetchall()
        except sqlite3.OperationalError as e:
            logger.error("Mail.app query failed: %s", e)
            conn.close()
            return []

        events = []
        for row in rows:
            sender = (row["sender_address"] or "").strip().lower()
            subject = row["subject_text"] or ""
            mailbox_url = row["mailbox_url"] or ""
            ts = row["date_sent"]

            if not ts or ts == 0:
                continue

            # Determine direction: Sent/Drafts mailbox or sender is us
            is_sent_mailbox = "sent" in mailbox_url.lower()
            is_from_me = is_sent_mailbox or (sender in my_addresses)
            direction = "outbound" if is_from_me else "inbound"

            # Determine counterparty
            if is_from_me:
                # For outbound, counterparty is the recipient
                recip_row = conn.execute(RECIPIENT_QUERY, (row["rowid"],)).fetchone()
                counterparty = recip_row["address"].lower() if recip_row and recip_row["address"] else "unknown"
            else:
                counterparty = sender if sender else "unknown"

            if counterparty == "unknown":
                continue

            # Use subject as text proxy
            if subject:
                stored_text, text_hash = redact_for_storage(subject, self.opt_in_text)
            else:
                stored_text, text_hash = None, ""

            # conversation_id for threading
            conv_id = str(row["conversation_id"]) if row["conversation_id"] else None

            events.append(
                Event(
                    source="email",
                    source_id=str(row["rowid"]),
                    ts=float(ts),
                    direction=direction,
                    counterparty_id=counterparty,
                    thread_id=conv_id,
                    is_group=False,
                    text_hash=text_hash,
                    text=stored_text,
                )
            )

        conn.close()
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

            _, msg_ids = mail.search(None, "ALL")
            if not msg_ids[0]:
                mail.logout()
                return []

            ids = msg_ids[0].split()
            cursor_val = int(cursor) if cursor is not None else 0
            ids_to_process = [i for i in ids if int(i) > cursor_val]

            events = []
            for msg_id in ids_to_process[-1000:]:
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
                        direction="inbound",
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
