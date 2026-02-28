from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import EXCHANGE_RECONCILIATION_EVENT, GLOBAL_TRADING_STATE_EVENT, PERFORMANCE_METRICS_EVENT, RECONCILIATION_STATE_EVENT, RISK_STATE_EVENT, SIZED_ORDER_INTENT_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import GlobalTradingState
from .state import GlobalTradingStateRef


class GlobalTradingStateEngine:
    def __init__(self, config: Any, *, state: GlobalTradingStateRef | None = None) -> None:
        self._config = config
        self._enable = bool(config.get("GLOBAL_KILL_SWITCH_ENABLE", True))
        self._manual_halt = bool(config.get("GLOBAL_MANUAL_HALT", False))
        self._risk_halt = False
        self._reconciliation_halt = False
        self._reconciliation_reason = ""
        self._capital_halt = False
        self._warmup_max_cycles = max(0, int(config.get("CAPITAL_WARMUP_MAX_CYCLES", 0)))
        self._warmup_cycles = 0
        self._warmup_done = self._warmup_max_cycles == 0
        self._warmup_alerted_cycle = ""
        self.state = state if state is not None else GlobalTradingStateRef()

    def handle_risk_state_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RISK_STATE_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._risk_halt = not bool(payload.get("trading_allowed", True))
        return self._emit_from(event)

    def handle_reconciliation_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RECONCILIATION_STATE_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._reconciliation_halt = not bool(payload.get("equity_match", True))
        self._reconciliation_reason = "RECONCILIATION" if self._reconciliation_halt else ""
        return self._emit_from(event)

    def handle_exchange_reconciliation_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXCHANGE_RECONCILIATION_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        critical_halt = bool(payload.get("critical_halt", False))
        self._reconciliation_halt = critical_halt
        self._reconciliation_reason = "reconciliation_critical" if critical_halt else ""
        return self._emit_from(event)

    def handle_sized_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != SIZED_ORDER_INTENT_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        direction = str(payload.get("direction", "FLAT")).upper()
        notional_usd = round(float(payload.get("notional_usd", 0.0)), 8)
        risk_allowed = bool(payload.get("risk_allowed", True))
        reason = str(payload.get("reason", "ok"))
        self._capital_halt = direction != "FLAT" and notional_usd <= 0.0 and risk_allowed and reason == "ok"
        return self._emit_from(event)

    def handle_performance_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERFORMANCE_METRICS_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        total_equity = round(float(payload.get("total_equity", 0.0)), 8)
        if not self._warmup_done:
            self._warmup_cycles += 1
            if total_equity > 0.0 or self._warmup_cycles >= self._warmup_max_cycles:
                self._warmup_done = True
                log_event("CAPITAL_WARMUP_DONE", module="global_state", cycle_id=event.cycle_id, snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")), warmup_cycles=self._warmup_cycles, total_equity=total_equity)
        return self._emit_from(event)

    def handle_manual_override_event(self, event: BaseEvent) -> list[BaseEvent]:
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        if "manual_halt" in payload:
            self._manual_halt = bool(payload.get("manual_halt"))
        return self._emit_from(event)

    def export_state(self) -> dict[str, Any]:
        return {
            "risk_halt": self._risk_halt,
            "reconciliation_halt": self._reconciliation_halt,
            "reconciliation_reason": self._reconciliation_reason,
            "capital_halt": self._capital_halt,
            "manual_halt": self._manual_halt,
            "warmup_cycles": self._warmup_cycles,
            "warmup_done": self._warmup_done,
            "state": {
                "trading_enabled": self.state.trading_enabled,
                "halt_reason": self.state.halt_reason,
                "snapshot_hash": self.state.snapshot_hash,
            },
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        self._risk_halt = bool(state.get("risk_halt", False))
        self._reconciliation_halt = bool(state.get("reconciliation_halt", False))
        self._reconciliation_reason = str(state.get("reconciliation_reason", ""))
        self._capital_halt = bool(state.get("capital_halt", False))
        self._manual_halt = bool(state.get("manual_halt", False))
        self._warmup_cycles = int(state.get("warmup_cycles", 0))
        self._warmup_done = bool(state.get("warmup_done", self._warmup_max_cycles == 0))
        payload = dict(state.get("state", {}))
        self.state.apply(
            trading_enabled=bool(payload.get("trading_enabled", True)),
            halt_reason=str(payload.get("halt_reason", "")),
            snapshot_hash=str(payload.get("snapshot_hash", "")),
        )

    def handle_global_state_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != GLOBAL_TRADING_STATE_EVENT:
            return []
        return []

    def _emit_from(self, event: BaseEvent) -> list[BaseEvent]:
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        source_snapshot = str(payload.get("snapshot_hash", event.snapshot_hash or ""))

        log_event(
            "GLOBAL_STATE_RECEIVED",
            module="global_state",
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot,
            trading_enabled=self.state.trading_enabled,
            halt_reason=self.state.halt_reason,
        )

        halt_reason = "NONE"
        if self._enable:
            if (not self._warmup_done):
                halt_reason = "WARMUP"
                if self._warmup_alerted_cycle != event.cycle_id:
                    self._warmup_alerted_cycle = event.cycle_id
                    log_event("CAPITAL_WARMUP_ACTIVE", module="global_state", cycle_id=event.cycle_id, snapshot_hash=source_snapshot, warmup_cycles=self._warmup_cycles, warmup_max_cycles=self._warmup_max_cycles)
            elif self._manual_halt:
                halt_reason = "MANUAL"
            elif self._reconciliation_halt:
                halt_reason = self._reconciliation_reason or "RECONCILIATION"
            elif self._risk_halt:
                halt_reason = "RISK"
            elif self._capital_halt:
                halt_reason = "CAPITAL"

        trading_enabled = halt_reason == "NONE"
        state = GlobalTradingState(
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot,
            trading_enabled=trading_enabled,
            halt_reason=halt_reason,
            metadata={
                "kill_switch_enable": self._enable,
                "manual_halt": self._manual_halt,
                "risk_halt": self._risk_halt,
                "reconciliation_halt": self._reconciliation_halt,
                "reconciliation_reason": self._reconciliation_reason,
                "capital_halt": self._capital_halt,
                "source_event": event.event_type,
            },
        )
        self.state.apply(trading_enabled=state.trading_enabled, halt_reason=state.halt_reason, snapshot_hash=state.snapshot_hash)

        log_event(
            "GLOBAL_STATE_UPDATED",
            module="global_state",
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot,
            trading_enabled=state.trading_enabled,
            halt_reason=state.halt_reason,
        )

        out_payload = {
            "cycle_id": state.cycle_id,
            "snapshot_hash": state.snapshot_hash,
            "trading_enabled": state.trading_enabled,
            "halt_reason": state.halt_reason,
            "global_state": asdict(state),
        }
        out_event = BaseEvent(
            event_id="",
            event_type=GLOBAL_TRADING_STATE_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=compute_snapshot_hash(out_payload),
            payload=out_payload,
        )

        log_event(
            "GLOBAL_STATE_EVENT_EMITTED",
            module="global_state",
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot,
            trading_enabled=state.trading_enabled,
            halt_reason=state.halt_reason,
        )
        log_event(
            "GLOBAL_STATE_BATCH_COMPLETE",
            module="global_state",
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot,
            trading_enabled=state.trading_enabled,
            halt_reason=state.halt_reason,
        )
        return [out_event]
