from __future__ import annotations

from collections import deque
from dataclasses import replace
from typing import Callable

from ..telemetry.logger import compute_snapshot_hash, log_event
from .base import BaseEvent

Handler = Callable[[BaseEvent], list[BaseEvent]]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}
        self._queue: deque[BaseEvent] = deque()
        self._event_index = 0

    def register_handler(self, event_type: str, handler: Handler) -> None:
        handlers = self._handlers.setdefault(event_type, [])
        handlers.append(handler)

    def publish(self, event: BaseEvent) -> BaseEvent:
        normalized = self._with_event_id(event)
        self._queue.append(normalized)
        log_event(
            "EVENT_ENQUEUED",
            module="events",
            cycle_id=normalized.cycle_id,
            snapshot_hash=normalized.snapshot_hash,
            event_type=normalized.event_type,
            handler_name="",
            queue_size=len(self._queue),
        )
        return normalized

    def process_queue(self) -> list[BaseEvent]:
        stream: list[BaseEvent] = []
        while self._queue:
            event = self._queue.popleft()
            stream.append(event)
            log_event(
                "EVENT_DISPATCHED",
                module="events",
                cycle_id=event.cycle_id,
                snapshot_hash=event.snapshot_hash,
                event_type=event.event_type,
                handler_name="",
                queue_size=len(self._queue),
            )

            for handler in self._handlers.get(event.event_type, []):
                emitted = handler(event)
                handler_name = getattr(handler, "__name__", handler.__class__.__name__)
                log_event(
                    "EVENT_HANDLER_EXECUTED",
                    module="events",
                    cycle_id=event.cycle_id,
                    snapshot_hash=event.snapshot_hash,
                    event_type=event.event_type,
                    handler_name=handler_name,
                    queue_size=len(self._queue),
                )
                for candidate in emitted:
                    self.publish(candidate)

        return stream

    def replay(self, events: list[BaseEvent]) -> list[BaseEvent]:
        self._queue.clear()
        self._event_index = 0
        for event in events:
            self.publish(event)
        return self.process_queue()

    def _with_event_id(self, event: BaseEvent) -> BaseEvent:
        self._event_index += 1
        generated_event_id = f"{event.cycle_id}-{event.event_type}-{self._event_index}"
        payload_for_hash = {
            "event_type": event.event_type,
            "timestamp": event.timestamp,
            "cycle_id": event.cycle_id,
            "payload": event.payload,
        }
        return replace(
            event,
            event_id=generated_event_id,
            snapshot_hash=compute_snapshot_hash(payload_for_hash),
        )
