from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import EXECUTION_EVENT, ORDER_INTENT_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import ExecutionResult


class ExecutionEngine:
    def __init__(self, config: Any) -> None:
        self._config = config

    def handle_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != ORDER_INTENT_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", ""))
        direction = str(payload.get("direction", "FLAT"))
        cluster = str(payload.get("cluster", "other"))
        risk_allowed = bool(payload.get("risk_allowed", False))
        target_size = float(payload.get("target_size", 0.0))
        notional_usd = float(payload.get("notional_usd", 0.0))

        log_event(
            "EXECUTION_RECEIVED",
            module="execution",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        if not risk_allowed:
            executed_size = 0.0
            fill_price = 0.0
        else:
            executed_size = target_size
            fill_price = 1.0

        result_payload = {
            "pair": pair,
            "direction": direction,
            "executed_size": executed_size,
            "fill_price": fill_price,
            "notional_usd": notional_usd,
            "execution_type": "DRY_RUN",
            "risk_allowed": risk_allowed,
            "cluster": cluster,
            "source_snapshot_hash": str(payload.get("snapshot_hash", event.snapshot_hash or "")),
        }
        execution_hash = compute_snapshot_hash(result_payload)
        result = ExecutionResult(
            pair=pair,
            direction=direction,
            executed_size=executed_size,
            fill_price=fill_price,
            notional_usd=notional_usd,
            execution_type="DRY_RUN",
            snapshot_hash=execution_hash,
            metadata={
                "cluster": cluster,
                "risk_allowed": risk_allowed,
                "source_snapshot_hash": str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            },
        )

        log_event(
            "EXECUTION_SIMULATED",
            module="execution",
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        exec_payload = {
            "pair": result.pair,
            "direction": result.direction,
            "executed_size": result.executed_size,
            "fill_price": result.fill_price,
            "notional_usd": result.notional_usd,
            "execution_type": result.execution_type,
            "cluster": cluster,
            "snapshot_hash": result.snapshot_hash,
            "execution": asdict(result),
        }
        exec_event = BaseEvent(
            event_id="",
            event_type=EXECUTION_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            payload=exec_payload,
        )

        log_event(
            "EXECUTION_EVENT_EMITTED",
            module="execution",
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )
        log_event(
            "EXECUTION_BATCH_COMPLETE",
            module="execution",
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        return [exec_event]

    def handle_execution_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXECUTION_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        log_event(
            "EXECUTION_CONSUMED",
            module="execution",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            pair=str(payload.get("pair", "")),
            direction=str(payload.get("direction", "FLAT")),
            cluster=str(payload.get("cluster", "other")),
        )
        return []
