from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

from ..portfolio.models import Position


@dataclass(frozen=True)
class TradeRecord:
    pair: str
    side: str
    size: float
    fill_price: float
    notional: float
    fee: float
    txid: str
    snapshot_hash: str
    cluster: str
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", round(float(self.size), 8))
        object.__setattr__(self, "fill_price", round(float(self.fill_price), 8))
        object.__setattr__(self, "notional", round(float(self.notional), 8))
        object.__setattr__(self, "fee", round(float(self.fee), 8))
        object.__setattr__(self, "metadata", copy.deepcopy(self.metadata))

    def __repr__(self) -> str:
        payload = {
            "pair": self.pair,
            "side": self.side,
            "size": self.size,
            "fill_price": self.fill_price,
            "notional": self.notional,
            "fee": self.fee,
            "txid": self.txid,
            "snapshot_hash": self.snapshot_hash,
            "cluster": self.cluster,
            "metadata": self.metadata,
        }
        return f"TradeRecord({json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)})"


@dataclass(frozen=True)
class AccountedPortfolioSnapshot:
    cash_usd: float
    positions: dict[str, Position]
    last_trade_txid: str | None
    portfolio_version: int
    snapshot_hash: str

    def __post_init__(self) -> None:
        stable_positions = {k: self.positions[k] for k in sorted(self.positions)}
        object.__setattr__(self, "cash_usd", round(float(self.cash_usd), 8))
        object.__setattr__(self, "positions", copy.deepcopy(stable_positions))
