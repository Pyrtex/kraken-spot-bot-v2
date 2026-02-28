from __future__ import annotations

from bot.events import BaseEvent, MARKET_EVENT, SIGNAL_EVENT
from bot.strategy import StrategyEngine


def _market_event(*, pair: str = "BTCUSD", timeframe: int = 300, closes: tuple[float, float] = (100.0, 110.0), cluster: str = "store_of_value", cycle_id: str = "c-1") -> BaseEvent:
    payload = {
        "pair": pair,
        "timeframe": timeframe,
        "cluster": cluster,
        "candles": [{"close": closes[0]}, {"close": closes[1]}],
        "snapshot_hash": "market-hash",
    }
    return BaseEvent(
        event_id="",
        event_type=MARKET_EVENT,
        timestamp=1000,
        cycle_id=cycle_id,
        snapshot_hash="event-hash",
        payload=payload,
    )


def _engine() -> StrategyEngine:
    return StrategyEngine(config={})


def test_long_signal():
    out = _engine().handle_market_event(_market_event(closes=(100.0, 101.0)))
    assert out[0].payload["signal"]["direction"] == "LONG"


def test_short_signal():
    out = _engine().handle_market_event(_market_event(closes=(100.0, 99.0)))
    assert out[0].payload["signal"]["direction"] == "SHORT"


def test_flat_signal():
    out = _engine().handle_market_event(_market_event(closes=(100.0, 100.0)))
    assert out[0].payload["signal"]["direction"] == "FLAT"


def test_strength_calculation():
    out = _engine().handle_market_event(_market_event(closes=(100.0, 110.0)))
    assert out[0].payload["signal"]["strength"] == 0.1


def test_strength_rounding():
    out = _engine().handle_market_event(_market_event(closes=(3.0, 3.123456789)))
    assert out[0].payload["signal"]["strength"] == 0.04115226


def test_signal_event_generated():
    out = _engine().handle_market_event(_market_event())
    assert len(out) == 1
    assert out[0].event_type == SIGNAL_EVENT


def test_cluster_metadata_propagation():
    out = _engine().handle_market_event(_market_event(cluster="smart_contract"))
    assert out[0].payload["signal"]["cluster"] == "smart_contract"


def test_deterministic_output_same_input():
    event = _market_event(closes=(90.0, 99.0), cycle_id="c-22")
    a = _engine().handle_market_event(event)
    b = _engine().handle_market_event(event)
    assert repr(a[0]) == repr(b[0])


def test_multiple_market_events_order():
    engine = _engine()
    e1 = _market_event(pair="BTCUSD", closes=(100.0, 101.0), cycle_id="c-1")
    e2 = _market_event(pair="ETHUSD", closes=(50.0, 49.0), cycle_id="c-1")
    out = [*engine.handle_market_event(e1), *engine.handle_market_event(e2)]
    assert [item.payload["signal"]["pair"] for item in out] == ["BTCUSD", "ETHUSD"]
