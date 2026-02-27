from __future__ import annotations

from pathlib import Path

from bot.capital import CapitalAllocationEngine
from bot.events import ORDER_INTENT_EVENT, PERFORMANCE_METRICS_EVENT, RISK_STATE_EVENT, SIZED_ORDER_INTENT_EVENT, BaseEvent


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(**overrides) -> CapitalAllocationEngine:
    cfg = _Config(
        {
            "CAPITAL_ENABLE": True,
            "CAPITAL_RISK_PER_TRADE_PCT": 0.02,
            "CAPITAL_MAX_NOTIONAL_PCT": 0.10,
            "CAPITAL_MIN_NOTIONAL_USD": 10.0,
        }
    )
    cfg.update(overrides)
    return CapitalAllocationEngine(cfg)


def _perf_event(*, equity: float = 1000.0, exposure: float = 0.2, cycle_id: str = "c-perf", snapshot_hash: str = "perf-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PERFORMANCE_METRICS_EVENT,
        timestamp=1,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={"total_equity": equity, "exposure_ratio": exposure, "snapshot_hash": snapshot_hash},
    )


def _risk_state_event(*, trading_allowed: bool = True, cycle_id: str = "c-risk", snapshot_hash: str = "risk-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=RISK_STATE_EVENT,
        timestamp=2,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={"trading_allowed": trading_allowed, "snapshot_hash": snapshot_hash},
    )


def _order_event(*, direction: str = "LONG", target_size: float = 1.0, cycle_id: str = "c-order", snapshot_hash: str = "order-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=ORDER_INTENT_EVENT,
        timestamp=3,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "pair": "BTCUSD",
            "direction": direction,
            "target_size": target_size,
            "notional_usd": 20.0,
            "risk_allowed": True,
            "reason": "ok",
            "cluster": "store_of_value",
            "snapshot_hash": snapshot_hash,
        },
    )


def test_sized_event_emitted():
    engine = _engine()
    engine.handle_performance_metrics_event(_perf_event())
    out = engine.handle_order_intent_event(_order_event())
    assert len(out) == 1
    assert out[0].event_type == SIZED_ORDER_INTENT_EVENT


def test_equity_updates_internal_state():
    engine = _engine()
    engine.handle_performance_metrics_event(_perf_event(equity=1500.0, exposure=0.33))
    out = engine.handle_order_intent_event(_order_event())[0]
    assert out.payload["equity_reference"] == 1500.0
    assert out.payload["exposure_ratio"] == 0.33


def test_risk_halt_blocks_non_flat():
    engine = _engine()
    engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    engine.handle_risk_state_event(_risk_state_event(trading_allowed=False))
    out = engine.handle_order_intent_event(_order_event(direction="LONG"))[0]
    assert out.payload["notional_usd"] == 0.0
    assert out.payload["sized_quantity"] == 0.0


def test_flat_allowed_under_halt():
    engine = _engine()
    engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    engine.handle_risk_state_event(_risk_state_event(trading_allowed=False))
    out = engine.handle_order_intent_event(_order_event(direction="FLAT", target_size=0.0))[0]
    assert out.payload["sized_quantity"] == 0.0
    assert out.payload["notional_usd"] == 0.0


def test_notional_calculation_correct():
    engine = _engine(CAPITAL_RISK_PER_TRADE_PCT=0.02, CAPITAL_MAX_NOTIONAL_PCT=0.10)
    engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    out = engine.handle_order_intent_event(_order_event())[0]
    assert out.payload["notional_usd"] == 20.0


def test_min_notional_blocks():
    engine = _engine(CAPITAL_MIN_NOTIONAL_USD=30.0)
    engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    out = engine.handle_order_intent_event(_order_event())[0]
    assert out.payload["notional_usd"] == 0.0


def test_multiple_events_preserve_order():
    engine = _engine()
    engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    a = engine.handle_order_intent_event(_order_event(cycle_id="c-1"))[0]
    b = engine.handle_order_intent_event(_order_event(cycle_id="c-2"))[0]
    assert [a.payload["cycle_id"], b.payload["cycle_id"]] == ["c-1", "c-2"]


def test_deterministic_same_input_same_output():
    event = _order_event(cycle_id="c-d", snapshot_hash="s-d")
    a_engine = _engine()
    a_engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    b_engine = _engine()
    b_engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    a = a_engine.handle_order_intent_event(event)[0]
    b = b_engine.handle_order_intent_event(event)[0]
    assert repr(a) == repr(b)


def test_no_time_usage_in_capital_module():
    src = Path("bot/capital/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    engine = _engine()
    engine.handle_performance_metrics_event(_perf_event(equity=1000.0))
    out = engine.handle_order_intent_event(_order_event(snapshot_hash="snap-123"))[0]
    assert out.payload["snapshot_hash"] == "snap-123"
