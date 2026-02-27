from __future__ import annotations

from bot.events import BaseEvent, EXECUTION_EVENT
from bot.oms import OMSEngine, PORTFOLIO_ACCOUNTED_EVENT


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine() -> OMSEngine:
    return OMSEngine(_Config({"INITIAL_CASH_USD": 1000.0, "OMS_ENABLE_LEDGER": True, "OMS_MAX_LEDGER_SIZE": 10000, "OMS_STRICT_MODE": True}))


def _exec_event(*, pair: str = "BTCUSD", direction: str = "LONG", size: float = 1.0, price: float = 100.0, fee: float = 1.0, ok: bool = True, txid: str = "TX1", cycle_id: str = "c-1") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=EXECUTION_EVENT,
        timestamp=100,
        cycle_id=cycle_id,
        snapshot_hash="exec-hash",
        payload={
            "ok": ok,
            "pair": pair,
            "direction": direction,
            "executed_size": size,
            "fill_price": price,
            "notional_usd": round(size * price, 8),
            "cluster": "store_of_value",
            "snapshot_hash": "exec-hash",
            "broker": {
                "fills": [
                    {
                        "pair": pair,
                        "side": "buy" if direction == "LONG" else "sell",
                        "size": size,
                        "price": price,
                        "fee_usd": fee,
                        "cost_usd": round(size * price, 8),
                        "txid": txid,
                        "raw": {},
                    }
                ]
            },
        },
    )


def test_execution_event_updates_position_buy():
    engine = _engine()
    out = engine.handle_execution_event(_exec_event(direction="LONG", size=2.0, price=100.0, fee=1.0))
    assert out[0].event_type == PORTFOLIO_ACCOUNTED_EVENT
    assert out[0].payload["new_position_size"] == 2.0


def test_execution_event_updates_position_sell():
    engine = _engine()
    engine.handle_execution_event(_exec_event(direction="LONG", size=2.0, price=100.0, fee=0.0, txid="TXB"))
    out = engine.handle_execution_event(_exec_event(direction="SHORT", size=1.0, price=120.0, fee=0.0, txid="TXS"))
    assert out[0].payload["new_position_size"] == 1.0


def test_fee_deducted_from_cash():
    engine = _engine()
    out = engine.handle_execution_event(_exec_event(direction="LONG", size=1.0, price=100.0, fee=2.5))
    assert out[0].payload["cash_usd"] == 897.5


def test_flat_execution_does_not_modify_portfolio():
    engine = _engine()
    before = engine.snapshot.snapshot_hash
    out = engine.handle_execution_event(_exec_event(ok=False))
    assert out[0].payload["snapshot_hash"] == before


def test_deterministic_same_input_same_output():
    event = _exec_event(direction="LONG", size=1.5, price=99.0, fee=1.0, cycle_id="c-22")
    a = _engine().handle_execution_event(event)
    b = _engine().handle_execution_event(event)
    assert repr(a[0]) == repr(b[0])


def test_trade_record_appended():
    engine = _engine()
    engine.handle_execution_event(_exec_event(txid="T1"))
    assert len(engine.trade_ledger) == 1
    assert engine.trade_ledger[0].txid == "T1"


def test_multiple_events_preserve_order():
    engine = _engine()
    a = engine.handle_execution_event(_exec_event(pair="BTCUSD", txid="T1"))[0]
    b = engine.handle_execution_event(_exec_event(pair="ETHUSD", txid="T2"))[0]
    assert [a.payload["pair"], b.payload["pair"]] == ["BTCUSD", "ETHUSD"]


def test_snapshot_hash_changes_only_on_state_change():
    engine = _engine()
    h0 = engine.snapshot.snapshot_hash
    engine.handle_execution_event(_exec_event(ok=False))
    h1 = engine.snapshot.snapshot_hash
    engine.handle_execution_event(_exec_event(ok=True, txid="TT"))
    h2 = engine.snapshot.snapshot_hash
    assert h0 == h1
    assert h1 != h2


def test_no_time_usage_in_oms_module():
    from pathlib import Path

    src = Path("bot/oms/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src
