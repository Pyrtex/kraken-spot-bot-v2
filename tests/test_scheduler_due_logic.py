from bot.scheduler.mtf_scheduler import MTFScheduler


def test_scheduler_due_logic():
    scheduler = MTFScheduler(
        timeframes=[60, 300, 900],
        primary_timeframe=300,
        due_margin_seconds=2,
        scheduler_margin_seconds=1,
    )
    due = scheduler.due(now_ts=302, pairs=['BTCUSD'])
    assert any(item.timeframe == 60 for item in due)
