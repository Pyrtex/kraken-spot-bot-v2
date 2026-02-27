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
