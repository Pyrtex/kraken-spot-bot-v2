from __future__ import annotations

from .config import BotConfig, ConfigValidationError
from .control.runtime import resolve_control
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
        config = BotConfig.load()
    except ConfigValidationError as exc:
        _log_event(
            logger,
            "CONFIG_ERROR",
            "unknown",
            {
                "reason": "config_validation_failed",
                "details": str(exc),
            },
        )
        return 1

    logger = configure_logger(level=config.get("BOT_LOG_LEVEL", "INFO"))
    environment = str(config.get("BOT_ENV", "dev"))

    _log_event(
        logger,
        "ENV_BOOTSTRAP",
        environment,
        {
            "dotenv_loaded": config.meta.dotenv_loaded,
            "env_path": config.meta.env_path,
            "overrides_path": config.meta.overrides_path,
            "strict_config": config.get("STRICT_CONFIG"),
        },
    )

    _log_event(
        logger,
        "CONFIG_FINAL",
        environment,
        {
            "effective_config": config.as_dict(redacted=True),
        },
    )

    control = resolve_control(config.require("STRATEGY_PRESET"))
    _log_event(
        logger,
        "CONTROL_FINAL",
        environment,
        {
            "state": control.state,
            "strategy_preset": control.strategy_preset,
            "source": control.source,
        },
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
