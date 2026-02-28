from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReconciliationState:
    cycle_id: str
    snapshot_hash: str

    portfolio_cash: float
    equity_total: float
    equity_gross_position_value: float

    calculated_total_equity: float

    cash_match: bool
    equity_match: bool
    exposure_consistent: bool

    drift_abs: float

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "portfolio_cash", round(float(self.portfolio_cash), 8))
        object.__setattr__(self, "equity_total", round(float(self.equity_total), 8))
        object.__setattr__(self, "equity_gross_position_value", round(float(self.equity_gross_position_value), 8))
        object.__setattr__(self, "calculated_total_equity", round(float(self.calculated_total_equity), 8))
        object.__setattr__(self, "drift_abs", round(float(self.drift_abs), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "portfolio_cash": self.portfolio_cash,
            "equity_total": self.equity_total,
            "equity_gross_position_value": self.equity_gross_position_value,
            "calculated_total_equity": self.calculated_total_equity,
            "cash_match": self.cash_match,
            "equity_match": self.equity_match,
            "exposure_consistent": self.exposure_consistent,
            "drift_abs": self.drift_abs,
            "metadata": self.metadata,
        }
        return f"ReconciliationState({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"


@dataclass(frozen=True)
class ReconciliationReport:
    cycle_id: str
    snapshot_hash: str

    balances_match: bool
    positions_match: bool
    open_orders_match: bool

    balance_drift: float
    position_drift: float
    order_drift: int

    drift_classification: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "balance_drift", round(float(self.balance_drift), 8))
        object.__setattr__(self, "position_drift", round(float(self.position_drift), 8))
        object.__setattr__(self, "order_drift", int(self.order_drift))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "balances_match": self.balances_match,
            "positions_match": self.positions_match,
            "open_orders_match": self.open_orders_match,
            "balance_drift": self.balance_drift,
            "position_drift": self.position_drift,
            "order_drift": self.order_drift,
            "drift_classification": self.drift_classification,
            "metadata": self.metadata,
        }
        return f"ReconciliationReport({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
