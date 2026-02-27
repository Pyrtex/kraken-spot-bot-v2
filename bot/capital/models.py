from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SizedOrderIntent:
    cycle_id: str
    snapshot_hash: str

    pair: str
    direction: str

    logical_target: float
    sized_quantity: float
    notional_usd: float

    equity_reference: float
    exposure_ratio: float

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "logical_target", round(float(self.logical_target), 8))
        object.__setattr__(self, "sized_quantity", round(float(self.sized_quantity), 8))
        object.__setattr__(self, "notional_usd", round(float(self.notional_usd), 8))
        object.__setattr__(self, "equity_reference", round(float(self.equity_reference), 8))
        object.__setattr__(self, "exposure_ratio", round(float(self.exposure_ratio), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "pair": self.pair,
            "direction": self.direction,
            "logical_target": self.logical_target,
            "sized_quantity": self.sized_quantity,
            "notional_usd": self.notional_usd,
            "equity_reference": self.equity_reference,
            "exposure_ratio": self.exposure_ratio,
            "metadata": self.metadata,
        }
        return f"SizedOrderIntent({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
