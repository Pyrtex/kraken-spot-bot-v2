from __future__ import annotations

from pathlib import Path

from bot.events import BaseEvent, EQUITY_METRICS_EVENT, PERFORMANCE_METRICS_EVENT
from bot.performance import PerformanceEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(window: int = 3) -> PerformanceEngine:
    return PerformanceEngine(_Config({"PERFORMANCE_ROLLING_WINDOW": window, "PERFORMANCE_ENABLE": True}))


def _equity_event(*, cycle_id: str = "c-1", snapshot_hash: str = "eq-1", total_equity: float = 1000.0, exposure_ratio: float = 0.2) -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=EQUITY_METRICS_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "snapshot_hash": snapshot_hash,
            "total_equity": total_equity,
            "exposure_ratio": exposure_ratio,
        },
    )


def test_performance_event_emitted():
    out = _engine().handle_equity_metrics_event(_equity_event())
    assert len(out) == 1
    assert out[0].event_type == PERFORMANCE_METRICS_EVENT


def test_equity_peak_updates():
    engine = _engine()
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_equity_metrics_event(_equity_event(total_equity=1200.0))[0]
    assert out.payload["equity_peak"] == 1200.0


def test_drawdown_calculation():
    engine = _engine()
    engine.handle_equity_metrics_event(_equity_event(total_equity=1200.0))
    out = engine.handle_equity_metrics_event(_equity_event(total_equity=900.0))[0]
    assert out.payload["drawdown_abs"] == 300.0
    assert out.payload["drawdown_pct"] == 0.25


def test_drawdown_zero_at_peak():
    out = _engine().handle_equity_metrics_event(_equity_event(total_equity=500.0))[0]
    assert out.payload["drawdown_abs"] == 0.0
    assert out.payload["drawdown_pct"] == 0.0


def test_rolling_return_calculation():
    engine = _engine()
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))
    out = engine.handle_equity_metrics_event(_equity_event(total_equity=980.0))[0]
    assert out.payload["rolling_return"] == -20.0


def test_volatility_proxy_calculation():
    engine = _engine(window=3)
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0))  # +1000
    engine.handle_equity_metrics_event(_equity_event(total_equity=1100.0))  # +100
    out = engine.handle_equity_metrics_event(_equity_event(total_equity=1050.0))[0]  # -50
    assert out.payload["rolling_volatility_proxy"] == round((1000.0 + 100.0 + 50.0) / 3, 8)


def test_multiple_events_preserve_order():
    engine = _engine()
    a = engine.handle_equity_metrics_event(_equity_event(cycle_id="c-1", total_equity=1000.0))[0]
    b = engine.handle_equity_metrics_event(_equity_event(cycle_id="c-2", total_equity=1050.0))[0]
    assert [a.payload["cycle_id"], b.payload["cycle_id"]] == ["c-1", "c-2"]


def test_deterministic_same_input_same_output():
    event = _equity_event(cycle_id="c-9", snapshot_hash="snap-9", total_equity=777.0)
    a = _engine().handle_equity_metrics_event(event)[0]
    b = _engine().handle_equity_metrics_event(event)[0]
    assert repr(a) == repr(b)


def test_no_time_usage_in_performance_module():
    src = Path("bot/performance/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    out = _engine().handle_equity_metrics_event(_equity_event(snapshot_hash="eq-777"))[0]
    assert out.payload["snapshot_hash"] == "eq-777"
