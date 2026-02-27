from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskState:
    cycle_id: str
    snapshot_hash: str

    trading_allowed: bool
    halt_reason: str

    drawdown_pct: float
    exposure_ratio: float

    max_drawdown_limit: float
    max_exposure_limit: float

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "drawdown_pct", round(float(self.drawdown_pct), 8))
        object.__setattr__(self, "exposure_ratio", round(float(self.exposure_ratio), 8))
        object.__setattr__(self, "max_drawdown_limit", round(float(self.max_drawdown_limit), 8))
        object.__setattr__(self, "max_exposure_limit", round(float(self.max_exposure_limit), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "trading_allowed": self.trading_allowed,
            "halt_reason": self.halt_reason,
            "drawdown_pct": self.drawdown_pct,
            "exposure_ratio": self.exposure_ratio,
            "max_drawdown_limit": self.max_drawdown_limit,
            "max_exposure_limit": self.max_exposure_limit,
            "metadata": self.metadata,
        }
        return f"RiskState({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
