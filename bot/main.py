from __future__ import annotations

import os

from .config import BotConfig, ConfigValidationError
from .control.fsm import resolve_control_state
from .telemetry.logger import compute_snapshot_hash, log_event, new_cycle_id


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

    cycle_id = new_cycle_id()

    bootstrap_payload = {
        "dotenv_loaded": config.meta.dotenv_loaded,
        "env_path": config.meta.env_path,
        "overrides_path": config.meta.overrides_path,
        "strict_config": config.get("STRICT_CONFIG"),
    }
    log_event(
        "ENV_BOOTSTRAP",
        module="main",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash(bootstrap_payload),
        **bootstrap_payload,
    )

    config_payload = {"effective_config": config.as_dict(redacted=True)}
    log_event(
        "CONFIG_FINAL",
        module="config",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash(config_payload["effective_config"]),
        **config_payload,
    )

    runtime_flags = {
        "manual_override": None,
        "emergency_halt": False,
    }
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

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
