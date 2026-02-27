from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import PERFORMANCE_METRICS_EVENT, RISK_STATE_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import RiskState
from .state import RiskGuardState


class RiskGuardEngine:
    def __init__(self, config: Any, *, state: RiskGuardState | None = None) -> None:
        self._config = config
        self._enable = bool(config.get("RISK_GUARD_ENABLE", True))
        self._max_drawdown = round(float(config.get("RISK_MAX_DRAWDOWN_PCT", 0.20)), 8)
        self._max_exposure = round(float(config.get("RISK_MAX_EXPOSURE_RATIO", 1.00)), 8)
        self._halt_persistent = bool(config.get("RISK_HALT_PERSISTENT", True))
        self._halted = False
        self._halt_reason = ""
        self.state = state if state is not None else RiskGuardState()

    def handle_performance_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERFORMANCE_METRICS_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        cycle_id = event.cycle_id
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        drawdown_pct = round(float(payload.get("drawdown_pct", 0.0)), 8)
        exposure_ratio = round(float(payload.get("exposure_ratio", 0.0)), 8)

        log_event(
            "RISK_GUARD_RECEIVED",
            module="risk_guard",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            drawdown_pct=drawdown_pct,
            exposure_ratio=exposure_ratio,
            trading_allowed=not self._halted,
        )

        halted = self._halted if self._halt_persistent else False
        halt_reason = self._halt_reason if halted else ""

        if self._enable:
            if drawdown_pct >= self._max_drawdown:
                halted = True
                halt_reason = "max_drawdown_exceeded"
            elif exposure_ratio > self._max_exposure:
                halted = True
                halt_reason = "exposure_limit_exceeded"

        if self._halt_persistent:
            self._halted = halted
            self._halt_reason = halt_reason
        else:
            self._halted = halted
            self._halt_reason = halt_reason

        trading_allowed = True if not self._enable else (not halted)

        risk_state = RiskState(
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            trading_allowed=trading_allowed,
            halt_reason=halt_reason,
            drawdown_pct=drawdown_pct,
            exposure_ratio=exposure_ratio,
            max_drawdown_limit=self._max_drawdown,
            max_exposure_limit=self._max_exposure,
            metadata={
                "risk_guard_enable": self._enable,
                "risk_halt_persistent": self._halt_persistent,
            },
        )

        self.state.apply(trading_allowed=risk_state.trading_allowed, halt_reason=risk_state.halt_reason, snapshot_hash=risk_state.snapshot_hash)

        log_event(
            "RISK_GUARD_EVALUATED",
            module="risk_guard",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            drawdown_pct=drawdown_pct,
            exposure_ratio=exposure_ratio,
            trading_allowed=risk_state.trading_allowed,
        )
        if not risk_state.trading_allowed:
            log_event(
                "RISK_GUARD_HALTED",
                module="risk_guard",
                cycle_id=cycle_id,
                snapshot_hash=snapshot_hash,
                drawdown_pct=drawdown_pct,
                exposure_ratio=exposure_ratio,
                trading_allowed=risk_state.trading_allowed,
                halt_reason=risk_state.halt_reason,
            )

        output_payload = {
            "cycle_id": risk_state.cycle_id,
            "snapshot_hash": risk_state.snapshot_hash,
            "trading_allowed": risk_state.trading_allowed,
            "halt_reason": risk_state.halt_reason,
            "drawdown_pct": risk_state.drawdown_pct,
            "exposure_ratio": risk_state.exposure_ratio,
            "max_drawdown_limit": risk_state.max_drawdown_limit,
            "max_exposure_limit": risk_state.max_exposure_limit,
            "risk_state": asdict(risk_state),
        }
        out_event = BaseEvent(
            event_id="",
            event_type=RISK_STATE_EVENT,
            timestamp=event.timestamp,
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(output_payload),
            payload=output_payload,
        )

        log_event(
            "RISK_STATE_EVENT_EMITTED",
            module="risk_guard",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            drawdown_pct=drawdown_pct,
            exposure_ratio=exposure_ratio,
            trading_allowed=risk_state.trading_allowed,
        )
        log_event(
            "RISK_GUARD_BATCH_COMPLETE",
            module="risk_guard",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            drawdown_pct=drawdown_pct,
            exposure_ratio=exposure_ratio,
            trading_allowed=risk_state.trading_allowed,
        )

        return [out_event]

    def export_state(self) -> dict[str, Any]:
        return {
            "halted": self._halted,
            "halt_reason": self._halt_reason,
            "state": {
                "trading_allowed": self.state.trading_allowed,
                "halt_reason": self.state.halt_reason,
                "snapshot_hash": self.state.snapshot_hash,
            },
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        self._halted = bool(state.get("halted", False))
        self._halt_reason = str(state.get("halt_reason", ""))
        state_payload = dict(state.get("state", {}))
        self.state.apply(
            trading_allowed=bool(state_payload.get("trading_allowed", True)),
            halt_reason=str(state_payload.get("halt_reason", "")),
            snapshot_hash=str(state_payload.get("snapshot_hash", "")),
        )


    def handle_risk_state_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RISK_STATE_EVENT:
            return []
        return []
