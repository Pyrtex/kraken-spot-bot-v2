from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from bot.events import BaseEvent, EventBus, MARKET_EVENT, PORTFOLIO_UPDATE_EVENT, SIGNAL_EVENT
from bot.portfolio import PortfolioEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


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

    def passthrough(_: BaseEvent) -> list[BaseEvent]:
        return []

    bus.register_handler(MARKET_EVENT, passthrough)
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
    with pytest.raises(TypeError):
        event.payload["nested"] = {"value": 2}
    with pytest.raises(FrozenInstanceError):
        event.cycle_id = "changed"


def test_handler_returned_events_appended():
    bus = EventBus()

    def to_signal(event: BaseEvent) -> list[BaseEvent]:
        return [_event(event_type=SIGNAL_EVENT, cycle_id=event.cycle_id, payload={"source": event.event_type})]

    def consume_signal(_: BaseEvent) -> list[BaseEvent]:
        return []

    bus.register_handler(MARKET_EVENT, to_signal)
    bus.register_handler(SIGNAL_EVENT, consume_signal)
    bus.publish(_event(event_type=MARKET_EVENT))
    stream = bus.process_queue()
    assert [item.event_type for item in stream] == [MARKET_EVENT, SIGNAL_EVENT]


def test_replay_determinism():
    bus_a = EventBus()
    bus_b = EventBus()

    def consume(_: BaseEvent) -> list[BaseEvent]:
        return []

    bus_a.register_handler(MARKET_EVENT, consume)
    bus_b.register_handler(MARKET_EVENT, consume)
    events = [_event(cycle_id="c-1", payload={"i": 1}), _event(cycle_id="c-1", payload={"i": 2})]
    assert [repr(item) for item in bus_a.replay(events)] == [repr(item) for item in bus_b.replay(events)]


def test_no_time_usage():
    from pathlib import Path

    source = Path("bot/events/event_bus.py").read_text()
    assert "time(" not in source
    assert "random" not in source


def test_stable_event_id_generation():
    bus = EventBus()

    def consume(_: BaseEvent) -> list[BaseEvent]:
        return []

    bus.register_handler(MARKET_EVENT, consume)
    bus.register_handler(SIGNAL_EVENT, consume)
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

    def consume(_: BaseEvent) -> list[BaseEvent]:
        return []

    bus.register_handler(MARKET_EVENT, h1)
    bus.register_handler(MARKET_EVENT, h2)
    bus.register_handler(SIGNAL_EVENT, consume)
    bus.publish(_event(event_type=MARKET_EVENT))
    stream = bus.process_queue()
    assert [item.payload["h"] for item in stream if item.event_type == SIGNAL_EVENT] == [1, 2]


def test_event_without_handler_strict_raises():
    bus = EventBus(strict_events=True)
    with pytest.raises(RuntimeError):
        bus.publish(_event(event_type="UNKNOWN_EVENT"))


def test_event_without_handler_non_strict_drops_and_logs(capsys):
    bus = EventBus(strict_events=False)
    result = bus.publish(_event(event_type="UNKNOWN_EVENT"))
    assert result is None
    stream = bus.process_queue()
    assert stream == []
    captured = capsys.readouterr().out
    assert "EVENT_DROPPED_NO_HANDLER" in captured


def test_portfolio_update_event_is_consumed():
    engine = PortfolioEngine(_Config({"INITIAL_CASH_USD": 0.0}))
    bus = EventBus(strict_events=True)
    bus.register_handler(PORTFOLIO_UPDATE_EVENT, engine.handle_portfolio_update_event)
    bus.publish(
        _event(
            event_type=PORTFOLIO_UPDATE_EVENT,
            payload={"pair": "BTCUSD", "side": "LONG", "size": 1.0, "cluster": "store_of_value", "snapshot_hash": "h1"},
        )
    )
    stream = bus.process_queue()
    assert len(stream) == 1
    assert stream[0].event_type == PORTFOLIO_UPDATE_EVENT
    assert engine.portfolio.positions["BTCUSD"].side == "LONG"


def test_queue_guard_triggers_deterministically():
    bus = EventBus(max_events_per_cycle=2, halt_on_queue_guard=True)

    def looper(event: BaseEvent) -> list[BaseEvent]:
        return [_event(event_type=MARKET_EVENT, cycle_id=event.cycle_id, payload={"loop": event.payload.get("loop", 0) + 1})]

    bus.register_handler(MARKET_EVENT, looper)
    bus.publish(_event(event_type=MARKET_EVENT, payload={"loop": 0}))
    with pytest.raises(RuntimeError):
        bus.process_queue()
