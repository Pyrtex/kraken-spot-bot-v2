from __future__ import annotations

from bot.events import BaseEvent, PORTFOLIO_UPDATE_EVENT, SIGNAL_EVENT
from bot.portfolio import PortfolioEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _signal_event(*, pair: str = "BTCUSD", direction: str = "LONG", cluster: str = "store_of_value", cycle_id: str = "c-1", snapshot_hash: str = "sig-hash") -> BaseEvent:
    payload = {
        "signal": {
            "pair": pair,
            "direction": direction,
            "strength": 0.25,
            "timeframe": 300,
            "cluster": cluster,
            "snapshot_hash": snapshot_hash,
        }
    }
    return BaseEvent(
        event_id="",
        event_type=SIGNAL_EVENT,
        timestamp=12345,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload=payload,
    )


def _engine() -> PortfolioEngine:
    return PortfolioEngine(_Config({"INITIAL_CASH_USD": 1000.0}))


def test_signal_creates_update_event():
    out = _engine().handle_signal_event(_signal_event())
    assert len(out) == 1
    assert out[0].event_type == PORTFOLIO_UPDATE_EVENT


def test_long_position_created():
    engine = _engine()
    engine.handle_signal_event(_signal_event(direction="LONG"))
    pos = engine.portfolio.positions["BTCUSD"]
    assert pos.side == "LONG"
    assert pos.size == 1.0


def test_short_position_created():
    engine = _engine()
    engine.handle_signal_event(_signal_event(direction="SHORT"))
    pos = engine.portfolio.positions["BTCUSD"]
    assert pos.side == "SHORT"
    assert pos.size == -1.0


def test_flat_closes_position():
    engine = _engine()
    engine.handle_signal_event(_signal_event(direction="LONG"))
    engine.handle_signal_event(_signal_event(direction="FLAT"))
    pos = engine.portfolio.positions["BTCUSD"]
    assert pos.side == "FLAT"
    assert pos.size == 0.0


def test_deterministic_same_input_same_output():
    event = _signal_event(direction="SHORT", cycle_id="c-22")
    out_a = _engine().handle_signal_event(event)
    out_b = _engine().handle_signal_event(event)
    assert repr(out_a[0]) == repr(out_b[0])


def test_multiple_signals_preserve_order():
    engine = _engine()
    a = _signal_event(pair="BTCUSD", direction="LONG", cycle_id="c-1")
    b = _signal_event(pair="ETHUSD", direction="SHORT", cycle_id="c-1")
    out = [*engine.handle_signal_event(a), *engine.handle_signal_event(b)]
    assert [item.payload["pair"] for item in out] == ["BTCUSD", "ETHUSD"]


def test_metadata_propagation():
    engine = _engine()
    engine.handle_signal_event(_signal_event(cluster="smart_contract", snapshot_hash="abc123"))
    pos = engine.portfolio.positions["BTCUSD"]
    assert pos.metadata["cluster"] == "smart_contract"
    assert pos.metadata["source_snapshot_hash"] == "abc123"


def test_no_time_usage_in_portfolio():
    from pathlib import Path

    assert "time(" not in Path("bot/portfolio/engine.py").read_text()
    assert "datetime" not in Path("bot/portfolio/engine.py").read_text()
    assert "random" not in Path("bot/portfolio/engine.py").read_text()
    assert "uuid" not in Path("bot/portfolio/engine.py").read_text()
