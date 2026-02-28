# Config Keys (v2 Canonical, Non-secret)

Deterministic config precedence is:

`data/overrides.json` > `.env` > built-in defaults.

Unknown keys are rejected when `STRICT_CONFIG=true` (default).

## Runtime allowlist (current)

- `BOT_ENV` (str, default `dev`)
- `BOT_LOG_LEVEL` (str, default `INFO`)
- `STRATEGY_PRESET` (str enum: `AUTO|SCALPING|TEST`, default `AUTO`)
- `USD_ONLY` (bool, default `true`)
- `CORE_PAIRS` (list[str], default `BTCUSD,ETHUSD,SOLUSD,LINKUSD`)
- `DYNAMIC_ROTATION_SIZE` (int, default `4`)
- `DYNAMIC_MIN` (int, default `0`)
- `UNIVERSE_EXCLUDE_PAIRS` (list[str], default empty)
- `MIN_NOTIONAL_USD` (float, default `20.0`)
- `MAKER_FEE_RATE` (float, default `0.0025`)
- `TAKER_FEE_RATE` (float, default `0.0040`)
- `TELEGRAM_ENABLED` (bool, default `false`)
- `DRY_RUN` (bool, default `true`)
- `STRICT_CONFIG` (bool, default `true`)
- `CONTROL_MODE` (str, default `PRESET_ONLY`)
- `KRAKEN_MAX_RPS` (int, default `2`)
- `KRAKEN_TIMEOUT_SECONDS` (int, default `10`)
- `CANDLE_SCHEDULER_MARGIN_SECONDS` (int, default `1`)
- `MTF_DUE_MARGIN_SECONDS` (int, default `2`)
- `MTF_TIMEFRAMES` (list[int], default `60,300,900`)
- `PRIMARY_TIMEFRAME` (int, default `300`)
- `BOT_MAX_CYCLES` (int, default `0` for continuous run)
- `CLUSTER_STRICT_MODE` (bool, default `false`)
- `CLUSTER_MAX_PER_CLUSTER` (int, default `2`)
- `CLUSTER_ENABLED` (bool, default `true`)
- `UNIVERSE_TARGET_SIZE` (int, default `30`)

## Notes

- `DRY_RUN=true` by default for safe startup behavior.
- `STRATEGY_PRESET` is validated through the shared preset parser.
- Sensitive key names matching `*TOKEN*`, `*KEY*`, `*SECRET*`, `*PASS*` are redacted in config snapshot logs.

- Candle cache persists restart-safe state in `data/candle_state.json`.
This file lists expected v2 config keys grouped by module. No secrets are included here.

## Global

- `env` (`dev|staging|prod`)
- `preset` (`AUTO|SCALPING|TEST`)
- `dry_run` (bool)
- `log_level` (`DEBUG|INFO|WARNING|ERROR`)
- `routing_mode` (must be `USD_ONLY`)

## Exchange (Kraken Spot)

- `exchange.name` (must be `kraken_spot`)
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
