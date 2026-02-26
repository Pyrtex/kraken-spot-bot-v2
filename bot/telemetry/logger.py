from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any

_ALLOWED_TOP_LEVEL_KEYS = {
    "event",
    "timestamp",
    "level",
    "environment",
    "module",
    "cycle_id",
    "snapshot_hash",
    "payload",
}
_LEVEL_ORDER = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}

_counter_lock = threading.Lock()
_cycle_counter = 0


def _current_level() -> str:
    level = os.getenv("BOT_LOG_LEVEL", "INFO").upper()
    return level if level in _LEVEL_ORDER else "INFO"


def _should_emit(level: str) -> bool:
    normalized = level.upper()
    if normalized not in _LEVEL_ORDER:
        normalized = "INFO"
    return _LEVEL_ORDER[normalized] >= _LEVEL_ORDER[_current_level()]


def new_cycle_id() -> str:
    global _cycle_counter
    epoch_ms = int(time.time() * 1000)
    with _counter_lock:
        _cycle_counter += 1
        counter_value = _cycle_counter
    return f"{epoch_ms}-{counter_value}"


def compute_snapshot_hash(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_log_schema(event: dict[str, Any]) -> bool:
    if set(event.keys()) != _ALLOWED_TOP_LEVEL_KEYS:
        return False
    if not isinstance(event.get("payload"), dict):
        return False
    if not isinstance(event.get("event"), str):
        return False
    if not isinstance(event.get("level"), str):
        return False
    if not isinstance(event.get("environment"), str):
        return False
    if not isinstance(event.get("module"), str):
        return False
    if event.get("cycle_id") is not None and not isinstance(event.get("cycle_id"), str):
        return False
    if event.get("snapshot_hash") is not None and not isinstance(event.get("snapshot_hash"), str):
        return False
    return isinstance(event.get("timestamp"), str)


def log_event(
    event: str,
    level: str = "INFO",
    module: str = "main",
    cycle_id: str | None = None,
    snapshot_hash: str | None = None,
    **payload: Any,
) -> dict[str, Any] | None:
    normalized_level = level.upper()
    if not _should_emit(normalized_level):
        return None

    record = {
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": normalized_level if normalized_level in _LEVEL_ORDER else "INFO",
        "environment": os.getenv("BOT_ENV", "unknown"),
        "module": module,
        "cycle_id": cycle_id,
        "snapshot_hash": snapshot_hash,
        "payload": payload,
    }

    if not validate_log_schema(record):
        raise ValueError("invalid log schema")

    sys.stdout.write(json.dumps(record, separators=(",", ":"), default=str) + "\n")
    sys.stdout.flush()
    return record
