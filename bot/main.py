from __future__ import annotations

from .config import BotConfig, ConfigValidationError
from .control.runtime import resolve_control
from .control.presets import preset_to_str
from .telemetry.logging import configure_logger


def _log_event(logger, event: str, environment: str, payload: dict) -> None:
    logger.info(
        event,
        extra={
            "event": event,
            "environment": environment,
            "payload": payload,
        },
    )


def main() -> int:
    logger = configure_logger()

    try:
        config = BotConfig.from_sources()
    except ConfigValidationError as exc:
        _log_event(
            logger,
            "CONFIG_ERROR",
            "unknown",
            {
                "error": str(exc),
                "key": "STRATEGY_PRESET",
            },
        )
        return 1

    logger = configure_logger(level=config.log_level)

    _log_event(
        logger,
        "ENV_BOOTSTRAP",
        config.environment,
        {
            "exchange": config.exchange,
            "routing_mode": "USD_ONLY",
            "preset": preset_to_str(config.strategy_preset),
        },
    )

    _log_event(
        logger,
        "CONFIG_FINAL",
        config.environment,
        {
            "strategy_preset": preset_to_str(config.strategy_preset),
            "legacy_preset_detected": False,
            "control_mode": config.control_mode,
        },
    )

    control = resolve_control(config.strategy_preset)
    _log_event(
        logger,
        "CONTROL_FINAL",
        config.environment,
        {
            "state": control.state,
            "strategy_preset": control.strategy_preset,
            "source": control.source,
        },
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
