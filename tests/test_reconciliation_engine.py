from __future__ import annotations

from pathlib import Path

import pytest

from bot.events import BaseEvent, EQUITY_METRICS_EVENT, PERFORMANCE_METRICS_EVENT, PORTFOLIO_ACCOUNTED_EVENT, RECONCILIATION_STATE_EVENT
from bot.reconciliation import ReconciliationEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(**overrides) -> ReconciliationEngine:
    cfg = _Config(
        {
            "RECONCILIATION_ENABLE": True,
            "RECONCILIATION_STRICT": False,
            "RECONCILIATION_TOLERANCE": 0.00000001,
        }
    )
    cfg.update(overrides)
    return ReconciliationEngine(cfg)


def _portfolio_event(*, cash_usd: float = 900.0, pair: str = "BTCUSD", size: float = 1.0, cycle_id: str = "c-p", snapshot_hash: str = "p-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PORTFOLIO_ACCOUNTED_EVENT,
        timestamp=1,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "cash_usd": cash_usd,
            "pair": pair,
            "new_position_size": size,
            "snapshot_hash": snapshot_hash,
        },
    )


def _equity_event(*, total_equity: float = 1000.0, gross_position_value: float = 100.0, exposure_ratio: float = 0.1, cycle_id: str = "c-e", snapshot_hash: str = "e-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=EQUITY_METRICS_EVENT,
        timestamp=2,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "total_equity": total_equity,
            "gross_position_value": gross_position_value,
            "exposure_ratio": exposure_ratio,
            "snapshot_hash": snapshot_hash,
        },
    )


def _performance_event(*, cycle_id: str = "c-perf", snapshot_hash: str = "perf-h") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PERFORMANCE_METRICS_EVENT,
        timestamp=3,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={"snapshot_hash": snapshot_hash},
    )


def _seed_consistent(engine: ReconciliationEngine) -> None:
    engine.handle_portfolio_accounted_event(_portfolio_event(cash_usd=900.0))
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0, gross_position_value=100.0, exposure_ratio=0.1))


def test_reconciliation_event_emitted():
    engine = _engine()
    _seed_consistent(engine)
    out = engine.handle_performance_metrics_event(_performance_event())
    assert len(out) == 1
    assert out[0].event_type == RECONCILIATION_STATE_EVENT


def test_equity_match_true():
    engine = _engine()
    _seed_consistent(engine)
    out = engine.handle_performance_metrics_event(_performance_event())[0]
    assert out.payload["equity_match"] is True


def test_equity_drift_detected():
    engine = _engine(RECONCILIATION_STRICT=False)
    engine.handle_portfolio_accounted_event(_portfolio_event(cash_usd=900.0))
    engine.handle_equity_metrics_event(_equity_event(total_equity=1005.0, gross_position_value=100.0, exposure_ratio=0.1))
    out = engine.handle_performance_metrics_event(_performance_event())[0]
    assert out.payload["equity_match"] is False
    assert out.payload["drift_abs"] == 5.0


def test_strict_mode_raises_on_drift():
    engine = _engine(RECONCILIATION_STRICT=True)
    engine.handle_portfolio_accounted_event(_portfolio_event(cash_usd=900.0))
    engine.handle_equity_metrics_event(_equity_event(total_equity=1005.0, gross_position_value=100.0, exposure_ratio=0.1))
    with pytest.raises(RuntimeError, match="RECONCILIATION_DRIFT_DETECTED"):
        engine.handle_performance_metrics_event(_performance_event())


def test_cash_non_negative():
    engine = _engine()
    engine.handle_portfolio_accounted_event(_portfolio_event(cash_usd=-1.0))
    engine.handle_equity_metrics_event(_equity_event(total_equity=99.0, gross_position_value=100.0, exposure_ratio=0.1))
    out = engine.handle_performance_metrics_event(_performance_event())[0]
    assert out.payload["cash_match"] is False


def test_exposure_non_negative():
    engine = _engine()
    engine.handle_portfolio_accounted_event(_portfolio_event(cash_usd=900.0))
    engine.handle_equity_metrics_event(_equity_event(total_equity=1000.0, gross_position_value=100.0, exposure_ratio=-0.1))
    out = engine.handle_performance_metrics_event(_performance_event())[0]
    assert out.payload["exposure_consistent"] is False


def test_deterministic_same_input_same_output():
    a = _engine()
    _seed_consistent(a)
    out_a = a.handle_performance_metrics_event(_performance_event(cycle_id="c-d", snapshot_hash="s-d"))[0]

    b = _engine()
    _seed_consistent(b)
    out_b = b.handle_performance_metrics_event(_performance_event(cycle_id="c-d", snapshot_hash="s-d"))[0]

    assert repr(out_a) == repr(out_b)


def test_multiple_events_preserve_order():
    engine = _engine()
    _seed_consistent(engine)
    a = engine.handle_performance_metrics_event(_performance_event(cycle_id="c-1", snapshot_hash="s-1"))[0]
    b = engine.handle_performance_metrics_event(_performance_event(cycle_id="c-2", snapshot_hash="s-2"))[0]
    assert [a.payload["cycle_id"], b.payload["cycle_id"]] == ["c-1", "c-2"]


def test_no_time_usage_in_reconciliation_module():
    src = Path("bot/reconciliation/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    engine = _engine()
    _seed_consistent(engine)
    out = engine.handle_performance_metrics_event(_performance_event(snapshot_hash="snap-123"))[0]
    assert out.payload["snapshot_hash"] == "snap-123"
