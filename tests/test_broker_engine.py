from __future__ import annotations

import pytest

from bot.broker import BrokerEngine
from bot.events import BROKER_ORDER_EVENT, BaseEvent, EventBus, ORDER_INTENT_EVENT


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def require(self, key):
        return self[key]


def _config(**overrides):
    base = {
        "BROKER_MODE": "DRY_RUN",
        "BROKER_ORDER_TYPE": "market",
        "BROKER_USE_TAKER_FEE": True,
        "BROKER_PAIR_ALLOWLIST": ["BTCUSD", "ETHUSD"],
        "BROKER_REQUIRE_ALLOWLIST": False,
        "MIN_NOTIONAL_USD": 20.0,
        "TAKER_FEE_RATE": 0.004,
        "MAKER_FEE_RATE": 0.0025,
        "KRAKEN_MAX_RPS": 2,
        "KRAKEN_TIMEOUT_SECONDS": 10,
        "STRICT_CONFIG": True,
        "BROKER_LIVE_CONFIRMATION_TOKEN": "",
    }
    base.update(overrides)
    return _Config(base)


def _intent_event(*, pair: str = "BTCUSD", direction: str = "LONG", risk_allowed: bool = True, cycle_id: str = "c-1", snapshot_hash: str = "intent-hash") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=ORDER_INTENT_EVENT,
        timestamp=123,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "pair": pair,
            "direction": direction,
            "target_size": 1.0,
            "notional_usd": 20.0,
            "risk_allowed": risk_allowed,
            "cluster": "store_of_value",
            "snapshot_hash": snapshot_hash,
            "reference_price": 100.0,
        },
    )


def test_dry_run_emits_broker_order_event():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    out = engine.handle_order_intent_event(_intent_event())
    assert len(out) == 1
    assert out[0].event_type == BROKER_ORDER_EVENT
    assert out[0].payload["mode"] == "DRY_RUN"


def test_blocked_intent_emits_failed_broker_order_event():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    out = engine.handle_order_intent_event(_intent_event(risk_allowed=False))
    assert out[0].payload["ok"] is False
    assert out[0].payload["error_code"] == "risk_disallowed"


def test_deterministic_same_input_same_output_dry_run():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    event = _intent_event(cycle_id="c-22", snapshot_hash="hash-22")
    a = engine.handle_order_intent_event(event)
    b = engine.handle_order_intent_event(event)
    assert repr(a[0]) == repr(b[0])


def test_multiple_events_preserve_order():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD", "ETHUSD"])
    e1 = _intent_event(pair="BTCUSD")
    e2 = _intent_event(pair="ETHUSD")
    out = [*engine.handle_order_intent_event(e1), *engine.handle_order_intent_event(e2)]
    assert [item.payload["pair"] for item in out] == ["BTCUSD", "ETHUSD"]


def test_no_time_usage_in_broker_engine():
    from pathlib import Path

    src = Path("bot/broker/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_live_mode_requires_confirmation_token():
    engine = BrokerEngine(_config(BROKER_MODE="LIVE", BROKER_LIVE_CONFIRMATION_TOKEN=""), allowed_pairs=["BTCUSD"])
    with pytest.raises(RuntimeError):
        engine.validate_startup()


def test_event_routing_completeness_order_intent_to_broker_order_event():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    bus = EventBus(strict_events=True)
    bus.register_handler(ORDER_INTENT_EVENT, engine.handle_order_intent_event)
    bus.register_handler(BROKER_ORDER_EVENT, engine.handle_execution_event)
    bus.publish(_intent_event())
    stream = bus.process_queue()
    assert [item.event_type for item in stream] == [ORDER_INTENT_EVENT, BROKER_ORDER_EVENT]


def test_snapshot_hash_propagation():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    out = engine.handle_order_intent_event(_intent_event(snapshot_hash="intent-123"))
    assert out[0].payload["snapshot_hash"] == out[0].snapshot_hash


def test_dry_run_makes_no_live_adapter_calls():
    engine = BrokerEngine(_config(BROKER_MODE="DRY_RUN"), allowed_pairs=["BTCUSD"])

    class _Adapter:
        def place_market_order(self, **_kwargs):
            raise AssertionError("LIVE adapter must not be called in DRY_RUN")

    engine._adapter = _Adapter()  # test-only override
    out = engine.handle_order_intent_event(_intent_event())
    assert out[0].payload["ok"] is True
