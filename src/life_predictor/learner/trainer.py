"""Batch trainer: extract response pairs, fit global model + adapters."""

from __future__ import annotations

import logging
import time
from collections import defaultdict

import numpy as np

from life_predictor.constants import ACTIVE_CONTACT_WINDOW, DB_PATH
from life_predictor.features.extractor import assign_bin, extract_features
from life_predictor.models.adapters import CounterpartyAdapter
from life_predictor.models.timing import DiscreteHazardModel
from life_predictor.output.predictions import PredictionWriter
from life_predictor.store.database import EventStore

logger = logging.getLogger(__name__)


class BatchTrainer:
    def __init__(self, store: EventStore | None = None):
        self.store = store or EventStore()
        self.model = DiscreteHazardModel()

    def run(self) -> None:
        """Full batch training pipeline."""
        logger.info("Starting batch training...")
        start = time.time()

        # 1. Extract all response pairs
        pairs = self.store.query_response_pairs()
        if not pairs:
            logger.warning("No response pairs found. Import messages first.")
            return

        logger.info("Found %d response pairs", len(pairs))

        # 2. Build per-counterparty event lists for context
        counterparty_events: dict[str, list] = defaultdict(list)
        for event in self.store.iter_events():
            counterparty_events[event.counterparty_id].append(event)

        # 3. Compute per-counterparty avg response times
        counterparty_avg_rt: dict[str, float] = {}
        counterparty_pairs: dict[str, list] = defaultdict(list)
        for outbound, inbound in pairs:
            rt = inbound.ts - outbound.ts
            counterparty_pairs[outbound.counterparty_id].append(rt)

        for cid, rts in counterparty_pairs.items():
            counterparty_avg_rt[cid] = sum(rts) / len(rts)

        # 4. Extract features and labels
        X_list = []
        y_list = []
        pair_counterparties = []

        for outbound, inbound in pairs:
            rt = inbound.ts - outbound.ts
            if rt <= 0:
                continue
            bin_idx = assign_bin(rt)
            thread = counterparty_events.get(outbound.counterparty_id, [])
            avg_rt = counterparty_avg_rt.get(outbound.counterparty_id)

            features = extract_features(outbound, inbound, thread, avg_rt)
            X_list.append(features)
            y_list.append(bin_idx)
            pair_counterparties.append(outbound.counterparty_id)

        X = np.array(X_list)
        y = np.array(y_list)
        logger.info("Feature matrix: %s, labels: %s", X.shape, np.bincount(y, minlength=7))

        # 5. Train global model
        self.model.fit(X, y)
        self.model.save()

        # 6. Train per-counterparty adapters
        adapter_count = 0
        for cid in set(pair_counterparties):
            adapter = CounterpartyAdapter(cid)
            for (outbound, inbound), pc in zip(pairs, pair_counterparties):
                if pc == cid:
                    rt = inbound.ts - outbound.ts
                    if rt > 0:
                        adapter.update(assign_bin(rt))
            adapter.save()
            adapter_count += 1

        logger.info("Trained %d per-counterparty adapters", adapter_count)

        # 7. Generate predictions
        writer = PredictionWriter(store=self.store, model=self.model)
        writer.write_predictions()

        elapsed = time.time() - start
        logger.info("Batch training complete in %.1fs", elapsed)
