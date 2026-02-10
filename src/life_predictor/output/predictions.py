"""Prediction output: generate and write predictions.json atomically."""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import numpy as np

from life_predictor.constants import (
    ACTIVE_CONTACT_WINDOW,
    FILE_PERMS,
    HAZARD_BIN_EDGES,
    PREDICTIONS_PATH,
)
from life_predictor.features.extractor import extract_features
from life_predictor.models.adapters import CounterpartyAdapter
from life_predictor.models.timing import DiscreteHazardModel
from life_predictor.store.database import EventStore
from life_predictor.store.models import Prediction

logger = logging.getLogger(__name__)

BIN_LABELS = ["<5m", "5-30m", "30m-2h", "2-6h", "6-24h", "1-7d", ">7d"]


class PredictionWriter:
    def __init__(
        self,
        store: EventStore | None = None,
        model: DiscreteHazardModel | None = None,
        output_path: Path | None = None,
    ):
        self.store = store or EventStore()
        self.model = model or DiscreteHazardModel()
        self.output_path = output_path or PREDICTIONS_PATH

    def generate_predictions(self) -> list[Prediction]:
        """Generate predictions for all active contacts."""
        now = time.time()
        since = now - ACTIVE_CONTACT_WINDOW
        active = self.store.get_active_counterparties(since)
        logger.info("Generating predictions for %d active contacts", len(active))

        predictions = []
        for cid in active:
            stats = self.store.get_counterparty_stats(cid)
            thread = self.store.get_recent_thread(cid, limit=20)
            if not thread:
                continue

            last_event = thread[-1]

            # Build a synthetic "current" feature vector
            # Use the last message as the "outbound" reference point
            dummy_inbound = last_event  # placeholder
            features = extract_features(
                last_event,
                dummy_inbound,
                thread,
                stats.avg_response_time,
            )

            # Get global model prediction
            probs = self.model.predict_proba(features.reshape(1, -1))[0]

            # Blend with adapter
            adapter = CounterpartyAdapter.load(cid)
            if adapter.n_observations > 0:
                probs = adapter.blend(probs)

            cumulative = self.model.cumulative_proba(probs)
            current_bin = int(np.argmax(probs))

            # Determine likely windows
            top_bins = np.argsort(probs)[::-1][:3]
            likely_windows = [BIN_LABELS[b] for b in top_bins if probs[b] > 0.1]

            predictions.append(
                Prediction(
                    counterparty_id=cid,
                    display_name=stats.display_name,
                    p_within_1h=cumulative["p_within_1h"],
                    p_within_6h=cumulative["p_within_6h"],
                    p_within_24h=cumulative["p_within_24h"],
                    likely_windows=likely_windows,
                    current_bin=current_bin,
                    last_contact_ts=stats.last_message_ts,
                    direction_of_last=stats.last_direction,
                    candidate_messages=[],
                    updated_at=now,
                )
            )

        return predictions

    def write_predictions(self, predictions: list[Prediction] | None = None) -> None:
        """Write predictions.json atomically."""
        if predictions is None:
            predictions = self.generate_predictions()

        output = {
            "generated_at": time.time(),
            "version": "0.1.0",
            "predictions": [p.model_dump() for p in predictions],
        }

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.output_path.with_suffix(".tmp")
        with open(tmp_path, "w") as f:
            json.dump(output, f, indent=2)
        os.replace(tmp_path, self.output_path)
        os.chmod(self.output_path, FILE_PERMS)
        logger.info("Wrote %d predictions to %s", len(predictions), self.output_path)

    def load_predictions(self) -> list[Prediction]:
        """Load predictions from predictions.json."""
        if not self.output_path.exists():
            return []
        with open(self.output_path) as f:
            data = json.load(f)
        return [Prediction(**p) for p in data.get("predictions", [])]
