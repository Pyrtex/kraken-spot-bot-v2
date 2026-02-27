from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import EQUITY_METRICS_EVENT, PERFORMANCE_METRICS_EVENT, PORTFOLIO_ACCOUNTED_EVENT, RECONCILIATION_STATE_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import ReconciliationState


class ReconciliationEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._enable = bool(config.get("RECONCILIATION_ENABLE", True))
        self._strict = bool(config.get("RECONCILIATION_STRICT", False))
        self._tolerance = round(float(config.get("RECONCILIATION_TOLERANCE", 0.00000001)), 8)

        self._last_portfolio_cash = 0.0
        self._last_positions_snapshot: dict[str, float] = {}
        self._last_equity_total = 0.0
        self._last_gross_position_value = 0.0
        self._last_exposure_ratio = 0.0

    def handle_portfolio_accounted_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_ACCOUNTED_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        size = round(float(payload.get("new_position_size", 0.0)), 8)
        if size == 0.0:
            self._last_positions_snapshot.pop(pair, None)
        else:
            self._last_positions_snapshot[pair] = size
        self._last_portfolio_cash = round(float(payload.get("cash_usd", self._last_portfolio_cash)), 8)
        return []

    def handle_equity_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EQUITY_METRICS_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._last_equity_total = round(float(payload.get("total_equity", self._last_equity_total)), 8)
        self._last_gross_position_value = round(float(payload.get("gross_position_value", self._last_gross_position_value)), 8)
        self._last_exposure_ratio = round(float(payload.get("exposure_ratio", self._last_exposure_ratio)), 8)
        return []

    def handle_performance_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERFORMANCE_METRICS_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        cycle_id = event.cycle_id
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))

        log_event(
            "RECONCILIATION_RECEIVED",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity_total=self._last_equity_total,
            calculated_total_equity=round(self._last_portfolio_cash + self._last_gross_position_value, 8),
            drift_abs=round(abs((self._last_portfolio_cash + self._last_gross_position_value) - self._last_equity_total), 8),
        )

        calculated_total_equity = round(self._last_portfolio_cash + self._last_gross_position_value, 8)
        drift_abs = round(abs(calculated_total_equity - self._last_equity_total), 8)
        equity_match = drift_abs <= self._tolerance
        cash_match = self._last_portfolio_cash >= 0.0
        exposure_consistent = self._last_exposure_ratio >= 0.0

        state = ReconciliationState(
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            portfolio_cash=self._last_portfolio_cash,
            equity_total=self._last_equity_total,
            equity_gross_position_value=self._last_gross_position_value,
            calculated_total_equity=calculated_total_equity,
            cash_match=cash_match,
            equity_match=equity_match,
            exposure_consistent=exposure_consistent,
            drift_abs=drift_abs,
            metadata={
                "reconciliation_enable": self._enable,
                "positions_count": len(self._last_positions_snapshot),
                "last_exposure_ratio": self._last_exposure_ratio,
                "tolerance": self._tolerance,
            },
        )

        log_event(
            "RECONCILIATION_CALCULATED",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity_total=state.equity_total,
            calculated_total_equity=state.calculated_total_equity,
            drift_abs=state.drift_abs,
        )

        if self._enable and (not state.equity_match):
            log_event(
                "RECONCILIATION_DRIFT_DETECTED",
                level="ERROR" if self._strict else "WARNING",
                module="reconciliation",
                cycle_id=cycle_id,
                snapshot_hash=snapshot_hash,
                equity_total=state.equity_total,
                calculated_total_equity=state.calculated_total_equity,
                drift_abs=state.drift_abs,
            )
            if self._strict:
                raise RuntimeError("RECONCILIATION_DRIFT_DETECTED")

        out_payload = {
            "cycle_id": state.cycle_id,
            "snapshot_hash": state.snapshot_hash,
            "portfolio_cash": state.portfolio_cash,
            "equity_total": state.equity_total,
            "equity_gross_position_value": state.equity_gross_position_value,
            "calculated_total_equity": state.calculated_total_equity,
            "cash_match": state.cash_match,
            "equity_match": state.equity_match,
            "exposure_consistent": state.exposure_consistent,
            "drift_abs": state.drift_abs,
            "reconciliation_state": asdict(state),
        }
        out_event = BaseEvent(
            event_id="",
            event_type=RECONCILIATION_STATE_EVENT,
            timestamp=event.timestamp,
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(out_payload),
            payload=out_payload,
        )

        log_event(
            "RECONCILIATION_EVENT_EMITTED",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity_total=state.equity_total,
            calculated_total_equity=state.calculated_total_equity,
            drift_abs=state.drift_abs,
        )
        log_event(
            "RECONCILIATION_BATCH_COMPLETE",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity_total=state.equity_total,
            calculated_total_equity=state.calculated_total_equity,
            drift_abs=state.drift_abs,
        )

        return [out_event]

    def handle_reconciliation_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RECONCILIATION_STATE_EVENT:
            return []
        return []
