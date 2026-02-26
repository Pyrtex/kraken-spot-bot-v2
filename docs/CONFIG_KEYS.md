# Config Keys (v2 Canonical, Non-secret)

This file lists expected v2 config keys grouped by module. No secrets are included here.

## Global

- `BOT_ENV` (`dev|staging|prod`)
- `BOT_LOG_LEVEL` (`DEBUG|INFO|WARNING|ERROR`)
- `STRATEGY_PRESET` (`AUTO|SCALPING|TEST` only)
- `CONTROL_MODE` (default `PRESET_ONLY`)
- `routing_mode` (must be `USD_ONLY`)

## Exchange (Kraken Spot)

- `BOT_EXCHANGE` (must be `kraken`)
- `BOT_BASE_CURRENCY` (must be `USD`)
- `BOT_QUOTE_CURRENCY` (runtime quote symbol, default `BTC`)
- `exchange.quote_whitelist` (must include only `USD`)
- `exchange.quote_blacklist` (must include `USDT`)
- `exchange.pairs.core` (must include `BTCUSD,ETHUSD,SOLUSD,LINKUSD`)
- `exchange.pairs.dynamic_max` (int, max `4`)
- `exchange.pairs.dynamic_min` (int, min `0`)

## Control Plane / FSM

- `control.fsm.initial_state`
- `control.fsm.allow_transitions` (mapping/list)
- `control.override_priority` (ordered list matching SPEC)
- `control.mode_lock_enabled` (bool)
- `control.kill_switch_enabled` (bool)

## Scheduler / MTF

- `scheduler.timeframes` (must contain `1m,5m,15m`)
- `scheduler.primary_tf` (must be `5m`)
- `scheduler.margin.early_seconds` (int >= 0)
- `scheduler.margin.late_seconds` (int >= 0)
- `scheduler.dedupe_enabled` (bool)

## Strategy

- `strategy.enabled` (bool)
- `strategy.signal_ttl_seconds` (int)
- `strategy.require_mtf_alignment` (bool)

## Risk

- `risk.max_positions` (int)
- `risk.max_notional_usd` (number)
- `risk.max_symbol_notional_usd` (number)
- `risk.rejection_threshold` (number)

## Exit Engine (Stage 4)

- `exit.priority_order` (must match canonical order)
- `exit.hard_sl.enabled` (bool)
- `exit.trailing.enabled` (bool)
- `exit.tp_ladder.enabled` (bool)
- `exit.time_stop.enabled` (bool)
- `exit.fee_aware_guard.enabled` (bool)

## Execution

- `execution.order_type_default`
- `execution.time_in_force`
- `execution.max_slippage_bps`
- `execution.retry.max_attempts`
- `execution.retry.backoff_ms`

## Storage / Restart Safety

- `storage.state_dir` (default `data/`)
- `storage.control_state_file`
- `storage.rotation_state_file`
- `storage.positions_state_file`
- `storage.scheduler_state_file`

## Telemetry

- `telemetry.json_single_line` (must be true)
- `telemetry.include_event_version` (bool)
- `telemetry.redact_fields` (list)

## Testing / QA gates

- `qa.require_pytest` (bool)
- `qa.require_log_schema_tests` (bool)
- `qa.fail_on_unknown_event` (bool)
