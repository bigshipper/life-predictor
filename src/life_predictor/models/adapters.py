"""Per-counterparty Dirichlet adapters for blending with global model."""

from __future__ import annotations

import logging
from pathlib import Path

import joblib
import numpy as np

from life_predictor.constants import ADAPTERS_DIR, HAZARD_N_BINS
from life_predictor.privacy.hashing import hash_text

logger = logging.getLogger(__name__)


class CounterpartyAdapter:
    """Dirichlet posterior over hazard bins for a single counterparty."""

    def __init__(self, counterparty_id: str, alpha_prior: float = 1.0):
        self.counterparty_id = counterparty_id
        self.alpha = np.full(HAZARD_N_BINS, alpha_prior)
        self.n_observations = 0

    def update(self, bin_index: int) -> None:
        """Update posterior with an observed response in the given bin."""
        self.alpha[bin_index] += 1
        self.n_observations += 1

    def posterior_mean(self) -> np.ndarray:
        """Return the Dirichlet posterior mean (expected probabilities)."""
        return self.alpha / self.alpha.sum()

    def blend(self, global_probs: np.ndarray) -> np.ndarray:
        """Blend global model probs with this adapter's posterior.

        weight = min(n_observations / 50, 1.0)
        blended = (1 - weight) * global + weight * adapter
        """
        w = min(self.n_observations / 50.0, 1.0)
        blended = (1 - w) * global_probs + w * self.posterior_mean()
        # Renormalize
        return blended / blended.sum()

    def save(self, base_dir: Path | None = None) -> None:
        base_dir = base_dir or ADAPTERS_DIR
        base_dir.mkdir(parents=True, exist_ok=True)
        hashed = hash_text(self.counterparty_id)[:16]
        path = base_dir / f"{hashed}.joblib"
        joblib.dump(
            {
                "counterparty_id": self.counterparty_id,
                "alpha": self.alpha,
                "n_observations": self.n_observations,
            },
            path,
        )

    @classmethod
    def load(cls, counterparty_id: str, base_dir: Path | None = None) -> "CounterpartyAdapter":
        base_dir = base_dir or ADAPTERS_DIR
        hashed = hash_text(counterparty_id)[:16]
        path = base_dir / f"{hashed}.joblib"
        adapter = cls(counterparty_id)
        if path.exists():
            data = joblib.load(path)
            adapter.alpha = data["alpha"]
            adapter.n_observations = data["n_observations"]
        return adapter
