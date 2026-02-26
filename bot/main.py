from __future__ import annotations

import os
import time

from .config import BotConfig, ConfigValidationError
from .control.fsm import resolve_control_state
from .data.candle_cache import CandleCache
from .exchange.kraken_client import KrakenClient
from .scheduler.mtf_scheduler import MTFScheduler
from .telemetry.logger import compute_snapshot_hash, log_event, new_cycle_id


def _parse_timeframes(raw: list[str]) -> list[int]:
    return [int(item) for item in raw]


def main() -> int:
    try:
        config = BotConfig.load()
    except ConfigValidationError as exc:
        log_event(
            "CONFIG_ERROR",
            level="ERROR",
            module="config",
            reason="config_validation_failed",
            details=str(exc),
        )
        return 1

    environment = str(config.get("BOT_ENV", "dev"))
    os.environ["BOT_ENV"] = environment
    os.environ["BOT_LOG_LEVEL"] = str(config.get("BOT_LOG_LEVEL", "INFO"))

    bootstrap_payload = {
        "dotenv_loaded": config.meta.dotenv_loaded,
        "env_path": config.meta.env_path,
        "overrides_path": config.meta.overrides_path,
        "strict_config": config.get("STRICT_CONFIG"),
    }
    startup_cycle_id = new_cycle_id()
    log_event(
        "ENV_BOOTSTRAP",
        module="main",
        cycle_id=startup_cycle_id,
        snapshot_hash=compute_snapshot_hash(bootstrap_payload),
        **bootstrap_payload,
    )

    config_payload = {"effective_config": config.as_dict(redacted=True)}
    log_event(
        "CONFIG_FINAL",
        module="config",
        cycle_id=startup_cycle_id,
        snapshot_hash=compute_snapshot_hash(config_payload["effective_config"]),
        **config_payload,
    )

    scheduler = MTFScheduler(
        timeframes=_parse_timeframes(config.require("MTF_TIMEFRAMES")),
        primary_timeframe=int(config.require("PRIMARY_TIMEFRAME")),
        due_margin_seconds=int(config.require("MTF_DUE_MARGIN_SECONDS")),
        scheduler_margin_seconds=int(config.require("CANDLE_SCHEDULER_MARGIN_SECONDS")),
    )
    cache = CandleCache()
    client = KrakenClient(
        max_rps=int(config.require("KRAKEN_MAX_RPS")),
        timeout_seconds=int(config.require("KRAKEN_TIMEOUT_SECONDS")),
    )

    pairs = list(config.require("CORE_PAIRS"))

    # Single deterministic cycle by default, configurable for continuous runs.
    max_cycles = int(os.getenv("BOT_MAX_CYCLES", "1"))
    cycles_done = 0

    while max_cycles <= 0 or cycles_done < max_cycles:
        cycle_id = new_cycle_id()
        now_ts = int(time.time())
        cache.begin_cycle(cycle_id)

        runtime_flags = {"manual_override": None, "emergency_halt": False}
        control_inputs_payload = {
            "strategy_preset": config.require("STRATEGY_PRESET"),
            "manual_override": runtime_flags["manual_override"],
            "emergency_halt": runtime_flags["emergency_halt"],
        }
        log_event(
            "CONTROL_INPUTS",
            module="control",
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(control_inputs_payload),
            **control_inputs_payload,
        )

        control = resolve_control_state(config, runtime_flags)
        control_final_payload = {
            "effective_state": control.effective_state.value,
            "effective_preset": control.effective_preset,
            "source": control.source,
        }
        log_event(
            "CONTROL_FINAL",
            module="control",
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(control_final_payload),
            **control_final_payload,
        )

        due_items = scheduler.due(now_ts=now_ts, pairs=pairs)
        for due in due_items:
            due_payload = {"pair": due.pair, "timeframe": due.timeframe, "due_slot": due.due_slot}
            log_event(
                "MTF_DUE",
                module="scheduler",
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash(due_payload),
                **due_payload,
            )

            if not cache.should_fetch(due.pair, due.timeframe, cycle_id=cycle_id, due_slot=due.due_slot):
                continue

            fetch_payload = {"pair": due.pair, "timeframe": due.timeframe}
            log_event(
                "MTF_FETCH",
                module="scheduler",
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash(fetch_payload),
                **fetch_payload,
            )

            candles = client.get_ohlc(pair=due.pair, interval=max(1, due.timeframe // 60), cycle_id=cycle_id)
            entry = cache.update(
                pair=due.pair,
                timeframe=due.timeframe,
                cycle_id=cycle_id,
                fetch_ts=now_ts,
                candles=candles,
                due_slot=due.due_slot,
            )

            update_payload = {
                "pair": due.pair,
                "timeframe": due.timeframe,
                "last_fetch_timestamp": entry.last_fetch_timestamp,
                "has_complete_candle": entry.last_complete_candle is not None,
            }
            log_event(
                "MTF_CACHE_UPDATE",
                module="scheduler",
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash(update_payload),
                **update_payload,
            )

        cycles_done += 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
