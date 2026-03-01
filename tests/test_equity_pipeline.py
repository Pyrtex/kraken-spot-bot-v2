"""
T1-T6: Unit-level tests for the equity/balance pipeline fix.
No dependency on main.py or preflight logic — all tests are pure unit tests.
"""
from __future__ import annotations

import pytest

import bot.broker.engine as broker_eng_mod
import bot.capital.engine as capital_eng_mod
import bot.global_state.engine as gs_eng_mod
import bot.reconciliation.engine as recon_eng_mod

from bot.broker import BrokerEngine
from bot.broker.errors import BalanceUnavailable
from bot.capital import CapitalAllocationEngine
from bot.events import (
    BaseEvent,
    EXCHANGE_RECONCILIATION_EVENT,
    GLOBAL_TRADING_STATE_EVENT,
    ORDER_INTENT_EVENT,
    PERFORMANCE_METRICS_EVENT,
    RISK_STATE_EVENT,
    SIZED_ORDER_INTENT_EVENT,
)
from bot.global_state import GlobalTradingStateEngine, GlobalTradingStateRef
from bot.reconciliation import ReconciliationEngine


# ---------------------------------------------------------------------------
# Shared config helpers
# ---------------------------------------------------------------------------

class _Cfg(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _live_cfg(**kw):
    base = {
        "BROKER_MODE": "LIVE",
        "KRAKEN_MAX_RPS": 2,
        "KRAKEN_TIMEOUT_SECONDS": 10,
        "PRIVATE_MIN_INTERVAL_MS": 0,
        "KRAKEN_LIVE_ENABLE": True,
        "BROKER_LIVE_CONFIRMATION_TOKEN": "I_UNDERSTAND_LIVE_TRADING",
    }
    base.update(kw)
    return _Cfg(base)


def _capital_cfg(**kw):
    base = {
        "CAPITAL_ENABLE": True,
        "CAPITAL_RISK_PER_TRADE_PCT": 0.02,
        "CAPITAL_MAX_NOTIONAL_PCT": 0.10,
        "CAPITAL_MIN_NOTIONAL_USD": 10.0,
    }
    base.update(kw)
    return _Cfg(base)


def _gs_cfg(**kw):
    base = {"GLOBAL_KILL_SWITCH_ENABLE": True, "GLOBAL_MANUAL_HALT": False}
    base.update(kw)
    return _Cfg(base)


def _recon_cfg(**kw):
    base = {
        "RECONCILIATION_ENABLE": True,
        "RECONCILIATION_MODE": "EXCHANGE",
        "RECONCILIATION_INTERVAL_CYCLES": 1,
        "RECONCILIATION_BALANCE_TOLERANCE": 0.00000001,
        "RECONCILIATION_POSITION_TOLERANCE": 0.00000001,
        "RECONCILIATION_ORDER_TOLERANCE": 0.00000001,
        "RECONCILIATION_HALT_ON_CRITICAL": True,
        "RECONCILIATION_TOLERANCE": 0.00000001,
    }
    base.update(kw)
    return _Cfg(base)


# ---------------------------------------------------------------------------
# Shared event factories
# ---------------------------------------------------------------------------

def _order_intent_event(*, direction: str = "LONG", pair: str = "XBTUSD",
                         cycle_id: str = "c-1", snapshot_hash: str = "h-1") -> BaseEvent:
    return BaseEvent(
        event_id="", event_type=ORDER_INTENT_EVENT, timestamp=1,
        cycle_id=cycle_id, snapshot_hash=snapshot_hash,
        payload={
            "pair": pair, "direction": direction,
            "target_size": 1.0, "notional_usd": 100.0,
            "risk_allowed": True, "cluster": "core",
            "snapshot_hash": snapshot_hash,
        },
    )


def _risk_event(*, trading_allowed: bool = True, cycle_id: str = "c-r",
                snapshot_hash: str = "r-h") -> BaseEvent:
    return BaseEvent(
        event_id="", event_type=RISK_STATE_EVENT, timestamp=1,
        cycle_id=cycle_id, snapshot_hash=snapshot_hash,
        payload={"trading_allowed": trading_allowed, "snapshot_hash": snapshot_hash},
    )


def _perf_event(*, cycle_id: str = "c-p", snapshot_hash: str = "p-h") -> BaseEvent:
    return BaseEvent(
        event_id="", event_type=PERFORMANCE_METRICS_EVENT, timestamp=1,
        cycle_id=cycle_id, snapshot_hash=snapshot_hash,
        payload={"total_equity": 1000.0, "exposure_ratio": 0.1, "snapshot_hash": snapshot_hash},
    )


# ---------------------------------------------------------------------------
# T1 — BrokerEngine raises BalanceUnavailable on auth failure
# ---------------------------------------------------------------------------

def test_balance_auth_error_halts(monkeypatch):
    """
    BrokerEngine.get_balances() with get_balances_with_meta returning auth failure
    → raises BalanceUnavailable(reason="auth"), logs BALANCE_FETCH_FAILED, never logs BALANCE_FETCH_OK.
    """
    events: list[dict] = []
    monkeypatch.setattr(
        broker_eng_mod, "log_event",
        lambda ev, level="INFO", module="broker", cycle_id=None,
               snapshot_hash=None, **kw: events.append({"event": ev, **kw}),
    )

    engine = BrokerEngine(_live_cfg())

    def _bad_meta(self, *, cycle_id):
        return {
            "auth_ok": False,
            "balance_call_ok": False,
            "balance_call_attempted": True,
            "last_balance_error": "EAPI:Invalid key",
            "balances": {},
        }

    monkeypatch.setattr(type(engine._adapter), "get_balances_with_meta", _bad_meta)

    with pytest.raises(BalanceUnavailable) as exc_info:
        engine.get_balances(cycle_id="X")

    assert exc_info.value.reason == "auth"

    failed = [e for e in events if e["event"] == "BALANCE_FETCH_FAILED"]
    assert len(failed) == 1
    assert failed[0]["reason_code"] == "auth"

    ok_events = [e for e in events if e["event"] == "BALANCE_FETCH_OK"]
    assert len(ok_events) == 0


# ---------------------------------------------------------------------------
# T2 — ReconciliationEngine emits UNAVAILABLE status when balance fetch fails
# ---------------------------------------------------------------------------

class _ErrorAdapter:
    """Adapter that raises BalanceUnavailable on get_balances()."""
    def get_balances(self, cycle_id=None):
        raise BalanceUnavailable(reason="transport", details="network timeout")

    def get_open_orders(self, cycle_id=None):
        return []

    def get_trades(self, cycle_id=None):
        return []


def test_balance_empty_payload_halts(monkeypatch):
    """
    When adapter.get_balances() raises BalanceUnavailable, the EXCHANGE_RECONCILIATION_EVENT
    must have exchange_truth_status=UNAVAILABLE, comparison_skipped=True, drift metrics=None.
    """
    events: list[dict] = []
    monkeypatch.setattr(
        recon_eng_mod, "log_event",
        lambda ev, level="INFO", module="reconciliation", cycle_id=None,
               snapshot_hash=None, **kw: events.append({"event": ev, **kw}),
    )

    engine = ReconciliationEngine(_recon_cfg(), exchange_adapter=_ErrorAdapter())
    out = engine.handle_performance_metrics_event(_perf_event())

    exchange_events = [e for e in out if e.event_type == EXCHANGE_RECONCILIATION_EVENT]
    assert len(exchange_events) == 1
    p = exchange_events[0].payload

    assert p["exchange_truth_status"] == "UNAVAILABLE"
    assert p["comparison_skipped"] is True
    assert p["critical_halt"] is True
    assert p["halt_reason"] == "BALANCE_UNAVAILABLE"
    assert p["balance_drift"] is None
    assert p["position_drift"] is None

    failed = [e for e in events if e["event"] == "BALANCE_FETCH_FAILED"]
    assert len(failed) == 1
    assert failed[0]["reason_code"] == "transport"


# ---------------------------------------------------------------------------
# T3 — _exchange_truth() normalizes ZUSD→USD and XXBT→XBT correctly
# ---------------------------------------------------------------------------

class _NormAdapter:
    """Adapter returning Kraken-format balance keys."""
    def get_balances(self, cycle_id=None):
        return {"ZUSD": 500.0, "XXBT": 0.1}

    def get_open_orders(self, cycle_id=None):
        return []

    def get_trades(self, cycle_id=None):
        return []


def test_balance_zusd_mapping_to_usd(monkeypatch):
    """
    _exchange_truth() with {"ZUSD": 500.0, "XXBT": 0.1}:
    - balances["USD"] == 500.0, balances["XBT"] == 0.1
    - holdings["XBT"] == 0.1
    - "USD" NOT in holdings (fiat excluded)
    - "XXBT" NOT in balances or holdings
    - BALANCE_NORMALIZED logged
    """
    events: list[dict] = []
    monkeypatch.setattr(
        recon_eng_mod, "log_event",
        lambda ev, level="INFO", module="reconciliation", cycle_id=None,
               snapshot_hash=None, **kw: events.append({"event": ev, **kw}),
    )

    engine = ReconciliationEngine(_recon_cfg(), exchange_adapter=_NormAdapter())
    balances, holdings, _orders, _trades, balance_unavailable = engine._exchange_truth("c-t3")

    assert balance_unavailable is False

    assert "USD" in balances
    assert balances["USD"] == 500.0
    assert "XBT" in balances
    assert balances["XBT"] == 0.1

    assert "XBT" in holdings
    assert holdings["XBT"] == 0.1
    assert "USD" not in holdings  # fiat excluded from holdings

    assert "XXBT" not in balances
    assert "XXBT" not in holdings
    assert "ZUSD" not in balances
    assert "ZUSD" not in holdings

    norm_logged = [e for e in events if e["event"] == "BALANCE_NORMALIZED"]
    assert len(norm_logged) == 1


# ---------------------------------------------------------------------------
# T4 — EQUITY_UNINITIALIZED halt before first performance event
# ---------------------------------------------------------------------------

def test_equity_requires_cash_in_usd_only_mode(monkeypatch):
    """
    CapitalAllocationEngine with _equity_initialized=False receiving LONG ORDER_INTENT
    → sized_event has reason=EQUITY_UNINITIALIZED, block_trade=True, notional_usd=0.0
    → GlobalTradingStateEngine sets _equity_uninitialized_halt=True, _capital_halt=False
    → GLOBAL_TRADING_STATE_EVENT has trading_enabled=False, halt_reason=EQUITY_UNINITIALIZED
    """
    capital_events: list[dict] = []
    gs_events: list[dict] = []
    monkeypatch.setattr(
        capital_eng_mod, "log_event",
        lambda ev, level="INFO", module="capital", cycle_id=None,
               snapshot_hash=None, **kw: capital_events.append({"event": ev, **kw}),
    )
    monkeypatch.setattr(
        gs_eng_mod, "log_event",
        lambda ev, level="INFO", module="global_state", cycle_id=None,
               snapshot_hash=None, **kw: gs_events.append({"event": ev, **kw}),
    )

    capital_engine = CapitalAllocationEngine(_capital_cfg())
    assert capital_engine._equity_initialized is False

    gs_engine = GlobalTradingStateEngine(_gs_cfg())
    order_event = _order_intent_event(direction="LONG")

    sized_events = capital_engine.handle_order_intent_event(order_event)
    assert len(sized_events) == 1
    sized_event = sized_events[0]

    p = sized_event.payload
    assert p["equity_initialized"] is False
    assert p["reason"] == "EQUITY_UNINITIALIZED"
    assert p["block_trade"] is True
    assert p["notional_usd"] == 0.0

    global_out = gs_engine.handle_sized_order_intent_event(sized_event)

    assert gs_engine._equity_uninitialized_halt is True
    assert gs_engine._capital_halt is False

    global_state_events = [e for e in global_out if e.event_type == GLOBAL_TRADING_STATE_EVENT]
    assert len(global_state_events) == 1
    gp = global_state_events[0].payload
    assert gp["trading_enabled"] is False
    assert gp["halt_reason"] == "EQUITY_UNINITIALIZED"

    assert any(e["event"] == "CAPITAL_EQUITY_UNINITIALIZED" for e in capital_events)
    assert any(e["event"] == "GLOBAL_HALT" and e.get("reason_code") == "EQUITY_UNINITIALIZED"
               for e in gs_events)


# ---------------------------------------------------------------------------
# T5 — GlobalTradingStateEngine dedup: identical events suppressed
# ---------------------------------------------------------------------------

def test_global_state_event_dedup_bounded(monkeypatch):
    """
    5 identical RISK_STATE_EVENT (same snapshot_hash, trading_allowed=True)
    → exactly 1 GLOBAL_TRADING_STATE_EVENT emitted; calls 2-5 return [].
    GLOBAL_STATE_UNCHANGED logged 4 times.
    Then 1 event with different snapshot_hash → 1 more emission.
    """
    gs_events: list[dict] = []
    monkeypatch.setattr(
        gs_eng_mod, "log_event",
        lambda ev, level="INFO", module="global_state", cycle_id=None,
               snapshot_hash=None, **kw: gs_events.append({"event": ev, **kw}),
    )

    engine = GlobalTradingStateEngine(_gs_cfg())
    total_emitted = 0

    for i in range(5):
        out = engine.handle_risk_state_event(_risk_event(
            trading_allowed=True, snapshot_hash="same-hash-for-all-five",
        ))
        global_evs = [e for e in out if e.event_type == GLOBAL_TRADING_STATE_EVENT]
        total_emitted += len(global_evs)

    assert total_emitted == 1

    unchanged = [e for e in gs_events if e["event"] == "GLOBAL_STATE_UNCHANGED"]
    assert len(unchanged) == 4

    # Different snapshot_hash → should emit one more
    out2 = engine.handle_risk_state_event(_risk_event(
        trading_allowed=True, snapshot_hash="different-hash",
    ))
    global_evs2 = [e for e in out2 if e.event_type == GLOBAL_TRADING_STATE_EVENT]
    assert len(global_evs2) == 1


# ---------------------------------------------------------------------------
# T6 — BALANCE_UNAVAILABLE outranks EQUITY_UNINITIALIZED (A4 priority)
# ---------------------------------------------------------------------------

def test_no_silent_equity_zero_on_missing_balance(monkeypatch):
    """
    When both _reconciliation_halt=True/_reconciliation_reason="BALANCE_UNAVAILABLE"
    AND _equity_uninitialized_halt=True are set, halt_reason must be "BALANCE_UNAVAILABLE"
    (not "EQUITY_UNINITIALIZED"). _capital_halt must remain False.
    """
    gs_events: list[dict] = []
    monkeypatch.setattr(
        gs_eng_mod, "log_event",
        lambda ev, level="INFO", module="global_state", cycle_id=None,
               snapshot_hash=None, **kw: gs_events.append({"event": ev, **kw}),
    )

    engine = GlobalTradingStateEngine(_gs_cfg())
    # Manually set both flags active simultaneously
    engine._reconciliation_halt = True
    engine._reconciliation_reason = "BALANCE_UNAVAILABLE"
    engine._equity_uninitialized_halt = True

    # Trigger via risk_event with trading_allowed=True (so _risk_halt=False)
    out = engine.handle_risk_state_event(_risk_event(trading_allowed=True, snapshot_hash="t6-h"))

    global_evs = [e for e in out if e.event_type == GLOBAL_TRADING_STATE_EVENT]
    assert len(global_evs) == 1
    p = global_evs[0].payload

    assert p["trading_enabled"] is False
    assert p["halt_reason"] == "BALANCE_UNAVAILABLE"

    # CAPITAL must never have been set by this path
    assert engine._capital_halt is False
