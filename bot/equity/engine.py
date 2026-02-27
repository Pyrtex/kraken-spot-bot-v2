from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import EQUITY_METRICS_EVENT, MTM_PRICE_EVENT, PORTFOLIO_ACCOUNTED_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import EquityMetrics


class EquityEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._initial_cash = round(float(config.get("INITIAL_CASH_USD", 0.0)), 8)
        self._positions: dict[str, float] = {}
        self._mark_prices: dict[str, float] = {}

    def handle_portfolio_accounted_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_ACCOUNTED_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        cluster = str(payload.get("cluster", "other"))
        side = str(payload.get("side", "FLAT"))
        cash_usd = round(float(payload.get("cash_usd", 0.0)), 8)
        position_size = round(float(payload.get("new_position_size", 0.0)), 8)
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))

        if position_size == 0.0:
            self._positions.pop(pair, None)
        else:
            self._positions[pair] = position_size

        gross_position_value = round(sum(abs(size) * self._mark_prices.get(pair_symbol, 0.0) for pair_symbol, size in sorted(self._positions.items())), 8)
        unrealized_pnl = 0.0
        realized_pnl = round(self._initial_cash - cash_usd, 8)
        total_equity = round(cash_usd + gross_position_value, 8)
        exposure_ratio = round((gross_position_value / total_equity) if total_equity > 0 else 0.0, 8)

        log_event(
            "EQUITY_RECEIVED",
            module="equity",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=total_equity,
            exposure_ratio=exposure_ratio,
            pair=pair,
            side=side,
        )

        metrics = EquityMetrics(
            cash_usd=cash_usd,
            gross_position_value=gross_position_value,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=realized_pnl,
            total_equity=total_equity,
            exposure_ratio=exposure_ratio,
            snapshot_hash=snapshot_hash,
            metadata={
                "pair": pair,
                "cluster": cluster,
                "side": side,
                "positions": {k: self._positions[k] for k in sorted(self._positions)},
            },
        )

        log_event(
            "EQUITY_CALCULATED",
            module="equity",
            cycle_id=event.cycle_id,
            snapshot_hash=metrics.snapshot_hash,
            total_equity=metrics.total_equity,
            exposure_ratio=metrics.exposure_ratio,
            pair=pair,
            side=side,
        )

        eq_payload = {
            "cash_usd": metrics.cash_usd,
            "gross_position_value": metrics.gross_position_value,
            "unrealized_pnl": metrics.unrealized_pnl,
            "realized_pnl": metrics.realized_pnl,
            "total_equity": metrics.total_equity,
            "exposure_ratio": metrics.exposure_ratio,
            "snapshot_hash": metrics.snapshot_hash,
            "equity": asdict(metrics),
            "pair": pair,
            "side": side,
        }
        eq_event = BaseEvent(
            event_id="",
            event_type=EQUITY_METRICS_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=compute_snapshot_hash(eq_payload),
            payload=eq_payload,
        )

        log_event(
            "EQUITY_EVENT_EMITTED",
            module="equity",
            cycle_id=event.cycle_id,
            snapshot_hash=metrics.snapshot_hash,
            total_equity=metrics.total_equity,
            exposure_ratio=metrics.exposure_ratio,
            pair=pair,
            side=side,
        )
        log_event(
            "EQUITY_BATCH_COMPLETE",
            module="equity",
            cycle_id=event.cycle_id,
            snapshot_hash=metrics.snapshot_hash,
            total_equity=metrics.total_equity,
            exposure_ratio=metrics.exposure_ratio,
            pair=pair,
            side=side,
        )

        return [eq_event]


    def handle_mtm_price_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != MTM_PRICE_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        price = round(float(payload.get("price", 0.0)), 8)
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        self._mark_prices[pair] = price

        log_event(
            "EQUITY_MARK_PRICE_UPDATED",
            module="equity",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=0.0,
            exposure_ratio=0.0,
            pair=pair,
            side="MARK",
            price=price,
        )
        return []

    def export_state(self) -> dict[str, Any]:
        return {
            "positions": {k: self._positions[k] for k in sorted(self._positions)},
            "mark_prices": {k: self._mark_prices[k] for k in sorted(self._mark_prices)},
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        self._positions = {str(k): round(float(v), 8) for k, v in sorted(dict(state.get("positions", {})).items())}
        self._mark_prices = {str(k): round(float(v), 8) for k, v in sorted(dict(state.get("mark_prices", {})).items())}


    def handle_equity_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EQUITY_METRICS_EVENT:
            return []
        return []
