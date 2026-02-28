from __future__ import annotations

from dataclasses import asdict
from collections.abc import Mapping
from typing import Any

from ..events.base import BaseEvent
from ..events.types import BROKER_ORDER_EVENT, EXECUTION_EVENT, ORDER_LIFECYCLE_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import OrderLifecycleState


class OrderLifecycleEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._orders: dict[str, OrderLifecycleState] = {}
        self._processed_event_ids: set[str] = set()
        self._execution_emitted_order_ids: set[str] = set()

    def handle_broker_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != BROKER_ORDER_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        order_id = str(payload.get("order_id", ""))
        pair = str(payload.get("pair", "")).upper()
        direction = str(payload.get("direction", "FLAT")).upper()
        source_snapshot = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        status = str(payload.get("status", "NEW")).upper()

        log_event("ORDER_LIFECYCLE_RECEIVED", module="order_lifecycle", cycle_id=event.cycle_id, snapshot_hash=source_snapshot, order_id=order_id, status=status)

        duplicate = event.event_id in self._processed_event_ids
        if duplicate:
            prev = self._orders.get(order_id)
            if prev is None:
                prev = OrderLifecycleState(order_id=order_id, pair=pair, direction=direction, original_size=0.0, filled_size=0.0, remaining_size=0.0, status="NEW", avg_fill_price=0.0, fees_total=0.0, snapshot_hash=source_snapshot)
            lifecycle_state = prev
        else:
            self._processed_event_ids.add(event.event_id)
            fills = list(payload.get("fills", []))
            original_size = round(float(payload.get("original_size", 0.0)), 8)
            prev = self._orders.get(order_id)
            prev_filled = prev.filled_size if prev else 0.0
            prev_fees = prev.fees_total if prev else 0.0
            prev_notional = round((prev.avg_fill_price * prev.filled_size) if prev else 0.0, 8)

            new_fill_size = round(sum(float(fill.get("size", 0.0)) for fill in fills), 8)
            new_fill_notional = round(sum(float(fill.get("size", 0.0)) * float(fill.get("price", 0.0)) for fill in fills), 8)
            new_fees = round(sum(float(fill.get("fee_usd", 0.0)) for fill in fills), 8)

            merged_filled = round(prev_filled + new_fill_size, 8)
            merged_fees = round(prev_fees + new_fees, 8)
            merged_notional = round(prev_notional + new_fill_notional, 8)
            avg_fill_price = round((merged_notional / merged_filled) if merged_filled > 0 else 0.0, 8)
            remaining_size = round(max(0.0, original_size - merged_filled), 8)

            if status not in {"NEW", "PARTIAL", "FILLED", "CANCELED", "REJECTED", "OPEN", "SUBMITTED", "FAILED", "BLOCKED", "DUPLICATE_SUPPRESSED"}:
                status = "NEW"
            if status == "PARTIAL" and merged_filled >= original_size and original_size > 0:
                status = "FILLED"

            lifecycle_state = OrderLifecycleState(
                order_id=order_id,
                pair=pair,
                direction=direction,
                original_size=original_size,
                filled_size=merged_filled,
                remaining_size=remaining_size,
                status=status,
                avg_fill_price=avg_fill_price,
                fees_total=merged_fees,
                snapshot_hash=source_snapshot,
            )
            self._orders[order_id] = lifecycle_state

        log_event("ORDER_LIFECYCLE_UPDATED", module="order_lifecycle", cycle_id=event.cycle_id, snapshot_hash=lifecycle_state.snapshot_hash, order_id=order_id, status=lifecycle_state.status)

        lifecycle_payload = {
            "order_id": lifecycle_state.order_id,
            "pair": lifecycle_state.pair,
            "direction": lifecycle_state.direction,
            "status": lifecycle_state.status,
            "original_size": lifecycle_state.original_size,
            "filled_size": lifecycle_state.filled_size,
            "remaining_size": lifecycle_state.remaining_size,
            "avg_fill_price": lifecycle_state.avg_fill_price,
            "fees_total": lifecycle_state.fees_total,
            "snapshot_hash": lifecycle_state.snapshot_hash,
            "duplicate_ignored": duplicate,
            "lifecycle": asdict(lifecycle_state),
        }
        lifecycle_event = BaseEvent(
            event_id="",
            event_type=ORDER_LIFECYCLE_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=compute_snapshot_hash(lifecycle_payload),
            payload=lifecycle_payload,
        )

        emitted: list[BaseEvent] = [lifecycle_event]
        if (not duplicate) and (order_id not in self._execution_emitted_order_ids) and lifecycle_state.status in {"FILLED", "CANCELED"}:
            execution_payload = {
                "ok": lifecycle_state.status == "FILLED",
                "mode": str(payload.get("mode", "DRY_RUN")),
                "pair": lifecycle_state.pair,
                "direction": lifecycle_state.direction,
                "executed_size": lifecycle_state.filled_size,
                "fill_price": lifecycle_state.avg_fill_price,
                "notional_usd": round(lifecycle_state.filled_size * lifecycle_state.avg_fill_price, 8),
                "execution_type": str(payload.get("mode", "DRY_RUN")),
                "cluster": str(payload.get("cluster", "other")),
                "error_code": payload.get("error_code"),
                "error_message": payload.get("error_message"),
                "snapshot_hash": lifecycle_state.snapshot_hash,
            }
            self._execution_emitted_order_ids.add(order_id)
            emitted.append(
                BaseEvent(
                    event_id="",
                    event_type=EXECUTION_EVENT,
                    timestamp=event.timestamp,
                    cycle_id=event.cycle_id,
                    snapshot_hash=lifecycle_state.snapshot_hash,
                    payload=execution_payload,
                )
            )

        log_event("ORDER_LIFECYCLE_EMITTED", module="order_lifecycle", cycle_id=event.cycle_id, snapshot_hash=lifecycle_state.snapshot_hash, order_id=order_id, status=lifecycle_state.status)
        log_event("ORDER_LIFECYCLE_BATCH_COMPLETE", module="order_lifecycle", cycle_id=event.cycle_id, snapshot_hash=lifecycle_state.snapshot_hash, order_id=order_id, status=lifecycle_state.status)
        return emitted

    def export_state(self) -> dict[str, Any]:
        return {
            "orders": {k: asdict(v) for k, v in sorted(self._orders.items())},
            "processed_event_ids": sorted(self._processed_event_ids),
            "execution_emitted_order_ids": sorted(self._execution_emitted_order_ids),
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        orders = dict(state.get("orders", {}))
        self._orders = {
            key: OrderLifecycleState(**value)
            for key, value in sorted(orders.items())
            if isinstance(value, dict)
        }
        self._processed_event_ids = {str(item) for item in list(state.get("processed_event_ids", []))}
        self._execution_emitted_order_ids = {str(item) for item in list(state.get("execution_emitted_order_ids", []))}


    def handle_lifecycle_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != ORDER_LIFECYCLE_EVENT:
            return []
        return []
