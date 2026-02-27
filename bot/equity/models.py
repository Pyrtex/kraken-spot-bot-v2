from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EquityMetrics:
    cash_usd: float
    gross_position_value: float
    unrealized_pnl: float
    realized_pnl: float
    total_equity: float
    exposure_ratio: float
    snapshot_hash: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "cash_usd", round(float(self.cash_usd), 8))
        object.__setattr__(self, "gross_position_value", round(float(self.gross_position_value), 8))
        object.__setattr__(self, "unrealized_pnl", round(float(self.unrealized_pnl), 8))
        object.__setattr__(self, "realized_pnl", round(float(self.realized_pnl), 8))
        object.__setattr__(self, "total_equity", round(float(self.total_equity), 8))
        object.__setattr__(self, "exposure_ratio", round(float(self.exposure_ratio), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cash_usd": self.cash_usd,
            "gross_position_value": self.gross_position_value,
            "unrealized_pnl": self.unrealized_pnl,
            "realized_pnl": self.realized_pnl,
            "total_equity": self.total_equity,
            "exposure_ratio": self.exposure_ratio,
            "snapshot_hash": self.snapshot_hash,
            "metadata": self.metadata,
        }
        return f"EquityMetrics({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
