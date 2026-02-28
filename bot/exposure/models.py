from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExposureValidatedIntent:
    cycle_id: str
    snapshot_hash: str

    pair: str
    side: str
    requested_notional: float
    approved_notional: float

    total_exposure_ratio: float
    pair_exposure_ratio: float

    blocked_reason: str | None

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "requested_notional", round(float(self.requested_notional), 8))
        object.__setattr__(self, "approved_notional", round(float(self.approved_notional), 8))
        object.__setattr__(self, "total_exposure_ratio", round(float(self.total_exposure_ratio), 8))
        object.__setattr__(self, "pair_exposure_ratio", round(float(self.pair_exposure_ratio), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "pair": self.pair,
            "side": self.side,
            "requested_notional": self.requested_notional,
            "approved_notional": self.approved_notional,
            "total_exposure_ratio": self.total_exposure_ratio,
            "pair_exposure_ratio": self.pair_exposure_ratio,
            "blocked_reason": self.blocked_reason,
            "metadata": self.metadata,
        }
        return f"ExposureValidatedIntent({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
