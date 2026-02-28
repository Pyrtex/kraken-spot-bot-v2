# Kraken Spot Bot v2 — Canonical SPEC

This document is the single source of truth for the clean v2 rebuild.

## 1) Market Scope and Routing

- **Exchange scope:** Kraken **Spot only**.
- **Routing policy:** `USD_ONLY`.
- **Quote asset constraints:**
  - Allowed: `USD` markets.
  - Disallowed: `USDT` markets (and any non-USD quote route in v2).

## 2) Universe Selection

### 2.1 Core pairs (always enabled)
The following pairs must always be in the active universe:

- `BTCUSD`
- `ETHUSD`
- `SOLUSD`
- `LINKUSD`

### 2.2 Dynamic rotation
- Dynamic rotation is supported with a cap of **up to 4** dynamically selected symbols.
- Dynamic minimum is **0** (system can choose none when filters reject all candidates).
- Dynamic symbols are additive to core pairs unless a separate control-mode override explicitly narrows scope.

## 3) Presets and Mode Surface

Only these presets are valid in v2:

- `AUTO`
- `SCALPING`
- `TEST`

No legacy preset or legacy routing alias is allowed in v2.
Explicitly removed from v2:

- `FULL_AUTO`
- legacy/non-deterministic routing presets or aliases

## 4) Control Plane Determinism

The control plane must be a deterministic finite-state machine (FSM):

- state transitions are explicit and auditable
- every transition records causal metadata and source of authority
- tie/override resolution uses a strict priority chain (highest wins)

### 4.1 Override priority (highest to lowest)
1. **Emergency/Safety override** (hard stop, kill-switch, circuit-breaker)
2. **Operator explicit override** (manual mode lock, preset pin)
3. **System policy override** (risk/control policy-enforced)
4. **Strategy suggestion** (advisory only)
5. **Default config fallback**

If multiple inputs arrive in the same decision window, the higher-priority source must be selected deterministically and logged.

## 5) MTF Scheduler Contract

- Supported timeframes: `1m`, `5m`, `15m`
- `primary_tf = 5m`
- Margin semantics:
  - **early margin:** tolerance before candle close for prep/eligibility checks
  - **late margin:** grace window after nominal due time for delayed processing
  - scheduler must never double-fire a timeframe within the same logical slot

## 6) Stage 4 Exit Engine Priority

Exit engine evaluation order is strict and first-match-wins unless policy states cumulative guards:

1. `emergency`
2. `hard_sl`
3. `invalidation`
4. `trailing`
5. `tp_ladder`
6. `time_stop`
7. `fee_aware_guard`

Any implementation must preserve this exact priority unless SPEC is revised.

## 7) Logging and Test Requirements

- Logs are structured, **single-line JSON**.
- Events must follow canonical names and required fields in `docs/LOG_EVENTS.md`.
- Pytest coverage is required for:
  - schema/shape validation of structured log payloads
  - contract-level behavior for config/control merges and deterministic selection

## 8) Restart-safe Persistent State

Runtime state required for safe restart must be persisted in `data/*.json` files, including at minimum:

- control-plane last known state
- symbol rotation snapshot
- open position/trade tracking metadata needed for recovery
- scheduler cursors/watermarks (where applicable)

Write patterns should prefer atomic replace semantics (`tmp` + rename) to avoid torn state.

---

If code or config differs from this document, this SPEC prevails until explicitly updated.


## 9) Control-plane FSM States

The deterministic control-plane states are:

- `RUNNING_AUTO`
- `RUNNING_SCALPING`
- `RUNNING_TEST`
- `HALTED`

Priority resolution is strict each cycle:

1. Emergency halt
2. Manual override
3. Base preset from config (`STRATEGY_PRESET`)

No implicit transitions or time-based preset switching are allowed.
