from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import EQUITY_METRICS_EVENT, EXPOSURE_VALIDATED_EVENT, PORTFOLIO_ACCOUNTED_EVENT, SIZED_ORDER_INTENT_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import ExposureValidatedIntent


class ExposureControlEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._enable = bool(config.get("EXPOSURE_ENABLE", True))
        self._max_total_ratio = round(float(config.get("EXPOSURE_MAX_TOTAL_RATIO", 1.0)), 8)
        self._max_single_ratio = round(float(config.get("EXPOSURE_MAX_SINGLE_RATIO", 0.35)), 8)
        self._max_active_positions = int(config.get("EXPOSURE_MAX_ACTIVE_POSITIONS", 5))

        self._current_positions: dict[str, float] = {}
        self._total_equity = 0.0

    def handle_equity_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EQUITY_METRICS_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._total_equity = round(float(payload.get("total_equity", self._total_equity)), 8)
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        log_event(
            "EXPOSURE_EQUITY_UPDATED",
            module="exposure",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            pair="*",
            approved_notional=0.0,
            total_exposure_ratio=self._current_total_ratio(),
        )
        return []

    def handle_portfolio_accounted_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_ACCOUNTED_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        size = round(abs(float(payload.get("new_position_size", 0.0))), 8)
        if size == 0.0:
            self._current_positions.pop(pair, None)
        else:
            self._current_positions[pair] = size

        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        log_event(
            "EXPOSURE_POSITIONS_UPDATED",
            module="exposure",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            approved_notional=0.0,
            total_exposure_ratio=self._current_total_ratio(),
        )
        return []

    def handle_sized_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != SIZED_ORDER_INTENT_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        cycle_id = event.cycle_id
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        pair = str(payload.get("pair", "")).upper()
        direction = str(payload.get("direction", "FLAT")).upper()
        side = "buy" if direction == "LONG" else "sell"
        requested_notional = round(abs(float(payload.get("notional_usd", 0.0))), 8)
        cluster = str(payload.get("cluster", "other"))

        log_event(
            "EXPOSURE_RECEIVED",
            module="exposure",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            approved_notional=0.0,
            total_exposure_ratio=self._current_total_ratio(),
        )

        existing_pair_notional = round(float(self._current_positions.get(pair, 0.0)), 8)
        existing_total_notional = round(sum(self._current_positions.values()), 8)
        new_pair_notional = round(existing_pair_notional + requested_notional, 8)
        new_total_notional = round(existing_total_notional + requested_notional, 8)

        equity = self._total_equity if self._total_equity > 0 else 0.0
        pair_exposure_ratio = round((new_pair_notional / equity) if equity > 0 else 0.0, 8)
        total_exposure_ratio = round((new_total_notional / equity) if equity > 0 else 0.0, 8)

        active_positions = len([p for p, n in self._current_positions.items() if n > 0])
        if requested_notional > 0 and existing_pair_notional == 0.0:
            active_positions += 1

        blocked_reason: str | None = None
        approved_notional = requested_notional

        if direction == "FLAT":
            approved_notional = 0.0
            blocked_reason = None
        elif not self._enable:
            approved_notional = requested_notional
            blocked_reason = None
        elif total_exposure_ratio > self._max_total_ratio:
            approved_notional = 0.0
            blocked_reason = "max_total_exposure"
        elif pair_exposure_ratio > self._max_single_ratio:
            approved_notional = 0.0
            blocked_reason = "max_single_exposure"
        elif active_positions > self._max_active_positions:
            approved_notional = 0.0
            blocked_reason = "max_active_positions"

        validated = ExposureValidatedIntent(
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            side=side,
            requested_notional=requested_notional,
            approved_notional=approved_notional,
            total_exposure_ratio=total_exposure_ratio,
            pair_exposure_ratio=pair_exposure_ratio,
            blocked_reason=blocked_reason,
            metadata={"cluster": cluster, "direction": direction, "active_positions": active_positions},
        )

        log_event(
            "EXPOSURE_VALIDATED",
            module="exposure",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            approved_notional=validated.approved_notional,
            total_exposure_ratio=validated.total_exposure_ratio,
        )
        if validated.blocked_reason:
            log_event(
                "EXPOSURE_BLOCKED",
                module="exposure",
                cycle_id=cycle_id,
                snapshot_hash=snapshot_hash,
                pair=pair,
                approved_notional=validated.approved_notional,
                total_exposure_ratio=validated.total_exposure_ratio,
                blocked_reason=validated.blocked_reason,
            )

        output_payload = {
            "cycle_id": validated.cycle_id,
            "snapshot_hash": validated.snapshot_hash,
            "pair": validated.pair,
            "direction": direction,
            "side": validated.side,
            "requested_notional": validated.requested_notional,
            "approved_notional": validated.approved_notional,
            "total_exposure_ratio": validated.total_exposure_ratio,
            "pair_exposure_ratio": validated.pair_exposure_ratio,
            "blocked_reason": validated.blocked_reason,
            "target_size": round(float(payload.get("target_size", payload.get("sized_quantity", 0.0))), 8),
            "cluster": cluster,
            "risk_allowed": bool(payload.get("risk_allowed", True)) and validated.approved_notional > 0 or direction == "FLAT",
            "reason": str(payload.get("reason", "ok")),
            "exposure_validated_intent": asdict(validated),
        }

        out_event = BaseEvent(
            event_id="",
            event_type=EXPOSURE_VALIDATED_EVENT,
            timestamp=event.timestamp,
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(output_payload),
            payload=output_payload,
        )

        log_event(
            "EXPOSURE_EVENT_EMITTED",
            module="exposure",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            approved_notional=validated.approved_notional,
            total_exposure_ratio=validated.total_exposure_ratio,
        )
        log_event(
            "EXPOSURE_BATCH_COMPLETE",
            module="exposure",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            approved_notional=validated.approved_notional,
            total_exposure_ratio=validated.total_exposure_ratio,
        )

        return [out_event]

    def export_state(self) -> dict[str, Any]:
        return {
            "current_positions": {k: self._current_positions[k] for k in sorted(self._current_positions)},
            "total_equity": self._total_equity,
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        self._current_positions = {str(k): round(float(v), 8) for k, v in sorted(dict(state.get("current_positions", {})).items())}
        self._total_equity = round(float(state.get("total_equity", 0.0)), 8)

    def _current_total_ratio(self) -> float:
        if self._total_equity <= 0:
            return 0.0
        return round(sum(self._current_positions.values()) / self._total_equity, 8)
