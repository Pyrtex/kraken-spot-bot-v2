from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PerformanceMetrics:
    cycle_id: str
    snapshot_hash: str

    total_equity: float
    equity_peak: float
    drawdown_abs: float
    drawdown_pct: float

    exposure_ratio: float

    rolling_return: float
    rolling_volatility_proxy: float

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "total_equity", round(float(self.total_equity), 8))
        object.__setattr__(self, "equity_peak", round(float(self.equity_peak), 8))
        object.__setattr__(self, "drawdown_abs", round(float(self.drawdown_abs), 8))
        object.__setattr__(self, "drawdown_pct", round(float(self.drawdown_pct), 8))
        object.__setattr__(self, "exposure_ratio", round(float(self.exposure_ratio), 8))
        object.__setattr__(self, "rolling_return", round(float(self.rolling_return), 8))
        object.__setattr__(self, "rolling_volatility_proxy", round(float(self.rolling_volatility_proxy), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "total_equity": self.total_equity,
            "equity_peak": self.equity_peak,
            "drawdown_abs": self.drawdown_abs,
            "drawdown_pct": self.drawdown_pct,
            "exposure_ratio": self.exposure_ratio,
            "rolling_return": self.rolling_return,
            "rolling_volatility_proxy": self.rolling_volatility_proxy,
            "metadata": self.metadata,
        }
        return f"PerformanceMetrics({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
