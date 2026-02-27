from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class OrderLifecycleState:
    order_id: str
    pair: str
    direction: str
    original_size: float
    filled_size: float
    remaining_size: float
    status: str
    avg_fill_price: float
    fees_total: float
    snapshot_hash: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "original_size", round(float(self.original_size), 8))
        object.__setattr__(self, "filled_size", round(float(self.filled_size), 8))
        object.__setattr__(self, "remaining_size", round(float(self.remaining_size), 8))
        object.__setattr__(self, "avg_fill_price", round(float(self.avg_fill_price), 8))
        object.__setattr__(self, "fees_total", round(float(self.fees_total), 8))

    def __repr__(self) -> str:
        payload = {
            "order_id": self.order_id,
            "pair": self.pair,
            "direction": self.direction,
            "original_size": self.original_size,
            "filled_size": self.filled_size,
            "remaining_size": self.remaining_size,
            "status": self.status,
            "avg_fill_price": self.avg_fill_price,
            "fees_total": self.fees_total,
            "snapshot_hash": self.snapshot_hash,
        }
        return f"OrderLifecycleState({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
