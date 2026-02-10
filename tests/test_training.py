"""Tests for feature extraction, timing model, and batch training."""

from pathlib import Path

import numpy as np

from life_predictor.config import Config
from life_predictor.features.extractor import assign_bin, extract_features
from life_predictor.importers.imessage import IMessageImporter
from life_predictor.models.adapters import CounterpartyAdapter
from life_predictor.models.timing import DiscreteHazardModel
from life_predictor.store.database import EventStore
from life_predictor.store.models import Event


def test_assign_bin():
    assert assign_bin(60) == 0  # < 5min
    assert assign_bin(600) == 1  # 5-30min
    assert assign_bin(3600) == 2  # 30min-2h
    assert assign_bin(10800) == 3  # 2-6h
    assert assign_bin(43200) == 4  # 6-24h
    assert assign_bin(172800) == 5  # 1-7d
    assert assign_bin(1000000) == 6  # >7d


def test_extract_features():
    outbound = Event(
        source="test", source_id="1", ts=1700000000.0,
        direction="outbound", counterparty_id="A", text_hash="h1",
    )
    inbound = Event(
        source="test", source_id="2", ts=1700003600.0,
        direction="inbound", counterparty_id="A", text_hash="h2",
    )
    features = extract_features(outbound, inbound)
    assert features.shape == (16,)
    assert not np.any(np.isnan(features))


def test_timing_model_fit_predict():
    model = DiscreteHazardModel()
    rng = np.random.RandomState(42)
    X = rng.randn(100, 16).astype(np.float32)
    y = rng.randint(0, 7, size=100)

    model.fit(X, y)
    probs = model.predict_proba(X[:5])
    assert probs.shape == (5, 7)
    assert np.allclose(probs.sum(axis=1), 1.0, atol=0.01)


def test_timing_model_cumulative_proba():
    model = DiscreteHazardModel()
    probs = np.array([0.3, 0.2, 0.15, 0.1, 0.1, 0.1, 0.05])
    cum = model.cumulative_proba(probs)
    assert 0 <= cum["p_within_1h"] <= 1
    assert 0 <= cum["p_within_6h"] <= 1
    assert 0 <= cum["p_within_24h"] <= 1
    assert cum["p_within_1h"] <= cum["p_within_6h"] <= cum["p_within_24h"]


def test_timing_model_save_load(tmp_path: Path):
    model = DiscreteHazardModel()
    rng = np.random.RandomState(42)
    X = rng.randn(50, 16).astype(np.float32)
    y = rng.randint(0, 7, size=50)
    model.fit(X, y)

    path = tmp_path / "model.joblib"
    model.save(path)

    model2 = DiscreteHazardModel()
    model2.load(path)
    probs1 = model.predict_proba(X[:3])
    probs2 = model2.predict_proba(X[:3])
    assert np.allclose(probs1, probs2)


def test_counterparty_adapter():
    adapter = CounterpartyAdapter("+14025551001")
    assert adapter.n_observations == 0

    # Update with some observations
    for _ in range(10):
        adapter.update(0)  # bin 0: <5min
    for _ in range(5):
        adapter.update(1)  # bin 1: 5-30min

    assert adapter.n_observations == 15
    posterior = adapter.posterior_mean()
    assert posterior[0] > posterior[1]  # bin 0 should be higher

    # Blend with uniform global
    global_probs = np.full(7, 1.0 / 7)
    blended = adapter.blend(global_probs)
    assert blended.shape == (7,)
    assert np.isclose(blended.sum(), 1.0)


def test_counterparty_adapter_save_load(tmp_path: Path):
    adapter = CounterpartyAdapter("+14025551001")
    for _ in range(20):
        adapter.update(2)
    adapter.save(tmp_path)

    loaded = CounterpartyAdapter.load("+14025551001", tmp_path)
    assert loaded.n_observations == 20
    assert np.allclose(adapter.alpha, loaded.alpha)


def test_end_to_end_train(event_store: EventStore, test_chat_db: Path, tmp_path: Path):
    """Test the full pipeline: import -> extract -> train -> predict."""
    config = Config()
    importer = IMessageImporter(
        store=event_store, config=config,
        chat_db_path=test_chat_db,
        state_path=tmp_path / "state.json",
    )
    importer.run()

    pairs = event_store.query_response_pairs()
    assert len(pairs) > 0

    # Extract features
    X_list, y_list = [], []
    for outbound, inbound in pairs:
        rt = inbound.ts - outbound.ts
        if rt > 0:
            X_list.append(extract_features(outbound, inbound))
            y_list.append(assign_bin(rt))

    X = np.array(X_list)
    y = np.array(y_list)
    assert X.shape[1] == 16

    # Train
    model = DiscreteHazardModel()
    model.fit(X, y)

    # Predict
    probs = model.predict_proba(X[:5])
    assert probs.shape[1] == 7
    for row in probs:
        cum = model.cumulative_proba(row)
        assert cum["p_within_1h"] <= cum["p_within_6h"] <= cum["p_within_24h"]
