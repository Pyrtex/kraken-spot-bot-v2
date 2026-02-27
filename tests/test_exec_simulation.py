from __future__ import annotations

from pathlib import Path

from bot.broker import BrokerEngine
from bot.events import BaseEvent, ORDER_INTENT_EVENT


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _config(**overrides):
    base = {
        "BROKER_MODE": "DRY_RUN",
        "BROKER_PAIR_ALLOWLIST": ["BTCUSD"],
        "BROKER_REQUIRE_ALLOWLIST": False,
        "MIN_NOTIONAL_USD": 20.0,
        "EXEC_SIM_ENABLE": True,
        "EXEC_SIM_SPREAD_BPS": 8.0,
        "EXEC_SIM_SLIPPAGE_BPS": 5.0,
        "EXEC_SIM_PARTIAL_FILLS": True,
        "EXEC_SIM_PARTIAL_FILL_COUNT": 2,
        "EXEC_SIM_PARTIAL_FILL_SPLITS": "60/40",
        "EXEC_SIM_FEE_MODE": "TAKER",
        "EXEC_SIM_TAKER_FEE_RATE": 0.004,
        "EXEC_SIM_MAKER_FEE_RATE": 0.0025,
        "EXEC_SIM_MIN_TICK": 0.00000001,
        "EXEC_SIM_MIN_SIZE": 0.00000001,
    }
    base.update(overrides)
    return _Config(base)


def _intent(*, direction: str, reference_price: float | None = 100.0, notional_usd: float = 20.0, target_size: float = 1.0, snapshot_hash: str = "snap-1") -> BaseEvent:
    payload = {
        "pair": "BTCUSD",
        "direction": direction,
        "target_size": target_size,
        "notional_usd": notional_usd,
        "risk_allowed": True,
        "cluster": "store_of_value",
        "snapshot_hash": snapshot_hash,
        "equity_reference": 200.0,
    }
    if reference_price is not None:
        payload["reference_price"] = reference_price
    return BaseEvent(event_id="", event_type=ORDER_INTENT_EVENT, timestamp=123, cycle_id="c-1", snapshot_hash=snapshot_hash, payload=payload)


def _fills(event):
    return event.payload["fills"]


def test_buy_uses_ask_and_positive_slippage():
    out = BrokerEngine(_config(), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="LONG"))[0]
    fill_price = _fills(out)[0]["price"]
    assert fill_price > 100.04  # ask with 8bps spread is 100.04 before slippage


def test_sell_uses_bid_and_negative_slippage():
    out = BrokerEngine(_config(), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="SHORT"))[0]
    fill_price = _fills(out)[0]["price"]
    assert fill_price < 99.96  # bid with 8bps spread is 99.96 before slippage


def test_missing_price_blocks_deterministically():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    out = engine.handle_order_intent_event(_intent(direction="LONG", reference_price=None))[0]
    assert out.payload["ok"] is False
    assert out.payload["error_code"] == "missing_price"


def test_fee_computation_taker_vs_maker():
    taker = BrokerEngine(_config(EXEC_SIM_FEE_MODE="TAKER"), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="LONG"))[0]
    maker = BrokerEngine(_config(EXEC_SIM_FEE_MODE="MAKER"), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="LONG"))[0]
    taker_fee = round(sum(float(item["fee_usd"]) for item in _fills(taker)), 8)
    maker_fee = round(sum(float(item["fee_usd"]) for item in _fills(maker)), 8)
    assert taker_fee > maker_fee


def test_partial_fills_sum_to_total_size():
    out = BrokerEngine(_config(EXEC_SIM_PARTIAL_FILLS=True), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="LONG", target_size=1.25))[0]
    total = round(sum(float(item["size"]) for item in _fills(out)), 8)
    assert total == 1.25


def test_deterministic_same_input_same_output():
    engine = BrokerEngine(_config(), allowed_pairs=["BTCUSD"])
    event = _intent(direction="LONG", snapshot_hash="hash-x")
    a = engine.handle_order_intent_event(event)[0]
    b = engine.handle_order_intent_event(event)[0]
    assert repr(a) == repr(b)


def test_rounding_tick_and_size_quantum_applied():
    out = BrokerEngine(_config(EXEC_SIM_MIN_TICK=0.01, EXEC_SIM_MIN_SIZE=0.1), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="LONG", target_size=1.03))[0]
    for item in _fills(out):
        price_steps = float(item["price"]) / 0.01
        size_steps = float(item["size"]) / 0.1
        assert abs(price_steps - round(price_steps)) <= 1e-8
        assert abs(size_steps - round(size_steps)) <= 1e-8


def test_snapshot_hash_propagation():
    out = BrokerEngine(_config(), allowed_pairs=["BTCUSD"]).handle_order_intent_event(_intent(direction="LONG", snapshot_hash="snap-123"))[0]
    assert out.payload["snapshot_hash"] == out.snapshot_hash


def test_no_time_usage_in_exec_sim_module():
    src = Path("bot/broker/exec_sim.py").read_text()
    assert "time(" not in src
    assert "random" not in src
