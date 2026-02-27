from bot.config import BotConfig


def test_config_types():
    cfg = BotConfig.load()
    assert isinstance(cfg.get('PRIMARY_TIMEFRAME'), int)
    assert isinstance(cfg.get('MTF_TIMEFRAMES'), list)
    assert all(isinstance(x, int) for x in cfg.get('MTF_TIMEFRAMES'))
    assert isinstance(cfg.get('MIN_NOTIONAL_USD'), float)
