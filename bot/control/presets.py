from __future__ import annotations

from enum import Enum


class Preset(str, Enum):
    AUTO = "AUTO"
    SCALPING = "SCALPING"
    TEST = "TEST"


LEGACY_PRESET_DENYLIST = {
    "FULL_AUTO",
    "SAFE",
    "BALANCED",
    "MAX_PROFIT",
    "TREND",
    "RANGE",
    "BREAKOUT",
    "CHAOP",
    "RISKY",
}


def preset_to_str(preset: Preset) -> str:
    return preset.value


def _normalize(value: str) -> str:
    return value.strip().upper()


def is_legacy_token(value: str) -> bool:
    return _normalize(value) in LEGACY_PRESET_DENYLIST


def parse_preset(value: str) -> Preset:
    normalized = _normalize(value)

    if normalized in LEGACY_PRESET_DENYLIST:
        raise ValueError(f"legacy preset is not supported: {normalized}")

    try:
        return Preset(normalized)
    except ValueError as exc:
        raise ValueError(f"invalid preset: {value}") from exc
