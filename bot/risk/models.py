from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskDecision:
    pair: str
    direction: str
    target_size: float
    notional_usd: float
    allowed: bool
    reason: str
    snapshot_hash: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_size", round(float(self.target_size), 8))
        object.__setattr__(self, "notional_usd", round(float(self.notional_usd), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        metadata_repr = json.dumps(self.metadata, sort_keys=True, separators=(",", ":"), default=str)
        return (
            "RiskDecision("
            f"pair={self.pair!r},"
            f"direction={self.direction!r},"
            f"target_size={self.target_size!r},"
            f"notional_usd={self.notional_usd!r},"
            f"allowed={self.allowed!r},"
            f"reason={self.reason!r},"
            f"snapshot_hash={self.snapshot_hash!r},"
            f"metadata={metadata_repr}"
            ")"
        )
