from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Position:
    pair: str
    side: str
    size: float
    avg_price: float
    opened_cycle_id: str
    metadata: dict[str, Any] = field(default_factory=dict)
    snapshot_hash: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", round(float(self.size), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        metadata_repr = json.dumps(self.metadata, sort_keys=True, separators=(",", ":"), default=str)
        return (
            "Position("
            f"pair={self.pair!r},"
            f"side={self.side!r},"
            f"size={self.size!r},"
            f"avg_price={self.avg_price!r},"
            f"opened_cycle_id={self.opened_cycle_id!r},"
            f"metadata={metadata_repr},"
            f"snapshot_hash={self.snapshot_hash!r}"
            ")"
        )


@dataclass
class Portfolio:
    cash_usd: float
    positions: dict[str, Position]
    last_snapshot_hash: str
