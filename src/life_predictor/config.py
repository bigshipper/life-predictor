"""Configuration loading from config.toml with env var overrides."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings

from life_predictor.constants import CONFIG_PATH


class PrivacySettings(BaseSettings):
    store_full_text: bool = False


class OllamaSettings(BaseSettings):
    enabled: bool = False
    url: str = "http://localhost:11434"
    model: str = "llama3.2:3b"


class SlackSettings(BaseSettings):
    enabled: bool = False
    token: str = ""


class EmailSettings(BaseSettings):
    enabled: bool = False
    strategy: str = "mailapp"  # "mailapp" or "imap"
    imap_host: str = ""
    imap_user: str = ""
    imap_token: str = ""


class Config(BaseSettings):
    model_config = {"env_prefix": "LP_"}

    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    slack: SlackSettings = Field(default_factory=SlackSettings)
    email: EmailSettings = Field(default_factory=EmailSettings)


def load_config(path: Path | None = None) -> Config:
    """Load config from TOML file, then overlay env vars."""
    path = path or CONFIG_PATH
    raw: dict[str, Any] = {}
    if path.exists():
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    return Config(**raw)
