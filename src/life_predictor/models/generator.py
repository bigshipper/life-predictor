"""Candidate message generator using local Ollama."""

from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

import httpx

from life_predictor.config import Config, load_config
from life_predictor.retrieval.context import ContextBuilder
from life_predictor.store.database import EventStore

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a prediction simulator. Given a conversation thread and similar past exchanges, predict what the other person is LIKELY to say next.

Rules:
- Generate exactly {count} distinct candidate messages, numbered 1-{count}
- Each candidate should be a plausible next message from the other person
- Vary the candidates: some short, some longer, different tones
- Base predictions on the conversation patterns you see
- These are PREDICTIONS/SIMULATIONS, not real messages
- Do NOT generate anything manipulative, harmful, or inappropriate
- Output ONLY the numbered candidates, nothing else"""

USER_PROMPT = """Based on this conversation context, predict what the other person will likely say next.

{context}

Generate {count} candidate predictions:"""


def _validate_ollama_url(url: str) -> bool:
    """Ensure Ollama URL points to localhost only."""
    parsed = urlparse(url)
    return parsed.hostname in ("localhost", "127.0.0.1", "::1")


class CandidateGenerator:
    def __init__(
        self,
        store: EventStore | None = None,
        config: Config | None = None,
    ):
        self.config = config or load_config()
        self.store = store or EventStore()
        self.context_builder = ContextBuilder(store=self.store)

    def generate(self, counterparty_id: str, count: int = 5) -> list[str]:
        """Generate candidate predicted messages for a counterparty."""
        if not self.config.ollama.enabled:
            logger.warning("Ollama not enabled in config")
            return []

        url = self.config.ollama.url
        if not _validate_ollama_url(url):
            logger.error("Ollama URL must be localhost, got: %s", url)
            return []

        # Build context
        context = self.context_builder.build_context(counterparty_id)
        if not context["thread_messages"]:
            logger.warning("No thread history for %s", counterparty_id)
            return []

        context_str = self.context_builder.format_for_prompt(context)

        # Call Ollama
        try:
            resp = httpx.post(
                f"{url}/api/generate",
                json={
                    "model": self.config.ollama.model,
                    "system": SYSTEM_PROMPT.format(count=count),
                    "prompt": USER_PROMPT.format(context=context_str, count=count),
                    "stream": False,
                    "options": {
                        "temperature": 0.8,
                        "top_p": 0.9,
                    },
                },
                timeout=60,
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as e:
            logger.error("Ollama request failed: %s", e)
            return []

        raw_response = data.get("response", "")
        return self._parse_candidates(raw_response, count)

    def _parse_candidates(self, text: str, expected: int) -> list[str]:
        """Parse numbered candidates from LLM response."""
        candidates = []
        # Match lines starting with a number followed by . or )
        pattern = r'^\s*\d+[.)]\s*(.+)$'
        for line in text.strip().split("\n"):
            match = re.match(pattern, line.strip())
            if match:
                candidate = match.group(1).strip().strip('"\'')
                if candidate:
                    candidates.append(candidate)

        # If parsing failed, try splitting by newlines
        if not candidates:
            for line in text.strip().split("\n"):
                line = line.strip()
                if line and not line.startswith("#"):
                    candidates.append(line)

        return candidates[:expected]
