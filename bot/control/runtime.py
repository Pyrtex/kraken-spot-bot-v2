from __future__ import annotations

from dataclasses import dataclass

from .presets import Preset, preset_to_str


@dataclass(frozen=True)
class ControlDecision:
    state: str
    strategy_preset: str
    source: str


def resolve_control(preset: Preset) -> ControlDecision:
    return ControlDecision(
        state="ACTIVE",
        strategy_preset=preset_to_str(preset),
        source="CONFIG_PRESET",
    )
