"""Compatibility wrapper for legacy imports.

Use `bot.telemetry.logger` as the canonical logging entry point.
"""

from .logger import compute_snapshot_hash, log_event, new_cycle_id, validate_log_schema

__all__ = ["log_event", "new_cycle_id", "compute_snapshot_hash", "validate_log_schema"]
