import json
from pathlib import Path

from bot.main import main


def test_redaction_in_config_final(monkeypatch, capsys):
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text(
        'BOT_ENV=test\n'
        'STRATEGY_PRESET=AUTO\n'
        'BOT_MAX_CYCLES=1\n'
        'MTF_TIMEFRAMES=999999\n'
        'API_SECRET=do_not_log\n'
        'STRICT_CONFIG=false\n'
    )

    try:
        code = main()
        out = capsys.readouterr().out.strip().splitlines()
    finally:
        if backup is None:
            env_path.unlink(missing_ok=True)
        else:
            env_path.write_text(backup)

    assert code == 0
    config_final = [json.loads(line) for line in out if json.loads(line)['event'] == 'CONFIG_FINAL'][0]
    effective = config_final['payload']['effective_config']
    assert effective['STRATEGY_PRESET'] == 'AUTO'
    assert effective['DRY_RUN'] is True
    assert 'API_SECRET' not in effective
from bot.config import BotConfig


def test_config_merges_env_and_overrides(monkeypatch):
    assert hasattr(BotConfig, "from_sources")
    monkeypatch.setenv("BOT_ENV", "staging")
    monkeypatch.setenv("BOT_EXCHANGE", "kraken")

    cfg = BotConfig.from_sources({"log_level": "DEBUG", "quote_currency": "ETH"})

    assert cfg.environment == "staging"
    assert cfg.exchange == "kraken"
    assert cfg.log_level == "DEBUG"
    assert cfg.quote_currency == "ETH"
