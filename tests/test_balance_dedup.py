from __future__ import annotations

import pytest
import bot.broker.engine as eng_mod
from bot.broker import BrokerEngine
from bot.broker.kraken_adapter import KrakenBrokerAdapter
from bot.exchange.kraken_client import KrakenClient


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


def _adapter_cfg(**kw):
    base = {
        "KRAKEN_MAX_RPS": 2,
        "KRAKEN_TIMEOUT_SECONDS": 10,
        "PRIVATE_MIN_INTERVAL_MS": 0,
    }
    base.update(kw)
    return _Cfg(base)


_GOOD_RESPONSE = {"error": [], "result": {"ZUSD": "500.0"}}
_GOOD_META = {
    "balances": {"ZUSD": 500.0},
    "auth_ok": True,
    "last_auth_error": None,
    "balance_call_attempted": True,
    "balance_call_ok": True,
    "last_balance_error": None,
}


# ---------------------------------------------------------------------------
# T1 — Cycle cache only (TTL disabled via monkeypatch on module constant)
# ---------------------------------------------------------------------------

def test_cycle_cache_one_call_per_cycle_id(monkeypatch):
    """Same cycle_id → 1 adapter call; different cycle_id → 1 more. TTL disabled."""
    monkeypatch.setattr(eng_mod, "_BALANCE_TTL_S", 0.0)  # disable TTL layer

    call_count = {"n": 0}

    def _fake_meta(self, *, cycle_id):
        call_count["n"] += 1
        return dict(_GOOD_META)

    engine = BrokerEngine(_live_cfg())
    monkeypatch.setattr(type(engine._adapter), "get_balances_with_meta", _fake_meta)

    # Three calls with same cycle_id → only 1 real adapter call
    engine.get_balances(cycle_id="CX")
    engine.get_balances(cycle_id="CX")
    engine.get_balances(cycle_id="CX")
    assert call_count["n"] == 1

    # New cycle_id — TTL is disabled, so no TTL hit → 1 more real call
    engine.get_balances(cycle_id="CY")
    assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# T2 — Single-flight: in-flight with prior result → returns last_result, no HTTP
# ---------------------------------------------------------------------------

def test_singleflight_returns_last_result_when_inflight(monkeypatch):
    """_balance_inflight=True + last_result set → returns cached, no HTTP call."""
    adapter = KrakenBrokerAdapter(
        KrakenClient(max_rps=2, timeout_seconds=5), config=_adapter_cfg()
    )
    adapter._balance_inflight = True
    adapter._balance_last_result = dict(_GOOD_META)

    # _safe_private_call must NOT be invoked
    monkeypatch.setattr(
        adapter, "_safe_private_call",
        lambda m, p: (_ for _ in ()).throw(AssertionError("HTTP called during inflight!")),
    )

    result = adapter.get_balances_with_meta(cycle_id="Z")
    assert result == _GOOD_META


# ---------------------------------------------------------------------------
# T3 — Single-flight: in-flight with no prior result → deterministic empty
# ---------------------------------------------------------------------------

def test_singleflight_no_last_result_returns_empty(monkeypatch):
    """_balance_inflight=True + last_result=None → empty meta, no HTTP call."""
    adapter = KrakenBrokerAdapter(
        KrakenClient(max_rps=2, timeout_seconds=5), config=_adapter_cfg()
    )
    adapter._balance_inflight = True
    adapter._balance_last_result = None

    monkeypatch.setattr(
        adapter, "_safe_private_call",
        lambda m, p: (_ for _ in ()).throw(AssertionError("HTTP called during inflight!")),
    )

    result = adapter.get_balances_with_meta(cycle_id="Z2")
    assert result["balance_call_ok"] is False
    assert result["last_balance_error"] == "inflight_no_last_result"
    assert result["balance_call_attempted"] is True
    assert "balances" in result


# ---------------------------------------------------------------------------
# T4 — Log pairing on success (monkeypatched log_event, no stdout parsing)
# ---------------------------------------------------------------------------

def test_balance_logs_paired_on_success(monkeypatch):
    """EXCHANGE_CALL Balance → exactly one EXCHANGE_RESPONSE(ok) on success."""
    import bot.broker.kraken_adapter as adapter_mod

    events: list[dict] = []
    monkeypatch.setattr(
        adapter_mod,
        "log_event",
        lambda ev, level="INFO", module="main", cycle_id=None,
               snapshot_hash=None, **kw: events.append({"event": ev, **kw}),
    )

    adapter = KrakenBrokerAdapter(
        KrakenClient(max_rps=2, timeout_seconds=5), config=_adapter_cfg()
    )
    monkeypatch.setattr(adapter, "_safe_private_call", lambda m, p: _GOOD_RESPONSE)
    adapter.get_balances_with_meta(cycle_id="R1")

    calls = [e for e in events if e["event"] == "EXCHANGE_CALL"
             and e.get("endpoint") == "Balance"]
    responses = [e for e in events if e["event"] == "EXCHANGE_RESPONSE"
                 and e.get("endpoint") == "Balance"]
    errors = [e for e in events if e["event"] == "EXCHANGE_ERROR"
              and e.get("endpoint") == "Balance"]

    assert len(calls) == 1
    assert len(responses) == 1
    assert responses[0]["status"] == "ok"
    assert len(errors) == 0


# ---------------------------------------------------------------------------
# T5 — Log pairing on exception (monkeypatched log_event, no stdout parsing)
# ---------------------------------------------------------------------------

def test_balance_logs_paired_on_exception(monkeypatch):
    """EXCHANGE_CALL Balance → exactly one EXCHANGE_ERROR on exception."""
    import bot.broker.kraken_adapter as adapter_mod

    events: list[dict] = []
    monkeypatch.setattr(
        adapter_mod,
        "log_event",
        lambda ev, level="INFO", module="main", cycle_id=None,
               snapshot_hash=None, **kw: events.append({"event": ev, **kw}),
    )

    adapter = KrakenBrokerAdapter(
        KrakenClient(max_rps=2, timeout_seconds=5), config=_adapter_cfg()
    )
    monkeypatch.setattr(
        adapter, "_safe_private_call",
        lambda m, p: (_ for _ in ()).throw(RuntimeError("timeout")),
    )
    adapter.get_balances_with_meta(cycle_id="R2")

    calls = [e for e in events if e["event"] == "EXCHANGE_CALL"
             and e.get("endpoint") == "Balance"]
    errors = [e for e in events if e["event"] == "EXCHANGE_ERROR"
              and e.get("endpoint") == "Balance"]
    responses = [e for e in events if e["event"] == "EXCHANGE_RESPONSE"
                 and e.get("endpoint") == "Balance"]

    assert len(calls) == 1
    assert len(errors) == 1
    assert "timeout" in errors[0]["error"]
    assert len(responses) == 0


# ---------------------------------------------------------------------------
# T6 — TTL cache across different cycle_ids (fake monotonic via monkeypatch)
# ---------------------------------------------------------------------------

def test_ttl_cache_across_different_cycle_ids(monkeypatch):
    """Different cycle_ids within TTL window → 1 adapter call; after TTL → new call."""
    # Start at t=1.0 so that after the first call _balance_last_ts > 0.0 (the guard).
    tick = [1.0]
    monkeypatch.setattr(eng_mod.time, "monotonic", lambda: tick[0])

    call_count = {"n": 0}

    def _fake_meta(self, *, cycle_id):
        call_count["n"] += 1
        return dict(_GOOD_META)

    engine = BrokerEngine(_live_cfg())
    monkeypatch.setattr(type(engine._adapter), "get_balances_with_meta", _fake_meta)

    # t=1.0: cold cache → real adapter call; _balance_last_ts set to 1.0
    engine.get_balances(cycle_id="A")
    assert call_count["n"] == 1

    # t=1.3s: within TTL (0.8s), new cycle_id → TTL cache hit
    tick[0] = 1.3
    engine.get_balances(cycle_id="B")
    assert call_count["n"] == 1

    # t=2.0s: past TTL (1.0 + 0.8 = 1.8s), new cycle_id → real adapter call
    tick[0] = 2.0
    engine.get_balances(cycle_id="C")
    assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# T7 — TTL invalidation after trade forces fresh fetch
# ---------------------------------------------------------------------------

def test_ttl_invalidation_forces_fresh_fetch(monkeypatch):
    """invalidate_balance_cache() makes next get_balances() bypass TTL."""
    # Start at t=1.0 so that after the first call _balance_last_ts > 0.0 (the guard).
    tick = [1.0]
    monkeypatch.setattr(eng_mod.time, "monotonic", lambda: tick[0])

    call_count = {"n": 0}

    def _fake_meta(self, *, cycle_id):
        call_count["n"] += 1
        return dict(_GOOD_META)

    engine = BrokerEngine(_live_cfg())
    monkeypatch.setattr(type(engine._adapter), "get_balances_with_meta", _fake_meta)

    # First call at t=1.0 → real fetch; _balance_last_ts = 1.0
    engine.get_balances(cycle_id="A")
    assert call_count["n"] == 1

    # Still within TTL — but mark dirty to force bypass
    tick[0] = 1.3
    engine.invalidate_balance_cache(reason="order_executed")

    # Next call with new cycle_id: dirty flag set → TTL bypassed → real fetch
    engine.get_balances(cycle_id="B")
    assert call_count["n"] == 2

    # Same cycle_id "B" again → cycle cache hit → no new call
    tick[0] = 1.5
    engine.get_balances(cycle_id="B")
    assert call_count["n"] == 2
