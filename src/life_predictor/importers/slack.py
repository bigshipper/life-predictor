"""Slack importer: reads from Slack Web API with user token."""

from __future__ import annotations

import logging
import time

import httpx

from life_predictor.config import Config
from life_predictor.importers.base import BaseImporter
from life_predictor.privacy.redactor import redact_for_storage
from life_predictor.store.database import EventStore
from life_predictor.store.models import Event

logger = logging.getLogger(__name__)

# Tier 3 rate limit: 50+ requests per minute, be conservative
RATE_LIMIT_DELAY = 1.5  # seconds between API calls


class SlackImporter(BaseImporter):
    source_name = "slack"

    def __init__(
        self,
        store: EventStore,
        config: Config | None = None,
        **kwargs,
    ):
        super().__init__(store, **kwargs)
        self.config = config
        self.opt_in_text = config.privacy.store_full_text if config else False
        self.token = config.slack.token if config else ""
        self._my_user_id: str | None = None

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def _get_my_user_id(self, client: httpx.Client) -> str:
        if self._my_user_id:
            return self._my_user_id
        resp = client.get("https://slack.com/api/auth.test", headers=self._headers())
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Slack auth.test failed: {data.get('error')}")
        self._my_user_id = data["user_id"]
        return self._my_user_id

    def _get_conversations(self, client: httpx.Client) -> list[dict]:
        """Get list of DM and group DM conversations."""
        conversations = []
        cursor = None
        while True:
            params: dict = {
                "types": "im,mpim",
                "limit": 200,
            }
            if cursor:
                params["cursor"] = cursor

            resp = client.get(
                "https://slack.com/api/conversations.list",
                headers=self._headers(),
                params=params,
            )
            data = resp.json()
            if not data.get("ok"):
                logger.error("conversations.list failed: %s", data.get("error"))
                break

            conversations.extend(data.get("channels", []))

            cursor = data.get("response_metadata", {}).get("next_cursor")
            if not cursor:
                break
            time.sleep(RATE_LIMIT_DELAY)

        return conversations

    def _get_history(
        self, client: httpx.Client, channel_id: str, oldest: str = "0"
    ) -> list[dict]:
        """Get message history for a channel with cursor pagination."""
        messages = []
        cursor = None
        while True:
            params: dict = {
                "channel": channel_id,
                "limit": 200,
                "oldest": oldest,
            }
            if cursor:
                params["cursor"] = cursor

            resp = client.get(
                "https://slack.com/api/conversations.history",
                headers=self._headers(),
                params=params,
            )
            data = resp.json()
            if not data.get("ok"):
                logger.error(
                    "conversations.history failed for %s: %s",
                    channel_id,
                    data.get("error"),
                )
                break

            messages.extend(data.get("messages", []))

            if not data.get("has_more"):
                break
            cursor = data.get("response_metadata", {}).get("next_cursor")
            if not cursor:
                break
            time.sleep(RATE_LIMIT_DELAY)

        return messages

    def fetch_events(self, cursor: int | str | None = None) -> list[Event]:
        if not self.token:
            logger.warning("Slack token not configured")
            return []

        oldest = str(cursor) if cursor else "0"

        with httpx.Client(timeout=30) as client:
            my_id = self._get_my_user_id(client)
            conversations = self._get_conversations(client)
            logger.info("Found %d Slack conversations", len(conversations))

            events = []
            for conv in conversations:
                channel_id = conv["id"]
                is_group = conv.get("is_mpim", False)

                messages = self._get_history(client, channel_id, oldest=oldest)
                time.sleep(RATE_LIMIT_DELAY)

                for msg in messages:
                    if msg.get("subtype"):
                        continue  # Skip system messages
                    text = msg.get("text", "")
                    if not text.strip():
                        continue

                    user = msg.get("user", "")
                    ts = float(msg.get("ts", 0))
                    if ts == 0:
                        continue

                    direction = "outbound" if user == my_id else "inbound"

                    # Counterparty: for DMs, the other user; for groups, channel ID
                    if is_group:
                        counterparty_id = channel_id
                    else:
                        counterparty_id = conv.get("user", user)

                    stored_text, text_hash = redact_for_storage(text, self.opt_in_text)

                    events.append(
                        Event(
                            source="slack",
                            source_id=f"{channel_id}:{msg['ts']}",
                            ts=ts,
                            direction=direction,
                            counterparty_id=counterparty_id,
                            thread_id=channel_id,
                            is_group=is_group,
                            text_hash=text_hash,
                            text=stored_text,
                        )
                    )

        logger.info("Fetched %d Slack events", len(events))
        return events

    def run(self) -> int:
        """Override to use float cursor (Slack timestamps)."""
        cursor = self.get_cursor()
        events = self.fetch_events(cursor)
        if not events:
            return 0
        inserted = self.store.batch_insert(events)
        # Cursor is the max Slack timestamp
        max_ts = max(e.ts for e in events)
        self.set_cursor(str(max_ts))
        return inserted
