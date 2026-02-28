from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .control.presets import preset_to_str, parse_preset

try:
    from dotenv import dotenv_values
except Exception:  # pragma: no cover - optional dependency
    dotenv_values = None


class ConfigValidationError(ValueError):
    pass


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"
OVERRIDES_PATH = PROJECT_ROOT / "data" / "overrides.json"


@dataclass(frozen=True)
class ConfigMeta:
    dotenv_loaded: bool
    env_path: str
    overrides_path: str


SCHEMA: dict[str, tuple[str, Any]] = {
    "BOT_ENV": ("str", "dev"),
    "BOT_LOG_LEVEL": ("str", "INFO"),
    "TRADING_MODE": ("str", "PAPER"),
    "STRATEGY_PRESET": ("preset", "AUTO"),
    "USD_ONLY": ("bool", True),
    "CORE_PAIRS": ("list[str]", ["BTCUSD", "ETHUSD", "SOLUSD", "LINKUSD"]),
    "DYNAMIC_ROTATION_SIZE": ("int", 4),
    "DYNAMIC_MIN": ("int", 0),
    "UNIVERSE_EXCLUDE_PAIRS": ("list[str]", []),
    "MIN_NOTIONAL_USD": ("float", 20.0),
    "MAKER_FEE_RATE": ("float", 0.0025),
    "TAKER_FEE_RATE": ("float", 0.0040),
    "TELEGRAM_ENABLED": ("bool", False),
    "DRY_RUN": ("bool", True),
    "STRICT_CONFIG": ("bool", True),
    "STRICT_EVENTS": ("bool", False),
    "CONTROL_MODE": ("str", "PRESET_ONLY"),
    "KRAKEN_MAX_RPS": ("int", 2),
    "KRAKEN_TIMEOUT_SECONDS": ("int", 10),
    "PRIMARY_TIMEFRAME": ("int", 300),
    "MTF_TIMEFRAMES": ("list[int]", [60, 300, 900]),
    "MTF_DUE_MARGIN_SECONDS": ("int", 2),
    "CANDLE_SCHEDULER_MARGIN_SECONDS": ("int", 1),
    "BOT_MAX_CYCLES": ("int", 0),
    "MAX_EVENTS_PER_CYCLE": ("int", 10000),
    "HALT_ON_QUEUE_GUARD": ("bool", True),
    "BROKER_MODE": ("str", "DRY_RUN"),
    "BROKER_PAIR_ALLOWLIST": ("list[str]", []),
    "BROKER_REQUIRE_ALLOWLIST": ("bool", False),
    "BROKER_ORDER_TYPE": ("str", "market"),
    "BROKER_USE_TAKER_FEE": ("bool", True),
    "BROKER_LIVE_CONFIRMATION_TOKEN": ("str", ""),
    "EXEC_SIM_ENABLE": ("bool", True),
    "EXEC_SIM_SPREAD_BPS": ("float", 8.0),
    "EXEC_SIM_SLIPPAGE_BPS": ("float", 5.0),
    "EXEC_SIM_PARTIAL_FILLS": ("bool", True),
    "EXEC_SIM_PARTIAL_FILL_COUNT": ("int", 2),
    "EXEC_SIM_PARTIAL_FILL_SPLITS": ("str", "60/40"),
    "EXEC_SIM_FEE_MODE": ("str", "TAKER"),
    "EXEC_SIM_TAKER_FEE_RATE": ("float", 0.0040),
    "EXEC_SIM_MAKER_FEE_RATE": ("float", 0.0025),
    "EXEC_SIM_MIN_TICK": ("float", 0.00000001),
    "EXEC_SIM_MIN_SIZE": ("float", 0.00000001),
    "KRAKEN_LIVE_ENABLE": ("bool", False),
    "KRAKEN_RETRY_MAX_ATTEMPTS": ("int", 6),
    "KRAKEN_RETRY_BASE_SLEEP_MS": ("int", 250),
    "KRAKEN_RETRY_MAX_SLEEP_MS": ("int", 3000),
    "KRAKEN_HTTP_TIMEOUT_SECONDS": ("int", 10),
    "KRAKEN_RATE_LIMIT_RPS": ("float", 2.0),
    "KRAKEN_RATE_LIMIT_BURST": ("int", 2),
    "KRAKEN_IDEMPOTENCY_ENABLE": ("bool", True),
    "KRAKEN_IDEMPOTENCY_TTL_SECONDS": ("int", 86400),
    "KRAKEN_ORDER_POLL_ENABLE": ("bool", True),
    "KRAKEN_ORDER_POLL_MAX_ROUNDS": ("int", 8),
    "KRAKEN_ORDER_POLL_SLEEP_MS": ("int", 250),
    "KRAKEN_API_KEY": ("str", ""),
    "KRAKEN_API_SECRET": ("str", ""),
    "OMS_ENABLE_LEDGER": ("bool", True),
    "OMS_MAX_LEDGER_SIZE": ("int", 10000),
    "OMS_STRICT_MODE": ("bool", True),
    "EQUITY_ENABLE": ("bool", True),
    "PERFORMANCE_ENABLE": ("bool", True),
    "PERFORMANCE_ROLLING_WINDOW": ("int", 50),
    "RISK_GUARD_ENABLE": ("bool", True),
    "RISK_MAX_DRAWDOWN_PCT": ("float", 0.20),
    "RISK_MAX_EXPOSURE_RATIO": ("float", 1.00),
    "RISK_HALT_PERSISTENT": ("bool", True),
    "CAPITAL_ENABLE": ("bool", True),
    "CAPITAL_RISK_PER_TRADE_PCT": ("float", 0.02),
    "CAPITAL_MAX_NOTIONAL_PCT": ("float", 0.10),
    "CAPITAL_MIN_NOTIONAL_USD": ("float", 10.0),
    "EXPOSURE_ENABLE": ("bool", True),
    "EXPOSURE_MAX_TOTAL_RATIO": ("float", 1.0),
    "EXPOSURE_MAX_SINGLE_RATIO": ("float", 0.35),
    "EXPOSURE_MAX_ACTIVE_POSITIONS": ("int", 5),
    "RECONCILIATION_ENABLE": ("bool", True),
    "RECONCILIATION_STRICT": ("bool", False),
    "RECONCILIATION_MODE": ("str", "PASSIVE"),
    "RECONCILIATION_INTERVAL_CYCLES": ("int", 10),
    "RECONCILIATION_BALANCE_TOLERANCE": ("float", 0.00000001),
    "RECONCILIATION_POSITION_TOLERANCE": ("float", 0.00000001),
    "RECONCILIATION_ORDER_TOLERANCE": ("float", 0.00000001),
    "RECONCILIATION_HALT_ON_CRITICAL": ("bool", True),
    "RECONCILIATION_TOLERANCE": ("float", 0.00000001),
    "CASH_KEY_PREFERENCE": ("list[str]", ["ZUSD", "USD"]),
    "CASH_KEY_ALLOWLIST": ("list[str]", ["ZUSD", "USD"]),
    "CASH_KEY_DENYLIST": ("list[str]", []),
    "CASH_KEY_MIN_BALANCE": ("float", 0.0),
    "RECONCILIATION_MISSING_CASH_KEY_CRITICAL": ("bool", False),
    "STARTUP_FAILFAST_ON_CREDS_MISSING": ("bool", False),
    "STARTUP_FAILFAST_ON_AUTH_FAILED": ("bool", False),
    "STARTUP_FAILFAST_ON_PREFLIGHT_FAIL": ("bool", False),
    "STARTUP_PREFLIGHT_MIN_CASH_USD": ("float", 10.0),
    "STARTUP_ALLOW_CORE_EMPTY": ("bool", False),
    "STARTUP_BOOTSTRAP_ENABLE": ("opt_bool", None),
    "STARTUP_BOOTSTRAP_MIN_CASH_USD": ("float", 10.0),
    "PRICE_FEED_ENABLE": ("opt_bool", None),
    "PRICE_FEED_STALE_MAX_SECONDS": ("int", 120),
    "CAPITAL_WARMUP_MAX_CYCLES": ("int", 0),
    "RECONCILIATION_BOOTSTRAP_CASH_ENABLE": ("opt_bool", None),
    "RECONCILIATION_BOOTSTRAP_CASH_MIN_USD": ("float", 1.0),
    "GLOBAL_KILL_SWITCH_ENABLE": ("bool", True),
    "PERSISTENCE_ENABLE": ("bool", True),
    "PERSISTENCE_PATH": ("str", "data/runtime_state.json"),
    "PERSISTENCE_ATOMIC_WRITE": ("bool", True),
    "PERSISTENCE_STRICT": ("bool", True),
    "GLOBAL_MANUAL_HALT": ("bool", False),
    "UNIVERSE_TARGET_SIZE": ("int", 30),
    "UNIVERSE_SYMBOL_ALLOWLIST": ("list[str]", []),
    "UNIVERSE_SYMBOL_DENYLIST": ("list[str]", []),
    "UNIVERSE_ALLOW_DIGIT_PREFIX": ("bool", False),
    "UNIVERSE_ALLOWED_QUOTES": ("list[str]", ["USD"]),
    "CLUSTER_ENABLED": ("bool", True),
    "CLUSTER_MAX_PER_CLUSTER": ("int", 2),
    "CLUSTER_STRICT_MODE": ("bool", False),
    "BACKTEST_ENABLE": ("bool", False),
    "BACKTEST_DATA_PATH": ("str", ""),
    "BACKTEST_START_INDEX": ("int", 0),
    "BACKTEST_END_INDEX": ("opt_int", None),
    "BACKTEST_INITIAL_EQUITY": ("float", 1000.0),
    "BACKTEST_FEE_OVERRIDE": ("opt_float", None),
    "BACKTEST_SLIPPAGE_OVERRIDE": ("opt_float", None),
}

SENSITIVE_PATTERNS = ("TOKEN", "KEY", "SECRET", "PASS")
import os
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass
class _BootstrapConfig:
    """Simple environment-bootstrapped config; returned by BotConfig.from_sources()."""

    environment: str = "dev"
    exchange: str = "kraken"
    base_currency: str = "USD"
    quote_currency: str = "BTC"
    log_level: str = "INFO"


@dataclass(frozen=True)
class BotConfig:
    _values: dict[str, Any]
    meta: ConfigMeta

    @classmethod
    def load(cls) -> "BotConfig":
        defaults = {key: default for key, (_, default) in SCHEMA.items()}

        env_values = _read_dotenv(ENV_PATH)
        overrides = _read_overrides(OVERRIDES_PATH)

        merged_raw = dict(defaults)
        merged_raw.update(env_values)
        merged_raw.update(overrides)

        strict_config = _coerce_bool(merged_raw["STRICT_CONFIG"], key="STRICT_CONFIG")

        unknown_keys = (set(env_values) | set(overrides)) - set(SCHEMA)
        if strict_config and unknown_keys:
            raise ConfigValidationError(f"unknown config keys in strict mode: {sorted(unknown_keys)}")

        values: dict[str, Any] = {}
        for key, (kind, _) in SCHEMA.items():
            values[key] = _coerce(kind, merged_raw[key], key)

        if values["CLUSTER_MAX_PER_CLUSTER"] < 1:
            raise ConfigValidationError("CLUSTER_MAX_PER_CLUSTER must be >= 1")
        if values["DYNAMIC_ROTATION_SIZE"] < 0:
            raise ConfigValidationError("DYNAMIC_ROTATION_SIZE must be >= 0")
        core_pairs = values["CORE_PAIRS"]
        if len(core_pairs) != len(set(core_pairs)):
            raise ConfigValidationError("CORE_PAIRS must be unique")
        if values["BACKTEST_ENABLE"] and not str(values["BACKTEST_DATA_PATH"]).strip():
            raise ConfigValidationError("BACKTEST_DATA_PATH is required when BACKTEST_ENABLE=true")
        if values["BACKTEST_ENABLE"] and (bool(values.get("KRAKEN_LIVE_ENABLE", False)) or not bool(values.get("DRY_RUN", True))):
            raise ConfigValidationError("BACKTEST_ENABLE cannot be used with live runtime settings")

        is_live_runtime = bool(values.get("KRAKEN_LIVE_ENABLE", False)) and (not bool(values.get("DRY_RUN", True))) and (not bool(values.get("BACKTEST_ENABLE", False)))
        if values.get("RECONCILIATION_BOOTSTRAP_CASH_ENABLE") is None:
            values["RECONCILIATION_BOOTSTRAP_CASH_ENABLE"] = is_live_runtime
        if values.get("STARTUP_BOOTSTRAP_ENABLE") is None:
            values["STARTUP_BOOTSTRAP_ENABLE"] = is_live_runtime
        if values.get("PRICE_FEED_ENABLE") is None:
            values["PRICE_FEED_ENABLE"] = is_live_runtime
        if str(values.get("RECONCILIATION_MODE", "PASSIVE")).upper() == "PASSIVE":
            values["RECONCILIATION_MODE"] = "EXCHANGE" if is_live_runtime else "INTERNAL"
        if int(values.get("CAPITAL_WARMUP_MAX_CYCLES", 0)) <= 0 and is_live_runtime:
            values["CAPITAL_WARMUP_MAX_CYCLES"] = 3

        trading_mode = str(values.get("TRADING_MODE", "PAPER")).upper()
        if trading_mode not in {"PAPER", "LIVE", "LIVE_STRICT", "TEST"}:
            raise ConfigValidationError("TRADING_MODE must be one of PAPER,LIVE,LIVE_STRICT,TEST")
        values["TRADING_MODE"] = trading_mode
        if trading_mode in {"LIVE", "LIVE_STRICT"}:
            values["DRY_RUN"] = False
            values["BROKER_MODE"] = "LIVE"
            values["KRAKEN_LIVE_ENABLE"] = True

        if trading_mode == "LIVE_STRICT":
            forced_overlay = {
                "RECONCILIATION_MISSING_CASH_KEY_CRITICAL": True,
                "STARTUP_FAILFAST_ON_CREDS_MISSING": True,
                "STARTUP_FAILFAST_ON_AUTH_FAILED": True,
                "STARTUP_FAILFAST_ON_PREFLIGHT_FAIL": True,
            }
            for key in sorted(forced_overlay):
                values[key] = forced_overlay[key]

        return cls(
            _values=values,
            meta=ConfigMeta(
                dotenv_loaded=ENV_PATH.exists(),
                env_path=str(ENV_PATH),
                overrides_path=str(OVERRIDES_PATH),
            ),
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    def require(self, key: str) -> Any:
        if key not in self._values:
            raise ConfigValidationError(f"required config key missing: {key}")
        value = self._values[key]
        if value is None:
            raise ConfigValidationError(f"required config key is null: {key}")
        return value

    def as_dict(self, redacted: bool = True) -> dict[str, Any]:
        if not redacted:
            return dict(self._values)

        output: dict[str, Any] = {}
        for key, value in self._values.items():
            if _is_sensitive_key(key):
                output[key] = "***REDACTED***"
            else:
                output[key] = value
        return output

    @classmethod
    def from_sources(cls, overrides: Mapping[str, Any] | None = None) -> "_BootstrapConfig":
        """Build bootstrap config from environment variables with optional overrides."""
        env_data: dict[str, Any] = {
            "environment": os.getenv("BOT_ENV", "dev"),
            "exchange": os.getenv("BOT_EXCHANGE", "kraken"),
            "base_currency": os.getenv("BOT_BASE_CURRENCY", "USD"),
            "quote_currency": os.getenv("BOT_QUOTE_CURRENCY", "BTC"),
            "log_level": os.getenv("BOT_LOG_LEVEL", "INFO"),
        }
        if overrides:
            env_data.update({str(k): v for k, v in dict(overrides).items()})
        return _BootstrapConfig(**env_data)


def _read_dotenv(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}

    if dotenv_values is not None:
        parsed = dotenv_values(path)
        return {str(k): v for k, v in parsed.items() if v is not None}

    result: dict[str, str] = {}
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def _read_overrides(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ConfigValidationError(f"invalid overrides json: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigValidationError("overrides.json must be a JSON object")
    return {str(k): v for k, v in data.items()}


def _coerce(kind: str, raw: Any, key: str) -> Any:
    if kind == "str":
        return str(raw)
    if kind == "bool":
        return _coerce_bool(raw, key)
    if kind == "int":
        return _coerce_int(raw, key)
    if kind == "float":
        return _coerce_float(raw, key)
    if kind == "list[str]":
        return _coerce_list_str(raw, key)
    if kind == "list[int]":
        return _coerce_list_int(raw, key)
    if kind == "preset":
        try:
            preset = parse_preset(str(raw))
        except ValueError as exc:
            raise ConfigValidationError("invalid STRATEGY_PRESET") from exc
        return preset_to_str(preset)
    if kind == "opt_int":
        return _coerce_opt_int(raw, key)
    if kind == "opt_float":
        return _coerce_opt_float(raw, key)
    if kind == "opt_bool":
        return _coerce_opt_bool(raw, key)
    raise ConfigValidationError(f"unsupported schema type for {key}: {kind}")


def _coerce_bool(value: Any, key: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    raise ConfigValidationError(f"{key} must be bool")


def _coerce_int(value: Any, key: str) -> int:
    if isinstance(value, bool):
        raise ConfigValidationError(f"{key} must be int")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise ConfigValidationError(f"{key} must be int")


def _coerce_float(value: Any, key: str) -> float:
    if isinstance(value, bool):
        raise ConfigValidationError(f"{key} must be float")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as exc:
            raise ConfigValidationError(f"{key} must be float") from exc
    raise ConfigValidationError(f"{key} must be float")


def _coerce_list_str(value: Any, key: str) -> list[str]:
    if isinstance(value, list):
        if not all(isinstance(item, str) for item in value):
            raise ConfigValidationError(f"{key} must be list[str]")
        return [item.strip().upper() for item in value if item.strip()]

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ConfigValidationError(f"{key} must be list[str]") from exc
            return _coerce_list_str(parsed, key)
        return [item.strip().upper() for item in text.split(",") if item.strip()]

    raise ConfigValidationError(f"{key} must be list[str]")


def _coerce_list_int(value: Any, key: str) -> list[int]:
    if isinstance(value, list):
        return [_coerce_int(item, key) for item in value]

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ConfigValidationError(f"{key} must be list[int]") from exc
            return _coerce_list_int(parsed, key)
        return [_coerce_int(item.strip(), key) for item in text.split(",") if item.strip()]

    raise ConfigValidationError(f"{key} must be list[int]")


def _coerce_opt_int(value: Any, key: str) -> int | None:
    if value in (None, "", "none", "null", "None", "NULL"):
        return None
    return _coerce_int(value, key)


def _coerce_opt_float(value: Any, key: str) -> float | None:
    if value in (None, "", "none", "null", "None", "NULL"):
        return None
    return _coerce_float(value, key)


def _coerce_opt_bool(value: Any, key: str) -> bool | None:
    if value in (None, "", "none", "null", "None", "NULL"):
        return None
    return _coerce_bool(value, key)


def _is_sensitive_key(key: str) -> bool:
    upper = key.upper()
    return any(pattern in upper for pattern in SENSITIVE_PATTERNS)
