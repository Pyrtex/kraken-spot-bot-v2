# Balance/Equity Pipeline Audit — Fix Report

## Root Cause Table

| ID   | File (line) | Symptom | Fix |
|------|-------------|---------|-----|
| RC-1 | `bot/broker/engine.py:224` | `get_balances()` called `adapter.get_balances()` directly, discarding `balance_call_ok=False` metadata → silent `{}` → cash=0.0 → equity=0.0 → CAPITAL halt | Now calls `get_balances_with_meta()` (with `hasattr` guard); raises `BalanceUnavailable` on failure; logs `BALANCE_FETCH_FAILED`; `BALANCE_FETCH_OK` only emitted when result is non-empty |
| RC-2 | `bot/capital/engine.py:21` | `_last_equity = 0.0` at init; before any `PERFORMANCE_METRICS_EVENT`, all `ORDER_INTENT_EVENT` produce `notional_usd=0.0` → CAPITAL halt, indistinguishable from "equity truly zero" | New `_equity_initialized` flag; when False and direction≠FLAT → `reason="EQUITY_UNINITIALIZED"`, `block_trade=True`; explicit `EQUITY_UNINITIALIZED` halt |
| RC-3 | `bot/global_state/engine.py:118` | `_emit_from()` called by 5 handlers per cycle unconditionally, emitting identical `GLOBAL_TRADING_STATE_EVENT` every cycle even when nothing changed (~75+ events/cycle) | Change detection on `(trading_enabled, halt_reason, source_snapshot)`; emit only on change; log `GLOBAL_STATE_UNCHANGED` when suppressed |
| RC-4 | `bot/reconciliation/engine.py:364` | Partial normalization (ZUSD→USD only); XXBT positions built as `f"{key}USD"` (pair-keyed) conflating spot holdings with open positions → false drift | Full normalization via `normalize_kraken_asset()`; return `exchange_holdings` (asset-keyed); position drift uses asset-key comparison |

---

## ASCII Dataflow

### Normal Path (balance available, equity known)

```
KrakenAdapter.get_balances_with_meta()
  └─ balance_call_ok=True, balances={ZUSD: 500.0, XXBT: 0.1}
       │
       ▼
BrokerEngine.get_balances()
  ├─ BALANCE_FETCH_START logged
  ├─ BALANCE_FETCH_OK logged (non-empty result)
  └─ Returns {ZUSD: 500.0, XXBT: 0.1}
       │
       ▼
ReconciliationEngine._exchange_truth()
  ├─ normalize_kraken_asset(): ZUSD→USD, XXBT→XBT
  ├─ BALANCE_NORMALIZED logged
  ├─ exchange_holdings = {XBT: 0.1}  (asset-keyed, fiat excluded)
  └─ returns (balances, holdings, orders, trades, balance_unavailable=False)
       │
       ▼
EXCHANGE_RECONCILIATION_EVENT(exchange_truth_status=OK, comparison_skipped=False)
       │
       ▼
GlobalTradingStateEngine._emit_from()
  ├─ Priority: WARMUP > MANUAL > RISK > BALANCE_UNAVAILABLE > EQUITY_UNINITIALIZED > CAPITAL > RECONCILIATION
  └─ trading_enabled=True (no halt conditions) — only emits if state changed
```

### Balance Failure Path

```
KrakenAdapter.get_balances_with_meta()
  └─ balance_call_ok=False, last_balance_error="EAPI:Invalid key"
       │
       ▼
BrokerEngine.get_balances()
  ├─ BALANCE_FETCH_START logged
  ├─ BALANCE_FETCH_FAILED logged (reason_code="auth")
  └─ raises BalanceUnavailable(reason="auth")
       │
       ▼
ReconciliationEngine._exchange_truth()
  ├─ Catches BalanceUnavailable
  ├─ BALANCE_FETCH_FAILED logged (reason_code from exc.reason)
  └─ balance_unavailable=True, balances={}
       │
       ▼
_build_exchange_reconciliation_event()
  ├─ balance_unavailable=True → early return
  └─ EXCHANGE_RECONCILIATION_EVENT(
         exchange_truth_status="UNAVAILABLE",
         comparison_skipped=True,
         critical_halt=True,
         halt_reason="BALANCE_UNAVAILABLE",
         balance_drift=None, position_drift=None
     )
       │
       ▼
GlobalTradingStateEngine.handle_exchange_reconciliation_event()
  └─ _reconciliation_reason="BALANCE_UNAVAILABLE"
       │
       ▼
_emit_from()
  └─ halt_reason="BALANCE_UNAVAILABLE" (outranks EQUITY_UNINITIALIZED per A4)
       │
       ▼
GLOBAL_TRADING_STATE_EVENT(trading_enabled=False, halt_reason="BALANCE_UNAVAILABLE")
GLOBAL_HALT logged with reason_code="BALANCE_UNAVAILABLE"
```

### Equity Uninitialized Path (balance OK, no performance event yet)

```
ORDER_INTENT_EVENT(direction=LONG, pair=XBTUSD)
       │
       ▼
CapitalAllocationEngine.handle_order_intent_event()
  ├─ _equity_initialized=False → EQUITY_UNINITIALIZED path
  ├─ CAPITAL_EQUITY_UNINITIALIZED logged
  ├─ CAPITAL_PREFLIGHT logged (missing_fields=["equity"])
  └─ SIZED_ORDER_INTENT_EVENT(
         reason="EQUITY_UNINITIALIZED",
         block_trade=True,
         equity_initialized=False,
         notional_usd=0.0
     )
       │
       ▼
GlobalTradingStateEngine.handle_sized_order_intent_event()
  ├─ block_trade=True → _equity_uninitialized_halt=True
  └─ _capital_halt=False (never set by uninitialized equity)
       │
       ▼
_emit_from()
  └─ halt_reason="EQUITY_UNINITIALIZED"
       │
       ▼
GLOBAL_TRADING_STATE_EVENT(trading_enabled=False, halt_reason="EQUITY_UNINITIALIZED")
GLOBAL_HALT logged with reason_code="EQUITY_UNINITIALIZED"
```

---

## Fix Summary per Root Cause

### RC-1 — Silent balance failure

**Before:** `result = self._adapter.get_balances(cycle_id=cycle_id)` — ignores `balance_call_ok=False`.

**After:** Calls `get_balances_with_meta()` when available (with `hasattr` guard for legacy adapters). If `balance_call_ok=False`, logs `BALANCE_FETCH_FAILED` and raises `BalanceUnavailable` with typed reason code (`"auth"` or `"transport"`). Falls back to legacy `get_balances()` path without raising for empty results (uses `BALANCE_FETCH_SUSPECT_EMPTY` instead).

### RC-2 — Uninitialized equity → CAPITAL halt

**Before:** `notional_usd = 0.0` silently when `_last_equity=0.0`; GlobalTradingStateEngine mapped zero notional to `CAPITAL` halt. System could not distinguish "equity not yet received" from "equity truly zero".

**After:** `_equity_initialized: bool = False` flag added. Set to `True` on first `PERFORMANCE_METRICS_EVENT` where `total_equity > 0`. Before initialization, non-FLAT orders produce `reason="EQUITY_UNINITIALIZED"` and `block_trade=True`. GlobalTradingStateEngine maps this to `_equity_uninitialized_halt=True` and `_capital_halt=False` — emitting `halt_reason="EQUITY_UNINITIALIZED"` rather than `"CAPITAL"`.

### RC-3 — GLOBAL_TRADING_STATE_EVENT storm

**Before:** `_emit_from()` always built and returned a new `GLOBAL_TRADING_STATE_EVENT`, called by 5 handlers per event cycle. Each MARKET_EVENT cycle could generate 75+ identical events.

**After:** Change detection on `(trading_enabled, halt_reason, source_snapshot)`. Shared state ref is always updated (so other components see current state), but the event is only emitted when state changes. Unchanged cycles log `GLOBAL_STATE_UNCHANGED` and return `[]`.

### RC-4 — Incomplete normalization / semantic conflation

**Before:** Only `ZUSD → USD` was handled. `XXBT` remained as-is. Positions built as `f"{key}USD"` (e.g., `"XXBTUSD"`) conflated spot holdings with open positions.

**After:** Full normalization via `normalize_kraken_asset()` (covering XXBT→XBT, XETH→ETH, ZUSD→USD, ZEUR→EUR, etc.). `exchange_holdings` is asset-keyed (e.g., `{XBT: 0.1}`, fiat excluded). Position drift comparison maps internal pair keys to asset keys by stripping the `"USD"` suffix.

---

## Log Events Added

| Event | Module | Key Fields |
|-------|--------|------------|
| `BALANCE_FETCH_START` | broker | `exchange`, `mode` |
| `BALANCE_FETCH_OK` | broker | `assets_count`, `has_cash`, `cash_key` (only when result non-empty) |
| `BALANCE_FETCH_FAILED` | broker / reconciliation | `reason_code`, `error_class`, `message_sanitized` |
| `BALANCE_FETCH_SUSPECT_EMPTY` | broker | (legacy path: result is `{}`) |
| `BALANCE_NORMALIZED` | reconciliation | `sample_keys_before`, `sample_keys_after`, `mapping_applied` |
| `CAPITAL_PREFLIGHT` | capital | `equity_usd`, `equity_initialized`, `missing_fields[]` |
| `CAPITAL_EQUITY_INITIALIZED` | capital | `equity` |
| `CAPITAL_EQUITY_UNINITIALIZED` | capital | `direction` |
| `GLOBAL_HALT` | global_state | `reason`, `reason_code`, `corr_id` |
| `GLOBAL_STATE_UNCHANGED` | global_state | `trading_enabled`, `halt_reason` |
| `STARTUP_BALANCE_UNAVAILABLE` | main | `reason_code`, `details` |

API key/secret never appear in any log payload.

---

## Before/After: Log Excerpt

### Before (broken state)

```
CAPITAL_SIZING_APPLIED  equity=0.0 notional_usd=0.0
GLOBAL_STATE_EVENT_EMITTED  trading_enabled=False halt_reason=CAPITAL
GLOBAL_STATE_EVENT_EMITTED  trading_enabled=False halt_reason=CAPITAL   # ×75 more
```

No root cause visible. No BALANCE_FETCH_FAILED. No indication of whether the zero equity came from a balance failure, uninitialized state, or a genuine zero-cash scenario.

### After (fixed)

```
BALANCE_FETCH_START  exchange=kraken mode=LIVE
BALANCE_FETCH_FAILED  reason_code=auth error_class=KrakenAPIError message_sanitized=EAPI:Invalid key
BALANCE_FETCH_FAILED  module=reconciliation reason_code=auth
RECONCILIATION_CLASSIFIED  balance_drift=None position_drift=None classification=CRITICAL
GLOBAL_HALT  reason=BALANCE_UNAVAILABLE reason_code=BALANCE_UNAVAILABLE
GLOBAL_STATE_UPDATED  trading_enabled=False halt_reason=BALANCE_UNAVAILABLE
GLOBAL_STATE_UNCHANGED  (all subsequent calls — no event storm)
```

Or when balance succeeds but equity not yet received:

```
BALANCE_FETCH_OK  assets_count=2 has_cash=True cash_key=ZUSD
CAPITAL_EQUITY_UNINITIALIZED  direction=LONG
CAPITAL_PREFLIGHT  equity_initialized=False missing_fields=["equity"]
GLOBAL_HALT  reason=EQUITY_UNINITIALIZED reason_code=EQUITY_UNINITIALIZED
```

---

## Event Count Reduction

| Condition | Before | After |
|-----------|--------|-------|
| Identical state repeated | ~75 GLOBAL_TRADING_STATE_EVENT/cycle | 0 (suppressed by dedup) |
| State change | 1 per handler call | 1 total per distinct `(enabled, reason, snapshot)` transition |
| Balance failure | 0 explicit events | BALANCE_FETCH_FAILED + GLOBAL_HALT |
| Equity uninitialized | CAPITAL halt (ambiguous) | EQUITY_UNINITIALIZED halt (explicit) |

---

## Hard Invariants (post-fix)

- Equity can be `0.0` only if cash balance truly equals `0`.
- Balance fetch failure always → `BALANCE_FETCH_FAILED` + explicit halt reason.
- `CAPITAL` halt is never triggered by missing/unknown balance.
- `BALANCE_UNAVAILABLE` outranks `EQUITY_UNINITIALIZED` in halt priority.
- `GLOBAL_TRADING_STATE_EVENT` only emitted on `(trading_enabled, halt_reason, snapshot_hash)` change.
- Holdings ≠ open positions; reconciliation drift computed over canonical asset keys, not synthetic pair keys.
- `BALANCE_FETCH_OK` emitted only when result dict is non-empty.
- No `except Exception` swallows silently: BrokerEngine re-raises as `BalanceUnavailable`; ReconciliationEngine sets `balance_unavailable=True` and propagates via event.
