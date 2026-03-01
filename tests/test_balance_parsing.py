"""
TP-1 to TP-6: Unit tests for Task 5 — Balance parsing and CAPITAL_PREFLIGHT guard.

TP-1: API error list → parse_reason=API_ERROR, balance_result_empty=False
TP-2: "result" key missing → parse_reason=BALANCE_RESULT_MISSING, balance_result_empty=True
TP-3: "result" is empty dict → parse_reason=BALANCE_RESULT_EMPTY, balance_result_empty=True
TP-4: Valid result → parse_reason=OK, balance_call_ok=True, balances populated
TP-5: Adapter selection — env=dev does NOT prevent request_private on KrakenClient
TP-6: CAPITAL_PREFLIGHT per-cycle guard — emits at most once per cycle_id
"""
from __future__ import annotations

import pytest

import bot.broker.kraken_adapter as adapter_mod
from bot.broker import BrokerEngine
from bot.broker.kraken_adapter import KrakenBrokerAdapter
from bot.capital import CapitalAllocationEngine
from bot.events import BaseEvent, ORDER_INTENT_EVENT
from bot.exchange.kraken_client import KrakenClient


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

class _Cfg(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def require(self, key):
        return self[key]


def _adapter_cfg(**kw):
    base = {
        "KRAKEN_MAX_RPS": 2,
        "KRAKEN_TIMEOUT_SECONDS": 10,
        "PRIVATE_MIN_INTERVAL_MS": 0,
    }
    base.update(kw)
    return _Cfg(base)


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


def _make_adapter(response, *, monotonic_fn=None):
    """Build a KrakenBrokerAdapter whose _safe_private_call returns `response`."""
    adapter = KrakenBrokerAdapter(
        KrakenClient(max_rps=2, timeout_seconds=5),
        config=_adapter_cfg(),
        monotonic_fn=monotonic_fn,
    )
    adapter._safe_private_call = lambda method, payload: response
    return adapter


def _order_intent(*, cycle_id: str = "c-1", snapshot_hash: str = "h-1") -> BaseEvent:
    return BaseEvent(
        event_id="", event_type=ORDER_INTENT_EVENT, timestamp=1,
        cycle_id=cycle_id, snapshot_hash=snapshot_hash,
        payload={
            "pair": "XBTUSD", "direction": "LONG",
            "target_size": 1.0, "notional_usd": 100.0,
            "risk_allowed": True, "cluster": "core",
            "snapshot_hash": snapshot_hash,
        },
    )


# ---------------------------------------------------------------------------
# TP-1 — API error list → parse_reason=API_ERROR
# ---------------------------------------------------------------------------

def test_balance_api_error_parse_reason(monkeypatch):
    """Non-empty error list → status=error, parse_reason=API_ERROR, balance_result_empty=False."""
    logged: list[dict] = []
    monkeypatch.setattr(
        adapter_mod, "log_event",
        lambda ev, level="INFO", module="exchange", **kw: logged.append({"event": ev, **kw}),
    )

    adapter = _make_adapter({"error": ["EAPI:Invalid key"], "result": {}})
    meta = adapter.get_balances_with_meta(cycle_id="x")

    assert meta["balance_call_ok"] is False
    assert meta["auth_ok"] is False
    assert meta["balance_result_empty"] is False
    assert "Invalid key" in meta["last_balance_error"]

    resp_events = [e for e in logged if e["event"] == "EXCHANGE_RESPONSE"]
    assert len(resp_events) == 1
    assert resp_events[0]["status"] == "error"
    assert resp_events[0]["parse_reason"] == "API_ERROR"
    assert resp_events[0]["keys_count"] == 0


# ---------------------------------------------------------------------------
# TP-2 — "result" key missing → BALANCE_RESULT_MISSING
# ---------------------------------------------------------------------------

def test_balance_result_key_missing(monkeypatch):
    """Response has no 'result' key → status=error, parse_reason=BALANCE_RESULT_MISSING."""
    logged: list[dict] = []
    monkeypatch.setattr(
        adapter_mod, "log_event",
        lambda ev, level="INFO", module="exchange", **kw: logged.append({"event": ev, **kw}),
    )

    adapter = _make_adapter({})  # empty dict — no "result" key at all
    meta = adapter.get_balances_with_meta(cycle_id="x")

    assert meta["balance_call_ok"] is False
    assert meta["auth_ok"] is None   # not an auth error
    assert meta["balance_result_empty"] is True
    assert meta["last_balance_error"] == "BALANCE_RESULT_MISSING"

    resp_events = [e for e in logged if e["event"] == "EXCHANGE_RESPONSE"]
    assert len(resp_events) == 1
    assert resp_events[0]["status"] == "error"
    assert resp_events[0]["parse_reason"] == "BALANCE_RESULT_MISSING"


# ---------------------------------------------------------------------------
# TP-3 — "result" is empty dict → BALANCE_RESULT_EMPTY
# ---------------------------------------------------------------------------

def test_balance_result_empty_dict(monkeypatch):
    """Response has result={} → status=error, parse_reason=BALANCE_RESULT_EMPTY."""
    logged: list[dict] = []
    monkeypatch.setattr(
        adapter_mod, "log_event",
        lambda ev, level="INFO", module="exchange", **kw: logged.append({"event": ev, **kw}),
    )

    adapter = _make_adapter({"error": [], "result": {}})
    meta = adapter.get_balances_with_meta(cycle_id="x")

    assert meta["balance_call_ok"] is False
    assert meta["auth_ok"] is None   # not an auth error
    assert meta["balance_result_empty"] is True
    assert meta["last_balance_error"] == "BALANCE_RESULT_EMPTY"
    assert meta["balances"] == {}

    resp_events = [e for e in logged if e["event"] == "EXCHANGE_RESPONSE"]
    assert len(resp_events) == 1
    assert resp_events[0]["status"] == "error"
    assert resp_events[0]["parse_reason"] == "BALANCE_RESULT_EMPTY"


# ---------------------------------------------------------------------------
# TP-4 — Valid result → OK
# ---------------------------------------------------------------------------

def test_balance_result_ok(monkeypatch):
    """Response has non-empty result → status=ok, parse_reason=OK, balances populated."""
    logged: list[dict] = []
    monkeypatch.setattr(
        adapter_mod, "log_event",
        lambda ev, level="INFO", module="exchange", **kw: logged.append({"event": ev, **kw}),
    )

    adapter = _make_adapter({"error": [], "result": {"ZUSD": "500.0", "XXBT": "0.1"}})
    meta = adapter.get_balances_with_meta(cycle_id="x")

    assert meta["balance_call_ok"] is True
    assert meta["auth_ok"] is True
    assert meta["balance_result_empty"] is False
    assert meta["balances"] == {"ZUSD": 500.0, "XXBT": 0.1}

    resp_events = [e for e in logged if e["event"] == "EXCHANGE_RESPONSE"]
    assert len(resp_events) == 1
    assert resp_events[0]["status"] == "ok"
    assert resp_events[0]["parse_reason"] == "OK"
    assert resp_events[0]["keys_count"] == 2
    assert "top_keys_sample" in resp_events[0]


# ---------------------------------------------------------------------------
# TP-5 — Adapter selection: env=dev does NOT prevent request_private
# ---------------------------------------------------------------------------

def test_live_adapter_has_request_private():
    """BrokerEngine with LIVE mode + BOT_ENV=dev has request_private on its client."""
    engine = BrokerEngine(_live_cfg(BOT_ENV="dev"))

    # The adapter's client must expose request_private regardless of environment
    assert hasattr(engine._adapter._client, "request_private"), (
        "KrakenClient must have request_private() for LIVE balance calls"
    )
    # api_key/secret are empty in test config — that's expected (no real creds)
    assert isinstance(engine._adapter._client.api_key, str)
    assert isinstance(engine._adapter._client.api_secret, str)


# ---------------------------------------------------------------------------
# TP-6 — CAPITAL_PREFLIGHT per-cycle guard
# ---------------------------------------------------------------------------

def test_capital_preflight_emitted_once_per_cycle(monkeypatch):
    """CAPITAL_PREFLIGHT is emitted at most once per distinct cycle_id."""
    import bot.capital.engine as cap_mod

    logged: list[dict] = []
    monkeypatch.setattr(
        cap_mod, "log_event",
        lambda ev, level="INFO", module="capital", **kw: logged.append({"event": ev, **kw}),
    )

    engine = CapitalAllocationEngine(_capital_cfg())

    # Seed equity so the engine isn't in EQUITY_UNINITIALIZED path
    from bot.events import PERFORMANCE_METRICS_EVENT
    perf = BaseEvent(
        event_id="", event_type=PERFORMANCE_METRICS_EVENT, timestamp=1,
        cycle_id="c-init", snapshot_hash="h-init",
        payload={"total_equity": 1000.0, "exposure_ratio": 0.1, "snapshot_hash": "h-init"},
    )
    engine.handle_performance_metrics_event(perf)

    # ── 5 ORDER_INTENT_EVENTs with the same cycle_id ──────────────────────
    for _ in range(5):
        engine.handle_order_intent_event(_order_intent(cycle_id="cycle-1"))

    preflight_events = [e for e in logged if e["event"] == "CAPITAL_PREFLIGHT"]
    assert len(preflight_events) == 1, (
        f"Expected exactly 1 CAPITAL_PREFLIGHT for cycle-1, got {len(preflight_events)}"
    )
    assert preflight_events[0]["cycle_id"] == "cycle-1"

    # ── 1 ORDER_INTENT_EVENT with a new cycle_id ──────────────────────────
    engine.handle_order_intent_event(_order_intent(cycle_id="cycle-2"))

    preflight_events = [e for e in logged if e["event"] == "CAPITAL_PREFLIGHT"]
    assert len(preflight_events) == 2, (
        f"Expected exactly 2 CAPITAL_PREFLIGHT total after cycle-2, got {len(preflight_events)}"
    )
    assert preflight_events[1]["cycle_id"] == "cycle-2"
