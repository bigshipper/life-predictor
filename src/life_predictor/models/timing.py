"""Discrete hazard timing model using SGDClassifier."""

from __future__ import annotations

import logging
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import SGDClassifier
from sklearn.preprocessing import StandardScaler

from life_predictor.constants import HAZARD_BIN_EDGES, HAZARD_N_BINS, MODELS_DIR

logger = logging.getLogger(__name__)

MODEL_PATH = MODELS_DIR / "global_timing.joblib"


class DiscreteHazardModel:
    """7-class SGD classifier over hazard time bins."""

    def __init__(self):
        self.scaler = StandardScaler()
        self.clf = SGDClassifier(
            loss="log_loss",
            class_weight="balanced",
            max_iter=1000,
            random_state=42,
            n_jobs=-1,
        )
        self._fitted = False

    def fit(self, X: np.ndarray, y: np.ndarray) -> None:
        """Batch train on feature matrix X and bin labels y."""
        X_scaled = self.scaler.fit_transform(X)
        self.clf.fit(X_scaled, y)
        self._fitted = True
        logger.info("Trained on %d samples, classes: %s", len(y), self.clf.classes_)

    def partial_fit(self, X: np.ndarray, y: np.ndarray) -> None:
        """Online update with new samples."""
        classes = np.arange(HAZARD_N_BINS)
        if not self._fitted:
            # First partial_fit needs all classes declared
            X_scaled = self.scaler.fit_transform(X)
            self.clf.partial_fit(X_scaled, y, classes=classes)
            self._fitted = True
        else:
            X_scaled = self.scaler.transform(X)
            self.clf.partial_fit(X_scaled, y)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Return probability distribution over 7 bins for each sample."""
        if not self._fitted:
            # Uniform prior before training
            return np.full((len(X), HAZARD_N_BINS), 1.0 / HAZARD_N_BINS)
        X_scaled = self.scaler.transform(X)
        raw_probs = self.clf.predict_proba(X_scaled)
        # Pad to always have HAZARD_N_BINS columns (SGD only returns seen classes)
        if raw_probs.shape[1] == HAZARD_N_BINS:
            return raw_probs
        full_probs = np.zeros((len(X), HAZARD_N_BINS))
        for i, cls in enumerate(self.clf.classes_):
            full_probs[:, int(cls)] = raw_probs[:, i]
        # Renormalize rows
        row_sums = full_probs.sum(axis=1, keepdims=True)
        row_sums[row_sums == 0] = 1.0
        return full_probs / row_sums

    def cumulative_proba(self, probs: np.ndarray) -> dict[str, float]:
        """Convert bin probabilities to cumulative P(reply within T).

        Args:
            probs: shape (7,) probability over bins

        Returns:
            dict with p_within_1h, p_within_6h, p_within_24h
        """
        # Bin edges: [0, 300, 1800, 7200, 21600, 86400, 604800, inf]
        # Bins:       0     1     2      3       4       5       6
        cumsum = np.cumsum(probs)

        # p_within_1h: bins 0+1 + partial of bin 2 (1800-7200, we want up to 3600)
        # bin 2 covers 1800-7200s, 1h=3600s is at (3600-1800)/(7200-1800) = 33% of bin 2
        p_within_1h = cumsum[1] + probs[2] * (3600 - 1800) / (7200 - 1800)

        # p_within_6h: bins 0-3 + partial of bin 4 (21600-86400, we want up to 21600)
        # 6h = 21600 is exactly the start of bin 4, so bins 0-3
        p_within_6h = cumsum[3]

        # p_within_24h: bins 0-4 + partial of bin 5 (86400-604800, we want up to 86400)
        # 24h = 86400 is exactly the start of bin 5, so bins 0-4
        p_within_24h = cumsum[4]

        # Interpolate CDF to find time at a given confidence threshold
        edges = np.array(HAZARD_BIN_EDGES[:-1] + [604800])  # cap last bin at 7d
        cumsum_arr = np.cumsum(probs)

        def _time_at_confidence(threshold: float) -> float:
            """Interpolate CDF to find time T where P(reply <= T) = threshold."""
            for i in range(len(cumsum_arr)):
                if cumsum_arr[i] >= threshold:
                    prev_cum = cumsum_arr[i - 1] if i > 0 else 0.0
                    frac = (threshold - prev_cum) / max(probs[i], 1e-10)
                    bin_start = edges[i]
                    bin_end = edges[i + 1] if i + 1 < len(edges) else edges[i] * 2
                    return float(bin_start + frac * (bin_end - bin_start))
            return float(edges[-1])

        return {
            "p_within_1h": float(np.clip(p_within_1h, 0, 1)),
            "p_within_6h": float(np.clip(p_within_6h, 0, 1)),
            "p_within_24h": float(np.clip(p_within_24h, 0, 1)),
            "likely_within_seconds": _time_at_confidence(0.80),
        }

    def save(self, path: Path | None = None) -> None:
        path = path or MODEL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"scaler": self.scaler, "clf": self.clf, "fitted": self._fitted}, path)
        logger.info("Saved model to %s", path)

    def load(self, path: Path | None = None) -> None:
        path = path or MODEL_PATH
        if not path.exists():
            logger.warning("No saved model at %s", path)
            return
        data = joblib.load(path)
        self.scaler = data["scaler"]
        self.clf = data["clf"]
        self._fitted = data["fitted"]
        logger.info("Loaded model from %s", path)
