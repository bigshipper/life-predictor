"""CLI entry point for life-predictor."""

from __future__ import annotations

import logging
import os
import sys
import time

import click

from life_predictor.constants import (
    ADAPTERS_DIR,
    CACHE_DIR,
    DATA_DIR,
    DIR_PERMS,
    FILE_PERMS,
    LOGS_DIR,
    MODELS_DIR,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@click.group()
def cli():
    """Life Predictor - local-first life predictions."""


@cli.command()
def init():
    """Initialize the ~/.life-predictor/ directory tree."""
    dirs = [DATA_DIR, MODELS_DIR, ADAPTERS_DIR, CACHE_DIR, LOGS_DIR]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, DIR_PERMS)
        click.echo(f"  Created {d}")

    # Check iMessage access
    from life_predictor.importers.imessage import CHAT_DB_PATH

    if not CHAT_DB_PATH.exists():
        click.echo("\nWarning: iMessage database not found at expected path.")
    else:
        from life_predictor.importers.imessage import IMessageImporter
        from life_predictor.store.database import EventStore

        store = EventStore()
        importer = IMessageImporter(store)
        if importer.check_access():
            click.echo("\niMessage database: accessible")
        else:
            click.echo(
                "\nWarning: Cannot read iMessage database.\n"
                "Grant Full Disk Access to Terminal in:\n"
                "  System Settings > Privacy & Security > Full Disk Access"
            )
        store.close()

    # Set file perms on DB if it exists
    from life_predictor.constants import DB_PATH

    if DB_PATH.exists():
        os.chmod(DB_PATH, FILE_PERMS)

    click.echo("\nInitialized ~/.life-predictor/")


@cli.group(name="import")
def import_group():
    """Import messages from various sources."""


@import_group.command(name="imessage")
def import_imessage():
    """Import messages from iMessage."""
    from life_predictor.config import load_config
    from life_predictor.importers.imessage import IMessageImporter
    from life_predictor.store.database import EventStore

    config = load_config()
    store = EventStore()
    importer = IMessageImporter(store, config=config)

    click.echo("Importing iMessage history...")
    start = time.time()
    count = importer.run()
    elapsed = time.time() - start

    total = store.count()
    store.close()
    click.echo(f"Imported {count:,} new events in {elapsed:.1f}s (total: {total:,})")


@import_group.command(name="email")
def import_email():
    """Import messages from email (Mail.app or IMAP)."""
    from life_predictor.config import load_config
    from life_predictor.importers.email import EmailImporter
    from life_predictor.store.database import EventStore

    config = load_config()
    store = EventStore()
    importer = EmailImporter(store, config=config)

    click.echo("Importing email history...")
    start = time.time()
    count = importer.run()
    elapsed = time.time() - start

    total = store.count()
    store.close()
    click.echo(f"Imported {count:,} new events in {elapsed:.1f}s (total: {total:,})")


@import_group.command(name="slack")
def import_slack():
    """Import messages from Slack."""
    from life_predictor.config import load_config
    from life_predictor.importers.slack import SlackImporter
    from life_predictor.store.database import EventStore

    config = load_config()
    if not config.slack.token:
        click.echo("Error: Slack token not configured. Add [slack] token to config.toml")
        sys.exit(1)
    store = EventStore()
    importer = SlackImporter(store, config=config)

    click.echo("Importing Slack history...")
    start = time.time()
    count = importer.run()
    elapsed = time.time() - start

    total = store.count()
    store.close()
    click.echo(f"Imported {count:,} new events in {elapsed:.1f}s (total: {total:,})")


@cli.command()
def train():
    """Train the timing prediction model."""
    from life_predictor.learner.trainer import BatchTrainer

    trainer = BatchTrainer()
    trainer.run()


@cli.group()
def query():
    """Query predictions."""


@query.command()
@click.option("--limit", "-n", default=10, help="Number of predictions to show")
@click.option("--format", "fmt", type=click.Choice(["table", "json"]), default="table")
def top(limit: int, fmt: str):
    """Show top predictions by reply probability."""
    from life_predictor.output.predictions import PredictionWriter

    writer = PredictionWriter()
    predictions = writer.load_predictions()
    if not predictions:
        click.echo("No predictions found. Run 'life-predictor train' first.")
        return

    sorted_preds = sorted(predictions, key=lambda p: p.p_within_6h, reverse=True)[:limit]

    if fmt == "json":
        import json

        click.echo(json.dumps([p.model_dump() for p in sorted_preds], indent=2))
    else:
        click.echo(f"{'Contact':<25} {'ETA':>10} {'1h':>6} {'6h':>6} {'24h':>6} {'Last':>10}")
        click.echo("-" * 69)
        for p in sorted_preds:
            name = (p.display_name or p.counterparty_id)[:24]
            last = ""
            if p.last_contact_ts:
                ago = time.time() - p.last_contact_ts
                if ago < 3600:
                    last = f"{ago/60:.0f}m ago"
                elif ago < 86400:
                    last = f"{ago/3600:.0f}h ago"
                else:
                    last = f"{ago/86400:.0f}d ago"
            eta = p.likely_within or "—"
            click.echo(
                f"{name:<25} {eta:>10} {p.p_within_1h:>5.0%} {p.p_within_6h:>5.0%} "
                f"{p.p_within_24h:>5.0%} {last:>10}"
            )


@cli.command()
@click.argument("contact")
@click.option("--count", "-c", default=5, help="Number of candidates")
def generate(contact: str, count: int):
    """Generate predicted messages for a contact."""
    from life_predictor.models.generator import CandidateGenerator

    gen = CandidateGenerator()
    candidates = gen.generate(contact, count=count)
    if not candidates:
        click.echo("No candidates generated. Is Ollama running?")
        return
    for i, msg in enumerate(candidates, 1):
        click.echo(f"  {i}. {msg}")


@cli.group()
def daemon():
    """Manage the background daemon."""


@daemon.command(name="run")
def daemon_run():
    """Run the daemon in the foreground."""
    from life_predictor.learner.loop import DaemonLoop

    loop = DaemonLoop()
    loop.run()


@daemon.command(name="install")
def daemon_install():
    """Install the macOS LaunchAgent."""
    from life_predictor.learner.loop import install_launchd

    install_launchd()
    click.echo("LaunchAgent installed. Start with: launchctl load ~/Library/LaunchAgents/com.life-predictor.daemon.plist")


@daemon.command(name="uninstall")
def daemon_uninstall():
    """Uninstall the macOS LaunchAgent."""
    from life_predictor.learner.loop import uninstall_launchd

    uninstall_launchd()
    click.echo("LaunchAgent removed.")


if __name__ == "__main__":
    cli()
