from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .cash_key import CashKeyResolution, resolve_cash_key


@dataclass(frozen=True)
class CapitalSnapshot:
    cash_key_resolved: str | None
    cash_key_reason: str
    cash_key_candidates: int
    cash_available_usd: float
    total_equity_usd: float
    notional_usd: float
    dust_usd: float
    market_data_unavailable: bool


def compute_capital_snapshot(*, exchange_balances: dict[str, float], config: Any) -> CapitalSnapshot:
    balances = {str(k).upper(): round(float(v), 8) for k, v in dict(exchange_balances or {}).items()}
    resolution = resolve_cash_key(exchange_balances=balances, config=config)

    cash_key = resolution.cash_key_used
    cash_available = round(float(resolution.exchange_cash), 8)

    dust_usd = 0.0
    for key in sorted(balances):
        if key == cash_key:
            continue
        if key.endswith("USD") and not any(ch.isdigit() for ch in key):
            dust_usd += abs(round(float(balances.get(key, 0.0)), 8))
    dust_usd = round(dust_usd, 8)

    non_cash_assets = [k for k, v in sorted(balances.items()) if k != cash_key and (not k.endswith("USD")) and abs(round(float(v), 8)) > 0.0]
    market_data_unavailable = bool(non_cash_assets)
    notional_usd = 0.0
    total_equity = round(cash_available + dust_usd + notional_usd, 8)

    return CapitalSnapshot(
        cash_key_resolved=cash_key,
        cash_key_reason=resolution.reason,
        cash_key_candidates=len(resolution.candidates),
        cash_available_usd=cash_available,
        total_equity_usd=total_equity,
        notional_usd=notional_usd,
        dust_usd=dust_usd,
        market_data_unavailable=market_data_unavailable,
    )


def evaluate_preflight(
    *,
    config: Any,
    trading_mode: str,
    api_key_present: bool,
    api_secret_present: bool,
    auth_ok: bool | None,
    snapshot: CapitalSnapshot,
    require_auth: bool,
    require_creds: bool,
    min_cash_usd: float,
    core_ready: bool,
    balance_call_attempted: bool = False,
    balance_call_ok: bool | None = None,
    balance_empty_response: bool = False,
) -> tuple[str, list[str]]:
    ordered: list[tuple[str, bool]] = [
        ("NO_API_CREDS", require_creds and ((not api_key_present) or (not api_secret_present))),
        ("AUTH_FAILED", require_auth and (auth_ok is False)),
        # BALANCE_EMPTY_RESPONSE: call returned valid JSON but result was empty/missing
        # (distinct from auth failure or transport error)
        ("BALANCE_EMPTY_RESPONSE", balance_call_attempted and balance_empty_response),
        # BALANCE_CALL_FAILED: API error or exception — mutually exclusive with BALANCE_EMPTY_RESPONSE
        ("BALANCE_CALL_FAILED", balance_call_attempted and balance_call_ok is False and not balance_empty_response),
        # CASH_KEY_MISSING: only when balance was successfully fetched but no USD key found
        ("CASH_KEY_MISSING", balance_call_attempted and balance_call_ok is True and snapshot.cash_key_resolved is None),
        ("CASH_BALANCE_ZERO", snapshot.cash_available_usd <= 0.0),
        ("EQUITY_ZERO", snapshot.total_equity_usd <= 0.0),
        ("MARKET_DATA_UNAVAILABLE", snapshot.market_data_unavailable),
        ("CORE_UNIVERSE_EMPTY", not core_ready),
        ("CASH_BELOW_MIN", snapshot.cash_available_usd < round(float(min_cash_usd), 8)),
    ]
    fail_reasons = [reason for reason, cond in ordered if cond]
    status = "PASS" if not fail_reasons else "FAIL"
    return status, fail_reasons
