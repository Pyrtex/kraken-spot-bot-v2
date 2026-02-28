from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import PORTFOLIO_UPDATE_EVENT, SIGNAL_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import Portfolio, Position


class PortfolioEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        initial_cash = float(getattr(config, "get", lambda *_args, **_kwargs: 0.0)("INITIAL_CASH_USD", 0.0))
        self.portfolio = Portfolio(cash_usd=initial_cash, positions={}, last_snapshot_hash="")
        self._version = 0

    def handle_signal_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != SIGNAL_EVENT:
            return []

        signal = _extract_signal(event.payload)
        pair = str(signal.get("pair", ""))
        direction = str(signal.get("direction", "FLAT"))
        cluster = str(signal.get("cluster", "other"))
        source_snapshot_hash = str(signal.get("snapshot_hash", event.snapshot_hash or ""))

        log_event(
            "PORTFOLIO_SIGNAL_RECEIVED",
            module="portfolio",
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        side_to_size = {"LONG": 1.0, "SHORT": -1.0, "FLAT": 0.0}
        side = direction if direction in side_to_size else "FLAT"
        size = side_to_size[side]

        self._apply_position_update(
            pair=pair,
            side=side,
            size=size,
            cluster=cluster,
            cycle_id=event.cycle_id,
            source_snapshot_hash=source_snapshot_hash,
        )

        log_event(
            "PORTFOLIO_UPDATED",
            module="portfolio",
            cycle_id=event.cycle_id,
            snapshot_hash=self.portfolio.last_snapshot_hash,
            pair=pair,
            side=side,
            size=round(size, 8),
            cluster=cluster,
        )

        update_payload = {
            "pair": pair,
            "side": side,
            "size": round(size, 8),
            "cluster": cluster,
            "cycle_id": event.cycle_id,
            "snapshot_hash": self.portfolio.last_snapshot_hash,
        }
        update_event = BaseEvent(
            event_id="",
            event_type=PORTFOLIO_UPDATE_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=self.portfolio.last_snapshot_hash,
            payload=update_payload,
        )

        log_event(
            "PORTFOLIO_BATCH_COMPLETE",
            module="portfolio",
            cycle_id=event.cycle_id,
            snapshot_hash=self.portfolio.last_snapshot_hash,
            pair=pair,
            side=side,
            size=round(size, 8),
        )

        return [update_event]

    def handle_portfolio_update_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_UPDATE_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", ""))
        side = str(payload.get("side", "FLAT"))
        cluster = str(payload.get("cluster", "other"))
        size = float(payload.get("size", 0.0))
        source_snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))

        self._apply_position_update(
            pair=pair,
            side=side,
            size=size,
            cluster=cluster,
            cycle_id=event.cycle_id,
            source_snapshot_hash=source_snapshot_hash,
        )

        log_event(
            "PORTFOLIO_UPDATE_APPLIED",
            module="portfolio",
            cycle_id=event.cycle_id,
            snapshot_hash=self.portfolio.last_snapshot_hash,
            pair=pair,
            side=side,
            size=round(size, 8),
            portfolio_hash=self.portfolio.last_snapshot_hash,
            version=self._version,
        )
        return []

    def _apply_position_update(self, *, pair: str, side: str, size: float, cluster: str, cycle_id: str, source_snapshot_hash: str) -> None:
        position_payload = {
            "pair": pair,
            "side": side,
            "size": round(size, 8),
            "avg_price": 0.0,
            "opened_cycle_id": cycle_id,
            "cluster": cluster,
            "source_snapshot_hash": source_snapshot_hash,
        }
        position_snapshot_hash = compute_snapshot_hash(position_payload)
        position = Position(
            pair=pair,
            side=side,
            size=size,
            avg_price=0.0,
            opened_cycle_id=cycle_id,
            metadata={"cluster": cluster, "source_snapshot_hash": source_snapshot_hash},
            snapshot_hash=position_snapshot_hash,
        )
        self.portfolio.positions[pair] = position

        portfolio_payload = {
            "cash_usd": self.portfolio.cash_usd,
            "positions": {symbol: asdict(self.portfolio.positions[symbol]) for symbol in sorted(self.portfolio.positions)},
        }
        self.portfolio.last_snapshot_hash = compute_snapshot_hash(portfolio_payload)
        self._version += 1


def _extract_signal(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        return {}
    raw = payload.get("signal")
    if isinstance(raw, Mapping):
        return dict(raw)
    return dict(payload)
