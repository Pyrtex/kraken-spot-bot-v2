from __future__ import annotations

from bot.reconciliation.cash_key import resolve_cash_key


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _cfg(**overrides):
    out = _Config(
        {
            "CASH_KEY_PREFERENCE": ["ZUSD", "USD"],
            "CASH_KEY_ALLOWLIST": ["ZUSD", "USD"],
            "CASH_KEY_DENYLIST": [],
            "CASH_KEY_MIN_BALANCE": 0.0,
        }
    )
    out.update(overrides)
    return out


def test_resolve_prefers_zusd_default():
    res = resolve_cash_key(exchange_balances={"ZUSD": "100.0"}, config=_cfg())
    assert res.cash_key_used == "ZUSD"
    assert res.exchange_cash == 100.0


def test_resolve_uses_usd_when_zusd_missing():
    res = resolve_cash_key(exchange_balances={"USD": "50.0"}, config=_cfg())
    assert res.cash_key_used == "USD"
    assert res.exchange_cash == 50.0


def test_resolve_usdg_denied_when_not_allowlisted():
    res = resolve_cash_key(exchange_balances={"USDG": "25.0"}, config=_cfg())
    assert res.cash_key_used is None
    assert res.exchange_cash == 0.0
    assert res.reason == "ALL_DENIED"


def test_resolve_none_for_non_cash_assets():
    res = resolve_cash_key(exchange_balances={"XBT": "0.1", "ETH": "1"}, config=_cfg())
    assert res.cash_key_used is None
    assert res.reason == "NO_USD_QUOTE_MATCH"


def test_resolve_ignores_pair_like_keys_and_picks_zusd():
    res = resolve_cash_key(exchange_balances={"2ZUSD": "999", "0GUSD": "999", "ZUSD": "10"}, config=_cfg())
    assert res.cash_key_used == "ZUSD"
    assert res.exchange_cash == 10.0


def test_resolve_invalid_digit_prefix_reason_when_only_bad_candidates():
    res = resolve_cash_key(exchange_balances={"2ZUSD": "9", "0GUSD": "9"}, config=_cfg())
    assert res.cash_key_used is None
    assert res.reason == "INVALID_DIGIT_PREFIX"
