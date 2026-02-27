from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CashKeyResolution:
    cash_key_used: str | None
    exchange_cash: float
    candidates: list[str]
    reason: str


def resolve_cash_key(
    *,
    exchange_balances: dict[str, float],
    config: Any,
    trade_balance: dict[str, Any] | None = None,
) -> CashKeyResolution:
    preference = [str(item).upper() for item in list(config.get("CASH_KEY_PREFERENCE", ["ZUSD", "USD"]))]
    allowlist = {str(item).upper() for item in list(config.get("CASH_KEY_ALLOWLIST", ["ZUSD", "USD"]))}
    denylist = {str(item).upper() for item in list(config.get("CASH_KEY_DENYLIST", []))}
    min_balance = round(float(config.get("CASH_KEY_MIN_BALANCE", 0.0)), 8)

    raw_balances = dict(exchange_balances or {})
    balances = {str(k).upper(): round(float(v), 8) for k, v in raw_balances.items()}
    if not balances:
        return CashKeyResolution(cash_key_used=None, exchange_cash=0.0, candidates=[], reason="MISSING_BALANCES")

    candidates: list[str] = []
    invalid_digit_prefix = False
    for key in sorted(balances):
        if _is_invalid_digit_prefix_usd_key(key):
            invalid_digit_prefix = True
            continue
        if not _is_valid_cash_asset_key(key):
            continue
        candidates.append(key)

    if not candidates:
        reason = "INVALID_DIGIT_PREFIX" if invalid_digit_prefix else "NO_USD_QUOTE_MATCH"
        return CashKeyResolution(cash_key_used=None, exchange_cash=0.0, candidates=[], reason=reason)

    for key in preference:
        if key not in candidates:
            continue
        if key in denylist:
            continue
        if key not in allowlist:
            continue
        amount = round(float(balances.get(key, 0.0)), 8)
        if amount < min_balance:
            continue
        return CashKeyResolution(cash_key_used=key, exchange_cash=amount, candidates=candidates, reason="preferred_found")

    allowlisted = [k for k in candidates if k in allowlist and k not in denylist]
    if not allowlisted:
        return CashKeyResolution(cash_key_used=None, exchange_cash=0.0, candidates=candidates, reason="ALL_DENIED")

    for key in sorted(allowlisted):
        amount = round(float(balances.get(key, 0.0)), 8)
        if amount >= min_balance:
            return CashKeyResolution(cash_key_used=key, exchange_cash=amount, candidates=candidates, reason="fallback_allowlisted")

    if trade_balance and isinstance(trade_balance, dict):
        try:
            eb = round(float(trade_balance.get("eb", 0.0)), 8)
        except (TypeError, ValueError):
            eb = 0.0
        if eb >= min_balance:
            return CashKeyResolution(cash_key_used=None, exchange_cash=0.0, candidates=candidates, reason="BELOW_MIN_BALANCE")

    return CashKeyResolution(cash_key_used=None, exchange_cash=0.0, candidates=candidates, reason="BELOW_MIN_BALANCE")


def _is_invalid_digit_prefix_usd_key(key: str) -> bool:
    sym = str(key).upper().strip()
    return bool(sym) and sym[0].isdigit() and sym.endswith("USD")


def _is_valid_cash_asset_key(key: str) -> bool:
    sym = str(key).upper().strip()
    if not sym:
        return False
    if any(ch.isdigit() for ch in sym):
        return False
    if not sym.isalpha():
        return False
    if sym.endswith("USD") or sym in {"USD", "ZUSD", "USDG"}:
        return True
    return False
