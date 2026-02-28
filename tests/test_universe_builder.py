from __future__ import annotations

import json

import pytest

from bot.universe.universe_builder import build_universe


def test_usd_only_filter():
    asset_pairs = {
        'A': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': 'ETHUSDT', 'wsname': 'ETH/USDT', 'status': 'online', 'quote': 'USDT', 'type': 'spot'},
        'C': {'altname': 'XRPUSD.D', 'wsname': 'XRP/USD.D', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'D': {'altname': 'SOLUSD', 'wsname': 'SOL/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }

    universe = build_universe(asset_pairs, exclude_pairs=[], target_size=30, cycle_id='t1')
    symbols = [p['symbol'] for p in universe['pairs']]
    assert symbols == ['BTCUSD', 'SOLUSD']


def test_exclude_pairs():
    asset_pairs = {
        'A': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': 'ETHUSD', 'wsname': 'ETH/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }

    universe = build_universe(asset_pairs, exclude_pairs=['ETHUSD'], target_size=30, cycle_id='t2')
    symbols = [p['symbol'] for p in universe['pairs']]
    assert symbols == ['BTCUSD']


def test_filters_out_digit_prefixed_and_non_usd_quote_symbols():
    asset_pairs = {
        'A': {'altname': '0GUSD', 'wsname': '0G/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': '2ZUSD', 'wsname': '2Z/ZUSD', 'status': 'online', 'quote': 'ZUSD', 'type': 'spot'},
        'C': {'altname': 'AAVEUSD', 'wsname': 'AAVE/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'D': {'altname': 'ADAUSD', 'wsname': 'ADA/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }
    out = build_universe(asset_pairs, exclude_pairs=[], target_size=30, cycle_id='u-1')
    symbols = [p['symbol'] for p in out['pairs']]
    assert symbols == ['AAVEUSD', 'ADAUSD']


def test_allowlist_does_not_override_digit_prefix_without_flag():
    asset_pairs = {
        'A': {'altname': '2ZUSD', 'wsname': '2Z/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }
    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='u-2',
        symbol_allowlist=['2ZUSD'],
        allow_digit_prefix=False,
    )
    assert out['pairs'] == []


def test_allowlist_overrides_quote_when_not_digit_prefixed():
    asset_pairs = {
        'A': {'altname': 'SOMEUSD', 'wsname': 'SOME/ZUSD', 'status': 'online', 'quote': 'ZUSD', 'type': 'spot'},
    }
    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='u-3',
        symbol_allowlist=['SOMEUSD'],
    )
    assert [p['symbol'] for p in out['pairs']] == ['SOMEUSD']


def test_denylist_removes_symbol():
    asset_pairs = {
        'A': {'altname': 'ADAUSD', 'wsname': 'ADA/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }
    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='u-4',
        symbol_denylist=['ADAUSD'],
    )
    assert [p['symbol'] for p in out['pairs']] == ['BTCUSD']


# ---------------------------------------------------------------------------
# T1: ZUSD is NOT dropped when UNIVERSE_ALLOWED_QUOTES explicitly includes it
# ---------------------------------------------------------------------------

def test_zusd_not_dropped_when_explicitly_allowed(capsys):
    """T1 – critical regression: ZUSD-quoted USD markets must pass when allowed."""
    asset_pairs = {
        f'P{i}': {
            'altname': f'TOKEN{i}USD',
            'wsname': f'TOKEN{i}/USD',
            'status': 'online',
            'quote': 'ZUSD',
            'type': 'spot',
        }
        for i in range(1, 11)
    }

    for allowed_quotes in (["USD", "ZUSD"], ["USD", "ZUSD"]):
        out = build_universe(
            asset_pairs,
            exclude_pairs=[],
            target_size=30,
            cycle_id='t1',
            allowed_quotes=allowed_quotes,
        )
        assert len(out['pairs']) > 0, (
            f"Expected non-empty universe with allowed_quotes={allowed_quotes}, got empty"
        )

    # Check UNIVERSE_FILTER_SUMMARY log has no 'zusd_quote' rule
    captured = capsys.readouterr()
    log_lines = [json.loads(ln) for ln in captured.out.strip().splitlines() if ln.strip()]
    for evt in log_lines:
        if evt.get("event") == "UNIVERSE_FILTER_SUMMARY":
            rbc = evt.get("payload", {}).get("removed_by_rule_counts", {})
            assert "zusd_quote" not in rbc, (
                f"'zusd_quote' must not appear in removed_by_rule_counts, got: {rbc}"
            )


# ---------------------------------------------------------------------------
# T2: ZUSD included via normalization even with UNIVERSE_ALLOWED_QUOTES=["USD"]
# ---------------------------------------------------------------------------

def test_zusd_included_via_normalization_usd_only(capsys):
    """T2 – ZUSD normalises to USD for quote matching; no explicit ZUSD needed."""
    asset_pairs = {
        'XXBTZUSD': {
            'altname': 'XBTUSD',
            'wsname': 'XBT/USD',
            'status': 'online',
            'quote': 'ZUSD',
            'type': 'spot',
        },
        'XETHZUSD': {
            'altname': 'ETHUSD',
            'wsname': 'ETH/USD',
            'status': 'online',
            'quote': 'ZUSD',
            'type': 'spot',
        },
    }

    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='t2',
        allowed_quotes=["USD"],  # No explicit ZUSD — relies on normalization
    )
    symbols = [p['symbol'] for p in out['pairs']]
    assert len(symbols) > 0, "ZUSD-quoted USD markets must be included via normalization"
    assert "XBTUSD" in symbols
    assert "ETHUSD" in symbols

    # Quote removals must be under 'quote', not 'zusd_quote'
    captured = capsys.readouterr()
    log_lines = [json.loads(ln) for ln in captured.out.strip().splitlines() if ln.strip()]
    for evt in log_lines:
        if evt.get("event") == "UNIVERSE_FILTER_SUMMARY":
            rbc = evt.get("payload", {}).get("removed_by_rule_counts", {})
            assert "zusd_quote" not in rbc, f"'zusd_quote' must be absent, got: {rbc}"


# ---------------------------------------------------------------------------
# T3: Core pairs found with ZUSD quote + XBT/BTC naming variants
# ---------------------------------------------------------------------------

def test_core_pairs_found_with_zusd_quote_and_xbt_naming(capsys):
    """T3 – BTCUSD/ETHUSD core pairs are matched via canonical normalisation."""
    asset_pairs = {
        'XXBTZUSD': {
            'altname': 'XBTUSD',
            'wsname': 'XBT/USD',
            'status': 'online',
            'quote': 'ZUSD',
            'type': 'spot',
        },
        'XETHZUSD': {
            'altname': 'ETHUSD',
            'wsname': 'ETH/USD',
            'status': 'online',
            'quote': 'ZUSD',
            'type': 'spot',
        },
        'XSOLUSD': {
            'altname': 'SOLUSD',
            'wsname': 'SOL/USD',
            'status': 'online',
            'quote': 'ZUSD',
            'type': 'spot',
        },
    }
    core_pairs = ["BTCUSD", "ETHUSD", "SOLUSD"]

    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='t3',
        allowed_quotes=["USD", "ZUSD"],
        core_pairs=core_pairs,
    )

    assert len(out['pairs']) == 3

    # UNIVERSE_CORE_MISSING must NOT have been logged for any of the core pairs
    captured = capsys.readouterr()
    log_lines = [json.loads(ln) for ln in captured.out.strip().splitlines() if ln.strip()]
    core_missing = [e for e in log_lines if e.get("event") == "UNIVERSE_CORE_MISSING"]
    assert core_missing == [], (
        f"No UNIVERSE_CORE_MISSING events expected, but got: {core_missing}"
    )
