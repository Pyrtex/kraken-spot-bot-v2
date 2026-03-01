from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import ORDER_INTENT_EVENT, PERFORMANCE_METRICS_EVENT, RISK_STATE_EVENT, SIZED_ORDER_INTENT_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import SizedOrderIntent


class CapitalAllocationEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._enable = bool(config.get("CAPITAL_ENABLE", True))
        self._risk_per_trade_pct = round(float(config.get("CAPITAL_RISK_PER_TRADE_PCT", 0.02)), 8)
        self._max_notional_pct = round(float(config.get("CAPITAL_MAX_NOTIONAL_PCT", 0.10)), 8)
        self._min_notional_usd = round(float(config.get("CAPITAL_MIN_NOTIONAL_USD", 10.0)), 8)

        self._last_equity = 0.0
        self._last_exposure_ratio = 0.0
        self._risk_halt = False
        self._equity_initialized: bool = False
        self._last_preflight_cycle_id: str = ""

    def export_state(self) -> dict[str, Any]:
        return {
            "last_equity": self._last_equity,
            "last_exposure_ratio": self._last_exposure_ratio,
            "risk_halt": self._risk_halt,
            "equity_initialized": self._equity_initialized,
            "last_preflight_cycle_id": self._last_preflight_cycle_id,
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        self._last_equity = round(float(state.get("last_equity", 0.0)), 8)
        self._last_exposure_ratio = round(float(state.get("last_exposure_ratio", 0.0)), 8)
        self._risk_halt = bool(state.get("risk_halt", False))
        self._equity_initialized = bool(state.get("equity_initialized", False))
        self._last_preflight_cycle_id = str(state.get("last_preflight_cycle_id", ""))


    def handle_performance_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERFORMANCE_METRICS_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._last_equity = round(float(payload.get("total_equity", self._last_equity)), 8)
        self._last_exposure_ratio = round(float(payload.get("exposure_ratio", self._last_exposure_ratio)), 8)
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        if self._last_equity > 0.0 and not self._equity_initialized:
            self._equity_initialized = True
            log_event(
                "CAPITAL_EQUITY_INITIALIZED", module="capital",
                cycle_id=event.cycle_id, equity=self._last_equity,
            )
        log_event(
            "CAPITAL_EQUITY_UPDATED",
            module="capital",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            equity=self._last_equity,
            risk_halt=self._risk_halt,
            notional_usd=0.0,
        )
        return []

    def handle_risk_state_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RISK_STATE_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._risk_halt = not bool(payload.get("trading_allowed", True))
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        log_event(
            "CAPITAL_RISK_STATE_UPDATED",
            module="capital",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            equity=self._last_equity,
            risk_halt=self._risk_halt,
            notional_usd=0.0,
        )
        return []

    def handle_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != ORDER_INTENT_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        direction = str(payload.get("direction", "FLAT")).upper()
        cycle_id = event.cycle_id
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        logical_target = round(float(payload.get("target_size", 0.0)), 8)
        cluster = str(payload.get("cluster", "other"))

        log_event(
            "CAPITAL_RECEIVED",
            module="capital",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity=self._last_equity,
            risk_halt=self._risk_halt,
            notional_usd=0.0,
        )

        if not self._equity_initialized and direction != "FLAT":
            log_event(
                "CAPITAL_EQUITY_UNINITIALIZED", module="capital",
                cycle_id=cycle_id, snapshot_hash=snapshot_hash, direction=direction,
            )
            effective_reason = "EQUITY_UNINITIALIZED"
            block_trade = True
            notional_usd = 0.0
            sized_quantity = 0.0
        else:
            effective_reason = str(payload.get("reason", "ok"))
            block_trade = False
            if (not self._enable) or direction == "FLAT":
                sized_quantity = logical_target
                notional_usd = 0.0 if direction == "FLAT" else round(float(payload.get("notional_usd", 0.0)), 8)
            elif self._risk_halt:
                sized_quantity = 0.0
                notional_usd = 0.0
                log_event(
                    "CAPITAL_BLOCKED_BY_HALT",
                    module="capital",
                    cycle_id=cycle_id,
                    snapshot_hash=snapshot_hash,
                    equity=self._last_equity,
                    risk_halt=self._risk_halt,
                    notional_usd=0.0,
                )
            else:
                base_notional = round(self._last_equity * self._risk_per_trade_pct, 8)
                cap_limit = round(self._last_equity * self._max_notional_pct, 8)
                final_notional = min(base_notional, cap_limit)
                if final_notional < self._min_notional_usd:
                    final_notional = 0.0
                notional_usd = round(final_notional, 8)
                sized_quantity = logical_target

        if cycle_id != self._last_preflight_cycle_id:
            self._last_preflight_cycle_id = cycle_id
            log_event(
                "CAPITAL_PREFLIGHT", module="capital", cycle_id=cycle_id,
                snapshot_hash=snapshot_hash,
                equity_usd=self._last_equity,
                equity_initialized=self._equity_initialized,
                missing_fields=[] if self._equity_initialized else ["equity"],
            )

        sized = SizedOrderIntent(
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            direction=direction,
            logical_target=logical_target,
            sized_quantity=sized_quantity,
            notional_usd=notional_usd,
            equity_reference=self._last_equity,
            exposure_ratio=self._last_exposure_ratio,
            metadata={"cluster": cluster},
        )

        log_event(
            "CAPITAL_SIZING_APPLIED",
            module="capital",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity=self._last_equity,
            risk_halt=self._risk_halt,
            notional_usd=sized.notional_usd,
        )

        out_payload = {
            "cycle_id": sized.cycle_id,
            "snapshot_hash": sized.snapshot_hash,
            "pair": sized.pair,
            "direction": sized.direction,
            "logical_target": sized.logical_target,
            "target_size": sized.sized_quantity,
            "sized_quantity": sized.sized_quantity,
            "notional_usd": sized.notional_usd,
            "equity_reference": sized.equity_reference,
            "exposure_ratio": sized.exposure_ratio,
            "cluster": cluster,
            "sized_order_intent": asdict(sized),
            "risk_allowed": bool(payload.get("risk_allowed", True)),
            "reason": effective_reason,
            "block_trade": block_trade,
            "equity_initialized": self._equity_initialized,
        }
        out_event = BaseEvent(
            event_id="",
            event_type=SIZED_ORDER_INTENT_EVENT,
            timestamp=event.timestamp,
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(out_payload),
            payload=out_payload,
        )

        log_event(
            "CAPITAL_EVENT_EMITTED",
            module="capital",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity=self._last_equity,
            risk_halt=self._risk_halt,
            notional_usd=sized.notional_usd,
        )
        log_event(
            "CAPITAL_BATCH_COMPLETE",
            module="capital",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            equity=self._last_equity,
            risk_halt=self._risk_halt,
            notional_usd=sized.notional_usd,
        )

        return [out_event]
