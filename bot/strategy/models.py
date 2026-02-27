from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Signal:
    pair: str
    direction: str
    strength: float
    timeframe: int
    cluster: str
    snapshot_hash: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "strength", round(float(self.strength), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))
