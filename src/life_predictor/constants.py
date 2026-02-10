"""Global constants for Life Predictor."""

from pathlib import Path

# Base directory for all data
DATA_DIR = Path.home() / ".life-predictor"
DB_PATH = DATA_DIR / "events.sqlite"
MODELS_DIR = DATA_DIR / "models"
ADAPTERS_DIR = MODELS_DIR / "adapters"
CACHE_DIR = DATA_DIR / "cache"
LOGS_DIR = DATA_DIR / "logs"
PREDICTIONS_PATH = DATA_DIR / "predictions.json"
STATE_PATH = DATA_DIR / "state.json"
CONFIG_PATH = DATA_DIR / "config.toml"

# Apple epoch: 2001-01-01 00:00:00 UTC in Unix time
APPLE_EPOCH_OFFSET = 978307200

# iMessage chat styles
IMESSAGE_DM_STYLE = 45
IMESSAGE_GROUP_STYLE = 43

# Hazard model bin edges (seconds)
# [0-5min, 5-30min, 30min-2h, 2-6h, 6-24h, 1-7d, 7d+]
HAZARD_BIN_EDGES = [0, 300, 1800, 7200, 21600, 86400, 604800, float("inf")]
HAZARD_N_BINS = len(HAZARD_BIN_EDGES) - 1  # 7

# Feature dimensions
FEATURE_DIM = 12

# File permissions
DIR_PERMS = 0o700
FILE_PERMS = 0o600

# Daemon intervals (seconds)
IMPORT_INTERVAL = 60
PREDICTION_INTERVAL = 300  # 5 minutes

# Active contact threshold (seconds)
ACTIVE_CONTACT_WINDOW = 30 * 86400  # 30 days
