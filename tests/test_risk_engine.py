from __future__ import annotations

from bot.events import BaseEvent, ORDER_INTENT_EVENT, PORTFOLIO_UPDATE_EVENT
from bot.risk import RiskEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def require(self, key):
        return self[key]


def _engine(min_notional: float = 20.0) -> RiskEngine:
    return RiskEngine(_Config({"MIN_NOTIONAL_USD": min_notional, "USD_ONLY": True, "STRICT_CONFIG": True}))


def _portfolio_update_event(*, pair: str = "BTCUSD", side: str = "LONG", cluster: str = "store_of_value", cycle_id: str = "c-1", snapshot_hash: str = "p-hash") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=PORTFOLIO_UPDATE_EVENT,
        timestamp=123,
        cycle_id=cycle_id,
        snapshot_hash=snapshot_hash,
        payload={
            "pair": pair,
            "side": side,
            "size": 1.0,
            "cluster": cluster,
            "snapshot_hash": snapshot_hash,
        },
    )


def test_portfolio_update_generates_order_intent():
    out = _engine().handle_portfolio_update_event(_portfolio_update_event())
    assert len(out) == 1
    assert out[0].event_type == ORDER_INTENT_EVENT


def test_flat_generates_zero_size_intent():
    out = _engine().handle_portfolio_update_event(_portfolio_update_event(side="FLAT"))
    assert out[0].payload["target_size"] == 0.0
    assert out[0].payload["notional_usd"] == 0.0


def test_invalid_min_notional_blocks():
    out = _engine(min_notional=0.0).handle_portfolio_update_event(_portfolio_update_event(side="LONG"))
    assert out[0].payload["risk_allowed"] is False
    assert out[0].payload["reason"] == "invalid_min_notional"


def test_deterministic_same_input_same_output():
    event = _portfolio_update_event(side="SHORT", cycle_id="c-22")
    a = _engine().handle_portfolio_update_event(event)
    b = _engine().handle_portfolio_update_event(event)
    assert repr(a[0]) == repr(b[0])


def test_multiple_events_preserve_order():
    engine = _engine()
    e1 = _portfolio_update_event(pair="BTCUSD", side="LONG")
    e2 = _portfolio_update_event(pair="ETHUSD", side="SHORT")
    out = [*engine.handle_portfolio_update_event(e1), *engine.handle_portfolio_update_event(e2)]
    assert [x.payload["pair"] for x in out] == ["BTCUSD", "ETHUSD"]


def test_no_time_usage_in_risk_module():
    from pathlib import Path

    source = Path("bot/risk/engine.py").read_text()
    assert "time(" not in source
    assert "datetime" not in source
    assert "random" not in source
    assert "uuid" not in source


def test_snapshot_hash_propagation():
    out = _engine().handle_portfolio_update_event(_portfolio_update_event(snapshot_hash="snap-123"))
    assert out[0].payload["snapshot_hash"] == out[0].snapshot_hash
    assert out[0].payload["risk"]["metadata"]["source_snapshot_hash"] == "snap-123"
