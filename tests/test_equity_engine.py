from __future__ import annotations

from bot.equity import EquityEngine
from bot.events import BaseEvent, EQUITY_METRICS_EVENT, MTM_PRICE_EVENT, PORTFOLIO_ACCOUNTED_EVENT


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(initial_cash: float = 1000.0) -> EquityEngine:
    return EquityEngine(_Config({"INITIAL_CASH_USD": initial_cash}))


def _accounted_event(*, pair: str = "BTCUSD", size: float = 2.0, cash_usd: float = 800.0, cycle_id: str = "c-1", snapshot_hash: str = "acc-hash") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PORTFOLIO_ACCOUNTED_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "pair": pair,
            "new_position_size": size,
            "cash_usd": cash_usd,
            "portfolio_version": 1,
            "snapshot_hash": snapshot_hash,
            "side": "LONG" if size > 0 else "FLAT",
            "cluster": "store_of_value",
        },
    )


def test_equity_event_emitted():
    out = _engine().handle_portfolio_accounted_event(_accounted_event())
    assert len(out) == 1
    assert out[0].event_type == EQUITY_METRICS_EVENT


def test_total_equity_calculation():
    engine = _engine()
    engine.handle_mtm_price_event(_mtm_event(pair="BTCUSD", price=1.0))
    out = engine.handle_portfolio_accounted_event(_accounted_event(size=2.0, cash_usd=800.0))
    assert out[0].payload["total_equity"] == 802.0


def test_exposure_ratio_calculation():
    engine = _engine()
    engine.handle_mtm_price_event(_mtm_event(pair="BTCUSD", price=1.0))
    out = engine.handle_portfolio_accounted_event(_accounted_event(size=2.0, cash_usd=800.0))
    assert out[0].payload["exposure_ratio"] == round(2.0 / 802.0, 8)


def test_zero_positions_equity():
    out = _engine().handle_portfolio_accounted_event(_accounted_event(size=0.0, cash_usd=800.0))
    assert out[0].payload["gross_position_value"] == 0.0
    assert out[0].payload["total_equity"] == 800.0


def test_deterministic_same_input_same_output():
    event = _accounted_event(cycle_id="c-22", snapshot_hash="s22")
    a = _engine().handle_portfolio_accounted_event(event)
    b = _engine().handle_portfolio_accounted_event(event)
    assert repr(a[0]) == repr(b[0])


def test_multiple_events_preserve_order():
    engine = _engine()
    a = engine.handle_portfolio_accounted_event(_accounted_event(pair="BTCUSD", size=1.0, cash_usd=900.0))[0]
    b = engine.handle_portfolio_accounted_event(_accounted_event(pair="ETHUSD", size=2.0, cash_usd=850.0))[0]
    assert [a.payload["pair"], b.payload["pair"]] == ["BTCUSD", "ETHUSD"]


def test_no_time_usage_in_equity_module():
    from pathlib import Path

    src = Path("bot/equity/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    out = _engine().handle_portfolio_accounted_event(_accounted_event(snapshot_hash="acc-123"))
    assert out[0].payload["snapshot_hash"] == "acc-123"


def _mtm_event(*, pair: str = "BTCUSD", price: float = 110.0, cycle_id: str = "c-1", snapshot_hash: str = "mtm-hash") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=MTM_PRICE_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={"pair": pair, "price": price, "timeframe": 300, "snapshot_hash": snapshot_hash},
    )


def test_gross_position_uses_mark_price():
    engine = _engine()
    engine.handle_mtm_price_event(_mtm_event(pair="BTCUSD", price=120.0))
    out = engine.handle_portfolio_accounted_event(_accounted_event(pair="BTCUSD", size=2.0, cash_usd=800.0))
    assert out[0].payload["gross_position_value"] == 240.0
    assert out[0].payload["total_equity"] == 1040.0


def test_missing_mark_price_returns_zero():
    out = _engine().handle_portfolio_accounted_event(_accounted_event(pair="BTCUSD", size=2.0, cash_usd=800.0))
    assert out[0].payload["gross_position_value"] == 0.0
