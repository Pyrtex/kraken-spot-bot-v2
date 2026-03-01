from __future__ import annotations

from bot.events import BaseEvent, PERFORMANCE_METRICS_EVENT, PORTFOLIO_ACCOUNTED_EVENT
from bot.reconciliation import ReconciliationEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _Adapter:
    def __init__(self, balances: dict[str, float]) -> None:
        self._balances = balances

    def get_balances(self, cycle_id: str):
        return dict(self._balances)

    def get_open_orders(self, cycle_id: str):
        return []

    def get_trades(self, cycle_id: str):
        return []


def _perf_event() -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PERFORMANCE_METRICS_EVENT,
        timestamp=2,
        cycle_id="c-1",
        snapshot_hash="snap-perf",
        payload={"snapshot_hash": "snap-perf"},
    )


def _portfolio_event(cash_usd: float) -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PORTFOLIO_ACCOUNTED_EVENT,
        timestamp=1,
        cycle_id="c-1",
        snapshot_hash="snap-portfolio",
        payload={
            "cash_usd": cash_usd,
            "pair": "BTCUSD",
            "new_position_size": 0.0,
            "snapshot_hash": "snap-portfolio",
        },
    )


def _engine_with_adapter(balances: dict[str, float]) -> ReconciliationEngine:
    cfg = _Config(
        {
            "RECONCILIATION_ENABLE": True,
            "RECONCILIATION_INTERVAL_CYCLES": 1,
            "RECONCILIATION_MODE": "PASSIVE",
            "RECONCILIATION_STRICT": False,
            "RECONCILIATION_BALANCE_TOLERANCE": 0.00000001,
            "RECONCILIATION_POSITION_TOLERANCE": 0.00000001,
            "RECONCILIATION_ORDER_TOLERANCE": 0.00000001,
            "RECONCILIATION_HALT_ON_CRITICAL": False,
        }
    )
    return ReconciliationEngine(cfg, exchange_adapter=_Adapter(balances))


def test_exchange_truth_normalizes_zusd_to_usd():
    engine = _engine_with_adapter({"ZUSD": 1000.0})
    balances, _, _, _, _ = engine._exchange_truth("c-test")
    assert balances["USD"] == 1000.0


def test_exchange_cash_uses_normalized_usd_not_zero_when_only_zusd():
    engine = _engine_with_adapter({"ZUSD": 1000.0})
    engine.handle_portfolio_accounted_event(_portfolio_event(1000.0))
    out_events = engine.handle_performance_metrics_event(_perf_event())
    exchange_event = out_events[1]
    assert exchange_event.payload["balance_drift"] == 0.0
    assert exchange_event.payload["balances_match"] is True
