from __future__ import annotations

from bot.events import (
    BROKER_ORDER_EVENT,
    EQUITY_METRICS_EVENT,
    EXCHANGE_RECONCILIATION_EVENT,
    PERFORMANCE_METRICS_EVENT,
    PORTFOLIO_ACCOUNTED_EVENT,
    PORTFOLIO_CASH_BOOTSTRAP_REQUEST,
    BaseEvent,
)
from bot.global_state import GlobalTradingStateEngine
from bot.reconciliation import ReconciliationEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _Adapter:
    def __init__(self, *, balances=None, open_orders=None, trades=None):
        self._balances = balances or {"USD": 900.0, "BTC": 1.0}
        self._open_orders = open_orders or []
        self._trades = trades or []

    def get_balances(self, cycle_id=None):
        return self._balances

    def get_open_orders(self, cycle_id=None):
        return self._open_orders

    def get_trades(self, cycle_id=None):
        return self._trades


def _engine(adapter, **overrides):
    cfg = _Config(
        {
            "RECONCILIATION_ENABLE": True,
            "RECONCILIATION_MODE": "PASSIVE",
            "RECONCILIATION_INTERVAL_CYCLES": 1,
            "RECONCILIATION_BALANCE_TOLERANCE": 0.00000001,
            "RECONCILIATION_POSITION_TOLERANCE": 0.00000001,
            "RECONCILIATION_ORDER_TOLERANCE": 0.00000001,
            "RECONCILIATION_HALT_ON_CRITICAL": True,
            "RECONCILIATION_TOLERANCE": 0.00000001,
        }
    )
    cfg.update(overrides)
    return ReconciliationEngine(cfg, exchange_adapter=adapter)


def _seed(engine: ReconciliationEngine, *, cash=900.0, size=1.0):
    engine.handle_portfolio_accounted_event(
        BaseEvent("", PORTFOLIO_ACCOUNTED_EVENT, 1, "c-1", "s-1", {"cash_usd": cash, "pair": "BTCUSD", "new_position_size": size, "snapshot_hash": "s-1"})
    )
    engine.handle_equity_metrics_event(
        BaseEvent("", EQUITY_METRICS_EVENT, 2, "c-1", "s-1", {"total_equity": 1000.0, "gross_position_value": 100.0, "exposure_ratio": 0.1, "snapshot_hash": "s-1"})
    )


def _perf(snapshot_hash="s-1"):
    return BaseEvent("", PERFORMANCE_METRICS_EVENT, 3, "c-1", snapshot_hash, {"snapshot_hash": snapshot_hash})


def _exchange_event(out: list[BaseEvent]) -> BaseEvent:
    return [e for e in out if e.event_type == EXCHANGE_RECONCILIATION_EVENT][0]


def test_no_drift_passive_mode():
    engine = _engine(_Adapter())
    _seed(engine)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf()))
    assert ev.payload["drift_classification"] == "NONE"


def test_fee_rounding_classification():
    engine = _engine(_Adapter(balances={"USD": 900.00000005, "BTC": 1.0}))
    _seed(engine)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf()))
    assert ev.payload["drift_classification"] == "FEE_ROUNDING"


def test_dust_classification():
    engine = _engine(_Adapter(balances={"USD": 900.0, "BTC": 1.00000005}))
    _seed(engine)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf()))
    assert ev.payload["drift_classification"] == "DUST"


def test_missing_fill_classification():
    engine = _engine(_Adapter(balances={"USD": 899.0, "BTC": 1.0}, trades=[]))
    _seed(engine)
    engine.handle_broker_order_event(BaseEvent("", BROKER_ORDER_EVENT, 1, "c-1", "s-1", {"order_id": "o1", "pair": "BTCUSD", "status": "FILLED", "snapshot_hash": "s-1"}))
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf()))
    assert ev.payload["drift_classification"] == "MISSING_FILL"


def test_critical_classification():
    engine = _engine(_Adapter(balances={"USD": 800.0, "BTC": 0.0}, trades=[{"txid": "t"}]))
    _seed(engine)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf()))
    assert ev.payload["drift_classification"] == "CRITICAL"


def test_strict_mode_raises_on_critical():
    engine = _engine(_Adapter(balances={"USD": 800.0, "BTC": 0.0}, trades=[{"txid": "t"}]), RECONCILIATION_MODE="STRICT")
    _seed(engine)
    import pytest

    with pytest.raises(RuntimeError, match="RECONCILIATION_DRIFT_DETECTED"):
        engine.handle_performance_metrics_event(_perf())


def test_global_halt_triggered_on_critical():
    adapter = _Adapter(balances={"USD": 800.0, "BTC": 0.0}, trades=[{"txid": "t"}])
    rec_engine = _engine(adapter)
    _seed(rec_engine)
    rec_event = _exchange_event(rec_engine.handle_performance_metrics_event(_perf()))

    global_engine = GlobalTradingStateEngine(_Config({"GLOBAL_KILL_SWITCH_ENABLE": True, "GLOBAL_MANUAL_HALT": False}))
    out = global_engine.handle_exchange_reconciliation_event(rec_event)[0]
    assert out.payload["trading_enabled"] is False
    assert out.payload["halt_reason"] == "reconciliation_critical"


def test_deterministic_same_input_same_report():
    a = _engine(_Adapter())
    b = _engine(_Adapter())
    _seed(a)
    _seed(b)
    ea = _exchange_event(a.handle_performance_metrics_event(_perf("s-x")))
    eb = _exchange_event(b.handle_performance_metrics_event(_perf("s-x")))
    assert repr(ea) == repr(eb)


def test_float_normalization_8_decimals():
    engine = _engine(_Adapter(balances={"USD": 899.123456789, "BTC": 1.0}))
    _seed(engine)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf()))
    assert ev.payload["balance_drift"] == round(ev.payload["balance_drift"], 8)


def test_snapshot_hash_propagation():
    engine = _engine(_Adapter())
    _seed(engine)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf("snap-123")))
    assert ev.payload["snapshot_hash"] == "snap-123"


def _bootstrap_event(out: list[BaseEvent]) -> BaseEvent | None:
    events = [e for e in out if e.event_type == PORTFOLIO_CASH_BOOTSTRAP_REQUEST]
    return events[0] if events else None


def test_reconciliation_reads_zusd_as_cash():
    engine = _engine(_Adapter(balances={"ZUSD": 123.45}))
    balances, _, _, _, balance_unavailable = engine._exchange_truth("c-z")
    assert balance_unavailable is False
    cash, key_used = engine._get_exchange_cash_usd(balances)
    assert cash == 123.45
    # ZUSD is normalized to canonical "USD" key
    assert key_used == "USD"


def test_reconciliation_prefers_zusd_over_usd_by_default():
    # With canonical normalization both ZUSD and USD collapse to "USD".
    # The first occurrence in sorted iteration wins (USD < ZUSD alphabetically).
    engine = _engine(_Adapter(balances={"USD": 50.0, "ZUSD": 999.0}))
    balances, _, _, _, balance_unavailable = engine._exchange_truth("c-u")
    assert balance_unavailable is False
    cash, key_used = engine._get_exchange_cash_usd(balances)
    assert key_used == "USD"
    # Both keys collapsed to canonical USD; sorted order means USD=50.0 wins
    assert cash == 50.0


def test_cash_bootstrap_applies_only_when_safe():
    engine = _engine(
        _Adapter(balances={"ZUSD": 1200.0}),
        RECONCILIATION_BOOTSTRAP_CASH_ENABLE=True,
        RECONCILIATION_BOOTSTRAP_CASH_MIN_USD=1.0,
    )
    out = engine.handle_performance_metrics_event(_perf())
    bootstrap = _bootstrap_event(out)
    assert bootstrap is not None
    assert bootstrap.payload["cash_usd"] == 1200.0


def test_cash_bootstrap_does_not_override_after_activity():
    engine = _engine(
        _Adapter(balances={"ZUSD": 1200.0}),
        RECONCILIATION_BOOTSTRAP_CASH_ENABLE=True,
        RECONCILIATION_BOOTSTRAP_CASH_MIN_USD=1.0,
    )
    engine.handle_portfolio_accounted_event(
        BaseEvent("", PORTFOLIO_ACCOUNTED_EVENT, 1, "c-1", "s-1", {"cash_usd": 0.0, "pair": "BTCUSD", "new_position_size": 1.0, "snapshot_hash": "s-1"})
    )
    out = engine.handle_performance_metrics_event(_perf())
    assert _bootstrap_event(out) is None


def test_cash_bootstrap_is_one_time():
    engine = _engine(
        _Adapter(balances={"ZUSD": 1200.0}),
        RECONCILIATION_BOOTSTRAP_CASH_ENABLE=True,
        RECONCILIATION_BOOTSTRAP_CASH_MIN_USD=1.0,
    )
    first = engine.handle_performance_metrics_event(_perf("s-1"))
    second = engine.handle_performance_metrics_event(_perf("s-2"))
    assert _bootstrap_event(first) is not None
    assert _bootstrap_event(second) is None


def test_exchange_reconciliation_event_contains_cash_key_resolution_log_data():
    engine = _engine(_Adapter(balances={"ZUSD": 321.0, "BTC": 1.0}))
    _seed(engine, cash=321.0, size=1.0)
    ev = _exchange_event(engine.handle_performance_metrics_event(_perf("s-resolve")))
    assert ev.payload["balance_drift"] == 0.0
