from __future__ import annotations

from dataclasses import dataclass

from .presets import parse_preset, preset_to_str


@dataclass(frozen=True)
class ControlDecision:
    state: str
    strategy_preset: str
    source: str


def resolve_control(preset_value: str) -> ControlDecision:
    preset = parse_preset(preset_value)
    return ControlDecision(
        state="ACTIVE",
        strategy_preset=preset_to_str(preset),
        source="CONFIG_PRESET",
    )
