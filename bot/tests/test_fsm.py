from bot.config import BotConfig, ConfigMeta
from bot.control.fsm import RuntimeState, resolve_control_state


def _cfg(preset: str) -> BotConfig:
    return BotConfig(
        _values={
            "STRATEGY_PRESET": preset,
            "BOT_ENV": "test",
            "BOT_LOG_LEVEL": "INFO",
            "STRICT_CONFIG": True,
        },
        meta=ConfigMeta(dotenv_loaded=False, env_path=".env", overrides_path="data/overrides.json"),
    )


def test_base_auto():
    state = resolve_control_state(_cfg("AUTO"), {"manual_override": None, "emergency_halt": False})
    assert state.effective_state == RuntimeState.RUNNING_AUTO
    assert state.effective_preset == "AUTO"
    assert state.source == "BASE"


def test_manual_override():
    state = resolve_control_state(_cfg("AUTO"), {"manual_override": "SCALPING", "emergency_halt": False})
    assert state.effective_state == RuntimeState.RUNNING_SCALPING
    assert state.effective_preset == "SCALPING"
    assert state.source == "MANUAL_OVERRIDE"


def test_emergency_priority():
    state = resolve_control_state(_cfg("AUTO"), {"manual_override": "SCALPING", "emergency_halt": True})
    assert state.effective_state == RuntimeState.HALTED
    assert state.effective_preset == "AUTO"
    assert state.source == "EMERGENCY"


def test_idempotent_resolution():
    flags = {"manual_override": "TEST", "emergency_halt": False}
    first = resolve_control_state(_cfg("AUTO"), flags)
    second = resolve_control_state(_cfg("AUTO"), flags)

    assert first == second
