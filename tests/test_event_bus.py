from __future__ import annotations

from dataclasses import FrozenInstanceError

from bot.events import BaseEvent, EventBus, MARKET_EVENT, SIGNAL_EVENT


def _event(cycle_id: str = "cycle-1", event_type: str = MARKET_EVENT, payload: dict | None = None, timestamp: int = 100) -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=event_type,
        timestamp=timestamp,
        cycle_id=cycle_id,
        snapshot_hash="",
        payload=payload or {"v": 1},
    )


def test_fifo_order():
    bus = EventBus()
    bus.publish(_event(payload={"i": 1}))
    bus.publish(_event(payload={"i": 2}))
    stream = bus.process_queue()
    assert [item.payload["i"] for item in stream] == [1, 2]


def test_handler_registration():
    bus = EventBus()

    def handler(_: BaseEvent) -> list[BaseEvent]:
        return []

    bus.register_handler(MARKET_EVENT, handler)
    bus.publish(_event())
    stream = bus.process_queue()
    assert len(stream) == 1


def test_event_immutability():
    event = _event(payload={"nested": {"value": 1}})
    try:
        event.payload["nested"] = {"value": 2}
        raised = False
    except TypeError:
        raised = True
    assert raised

    try:
        event.cycle_id = "changed"
        raised_frozen = False
    except FrozenInstanceError:
        raised_frozen = True
    assert raised_frozen


def test_handler_returned_events_appended():
    bus = EventBus()

    def to_signal(event: BaseEvent) -> list[BaseEvent]:
        return [_event(event_type=SIGNAL_EVENT, cycle_id=event.cycle_id, payload={"source": event.event_type})]

    bus.register_handler(MARKET_EVENT, to_signal)
    bus.publish(_event(event_type=MARKET_EVENT))
    stream = bus.process_queue()
    assert [item.event_type for item in stream] == [MARKET_EVENT, SIGNAL_EVENT]


def test_replay_determinism():
    bus_a = EventBus()
    bus_b = EventBus()

    def to_signal(event: BaseEvent) -> list[BaseEvent]:
        return [_event(event_type=SIGNAL_EVENT, cycle_id=event.cycle_id, payload={"source": event.event_type})]

    bus_a.register_handler(MARKET_EVENT, to_signal)
    bus_b.register_handler(MARKET_EVENT, to_signal)

    events = [_event(cycle_id="c-1", payload={"i": 1}), _event(cycle_id="c-1", payload={"i": 2})]
    stream_a = bus_a.replay(events)
    stream_b = bus_b.replay(events)

    assert [repr(item) for item in stream_a] == [repr(item) for item in stream_b]


def test_no_time_usage():
    from pathlib import Path

    source = Path("bot/events/event_bus.py").read_text()
    assert "time(" not in source
    assert "random" not in source


def test_stable_event_id_generation():
    bus = EventBus()
    bus.publish(_event(cycle_id="c-7", event_type=MARKET_EVENT))
    bus.publish(_event(cycle_id="c-7", event_type=SIGNAL_EVENT))
    stream = bus.process_queue()
    assert stream[0].event_id == "c-7-MARKET_EVENT-1"
    assert stream[1].event_id == "c-7-SIGNAL_EVENT-2"


def test_multiple_handlers_same_event():
    bus = EventBus()

    def h1(event: BaseEvent) -> list[BaseEvent]:
        return [_event(event_type=SIGNAL_EVENT, cycle_id=event.cycle_id, payload={"h": 1})]

    def h2(event: BaseEvent) -> list[BaseEvent]:
        return [_event(event_type=SIGNAL_EVENT, cycle_id=event.cycle_id, payload={"h": 2})]

    bus.register_handler(MARKET_EVENT, h1)
    bus.register_handler(MARKET_EVENT, h2)
    bus.publish(_event(event_type=MARKET_EVENT))
    stream = bus.process_queue()

    assert [item.payload["h"] for item in stream if item.event_type == SIGNAL_EVENT] == [1, 2]
