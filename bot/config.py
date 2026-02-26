from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping

from .control.presets import Preset, is_legacy_token, parse_preset


class ConfigValidationError(ValueError):
    pass


@dataclass(frozen=True)
class BotConfig:
    """Bootstrap-level configuration contract for the bot runtime."""

    environment: str = "dev"
    exchange: str = "kraken"
    base_currency: str = "USD"
    quote_currency: str = "BTC"
    log_level: str = "INFO"
    strategy_preset: Preset = Preset.AUTO
    control_mode: str = "PRESET_ONLY"

    @classmethod
    def from_sources(cls, overrides: Mapping[str, Any] | None = None) -> "BotConfig":
        """Build config from environment variables and optional overrides."""
        env_data: dict[str, Any] = {
            "environment": os.getenv("BOT_ENV", cls.environment),
            "exchange": os.getenv("BOT_EXCHANGE", cls.exchange),
            "base_currency": os.getenv("BOT_BASE_CURRENCY", cls.base_currency),
            "quote_currency": os.getenv("BOT_QUOTE_CURRENCY", cls.quote_currency),
            "log_level": os.getenv("BOT_LOG_LEVEL", cls.log_level),
            "strategy_preset": os.getenv("STRATEGY_PRESET", cls.strategy_preset.value),
            "control_mode": os.getenv("CONTROL_MODE", cls.control_mode),
        }

        if overrides:
            env_data.update(dict(overrides))

        try:
            strategy_preset = parse_preset(str(env_data["strategy_preset"]))
        except ValueError as exc:
            raise ConfigValidationError("invalid STRATEGY_PRESET") from exc

        control_mode = str(env_data["control_mode"]).strip().upper()
        if is_legacy_token(control_mode):
            raise ConfigValidationError("legacy CONTROL_MODE value is not allowed")

        return cls(
            environment=str(env_data["environment"]),
            exchange=str(env_data["exchange"]),
            base_currency=str(env_data["base_currency"]),
            quote_currency=str(env_data["quote_currency"]),
            log_level=str(env_data["log_level"]),
            strategy_preset=strategy_preset,
            control_mode=control_mode,
        )
