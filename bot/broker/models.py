from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class BrokerOrder:
    pair: str
    side: Literal["buy", "sell"]
    size: float
    order_type: Literal["market"]
    client_order_id: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", round(float(self.size), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))


@dataclass(frozen=True)
class BrokerFill:
    pair: str
    side: Literal["buy", "sell"]
    size: float
    price: float
    fee_usd: float
    cost_usd: float
    txid: str
    raw: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", round(float(self.size), 8))
        object.__setattr__(self, "price", round(float(self.price), 8))
        object.__setattr__(self, "fee_usd", round(float(self.fee_usd), 8))
        object.__setattr__(self, "cost_usd", round(float(self.cost_usd), 8))
        object.__setattr__(self, "raw", copy.deepcopy(self.raw))


@dataclass(frozen=True)
class BrokerResult:
    ok: bool
    mode: Literal["DRY_RUN", "LIVE"]
    order: BrokerOrder
    fills: list[BrokerFill]
    error_code: str | None
    error_message: str | None
    snapshot_hash: str
    cycle_id: str
    cluster: str

    def __post_init__(self) -> None:
        stable_fills = sorted(self.fills, key=lambda f: (f.price, f.size, f.txid))
        object.__setattr__(self, "fills", list(stable_fills))

    def __repr__(self) -> str:
        payload = {
            "ok": self.ok,
            "mode": self.mode,
            "order": self.order.__dict__,
            "fills": [f.__dict__ for f in self.fills],
            "error_code": self.error_code,
            "error_message": self.error_message,
            "snapshot_hash": self.snapshot_hash,
            "cycle_id": self.cycle_id,
            "cluster": self.cluster,
        }
        return f"BrokerResult({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"
