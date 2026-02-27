from __future__ import annotations

from collections import deque
from dataclasses import replace
from typing import Any, Callable

from ..telemetry.logger import compute_snapshot_hash, log_event
from .base import BaseEvent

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

    def register_handler(self, event_type: str, handler: Handler) -> None:
        handlers = self._handlers.setdefault(event_type, [])
        handlers.append(handler)

    def publish(self, event: BaseEvent) -> BaseEvent | None:
        normalized = self._with_event_id(event)
        handler_names = self._handler_names(normalized.event_type)
        handler_missing = len(handler_names) == 0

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

        while self._queue:
            if dispatched >= self._max_events_per_cycle:
                guard_payload = {
                    "processed": dispatched,
                    "max_events_per_cycle": self._max_events_per_cycle,
                    "end_size": len(self._queue),
                    "halt_on_queue_guard": self._halt_on_queue_guard,
                }
                log_event(
                    "QUEUE_GUARD_TRIGGERED",
                    level="ERROR" if self._halt_on_queue_guard else "WARNING",
                    module="events",
                    cycle_id=stream[-1].cycle_id if stream else None,
                    snapshot_hash=compute_snapshot_hash(guard_payload),
                    **guard_payload,
                )
                if self._halt_on_queue_guard:
                    raise RuntimeError(
                        f"queue guard triggered after {dispatched} events (limit={self._max_events_per_cycle})"
                    )
                break

            event = self._queue.popleft()
            stream.append(event)
            dispatched += 1
            log_event(
                "EVENT_DISPATCHED",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=event.snapshot_hash,
                event_type=event.event_type,
                handler_name="|".join(self._handler_names(event.event_type)),
                queue_size_after=len(self._queue),
            )

            for handler in self._handlers.get(event.event_type, []):
                emitted = handler(event)
                handler_name = getattr(handler, "__name__", handler.__class__.__name__)
                executed += 1
                log_event(
                    "EVENT_HANDLER_EXECUTED",
                    module="events",
                    cycle_id=event.cycle_id,
                    snapshot_hash=event.snapshot_hash,
                    event_type=event.event_type,
                    handler_name=handler_name,
                    queue_size_after=len(self._queue),
                )
                for candidate in emitted:
                    if self.publish(candidate) is not None:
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

    def _with_event_id(self, event: BaseEvent) -> BaseEvent:
        self._event_index += 1
        generated_event_id = f"{event.cycle_id}-{event.event_type}-{self._event_index}"
        payload_for_hash = {
            "event_type": event.event_type,
            "timestamp": event.timestamp,
            "payload": event.payload,
        }
        return replace(
            event,
            event_id=generated_event_id,
            snapshot_hash=compute_snapshot_hash(payload_for_hash),
        )

    def _handler_names(self, event_type: str) -> list[str]:
        handlers = self._handlers.get(event_type, [])
        return [getattr(h, "__name__", h.__class__.__name__) for h in handlers]

    def _handle_missing_handler(self, event: BaseEvent) -> None:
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
