from __future__ import annotations

from .config import BotConfig
from .telemetry.logging import build_bootstrap_event, configure_logger


def main() -> int:
    config = BotConfig.from_sources()
    logger = configure_logger(level=config.log_level)

    bootstrap = build_bootstrap_event(
        environment=config.environment,
        payload={
            "exchange": config.exchange,
            "base_currency": config.base_currency,
            "quote_currency": config.quote_currency,
        },
    )

    logger.info(
        "ENV_BOOTSTRAP",
        extra={
            "event": bootstrap.event,
            "environment": bootstrap.environment,
            "payload": bootstrap.payload,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
