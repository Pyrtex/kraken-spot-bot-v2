"""Compatibility wrapper for legacy imports.

Use `bot.telemetry.logger` as the canonical logging entry point.
"""

from .logger import compute_snapshot_hash, log_event, new_cycle_id, validate_log_schema

__all__ = ["log_event", "new_cycle_id", "compute_snapshot_hash", "validate_log_schema"]
from __future__ import annotations

import json
import logging
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Mapping


@dataclass(frozen=True)
class LogEvent:
    """Stable schema for structured, single-line JSON logs."""

    event: str
    timestamp: str
    level: str
    environment: str
    payload: Mapping[str, Any]


REQUIRED_KEYS = {"event", "timestamp", "level", "environment", "payload"}


def validate_log_payload_shape(payload: Mapping[str, Any]) -> bool:
    """Simple shape validation for emitted JSON payload objects."""
    return REQUIRED_KEYS.issubset(payload.keys())


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "event": getattr(record, "event", record.msg),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "environment": getattr(record, "environment", "unknown"),
            "payload": getattr(record, "payload", {}),
        }
        return json.dumps(data, separators=(",", ":"), default=str)


def configure_logger(level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("bot")
    logger.setLevel(level)
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def build_bootstrap_event(environment: str, payload: Mapping[str, Any]) -> LogEvent:
    return LogEvent(
        event="ENV_BOOTSTRAP",
        timestamp=datetime.now(timezone.utc).isoformat(),
        level="INFO",
        environment=environment,
        payload=payload,
    )


def to_json_line(event: LogEvent) -> str:
    return json.dumps(asdict(event), separators=(",", ":"), default=str)
