from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    bid: Decimal
    ask: Decimal
    last: Decimal
    timestamp: datetime


@dataclass(frozen=True)
class CandleSet:
    symbol: str
    timeframe: str
    open: tuple[Decimal, ...]
    high: tuple[Decimal, ...]
    low: tuple[Decimal, ...]
    close: tuple[Decimal, ...]
    volume: tuple[Decimal, ...]
    start_times: tuple[datetime, ...]


@dataclass(frozen=True)
class Signal:
    strategy_id: str
    symbol: str
    side: str
    confidence: float
    reason: str
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OrderIntent:
    symbol: str
    side: str
    order_type: str
    quantity: Decimal
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    client_order_id: str | None = None


@dataclass(frozen=True)
class PositionState:
    symbol: str
    quantity: Decimal
    average_entry_price: Decimal
    mark_price: Decimal
    unrealized_pnl: Decimal


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reason: str
    max_position_size: Decimal


@dataclass(frozen=True)
class ExitDecision:
    should_exit: bool
    reason: str
    target_price: Decimal | None = None
    stop_loss_price: Decimal | None = None
