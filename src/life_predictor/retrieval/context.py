"""Context builder: assemble thread history + similar messages for generation."""

from __future__ import annotations

import logging

from life_predictor.retrieval.embeddings import embed_single
from life_predictor.retrieval.index import RetrievalIndex
from life_predictor.store.database import EventStore

logger = logging.getLogger(__name__)


class ContextBuilder:
    """Builds context for message generation from thread history and similar exchanges."""

    def __init__(
        self,
        store: EventStore | None = None,
        index: RetrievalIndex | None = None,
    ):
        self.store = store or EventStore()
        self.index = index or RetrievalIndex()

    def build_context(
        self,
        counterparty_id: str,
        thread_limit: int = 10,
        similar_limit: int = 5,
    ) -> dict:
        """Build context dict with thread_messages and similar_exchanges."""
        # Get recent thread
        thread = self.store.get_recent_thread(counterparty_id, limit=thread_limit)

        thread_messages = []
        for e in thread:
            role = "you" if e.direction == "outbound" else "them"
            text = e.text or f"[message hash: {e.text_hash[:8]}...]"
            thread_messages.append({"role": role, "text": text})

        # Find similar exchanges via embedding search
        similar_exchanges = []
        if thread and self.index.size > 0:
            # Use the last message as the query
            last_text = thread[-1].text
            if last_text:
                query_emb = embed_single(last_text)
                results = self.index.search(query_emb, k=similar_limit)
                for r in results:
                    if r["text_preview"]:
                        similar_exchanges.append(r["text_preview"])

        return {
            "counterparty_id": counterparty_id,
            "thread_messages": thread_messages,
            "similar_exchanges": similar_exchanges,
        }

    def format_for_prompt(self, context: dict) -> str:
        """Format context into a string suitable for an LLM prompt."""
        parts = []

        parts.append("Recent conversation:")
        for msg in context["thread_messages"]:
            parts.append(f"  {msg['role']}: {msg['text']}")

        if context["similar_exchanges"]:
            parts.append("\nSimilar past exchanges:")
            for ex in context["similar_exchanges"]:
                parts.append(f"  - {ex}")

        return "\n".join(parts)
