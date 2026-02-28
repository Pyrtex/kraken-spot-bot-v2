from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExecutionResult:
    pair: str
    direction: str
    executed_size: float
    fill_price: float
    notional_usd: float
    execution_type: str
    snapshot_hash: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "executed_size", round(float(self.executed_size), 8))
        object.__setattr__(self, "fill_price", round(float(self.fill_price), 8))
        object.__setattr__(self, "notional_usd", round(float(self.notional_usd), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        metadata_repr = json.dumps(self.metadata, sort_keys=True, separators=(",", ":"), default=str)
        return (
            "ExecutionResult("
            f"pair={self.pair!r},"
            f"direction={self.direction!r},"
            f"executed_size={self.executed_size!r},"
            f"fill_price={self.fill_price!r},"
            f"notional_usd={self.notional_usd!r},"
            f"execution_type={self.execution_type!r},"
            f"snapshot_hash={self.snapshot_hash!r},"
            f"metadata={metadata_repr}"
            ")"
        )
