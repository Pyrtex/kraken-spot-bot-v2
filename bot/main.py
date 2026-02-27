from __future__ import annotations

import os
import time

from .config import BotConfig, ConfigValidationError
from .control.fsm import resolve_control_state
from .events import BaseEvent, BROKER_ORDER_EVENT, EQUITY_METRICS_EVENT, EXCHANGE_RECONCILIATION_EVENT, EXECUTION_EVENT, EXPOSURE_VALIDATED_EVENT, GLOBAL_TRADING_STATE_EVENT, MARKET_EVENT, MTM_PRICE_EVENT, ORDER_INTENT_EVENT, ORDER_LIFECYCLE_EVENT, PERFORMANCE_METRICS_EVENT, PERSISTENCE_STATE_EVENT, PORTFOLIO_ACCOUNTED_EVENT, PORTFOLIO_UPDATE_EVENT, RECONCILIATION_STATE_EVENT, RISK_STATE_EVENT, SIGNAL_EVENT, SIZED_ORDER_INTENT_EVENT
from .scheduler.mtf_scheduler import MTFScheduler
from .telemetry.logger import compute_snapshot_hash, log_event, new_cycle_id
from .universe import build_rotation, build_universe
from .exchange.kraken_client import KrakenClient
from .runtime_graph import build_runtime_graph


def main() -> int:
    try:
        config = BotConfig.load()
    except ConfigValidationError as exc:
        log_event("CONFIG_ERROR", level="ERROR", module="config", reason="config_validation_failed", details=str(exc))
        return 1

    environment = str(config.get("BOT_ENV", "dev"))
    os.environ["BOT_ENV"] = environment
    os.environ["BOT_LOG_LEVEL"] = str(config.get("BOT_LOG_LEVEL", "INFO"))

    startup_cycle_id = new_cycle_id()
    bootstrap_payload = {
        "dotenv_loaded": config.meta.dotenv_loaded,
        "env_path": config.meta.env_path,
        "overrides_path": config.meta.overrides_path,
        "strict_config": config.get("STRICT_CONFIG"),
    }
    log_event("ENV_BOOTSTRAP", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash(bootstrap_payload), **bootstrap_payload)

    config_payload = {"effective_config": config.as_dict(redacted=True)}
    log_event("CONFIG_FINAL", module="config", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash(config_payload["effective_config"]), **config_payload)

    timeframes = list(config.require("MTF_TIMEFRAMES"))
    scheduler = MTFScheduler(
        timeframes=timeframes,
        primary_timeframe=int(config.require("PRIMARY_TIMEFRAME")),
        due_margin_seconds=int(config.require("MTF_DUE_MARGIN_SECONDS")),
        scheduler_margin_seconds=int(config.require("CANDLE_SCHEDULER_MARGIN_SECONDS")),
    )
    if bool(config.require("DRY_RUN")):
        asset_pairs = {
            symbol: {"altname": symbol, "wsname": f"{symbol[:-3]}/USD", "status": "online"}
            for symbol in list(config.require("CORE_PAIRS"))
        }
    else:
        client = KrakenClient(max_rps=int(config.require("KRAKEN_MAX_RPS")), timeout_seconds=int(config.require("KRAKEN_TIMEOUT_SECONDS")))
        asset_pairs = client.get_asset_pairs(cycle_id=startup_cycle_id)

    universe_payload = build_universe(
        asset_pairs,
        exclude_pairs=list(config.require("UNIVERSE_EXCLUDE_PAIRS")),
        target_size=int(config.require("UNIVERSE_TARGET_SIZE")),
        cycle_id=startup_cycle_id,
    )
    rotation = build_rotation(
        universe_payload["pairs"],
        core_pairs=list(config.require("CORE_PAIRS")),
        dynamic_rotation_size=int(config.require("DYNAMIC_ROTATION_SIZE")),
        dynamic_min=int(config.require("DYNAMIC_MIN")),
        cluster_enabled=bool(config.require("CLUSTER_ENABLED")),
        cluster_max_per_cluster=int(config.require("CLUSTER_MAX_PER_CLUSTER")),
        cluster_strict_mode=bool(config.require("CLUSTER_STRICT_MODE")),
        cycle_id=startup_cycle_id,
    )
    pairs = rotation["active_pairs"]
    cluster_by_pair = {item["symbol"]: item["cluster"] for item in universe_payload["pairs"]}
    strict_events = bool(config.require("STRICT_CONFIG")) or bool(config.get("STRICT_EVENTS", False))
    runtime = build_runtime_graph(config=config, pairs=pairs, strict_events=strict_events, bootstrap_cycle_id=startup_cycle_id)
    bus = runtime.bus

    if bool(config.require("STRICT_CONFIG")):
        runtime.broker_engine.validate_startup()
        required = [MARKET_EVENT, SIGNAL_EVENT, PORTFOLIO_UPDATE_EVENT, ORDER_INTENT_EVENT, SIZED_ORDER_INTENT_EVENT, EXPOSURE_VALIDATED_EVENT, BROKER_ORDER_EVENT, ORDER_LIFECYCLE_EVENT, EXECUTION_EVENT, RECONCILIATION_STATE_EVENT, EXCHANGE_RECONCILIATION_EVENT, GLOBAL_TRADING_STATE_EVENT]
        if bool(config.get("PERSISTENCE_ENABLE", True)):
            required.extend([PERSISTENCE_STATE_EVENT])
        if bool(config.get("STRICT_EVENTS", False)):
            required.extend([PORTFOLIO_ACCOUNTED_EVENT, MTM_PRICE_EVENT, EQUITY_METRICS_EVENT, PERFORMANCE_METRICS_EVENT, RISK_STATE_EVENT, EXPOSURE_VALIDATED_EVENT, BROKER_ORDER_EVENT, ORDER_LIFECYCLE_EVENT, RECONCILIATION_STATE_EVENT, EXCHANGE_RECONCILIATION_EVENT, GLOBAL_TRADING_STATE_EVENT])
            if bool(config.get("PERSISTENCE_ENABLE", True)):
                required.extend([PERSISTENCE_STATE_EVENT])
        bus.ensure_handlers(required)

    poll_interval = max(1, min(timeframes))
    max_cycles = int(config.require("BOT_MAX_CYCLES"))
    cycles_done = 0

    while max_cycles <= 0 or cycles_done < max_cycles:
        cycle_id = new_cycle_id()
        now_ts = int(time.time())

        log_event("MTF_CYCLE_START", module="scheduler", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash({"pairs": pairs, "timeframes": timeframes}), pair="*", timeframe=0)

        runtime_flags = {"manual_override": None, "emergency_halt": False}
        control_inputs_payload = {
            "strategy_preset": config.require("STRATEGY_PRESET"),
            "manual_override": runtime_flags["manual_override"],
            "emergency_halt": runtime_flags["emergency_halt"],
        }
        log_event("CONTROL_INPUTS", module="control", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(control_inputs_payload), **control_inputs_payload)

        control = resolve_control_state(config, runtime_flags)
        control_final_payload = {
            "effective_state": control.effective_state.value,
            "effective_preset": control.effective_preset,
            "source": control.source,
        }
        log_event("CONTROL_FINAL", module="control", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(control_final_payload), **control_final_payload)

        due_items = scheduler.due(now_ts=now_ts, pairs=pairs)
        for due in due_items:
            due_payload = {
                "pair": due.pair,
                "timeframe": due.timeframe,
                "due_start_ts": due.due_start_ts,
                "due_close_ts": due.due_close_ts,
            }
            log_event("MTF_DUE", module="scheduler", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(due_payload), **due_payload)
            fetch_payload = {"pair": due.pair, "timeframe": due.timeframe}
            log_event("MTF_FETCH", module="scheduler", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(fetch_payload), **fetch_payload)
            if bool(config.require("DRY_RUN")):
                candles = [
                    {"close": "100.0"},
                    {"close": "100.0"},
                ]
            else:
                candles = client.get_ohlc(pair=due.pair, interval=max(1, due.timeframe // 60), cycle_id=cycle_id)

            market_payload = {
                "pair": due.pair,
                "timeframe": due.timeframe,
                "due_start_ts": due.due_start_ts,
                "due_close_ts": due.due_close_ts,
                "cluster": cluster_by_pair.get(due.pair, "other"),
                "candles": candles[-2:] if len(candles) >= 2 else candles,
            }
            market_payload["snapshot_hash"] = compute_snapshot_hash(market_payload)
            bus.publish(
                BaseEvent(
                    event_id="",
                    event_type=MARKET_EVENT,
                    timestamp=due.due_close_ts,
                    cycle_id=cycle_id,
                    snapshot_hash=market_payload["snapshot_hash"],
                    payload=market_payload,
                )
            )

        bus.process_queue()

        cycles_done += 1
        if max_cycles <= 0 or cycles_done < max_cycles:
            next_tick = ((now_ts // poll_interval) + 1) * poll_interval
            sleep_for = max(0, next_tick - int(time.time()))
            time.sleep(sleep_for)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
