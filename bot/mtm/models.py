from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MarkPrice:
    pair: str
    price: float
    snapshot_hash: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "price", round(float(self.price), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "pair": self.pair,
            "price": self.price,
            "snapshot_hash": self.snapshot_hash,
            "metadata": self.metadata,
        }
        return f"MarkPrice({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
