from __future__ import annotations

from collections import deque
from dataclasses import replace
from collections.abc import Mapping
from typing import Any, Callable

from ..telemetry.correlation import compute_corr_id
from ..telemetry.counters import CycleCounters
from ..telemetry.logger import compute_snapshot_hash, log_event
from .base import BaseEvent
from .errors import MissingRequiredFieldError, SnapshotPropagationError
from .requirements import REQUIRED_PAYLOAD_KEYS

Handler = Callable[[BaseEvent], list[BaseEvent]]


class EventBus:
    def __init__(
        self,
        *,
        strict_events: bool = False,
        max_events_per_cycle: int = 10_000,
        halt_on_queue_guard: bool = True,
    ) -> None:
        self._handlers: dict[str, list[Handler]] = {}
        self._queue: deque[BaseEvent] = deque()
        self._event_index = 0
        self._strict_events = strict_events
        self._max_events_per_cycle = max_events_per_cycle
        self._halt_on_queue_guard = halt_on_queue_guard
        self._cycle_counters: dict[str, CycleCounters] = {}

    def register_handler(self, event_type: str, handler: Handler) -> None:
        handlers = self._handlers.setdefault(event_type, [])
        handlers.append(handler)

    def publish(self, event: BaseEvent) -> BaseEvent | None:
        prepared = self._prepare_event(event)
        if prepared is None:
            return None
        normalized = self._with_event_id(prepared)
        handler_names = self._handler_names(normalized.event_type)
        handler_missing = len(handler_names) == 0

        self._counter(normalized.cycle_id).inc_enqueued(normalized.event_type)
        log_event(
            "EVENT_ENQUEUED",
            module="events",
            cycle_id=normalized.cycle_id,
            snapshot_hash=normalized.snapshot_hash,
            event_type=normalized.event_type,
            handler_name="|".join(handler_names),
            handler_missing=handler_missing,
            queue_size=len(self._queue) + 1,
        )

        if handler_missing:
            self._handle_missing_handler(normalized)
            return None

        self._queue.append(normalized)
        return normalized

    def process_queue(self) -> list[BaseEvent]:
        stream: list[BaseEvent] = []
        enqueued = 0
        dispatched = 0
        executed = 0
        max_size = len(self._queue)
        seen_cycles: set[str] = set()

        while self._queue:
            if dispatched >= self._max_events_per_cycle:
                guard_payload = {
                    "processed": dispatched,
                    "max_events_per_cycle": self._max_events_per_cycle,
                    "end_size": len(self._queue),
                    "halt_on_queue_guard": self._halt_on_queue_guard,
                }
                guard_hash = compute_snapshot_hash(guard_payload)
                log_event(
                    "QUEUE_GUARD_TRIGGERED",
                    level="ERROR" if self._halt_on_queue_guard else "WARNING",
                    module="events",
                    cycle_id=stream[-1].cycle_id if stream else None,
                    snapshot_hash=guard_hash,
                    **guard_payload,
                )
                log_event(
                    "ALERT_QUEUE_GUARD",
                    level="ERROR" if self._halt_on_queue_guard else "WARNING",
                    module="events",
                    cycle_id=stream[-1].cycle_id if stream else None,
                    snapshot_hash=guard_hash,
                    reason="queue_guard_triggered",
                    processed=dispatched,
                    limit=self._max_events_per_cycle,
                )
                if self._halt_on_queue_guard:
                    raise RuntimeError(
                        f"queue guard triggered after {dispatched} events (limit={self._max_events_per_cycle})"
                    )
                break

            event = self._queue.popleft()
            stream.append(event)
            seen_cycles.add(event.cycle_id)
            dispatched += 1
            self._counter(event.cycle_id).inc_dispatched(event.event_type)

            log_event(
                "EVENT_DISPATCHED",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=event.snapshot_hash,
                event_type=event.event_type,
                handler_name="|".join(self._handler_names(event.event_type)),
                queue_size_after=len(self._queue),
            )

            self._check_snapshot_match(event=event, handler_name="dispatch")
            self._emit_alerts(event)

            for handler in self._handlers.get(event.event_type, []):
                handler_name = getattr(handler, "__name__", handler.__class__.__name__)
                emitted = handler(event)
                executed += 1
                self._counter(event.cycle_id).inc_executed(event.event_type)
                log_event(
                    "EVENT_HANDLER_EXECUTED",
                    module="events",
                    cycle_id=event.cycle_id,
                    snapshot_hash=event.snapshot_hash,
                    event_type=event.event_type,
                    handler_name=handler_name,
                    queue_size_after=len(self._queue),
                )
                self._check_snapshot_match(event=event, handler_name=handler_name)

                parent_corr_id = self._payload_dict(event).get("corr_id", "")
                for candidate in emitted:
                    candidate_to_publish = self._with_parent_corr(candidate, parent_corr_id)
                    if self.publish(candidate_to_publish) is not None:
                        enqueued += 1
                        if len(self._queue) > max_size:
                            max_size = len(self._queue)

        stats_payload = {
            "enqueued": enqueued,
            "dispatched": dispatched,
            "executed": executed,
            "max_size": max_size,
            "end_size": len(self._queue),
        }
        log_event(
            "QUEUE_STATS",
            module="events",
            cycle_id=stream[-1].cycle_id if stream else None,
            snapshot_hash=compute_snapshot_hash(stats_payload),
            **stats_payload,
        )

        for cycle_id in sorted(seen_cycles):
            counters = self._counter(cycle_id)
            payload = counters.to_payload()
            log_event(
                "CYCLE_COUNTERS",
                module="events",
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash({"cycle_id": cycle_id, "counters": payload, "top_types": counters.top_types(5)}),
                counters=payload,
                top_types=counters.top_types(5),
                dropped_invalid=counters.dropped_invalid,
                dropped_no_handler=counters.dropped_no_handler,
                snapshot_mismatch=counters.snapshot_mismatch,
            )

        return stream

    def replay(self, events: list[BaseEvent]) -> list[BaseEvent]:
        self._queue.clear()
        self._event_index = 0
        for event in events:
            self.publish(event)
        return self.process_queue()

    def ensure_handlers(self, event_types: list[str]) -> None:
        missing = [event_type for event_type in event_types if len(self._handlers.get(event_type, [])) == 0]
        if missing:
            raise RuntimeError(f"Missing handlers for event types: {missing}")

    def _prepare_event(self, event: BaseEvent) -> BaseEvent | None:
        payload = self._payload_dict(event)
        if event.event_type in REQUIRED_PAYLOAD_KEYS:
            if "snapshot_hash" not in payload:
                payload["snapshot_hash"] = str(event.snapshot_hash or "")
            if "corr_id" not in payload:
                payload["corr_id"] = self._corr_from_payload(
                    cycle_id=event.cycle_id,
                    snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
                    payload=payload,
                )
        missing = [key for key in REQUIRED_PAYLOAD_KEYS.get(event.event_type, []) if key not in payload]
        if missing:
            return self._handle_invalid_payload(event=event, payload=payload, missing=missing)
        return replace(event, payload=payload)

    def _handle_invalid_payload(self, *, event: BaseEvent, payload: dict[str, Any], missing: list[str]) -> BaseEvent | None:
        self._counter(event.cycle_id).dropped_invalid += 1
        log_event(
            "EVENT_PAYLOAD_INVALID",
            level="ERROR" if self._strict_events else "WARNING",
            module="events",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            event_type=event.event_type,
            missing_keys=sorted(missing),
            queue_size=len(self._queue),
        )
        if not self._strict_events:
            log_event(
                "ALERT_PAYLOAD_INVALID",
                level="WARNING",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
                corr_id=str(payload.get("corr_id", "")),
                reason="missing_required_payload_keys",
                event_type=event.event_type,
                missing_keys=sorted(missing),
            )
            return None
        raise MissingRequiredFieldError(f"missing payload keys for {event.event_type}: {sorted(missing)}")

    def _with_event_id(self, event: BaseEvent) -> BaseEvent:
        self._event_index += 1
        generated_event_id = f"{event.cycle_id}-{event.event_type}-{self._event_index}"
        payload_snapshot_hash = str(self._payload_dict(event).get("snapshot_hash", ""))
        snapshot_hash = payload_snapshot_hash or str(event.snapshot_hash or "")
        if not snapshot_hash:
            snapshot_hash = compute_snapshot_hash({"event_type": event.event_type, "timestamp": event.timestamp, "payload": self._payload_dict(event)})
        return replace(event, event_id=generated_event_id, snapshot_hash=snapshot_hash)

    def _handler_names(self, event_type: str) -> list[str]:
        handlers = self._handlers.get(event_type, [])
        return [getattr(h, "__name__", h.__class__.__name__) for h in handlers]

    def _handle_missing_handler(self, event: BaseEvent) -> None:
        self._counter(event.cycle_id).dropped_no_handler += 1
        payload: dict[str, Any] = {
            "event_type": event.event_type,
            "event_id": event.event_id,
            "reason": "missing_handler",
        }
        if self._strict_events:
            log_event(
                "EVENT_HANDLER_MISSING",
                level="ERROR",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=event.snapshot_hash,
                **payload,
            )
            raise RuntimeError(f"No handler registered for event_type={event.event_type}")

        log_event(
            "EVENT_DROPPED_NO_HANDLER",
            level="WARNING",
            module="events",
            cycle_id=event.cycle_id,
            snapshot_hash=event.snapshot_hash,
            **payload,
        )

    def _check_snapshot_match(self, *, event: BaseEvent, handler_name: str) -> None:
        if event.event_type not in REQUIRED_PAYLOAD_KEYS:
            return
        payload = self._payload_dict(event)
        if "snapshot_hash" not in payload:
            return
        payload_hash = str(payload.get("snapshot_hash", ""))
        if payload_hash == event.snapshot_hash:
            return
        self._counter(event.cycle_id).snapshot_mismatch += 1
        log_event(
            "SNAPSHOT_MISMATCH",
            level="ERROR" if self._strict_events else "WARNING",
            module="events",
            cycle_id=event.cycle_id,
            snapshot_hash=event.snapshot_hash,
            event_type=event.event_type,
            envelope_hash=event.snapshot_hash,
            payload_hash=payload_hash,
            corr_id=str(payload.get("corr_id", "")),
            handler_name=handler_name,
        )
        if self._strict_events:
            raise SnapshotPropagationError(f"snapshot mismatch for {event.event_type}: {event.snapshot_hash} != {payload_hash}")

    def _with_parent_corr(self, event: BaseEvent, parent_corr_id: str) -> BaseEvent:
        if not parent_corr_id:
            return event
        payload = self._payload_dict(event)
        if "corr_id" in payload:
            return event
        payload["corr_id"] = parent_corr_id
        if event.event_type in REQUIRED_PAYLOAD_KEYS and "snapshot_hash" not in payload:
            payload["snapshot_hash"] = str(event.snapshot_hash or "")
        return replace(event, payload=payload)

    def _emit_alerts(self, event: BaseEvent) -> None:
        payload = self._payload_dict(event)
        if event.event_type == "EXCHANGE_RECONCILIATION_EVENT" and str(payload.get("drift_classification", "")) == "CRITICAL":
            log_event(
                "ALERT_DRIFT_CRITICAL",
                level="WARNING",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=event.snapshot_hash,
                corr_id=str(payload.get("corr_id", "")),
                reason="exchange_reconciliation_critical",
                balance_drift=float(payload.get("balance_drift", 0.0)),
                position_drift=float(payload.get("position_drift", 0.0)),
                order_drift=int(payload.get("order_drift", 0)),
            )
        if event.event_type == "GLOBAL_TRADING_STATE_EVENT" and (not bool(payload.get("trading_enabled", True))):
            log_event(
                "ALERT_GLOBAL_HALT",
                level="WARNING",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=event.snapshot_hash,
                corr_id=str(payload.get("corr_id", "")),
                reason=str(payload.get("halt_reason", "unknown")),
            )

    def _corr_from_payload(self, *, cycle_id: str, snapshot_hash: str, payload: dict[str, Any]) -> str:
        pair = str(payload.get("pair", ""))
        direction = str(payload.get("direction", ""))
        order_id = str(payload.get("order_id", payload.get("client_order_id", "")))
        return compute_corr_id(cycle_id=cycle_id, pair=pair, direction=direction, order_id=order_id, snapshot_hash=snapshot_hash)

    def _payload_dict(self, event: BaseEvent) -> dict[str, Any]:
        if not isinstance(event.payload, Mapping):
            return {}
        mutable = self._to_mutable(event.payload)
        return mutable if isinstance(mutable, dict) else {}

    def _to_mutable(self, value: Any) -> Any:
        if isinstance(value, Mapping):
            return {k: self._to_mutable(v) for k, v in value.items()}
        if isinstance(value, tuple):
            return [self._to_mutable(item) for item in value]
        if isinstance(value, frozenset):
            return [self._to_mutable(item) for item in sorted(value, key=str)]
        if isinstance(value, list):
            return [self._to_mutable(item) for item in value]
        if isinstance(value, set):
            return [self._to_mutable(item) for item in sorted(value, key=str)]
        return value

    def _counter(self, cycle_id: str) -> CycleCounters:
        return self._cycle_counters.setdefault(cycle_id, CycleCounters())
