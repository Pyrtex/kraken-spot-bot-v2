from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CashKeyResolution:
    cash_key_used: str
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

    balances = {str(k).upper(): round(float(v), 8) for k, v in dict(exchange_balances).items()}

    candidates: list[str] = []
    for key in sorted(balances):
        if not _is_valid_cash_asset_key(key):
            continue
        candidates.append(key)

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

    for key in sorted(candidates):
        if key in denylist:
            continue
        if key not in allowlist:
            continue
        amount = round(float(balances.get(key, 0.0)), 8)
        if amount < min_balance:
            continue
        return CashKeyResolution(cash_key_used=key, exchange_cash=amount, candidates=candidates, reason="fallback_allowlisted")

    if trade_balance and isinstance(trade_balance, dict):
        if "eb" in trade_balance:
            try:
                eb = round(float(trade_balance.get("eb", 0.0)), 8)
            except (TypeError, ValueError):
                eb = 0.0
            if eb >= min_balance:
                return CashKeyResolution(cash_key_used="NONE", exchange_cash=0.0, candidates=candidates, reason="trade_balance_only")

    if not candidates:
        return CashKeyResolution(cash_key_used="NONE", exchange_cash=0.0, candidates=[], reason="none_found")
    return CashKeyResolution(cash_key_used="NONE", exchange_cash=0.0, candidates=candidates, reason="no_allowlisted_candidate")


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
