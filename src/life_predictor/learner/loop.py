"""Daemon loop: scheduled import, model update, prediction regeneration."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from pathlib import Path

import schedule

from life_predictor.constants import IMPORT_INTERVAL, LOGS_DIR, PREDICTION_INTERVAL
from life_predictor.learner.online import OnlineUpdater

logger = logging.getLogger(__name__)

PLIST_NAME = "com.life-predictor.daemon.plist"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / PLIST_NAME


class DaemonLoop:
    def __init__(self):
        self._running = False
        self._updater: OnlineUpdater | None = None

    def _setup_logging(self) -> None:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(LOGS_DIR / "daemon.log")
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)

    def _handle_signal(self, signum: int, frame) -> None:
        logger.info("Received signal %d, shutting down...", signum)
        self._running = False

    def _do_import(self) -> None:
        try:
            count = self._updater.import_incremental()
            if count > 0:
                self._updater.update_model()
        except Exception:
            logger.exception("Import/update cycle failed")

    def _do_predictions(self) -> None:
        try:
            self._updater.regenerate_predictions()
        except Exception:
            logger.exception("Prediction generation failed")

    def run(self) -> None:
        """Run the daemon loop (foreground, suitable for launchd)."""
        self._setup_logging()
        self._updater = OnlineUpdater()
        self._running = True

        signal.signal(signal.SIGTERM, self._handle_signal)
        signal.signal(signal.SIGINT, self._handle_signal)

        logger.info("Daemon starting")

        # Schedule tasks
        schedule.every(IMPORT_INTERVAL).seconds.do(self._do_import)
        schedule.every(PREDICTION_INTERVAL).seconds.do(self._do_predictions)

        # Run once immediately
        self._do_import()
        self._do_predictions()

        while self._running:
            schedule.run_pending()
            time.sleep(1)

        logger.info("Daemon stopped")


def install_launchd() -> None:
    """Install the macOS LaunchAgent plist."""
    # Find the life-predictor executable
    venv_bin = Path(sys.executable).parent
    cli_path = venv_bin / "life-predictor"
    if not cli_path.exists():
        cli_path = Path(sys.prefix) / "bin" / "life-predictor"

    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{PLIST_NAME.replace('.plist', '')}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{cli_path}</string>
        <string>daemon</string>
        <string>run</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{LOGS_DIR}/daemon-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>{LOGS_DIR}/daemon-stderr.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>{venv_bin}:/usr/local/bin:/usr/bin:/bin</string>
    </dict>
</dict>
</plist>
"""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(PLIST_PATH, "w") as f:
        f.write(plist_content)
    logger.info("Installed LaunchAgent at %s", PLIST_PATH)


def uninstall_launchd() -> None:
    """Remove the macOS LaunchAgent plist."""
    if PLIST_PATH.exists():
        # Try to unload first
        os.system(f"launchctl unload {PLIST_PATH} 2>/dev/null")
        PLIST_PATH.unlink()
        logger.info("Removed LaunchAgent at %s", PLIST_PATH)
    else:
        logger.warning("No LaunchAgent found at %s", PLIST_PATH)
