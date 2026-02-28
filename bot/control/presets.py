from __future__ import annotations

from enum import Enum


class Preset(str, Enum):
    AUTO = "AUTO"
    SCALPING = "SCALPING"
    TEST = "TEST"


def preset_to_str(preset: Preset) -> str:
    return preset.value


def parse_preset(value: str) -> Preset:
    normalized = value.strip().upper()
    try:
        return Preset(normalized)
    except ValueError as exc:
        raise ValueError(f"invalid preset: {value}") from exc
