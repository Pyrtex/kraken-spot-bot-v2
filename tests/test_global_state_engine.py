from __future__ import annotations

from pathlib import Path

from bot.events import BaseEvent, EXPOSURE_VALIDATED_EVENT, GLOBAL_TRADING_STATE_EVENT, PERFORMANCE_METRICS_EVENT, RECONCILIATION_STATE_EVENT, RISK_STATE_EVENT, SIZED_ORDER_INTENT_EVENT
from bot.global_state import GlobalTradingStateEngine, GlobalTradingStateRef
from bot.broker import BrokerEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(**overrides) -> GlobalTradingStateEngine:
    cfg = _Config({"GLOBAL_KILL_SWITCH_ENABLE": True, "GLOBAL_MANUAL_HALT": False})
    cfg.update(overrides)
    return GlobalTradingStateEngine(cfg)


def _risk_event(*, trading_allowed: bool = True, cycle_id: str = "c-r", snapshot_hash: str = "r-h") -> BaseEvent:
    return BaseEvent("", RISK_STATE_EVENT, 1, cycle_id, snapshot_hash, {"trading_allowed": trading_allowed, "snapshot_hash": snapshot_hash})


def _recon_event(*, equity_match: bool = True, cycle_id: str = "c-re", snapshot_hash: str = "re-h") -> BaseEvent:
    return BaseEvent("", RECONCILIATION_STATE_EVENT, 2, cycle_id, snapshot_hash, {"equity_match": equity_match, "snapshot_hash": snapshot_hash})


def _perf_event(*, cycle_id: str = "c-p", snapshot_hash: str = "p-h") -> BaseEvent:
    return BaseEvent("", PERFORMANCE_METRICS_EVENT, 3, cycle_id, snapshot_hash, {"snapshot_hash": snapshot_hash})


def _sized_event(*, direction: str = "LONG", notional_usd: float = 10.0, risk_allowed: bool = True, reason: str = "ok", cycle_id: str = "c-s", snapshot_hash: str = "s-h") -> BaseEvent:
    return BaseEvent("", SIZED_ORDER_INTENT_EVENT, 4, cycle_id, snapshot_hash, {
        "direction": direction,
        "notional_usd": notional_usd,
        "risk_allowed": risk_allowed,
        "reason": reason,
        "snapshot_hash": snapshot_hash,
    })


def test_global_state_event_emitted():
    out = _engine().handle_performance_event(_perf_event())
    assert len(out) == 1
    assert out[0].event_type == GLOBAL_TRADING_STATE_EVENT


def test_manual_halt_blocks_trading():
    out = _engine(GLOBAL_MANUAL_HALT=True).handle_performance_event(_perf_event())[0]
    assert out.payload["trading_enabled"] is False
    assert out.payload["halt_reason"] == "MANUAL"


def test_reconciliation_halt_priority():
    engine = _engine()
    out = engine.handle_reconciliation_event(_recon_event(equity_match=False))[0]
    assert out.payload["trading_enabled"] is False
    assert out.payload["halt_reason"] == "RECONCILIATION"


def test_risk_halt_priority():
    engine = _engine()
    out = engine.handle_risk_state_event(_risk_event(trading_allowed=False))[0]
    assert out.payload["trading_enabled"] is False
    assert out.payload["halt_reason"] == "RISK"


def test_capital_halt_priority():
    engine = _engine()
    out = engine.handle_sized_order_intent_event(_sized_event(notional_usd=0.0, direction="LONG", risk_allowed=True, reason="ok"))[0]
    assert out.payload["trading_enabled"] is False
    assert out.payload["halt_reason"] == "CAPITAL"


def test_priority_resolution_order():
    engine = _engine(GLOBAL_MANUAL_HALT=True)
    engine.handle_risk_state_event(_risk_event(trading_allowed=False))
    engine.handle_reconciliation_event(_recon_event(equity_match=False))
    out = engine.handle_performance_event(_perf_event())[0]
    assert out.payload["halt_reason"] == "MANUAL"


def test_trading_enabled_when_all_clear():
    out = _engine().handle_performance_event(_perf_event())[0]
    assert out.payload["trading_enabled"] is True
    assert out.payload["halt_reason"] == "NONE"


def test_deterministic_same_input_same_output():
    event = _perf_event(cycle_id="c-d", snapshot_hash="s-d")
    a = _engine().handle_performance_event(event)[0]
    b = _engine().handle_performance_event(event)[0]
    assert repr(a) == repr(b)


def test_multiple_events_preserve_order():
    engine = _engine()
    a = engine.handle_performance_event(_perf_event(cycle_id="c-1", snapshot_hash="s-1"))[0]
    b = engine.handle_performance_event(_perf_event(cycle_id="c-2", snapshot_hash="s-2"))[0]
    assert [a.payload["cycle_id"], b.payload["cycle_id"]] == ["c-1", "c-2"]


def test_no_time_usage_in_global_state_module():
    src = Path("bot/global_state/engine.py").read_text()
    assert "time(" not in src
    assert "datetime" not in src
    assert "random" not in src
    assert "uuid" not in src


def test_snapshot_hash_propagation():
    out = _engine().handle_performance_event(_perf_event(snapshot_hash="snap-123"))[0]
    assert out.payload["snapshot_hash"] == "snap-123"


def test_broker_blocks_non_flat_when_global_halted():
    global_ref = GlobalTradingStateRef(trading_enabled=False, halt_reason="MANUAL", snapshot_hash="g")
    cfg = _Config({
        "BROKER_MODE": "DRY_RUN",
        "BROKER_ORDER_TYPE": "market",
        "BROKER_USE_TAKER_FEE": True,
        "BROKER_PAIR_ALLOWLIST": ["BTCUSD"],
        "BROKER_REQUIRE_ALLOWLIST": False,
        "MIN_NOTIONAL_USD": 20.0,
        "TAKER_FEE_RATE": 0.004,
        "MAKER_FEE_RATE": 0.0025,
        "KRAKEN_MAX_RPS": 2,
        "KRAKEN_TIMEOUT_SECONDS": 10,
    })
    broker = BrokerEngine(cfg, allowed_pairs=["BTCUSD"], global_state_ref=global_ref)
    ev = BaseEvent("", EXPOSURE_VALIDATED_EVENT, 5, "c-b", "s-b", {
        "pair": "BTCUSD",
        "direction": "LONG",
        "target_size": 1.0,
        "approved_notional": 20.0,
        "risk_allowed": True,
        "cluster": "other",
        "snapshot_hash": "s-b",
    })
    out = broker.handle_exposure_validated_event(ev)[0]
    assert out.payload["ok"] is False
    assert out.payload["error_code"] == "global_trading_halt"


def test_broker_allows_flat_when_global_halted():
    global_ref = GlobalTradingStateRef(trading_enabled=False, halt_reason="MANUAL", snapshot_hash="g")
    cfg = _Config({
        "BROKER_MODE": "DRY_RUN",
        "BROKER_ORDER_TYPE": "market",
        "BROKER_USE_TAKER_FEE": True,
        "BROKER_PAIR_ALLOWLIST": ["BTCUSD"],
        "BROKER_REQUIRE_ALLOWLIST": False,
        "MIN_NOTIONAL_USD": 20.0,
        "TAKER_FEE_RATE": 0.004,
        "MAKER_FEE_RATE": 0.0025,
        "KRAKEN_MAX_RPS": 2,
        "KRAKEN_TIMEOUT_SECONDS": 10,
    })
    broker = BrokerEngine(cfg, allowed_pairs=["BTCUSD"], global_state_ref=global_ref)
    ev = BaseEvent("", EXPOSURE_VALIDATED_EVENT, 5, "c-b", "s-b", {
        "pair": "BTCUSD",
        "direction": "FLAT",
        "target_size": 0.0,
        "approved_notional": 0.0,
        "risk_allowed": True,
        "cluster": "other",
        "snapshot_hash": "s-b",
    })
    out = broker.handle_exposure_validated_event(ev)[0]
    assert out.payload["error_code"] is None
