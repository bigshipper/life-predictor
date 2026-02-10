"""Temporal feature helpers: cyclical encoding, time deltas."""

from __future__ import annotations

import math


def sin_cos_encode(value: float, period: float) -> tuple[float, float]:
    """Encode a cyclic value as (sin, cos) pair."""
    angle = 2 * math.pi * value / period
    return math.sin(angle), math.cos(angle)


def hour_of_day(ts: float) -> float:
    """Extract fractional hour of day from unix timestamp (local time)."""
    import time

    t = time.localtime(ts)
    return t.tm_hour + t.tm_min / 60.0


def day_of_week(ts: float) -> float:
    """Extract day of week (0=Monday) from unix timestamp."""
    import time

    return float(time.localtime(ts).tm_wday)
