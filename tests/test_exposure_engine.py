from __future__ import annotations

from pathlib import Path

from bot.events import BaseEvent, EQUITY_METRICS_EVENT, EXPOSURE_VALIDATED_EVENT, PORTFOLIO_ACCOUNTED_EVENT, SIZED_ORDER_INTENT_EVENT
from bot.exposure import ExposureControlEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(**overrides) -> ExposureControlEngine:
    cfg = _Config(
        {
            "EXPOSURE_ENABLE": True,
            "EXPOSURE_MAX_TOTAL_RATIO": 1.0,
            "EXPOSURE_MAX_SINGLE_RATIO": 0.35,
            "EXPOSURE_MAX_ACTIVE_POSITIONS": 5,
        }
    )
    cfg.update(overrides)
    return ExposureControlEngine(cfg)


def _equity_event(*, total_equity: float = 1000.0, cycle_id: str = "c-eq", snapshot_hash: str = "eq-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=EQUITY_METRICS_EVENT,
        timestamp=1,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={"total_equity": total_equity, "snapshot_hash": snapshot_hash},
    )


def _portfolio_event(*, pair: str = "BTCUSD", size: float = 1.0, cycle_id: str = "c-p", snapshot_hash: str = "p-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PORTFOLIO_ACCOUNTED_EVENT,
        timestamp=2,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={"pair": pair, "new_position_size": size, "snapshot_hash": snapshot_hash},
    )


def _sized_event(*, pair: str = "BTCUSD", direction: str = "LONG", notional: float = 20.0, cycle_id: str = "c-s", snapshot_hash: str = "s-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=SIZED_ORDER_INTENT_EVENT,
        timestamp=3,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "pair": pair,
            "direction": direction,
            "target_size": 1.0 if direction != "FLAT" else 0.0,
            "notional_usd": notional,
            "cluster": "store_of_value",
            "risk_allowed": True,
            "reason": "ok",
            "snapshot_hash": snapshot_hash,
        },
    )


def test_pass_through_when_disabled():
    engine = _engine(EXPOSURE_ENABLE=False)
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_sized_order_intent_event(_sized_event(notional=200.0))[0]
    assert out.event_type == EXPOSURE_VALIDATED_EVENT
    assert out.payload["approved_notional"] == 200.0
    assert out.payload["blocked_reason"] is None


def test_block_total_exposure():
    engine = _engine(EXPOSURE_MAX_TOTAL_RATIO=0.1)
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_sized_order_intent_event(_sized_event(notional=150.0))[0]
    assert out.payload["approved_notional"] == 0.0
    assert out.payload["blocked_reason"] == "max_total_exposure"


def test_block_single_exposure():
    engine = _engine(EXPOSURE_MAX_TOTAL_RATIO=1.0, EXPOSURE_MAX_SINGLE_RATIO=0.1)
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_sized_order_intent_event(_sized_event(notional=150.0))[0]
    assert out.payload["approved_notional"] == 0.0
    assert out.payload["blocked_reason"] == "max_single_exposure"


def test_block_max_positions():
    engine = _engine(EXPOSURE_MAX_ACTIVE_POSITIONS=1, EXPOSURE_MAX_SINGLE_RATIO=1.0, EXPOSURE_MAX_TOTAL_RATIO=10.0)
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    engine.handle_portfolio_accounted_event(_portfolio_event(pair="BTCUSD", size=1.0))
    out = engine.handle_sized_order_intent_event(_sized_event(pair="ETHUSD", notional=20.0))[0]
    assert out.payload["approved_notional"] == 0.0
    assert out.payload["blocked_reason"] == "max_active_positions"


def test_flat_always_allowed():
    engine = _engine(EXPOSURE_MAX_TOTAL_RATIO=0.0, EXPOSURE_MAX_SINGLE_RATIO=0.0)
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_sized_order_intent_event(_sized_event(direction="FLAT", notional=20.0))[0]
    assert out.payload["blocked_reason"] is None


def test_deterministic_same_input_same_output():
    e1 = _engine()
    e1.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    a = e1.handle_sized_order_intent_event(_sized_event(cycle_id="c-d", snapshot_hash="s-d"))[0]

    e2 = _engine()
    e2.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    b = e2.handle_sized_order_intent_event(_sized_event(cycle_id="c-d", snapshot_hash="s-d"))[0]
    assert repr(a) == repr(b)


def test_multiple_events_preserve_order():
    engine = _engine()
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    a = engine.handle_sized_order_intent_event(_sized_event(pair="BTCUSD", cycle_id="c-1"))[0]
    b = engine.handle_sized_order_intent_event(_sized_event(pair="ETHUSD", cycle_id="c-2"))[0]
    assert [a.payload["cycle_id"], b.payload["cycle_id"]] == ["c-1", "c-2"]


def test_no_time_usage_in_exposure_module():
    src = Path("bot/exposure/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    engine = _engine()
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_sized_order_intent_event(_sized_event(snapshot_hash="snap-123"))[0]
    assert out.payload["snapshot_hash"] == "snap-123"
