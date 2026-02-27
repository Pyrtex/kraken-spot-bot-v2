from __future__ import annotations

from pathlib import Path

from bot.events import BROKER_ORDER_EVENT, EXECUTION_EVENT, ORDER_LIFECYCLE_EVENT, BaseEvent
from bot.order_lifecycle import OrderLifecycleEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine() -> OrderLifecycleEngine:
    return OrderLifecycleEngine(_Config())


def _broker_event(*, event_id: str = "e-1", order_id: str = "o-1", status: str = "NEW", fills: list[dict] | None = None, original_size: float = 1.0, cycle_id: str = "c-1", snapshot_hash: str = "b-h") -> BaseEvent:
    return BaseEvent(
        event_id=event_id,
        event_type=BROKER_ORDER_EVENT,
        timestamp=1,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "order_id": order_id,
            "pair": "BTCUSD",
            "direction": "LONG",
            "status": status,
            "mode": "DRY_RUN",
            "cluster": "other",
            "original_size": original_size,
            "fills": fills or [],
            "snapshot_hash": snapshot_hash,
        },
    )


def test_new_order_state():
    out = _engine().handle_broker_event(_broker_event(status="NEW"))
    assert out[0].event_type == ORDER_LIFECYCLE_EVENT
    assert out[0].payload["status"] == "NEW"


def test_partial_fill_merge():
    engine = _engine()
    engine.handle_broker_event(_broker_event(event_id="e-1", status="PARTIAL", fills=[{"size": 0.4, "price": 100.0, "fee_usd": 0.1}], original_size=1.0))
    out = engine.handle_broker_event(_broker_event(event_id="e-2", status="PARTIAL", fills=[{"size": 0.3, "price": 110.0, "fee_usd": 0.2}], original_size=1.0))[0]
    assert out.payload["filled_size"] == 0.7
    assert out.payload["remaining_size"] == 0.3


def test_full_fill_emits_execution():
    out = _engine().handle_broker_event(_broker_event(status="FILLED", fills=[{"size": 1.0, "price": 100.0, "fee_usd": 0.1}], original_size=1.0))
    assert [e.event_type for e in out] == [ORDER_LIFECYCLE_EVENT, EXECUTION_EVENT]


def test_duplicate_event_ignored():
    engine = _engine()
    e = _broker_event(event_id="dup", status="FILLED", fills=[{"size": 1.0, "price": 100.0, "fee_usd": 0.1}], original_size=1.0)
    first = engine.handle_broker_event(e)
    second = engine.handle_broker_event(e)
    assert [x.event_type for x in first] == [ORDER_LIFECYCLE_EVENT, EXECUTION_EVENT]
    assert [x.event_type for x in second] == [ORDER_LIFECYCLE_EVENT]
    assert second[0].payload["duplicate_ignored"] is True


def test_cancel_flow():
    out = _engine().handle_broker_event(_broker_event(status="CANCELED", fills=[], original_size=1.0))
    assert [e.event_type for e in out] == [ORDER_LIFECYCLE_EVENT, EXECUTION_EVENT]
    assert out[0].payload["status"] == "CANCELED"


def test_deterministic_same_input_same_output():
    e = _broker_event(event_id="x", status="FILLED", fills=[{"size": 1.0, "price": 100.0, "fee_usd": 0.1}], original_size=1.0, cycle_id="c-x", snapshot_hash="s-x")
    a = _engine().handle_broker_event(e)
    b = _engine().handle_broker_event(e)
    assert repr(a[0]) == repr(b[0])


def test_no_time_usage():
    src = Path("bot/order_lifecycle/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src


def test_snapshot_propagation():
    out = _engine().handle_broker_event(_broker_event(snapshot_hash="snap-123", status="NEW"))
    assert out[0].payload["snapshot_hash"] == "snap-123"
