import json
from pathlib import Path

import pytest

from bot.config import BotConfig, ConfigValidationError


@pytest.fixture
def clean_files():
    env_path = Path('.env')
    overrides_path = Path('data/overrides.json')
    data_dir = Path('data')

    env_backup = env_path.read_text() if env_path.exists() else None
    overrides_backup = overrides_path.read_text() if overrides_path.exists() else None

    if env_path.exists():
        env_path.unlink()
    if overrides_path.exists():
        overrides_path.unlink()
    data_dir.mkdir(exist_ok=True)

    yield env_path, overrides_path

    if env_backup is None:
        env_path.unlink(missing_ok=True)
    else:
        env_path.write_text(env_backup)

    if overrides_backup is None:
        overrides_path.unlink(missing_ok=True)
    else:
        overrides_path.write_text(overrides_backup)


def test_precedence_overrides_over_env_over_defaults(clean_files):
    env_path, overrides_path = clean_files
    env_path.write_text('DYNAMIC_MIN=1\nDRY_RUN=false\n')
    overrides_path.write_text(json.dumps({'DYNAMIC_MIN': 3}))

    cfg = BotConfig.load()

    assert cfg.get('DYNAMIC_MIN') == 3
    assert cfg.get('DRY_RUN') is False
    assert cfg.get('DYNAMIC_ROTATION_SIZE') == 4


def test_unknown_key_rejected_in_strict_mode(clean_files):
    env_path, _ = clean_files
    env_path.write_text('STRICT_CONFIG=true\nUNSUPPORTED_KEY=abc\n')

    with pytest.raises(ConfigValidationError):
        BotConfig.load()


def test_unknown_key_allowed_when_strict_off(clean_files):
    env_path, _ = clean_files
    env_path.write_text('STRICT_CONFIG=false\nUNSUPPORTED_KEY=abc\n')

    cfg = BotConfig.load()

    assert cfg.get('STRICT_CONFIG') is False


def test_type_validation_bool_int_float_liststr(clean_files):
    env_path, _ = clean_files
    env_path.write_text(
        'USD_ONLY=false\nDYNAMIC_ROTATION_SIZE=2\nMIN_NOTIONAL_USD=25.5\nCORE_PAIRS=BTCUSD,ETHUSD\n'
    )

    cfg = BotConfig.load()

    assert cfg.get('USD_ONLY') is False
    assert cfg.get('DYNAMIC_ROTATION_SIZE') == 2
    assert cfg.get('MIN_NOTIONAL_USD') == 25.5
    assert cfg.get('CORE_PAIRS') == ['BTCUSD', 'ETHUSD']


def test_timeframes_cast_from_string_list(clean_files):
    env_path, _ = clean_files
    env_path.write_text('MTF_TIMEFRAMES=["60","300","900"]\n')

    cfg = BotConfig.load()

    assert cfg.get('MTF_TIMEFRAMES') == [60, 300, 900]
    assert all(isinstance(v, int) for v in cfg.get('MTF_TIMEFRAMES'))


def test_timeframes_cast_from_csv_string(clean_files):
    env_path, _ = clean_files
    env_path.write_text('MTF_TIMEFRAMES=60,300,900\n')

    cfg = BotConfig.load()

    assert cfg.get('MTF_TIMEFRAMES') == [60, 300, 900]


def test_invalid_numeric_raises(clean_files):
    env_path, _ = clean_files
    env_path.write_text('KRAKEN_MAX_RPS=abc\n')

    with pytest.raises(ConfigValidationError):
        BotConfig.load()


def test_preset_validation_in_config_loader(clean_files):
    env_path, _ = clean_files
    env_path.write_text('STRATEGY_PRESET=INVALID_PRESET\n')

    with pytest.raises(ConfigValidationError):
        BotConfig.load()


def test_reconciliation_bootstrap_cash_default_disabled_in_dry_run(clean_files):
    env_path, _ = clean_files
    env_path.write_text('DRY_RUN=true\nKRAKEN_LIVE_ENABLE=false\n')

    cfg = BotConfig.load()

    assert cfg.get('RECONCILIATION_BOOTSTRAP_CASH_ENABLE') is False


def test_reconciliation_bootstrap_cash_default_enabled_in_live(clean_files):
    env_path, _ = clean_files
    env_path.write_text('DRY_RUN=false\nKRAKEN_LIVE_ENABLE=true\n')

    cfg = BotConfig.load()

    assert cfg.get('RECONCILIATION_BOOTSTRAP_CASH_ENABLE') is True


def test_trading_mode_live_strict_forces_overlay(clean_files):
    env_path, _ = clean_files
    env_path.write_text('STRICT_CONFIG=false\nTRADING_MODE=LIVE_STRICT\nSTARTUP_FAILFAST_ON_PREFLIGHT_FAIL=false\n')

    cfg = BotConfig.load()

    assert cfg.get('TRADING_MODE') == 'LIVE_STRICT'
    assert cfg.get('STARTUP_FAILFAST_ON_PREFLIGHT_FAIL') is True
    assert cfg.get('RECONCILIATION_MISSING_CASH_KEY_CRITICAL') is True


def test_trading_mode_live_forces_live_runtime_flags(clean_files):
    env_path, _ = clean_files
    env_path.write_text('STRICT_CONFIG=false\nTRADING_MODE=LIVE\n')

    cfg = BotConfig.load()

    assert cfg.get('DRY_RUN') is False
    assert cfg.get('BROKER_MODE') == 'LIVE'
    assert cfg.get('KRAKEN_LIVE_ENABLE') is True
