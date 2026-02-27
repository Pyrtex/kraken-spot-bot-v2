from __future__ import annotations

REQUIRED_PAYLOAD_KEYS: dict[str, list[str]] = {
    "ORDER_INTENT_EVENT": ["pair", "direction", "corr_id", "snapshot_hash"],
    "SIZED_ORDER_INTENT_EVENT": ["pair", "direction", "corr_id", "snapshot_hash"],
    "EXPOSURE_VALIDATED_EVENT": ["pair", "direction", "corr_id", "snapshot_hash"],
    "BROKER_ORDER_EVENT": ["pair", "direction", "corr_id", "snapshot_hash"],
    "ORDER_LIFECYCLE_EVENT": ["pair", "direction", "corr_id", "snapshot_hash"],
    "EXECUTION_EVENT": ["pair", "direction", "corr_id", "snapshot_hash"],
    "PORTFOLIO_ACCOUNTED_EVENT": ["pair", "corr_id", "snapshot_hash"],
    "EQUITY_METRICS_EVENT": ["corr_id", "snapshot_hash"],
    "PERFORMANCE_METRICS_EVENT": ["corr_id", "snapshot_hash"],
    "RISK_STATE_EVENT": ["corr_id", "snapshot_hash"],
    "RECONCILIATION_STATE_EVENT": ["corr_id", "snapshot_hash"],
    "EXCHANGE_RECONCILIATION_EVENT": ["corr_id", "snapshot_hash"],
    "GLOBAL_TRADING_STATE_EVENT": ["corr_id", "snapshot_hash"],
}
