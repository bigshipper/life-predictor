"""Feature extraction: 16-dimensional vector per response pair."""

from __future__ import annotations

import math
import time as time_mod
from typing import TYPE_CHECKING

import numpy as np

from life_predictor.constants import HAZARD_BIN_EDGES, HAZARD_N_BINS
from life_predictor.features.temporal import day_of_week, hour_of_day, sin_cos_encode

if TYPE_CHECKING:
    from life_predictor.store.models import Event


def assign_bin(response_time_seconds: float) -> int:
    """Assign a response time to a hazard bin index (0..6)."""
    for i in range(HAZARD_N_BINS):
        if response_time_seconds < HAZARD_BIN_EDGES[i + 1]:
            return i
    return HAZARD_N_BINS - 1


def extract_features(
    outbound: "Event",
    inbound: "Event",
    thread_events: list["Event"] | None = None,
    counterparty_avg_response: float | None = None,
    prediction_ts: float | None = None,
) -> np.ndarray:
    """Extract a 16-dimensional feature vector from an outbound->inbound pair.

    Features (last message context):
      0-1: sin/cos of hour of day of last message (÷24)
      2-3: sin/cos of day of week of last message (÷7)
      4:   log1p(time_since_last_inbound) — time from last inbound before this outbound
      5:   log1p(time_since_last_outbound) — time from previous outbound
      6:   who_sent_last (0=them, 1=us)
      7:   burstiness (msgs in last hour / mean msg rate)
      8:   conversation_active (last exchange < 30min)
      9:   log1p(thread_length)
      10:  log1p(avg_response_time_for_counterparty)
      11:  is_group (0/1)

    Features (current context — used at both train and predict time):
      12-13: sin/cos of hour of day at prediction time (÷24)
      14-15: sin/cos of day of week at prediction time (÷7)

    During training, prediction_ts defaults to the inbound (response) timestamp.
    During inference, prediction_ts should be time.time() (now).
    """
    features = np.zeros(16, dtype=np.float32)

    # --- Last message context (0-11) ---

    # Cyclical time encoding based on outbound message timestamp
    hour = hour_of_day(outbound.ts)
    dow = day_of_week(outbound.ts)
    features[0], features[1] = sin_cos_encode(hour, 24.0)
    features[2], features[3] = sin_cos_encode(dow, 7.0)

    # Time deltas from thread context
    if thread_events:
        last_inbound_ts = None
        last_outbound_ts = None
        msgs_last_hour = 0
        for e in thread_events:
            if e.ts >= outbound.ts:
                break
            if e.direction == "inbound":
                last_inbound_ts = e.ts
            else:
                last_outbound_ts = e.ts
            if outbound.ts - e.ts < 3600:
                msgs_last_hour += 1

        if last_inbound_ts is not None:
            features[4] = math.log1p(outbound.ts - last_inbound_ts)
        if last_outbound_ts is not None:
            features[5] = math.log1p(outbound.ts - last_outbound_ts)

        # who_sent_last
        prev_events = [e for e in thread_events if e.ts < outbound.ts]
        if prev_events:
            features[6] = 1.0 if prev_events[-1].direction == "outbound" else 0.0

        # burstiness
        total_span = outbound.ts - thread_events[0].ts if thread_events else 1.0
        mean_rate = len(thread_events) / max(total_span / 3600, 1.0)
        features[7] = msgs_last_hour / max(mean_rate, 0.01)

        # conversation_active
        if prev_events:
            features[8] = 1.0 if (outbound.ts - prev_events[-1].ts) < 1800 else 0.0

        # thread_length
        features[9] = math.log1p(len(thread_events))
    else:
        features[6] = 1.0  # we sent (outbound), so we sent last

    # avg_response_time for counterparty
    if counterparty_avg_response is not None:
        features[10] = math.log1p(counterparty_avg_response)

    # is_group
    features[11] = 1.0 if outbound.is_group else 0.0

    # --- Current context (12-15) ---
    # During training: use response timestamp (when the reply actually came)
    # During inference: use current time (now)
    now = prediction_ts if prediction_ts is not None else inbound.ts
    now_hour = hour_of_day(now)
    now_dow = day_of_week(now)
    features[12], features[13] = sin_cos_encode(now_hour, 24.0)
    features[14], features[15] = sin_cos_encode(now_dow, 7.0)

    return features
