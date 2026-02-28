from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GlobalTradingState:
    cycle_id: str
    snapshot_hash: str

    trading_enabled: bool
    halt_reason: str

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "cycle_id": self.cycle_id,
            "snapshot_hash": self.snapshot_hash,
            "trading_enabled": self.trading_enabled,
            "halt_reason": self.halt_reason,
            "metadata": self.metadata,
        }
        return f"GlobalTradingState({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
