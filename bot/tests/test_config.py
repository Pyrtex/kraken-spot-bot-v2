from bot.config import BotConfig


def test_config_merges_env_and_overrides(monkeypatch):
    monkeypatch.setenv("BOT_ENV", "staging")
    monkeypatch.setenv("BOT_EXCHANGE", "kraken")

    cfg = BotConfig.from_sources({"log_level": "DEBUG", "quote_currency": "ETH"})

    assert cfg.environment == "staging"
    assert cfg.exchange == "kraken"
    assert cfg.log_level == "DEBUG"
    assert cfg.quote_currency == "ETH"
