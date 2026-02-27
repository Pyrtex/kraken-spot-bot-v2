from __future__ import annotations

from bot.events import BaseEvent, EXECUTION_EVENT, ORDER_INTENT_EVENT
from bot.execution import ExecutionEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine() -> ExecutionEngine:
    return ExecutionEngine(_Config({}))


def _order_intent_event(*, pair: str = "BTCUSD", direction: str = "LONG", risk_allowed: bool = True, cycle_id: str = "c-1", snapshot_hash: str = "intent-hash") -> BaseEvent:
    payload = {
        "pair": pair,
        "direction": direction,
        "target_size": 1.0,
        "notional_usd": 20.0,
        "risk_allowed": risk_allowed,
        "reason": "ok" if risk_allowed else "blocked",
        "cluster": "store_of_value",
        "snapshot_hash": snapshot_hash,
    }
    return BaseEvent(
        event_id="",
        event_type=ORDER_INTENT_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload=payload,
    )


def test_order_intent_generates_execution_event():
    out = _engine().handle_order_intent_event(_order_intent_event())
    assert len(out) == 1
    assert out[0].event_type == EXECUTION_EVENT


def test_blocked_intent_generates_zero_execution():
    out = _engine().handle_order_intent_event(_order_intent_event(risk_allowed=False))
    assert out[0].payload["executed_size"] == 0.0
    assert out[0].payload["fill_price"] == 0.0


def test_deterministic_same_input_same_output():
    event = _order_intent_event(direction="SHORT", cycle_id="c-22")
    a = _engine().handle_order_intent_event(event)
    b = _engine().handle_order_intent_event(event)
    assert repr(a[0]) == repr(b[0])


def test_multiple_events_preserve_order():
    engine = _engine()
    e1 = _order_intent_event(pair="BTCUSD")
    e2 = _order_intent_event(pair="ETHUSD")
    out = [*engine.handle_order_intent_event(e1), *engine.handle_order_intent_event(e2)]
    assert [x.payload["pair"] for x in out] == ["BTCUSD", "ETHUSD"]


def test_no_time_usage_in_execution():
    from pathlib import Path

    source = Path("bot/execution/engine.py").read_text()
    assert "time(" not in source
    assert "datetime" not in source
    assert "random" not in source
    assert "uuid" not in source


def test_snapshot_hash_propagation():
    out = _engine().handle_order_intent_event(_order_intent_event(snapshot_hash="intent-123"))
    assert out[0].payload["snapshot_hash"] == out[0].snapshot_hash
    assert out[0].payload["execution"]["metadata"]["source_snapshot_hash"] == "intent-123"
