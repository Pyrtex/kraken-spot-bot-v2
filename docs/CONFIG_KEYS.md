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
