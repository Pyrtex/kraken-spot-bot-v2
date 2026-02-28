from __future__ import annotations

from pathlib import Path

from bot.broker import BrokerEngine
from bot.events import BaseEvent, PERFORMANCE_METRICS_EVENT, RISK_STATE_EVENT, ORDER_INTENT_EVENT
from bot.risk_guard import RiskGuardEngine, RiskGuardState


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(**overrides) -> RiskGuardEngine:
    cfg = _Config(
        {
            "RISK_GUARD_ENABLE": True,
            "RISK_MAX_DRAWDOWN_PCT": 0.2,
            "RISK_MAX_EXPOSURE_RATIO": 1.0,
            "RISK_HALT_PERSISTENT": True,
        }
    )
    cfg.update(overrides)
    return RiskGuardEngine(cfg)


def _performance_event(*, cycle_id: str = "c-1", snapshot_hash: str = "p-1", drawdown_pct: float = 0.0, exposure_ratio: float = 0.5) -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PERFORMANCE_METRICS_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "snapshot_hash": snapshot_hash,
            "drawdown_pct": drawdown_pct,
            "exposure_ratio": exposure_ratio,
            "total_equity": 1000.0,
        },
    )


def test_risk_state_event_emitted():
    out = _engine().handle_performance_metrics_event(_performance_event())
    assert len(out) == 1
    assert out[0].event_type == RISK_STATE_EVENT


def test_drawdown_triggers_halt():
    out = _engine().handle_performance_metrics_event(_performance_event(drawdown_pct=0.2))[0]
    assert out.payload["trading_allowed"] is False
    assert out.payload["halt_reason"] == "max_drawdown_exceeded"


def test_exposure_triggers_halt():
    out = _engine().handle_performance_metrics_event(_performance_event(drawdown_pct=0.1, exposure_ratio=1.01))[0]
    assert out.payload["trading_allowed"] is False
    assert out.payload["halt_reason"] == "exposure_limit_exceeded"


def test_persistent_halt_behavior():
    engine = _engine(RISK_HALT_PERSISTENT=True)
    engine.handle_performance_metrics_event(_performance_event(drawdown_pct=0.25))
    out = engine.handle_performance_metrics_event(_performance_event(drawdown_pct=0.0, exposure_ratio=0.1))[0]
    assert out.payload["trading_allowed"] is False
    assert out.payload["halt_reason"] == "max_drawdown_exceeded"


def test_non_persistent_halt_behavior():
    engine = _engine(RISK_HALT_PERSISTENT=False)
    engine.handle_performance_metrics_event(_performance_event(drawdown_pct=0.25))
    out = engine.handle_performance_metrics_event(_performance_event(drawdown_pct=0.0, exposure_ratio=0.1))[0]
    assert out.payload["trading_allowed"] is True
    assert out.payload["halt_reason"] == ""


def test_flat_allowed_when_halted():
    state = RiskGuardState(trading_allowed=False, halt_reason="max_drawdown_exceeded", snapshot_hash="h")
    broker_cfg = _Config(
        {
            "BROKER_MODE": "DRY_RUN",
            "BROKER_ORDER_TYPE": "market",
            "BROKER_USE_TAKER_FEE": True,
            "BROKER_PAIR_ALLOWLIST": ["BTCUSD"],
            "BROKER_REQUIRE_ALLOWLIST": False,
            "MIN_NOTIONAL_USD": 20.0,
            "TAKER_FEE_RATE": 0.004,
            "MAKER_FEE_RATE": 0.0025,
            "KRAKEN_MAX_RPS": 2,
            "KRAKEN_TIMEOUT_SECONDS": 10,
        }
    )
    broker = BrokerEngine(broker_cfg, allowed_pairs=["BTCUSD"], risk_guard_state=state)
    event = BaseEvent(
        event_id="",
        event_type=ORDER_INTENT_EVENT,
        timestamp=1,
        cycle_id="c-flat",
        snapshot_hash="s-flat",
        payload={
            "pair": "BTCUSD",
            "direction": "FLAT",
            "target_size": 0.0,
            "notional_usd": 0.0,
            "risk_allowed": True,
            "cluster": "other",
            "snapshot_hash": "s-flat",
        },
    )
    out = broker.handle_order_intent_event(event)[0]
    assert out.payload["ok"] is True


def test_deterministic_same_input_same_output():
    event = _performance_event(cycle_id="c-9", snapshot_hash="s-9", drawdown_pct=0.1, exposure_ratio=0.2)
    a = _engine().handle_performance_metrics_event(event)[0]
    b = _engine().handle_performance_metrics_event(event)[0]
    assert repr(a) == repr(b)


def test_multiple_events_preserve_order():
    engine = _engine()
    a = engine.handle_performance_metrics_event(_performance_event(cycle_id="c-1"))[0]
    b = engine.handle_performance_metrics_event(_performance_event(cycle_id="c-2"))[0]
    assert [a.payload["cycle_id"], b.payload["cycle_id"]] == ["c-1", "c-2"]


def test_no_time_usage_in_risk_guard_module():
    src = Path("bot/risk_guard/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    out = _engine().handle_performance_metrics_event(_performance_event(snapshot_hash="snap-123"))[0]
    assert out.payload["snapshot_hash"] == "snap-123"
