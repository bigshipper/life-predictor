# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Setup
make venv              # Create .venv with /usr/local/bin/python3.12
make install           # Install editable package
make dev               # Install with dev deps (pytest, ruff)

# Development
make test              # Run all tests
.venv/bin/pytest tests/test_store.py -v                # Single test file
.venv/bin/pytest tests/test_training.py::test_assign_bin -v  # Single test
make lint              # Ruff check
make create-test-db    # Regenerate tests/fixtures/chat.db

# CLI (after make install)
.venv/bin/life-predictor init
.venv/bin/life-predictor import imessage
.venv/bin/life-predictor train
.venv/bin/life-predictor query top -n 10
.venv/bin/life-predictor daemon run
```

## Architecture

**Data pipeline:** Import → EventStore → Feature Extraction → Train → predictions.json → Raycast/OpenClaw

### Importers (`importers/`)
All extend `BaseImporter` which handles cursor-based incremental state in `state.json`. Each importer's `fetch_events(cursor)` returns `list[Event]`, and `run()` does batch_insert + cursor update. iMessage opens `chat.db` read-only (`?mode=ro`). Apple timestamps convert via `date / 1e9 + 978307200`.

### Timing Model (`models/timing.py`)
7-class SGDClassifier over hazard bins: [0-5m, 5-30m, 30m-2h, 2-6h, 6-24h, 1-7d, 7d+]. `predict_proba()` pads output to always return 7 columns (SGD only returns seen classes). `cumulative_proba()` interpolates across bin boundaries for 1h/6h/24h probabilities.

### Per-Counterparty Adapters (`models/adapters.py`)
Dirichlet posterior blended with global model: `weight = min(n_obs / 50, 1.0)`. Stored per-contact at `~/.life-predictor/models/adapters/{hash}.joblib`.

### Feature Vector (12-dim)
Cyclical sin/cos of hour+dow, log1p time deltas, who_sent_last, burstiness, conversation_active flag, thread length, counterparty avg response time, is_group. Defined in `features/extractor.py`.

### Online Learning (`learner/`)
- `BatchTrainer.run()` — full retrain from all response pairs
- `OnlineUpdater` — incremental import every 60s, partial_fit on new pairs, regenerate predictions every 5min
- `DaemonLoop` — foreground process for launchd with SIGTERM handling

### Predictions Output
`predictions.json` written atomically (write .tmp → `os.replace()`). Raycast extension reads this file only — never touches SQLite.

## Key Paths
- Data: `~/.life-predictor/` (events.sqlite, predictions.json, state.json, models/, logs/)
- Config: `~/.life-predictor/config.toml` (pydantic-settings with `LP_` env prefix)
- Tests use synthetic `tests/fixtures/chat.db` (500 messages, 5 contacts)

## Privacy
Default mode hashes all message text (SHA-256). Full text storage requires `privacy.store_full_text = true` in config. The `redact_for_storage()` function gates this.
