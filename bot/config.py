from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class BotConfig:
    """Bootstrap-level configuration contract for the bot runtime."""

    environment: str = "dev"
    exchange: str = "kraken"
    base_currency: str = "USD"
    quote_currency: str = "BTC"
    log_level: str = "INFO"

    @classmethod
    def from_sources(cls, overrides: Mapping[str, Any] | None = None) -> "BotConfig":
        """Build config from environment variables and optional overrides."""
        env_data: dict[str, Any] = {
            "environment": os.getenv("BOT_ENV", cls.environment),
            "exchange": os.getenv("BOT_EXCHANGE", cls.exchange),
            "base_currency": os.getenv("BOT_BASE_CURRENCY", cls.base_currency),
            "quote_currency": os.getenv("BOT_QUOTE_CURRENCY", cls.quote_currency),
            "log_level": os.getenv("BOT_LOG_LEVEL", cls.log_level),
        }

        if overrides:
            env_data.update(dict(overrides))

        return cls(**env_data)
