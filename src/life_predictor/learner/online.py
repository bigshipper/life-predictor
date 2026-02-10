"""Online updater: incremental import + partial model updates."""

from __future__ import annotations

import logging
import time
from collections import defaultdict

import numpy as np

from life_predictor.config import Config, load_config
from life_predictor.features.extractor import assign_bin, extract_features
from life_predictor.importers.imessage import IMessageImporter
from life_predictor.models.adapters import CounterpartyAdapter
from life_predictor.models.timing import DiscreteHazardModel
from life_predictor.output.predictions import PredictionWriter
from life_predictor.store.database import EventStore

logger = logging.getLogger(__name__)


class OnlineUpdater:
    def __init__(
        self,
        store: EventStore | None = None,
        model: DiscreteHazardModel | None = None,
        config: Config | None = None,
    ):
        self.config = config or load_config()
        self.store = store or EventStore()
        self.model = model or DiscreteHazardModel()
        self.model.load()  # load saved model if exists
        self._last_import_count = 0

    def import_incremental(self) -> int:
        """Run incremental import from all enabled sources."""
        total = 0
        # iMessage (always enabled)
        importer = IMessageImporter(self.store, config=self.config)
        count = importer.run()
        total += count
        if count > 0:
            logger.info("Imported %d new iMessage events", count)

        # Email (if enabled) — imported lazily to avoid circular imports
        if self.config.email.enabled:
            try:
                from life_predictor.importers.email import EmailImporter

                email_imp = EmailImporter(self.store, config=self.config)
                email_count = email_imp.run()
                total += email_count
                if email_count > 0:
                    logger.info("Imported %d new email events", email_count)
            except Exception:
                logger.exception("Email import failed")

        # Slack (if enabled)
        if self.config.slack.enabled:
            try:
                from life_predictor.importers.slack import SlackImporter

                slack_imp = SlackImporter(self.store, config=self.config)
                slack_count = slack_imp.run()
                total += slack_count
                if slack_count > 0:
                    logger.info("Imported %d new Slack events", slack_count)
            except Exception:
                logger.exception("Slack import failed")

        self._last_import_count = total
        return total

    def update_model(self) -> None:
        """Partial-fit model with any new response pairs since last update."""
        # Get recent events and find new response pairs
        recent_pairs = self.store.query_response_pairs()
        if not recent_pairs:
            return

        # Extract features for the last N pairs (approximate "new" data)
        # In practice, we'd track which pairs are new; here we use the last batch
        n_recent = min(len(recent_pairs), max(self._last_import_count, 10))
        pairs_to_fit = recent_pairs[-n_recent:]

        X_list, y_list = [], []
        for outbound, inbound in pairs_to_fit:
            rt = inbound.ts - outbound.ts
            if rt <= 0:
                continue
            features = extract_features(outbound, inbound)
            X_list.append(features)
            y_list.append(assign_bin(rt))

            # Update counterparty adapter
            adapter = CounterpartyAdapter.load(outbound.counterparty_id)
            adapter.update(assign_bin(rt))
            adapter.save()

        if X_list:
            X = np.array(X_list)
            y = np.array(y_list)
            self.model.partial_fit(X, y)
            self.model.save()
            logger.info("Partial fit with %d samples", len(X_list))

    def regenerate_predictions(self) -> None:
        """Regenerate predictions.json."""
        writer = PredictionWriter(store=self.store, model=self.model)
        writer.write_predictions()
