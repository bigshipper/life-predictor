"""Privacy-aware text storage: hash by default, full text only on opt-in."""

from life_predictor.privacy.hashing import hash_text


def redact_for_storage(text: str, opt_in: bool = False) -> tuple[str | None, str]:
    """Return (stored_text, text_hash).

    If opt_in is True, both the original text and its hash are returned.
    Otherwise, only the hash is returned and stored_text is None.
    """
    h = hash_text(text)
    if opt_in:
        return text, h
    return None, h
