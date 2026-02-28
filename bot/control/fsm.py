from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from .presets import Preset, parse_preset, preset_to_str


class RuntimeState(str, Enum):
    RUNNING_AUTO = "RUNNING_AUTO"
    RUNNING_SCALPING = "RUNNING_SCALPING"
    RUNNING_TEST = "RUNNING_TEST"
    HALTED = "HALTED"


@dataclass(frozen=True)
class ControlState:
    effective_state: RuntimeState
    effective_preset: str
    source: str


def resolve_control_state(config: Any, runtime_flags: Mapping[str, Any]) -> ControlState:
    base_preset = parse_preset(str(config.require("STRATEGY_PRESET")))

    emergency_halt = bool(runtime_flags.get("emergency_halt", False))
    manual_override_raw = runtime_flags.get("manual_override")

    if emergency_halt:
        return ControlState(
            effective_state=RuntimeState.HALTED,
            effective_preset=preset_to_str(base_preset),
            source="EMERGENCY",
        )

    if manual_override_raw is not None:
        manual_preset = parse_preset(str(manual_override_raw))
        return ControlState(
            effective_state=_state_for_preset(manual_preset),
            effective_preset=preset_to_str(manual_preset),
            source="MANUAL_OVERRIDE",
        )

    return ControlState(
        effective_state=_state_for_preset(base_preset),
        effective_preset=preset_to_str(base_preset),
        source="BASE",
    )


def _state_for_preset(preset: Preset) -> RuntimeState:
    if preset is Preset.AUTO:
        return RuntimeState.RUNNING_AUTO
    if preset is Preset.SCALPING:
        return RuntimeState.RUNNING_SCALPING
    return RuntimeState.RUNNING_TEST
