from __future__ import annotations

from pathlib import Path

from bot.events import BaseEvent, MARKET_EVENT, MTM_PRICE_EVENT
from bot.mtm import MTMEngine


def _market_event(*, pair: str = "BTCUSD", close_a: str = "100.0", close_b: str = "101.5", cycle_id: str = "c-1", snapshot_hash: str = "mkt-1") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=MARKET_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "pair": pair,
            "timeframe": 300,
            "snapshot_hash": snapshot_hash,
            "candles": [{"close": close_a}, {"close": close_b}],
        },
    )


def test_market_event_generates_mtm_event():
    out = MTMEngine().handle_market_event(_market_event())
    assert len(out) == 1
    assert out[0].event_type == MTM_PRICE_EVENT


def test_last_close_used():
    out = MTMEngine().handle_market_event(_market_event(close_a="100.0", close_b="123.456"))
    assert out[0].payload["price"] == 123.456


def test_deterministic_same_input_same_output():
    engine = MTMEngine()
    event = _market_event(cycle_id="c-2", snapshot_hash="s-2")
    a = engine.handle_market_event(event)[0]
    b = MTMEngine().handle_market_event(event)[0]
    assert repr(a) == repr(b)


def test_multiple_pairs_preserve_order():
    engine = MTMEngine()
    a = engine.handle_market_event(_market_event(pair="BTCUSD"))[0]
    b = engine.handle_market_event(_market_event(pair="ETHUSD"))[0]
    assert [a.payload["pair"], b.payload["pair"]] == ["BTCUSD", "ETHUSD"]


def test_no_time_usage_in_mtm_module():
    src = Path("bot/mtm/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    out = MTMEngine().handle_market_event(_market_event(snapshot_hash="snap-123"))
    assert out[0].payload["snapshot_hash"] == "snap-123"
