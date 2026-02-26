from bot.data.candle_cache import CandleCache
from bot.scheduler.mtf_scheduler import MTFScheduler


def test_due_logic_on_boundary():
    scheduler = MTFScheduler(
        timeframes=[60, 300, 900],
        primary_timeframe=300,
        due_margin_seconds=2,
        scheduler_margin_seconds=1,
    )

    not_due = scheduler.due(now_ts=61, pairs=['BTCUSD'])
    assert not_due == []

    due = scheduler.due(now_ts=62, pairs=['BTCUSD'])
    assert any(item.timeframe == 60 for item in due)


def test_no_duplicate_fetch():
    cache = CandleCache()
    cycle_id = 'c1'
    pair = 'BTCUSD'
    timeframe = 60
    slot = 10

    assert cache.should_fetch(pair, timeframe, cycle_id, slot)
    cache.update(pair, timeframe, cycle_id, fetch_ts=1000, candles=[], due_slot=slot)
    assert not cache.should_fetch(pair, timeframe, cycle_id, slot)


def test_margin_behavior():
    scheduler = MTFScheduler(
        timeframes=[60],
        primary_timeframe=300,
        due_margin_seconds=2,
        scheduler_margin_seconds=1,
    )

    first = scheduler.due(now_ts=62, pairs=['BTCUSD'])
    second = scheduler.due(now_ts=62, pairs=['BTCUSD'])

    assert len(first) == 1
    assert second == []


def test_cache_update_logic():
    cache = CandleCache()
    cycle_id = 'c2'
    candles = [
        [1, 'o1', 'h1', 'l1', 'c1', 'v1'],
        [2, 'o2', 'h2', 'l2', 'c2', 'v2'],
        [3, 'o3', 'h3', 'l3', 'c3', 'v3'],
    ]

    entry = cache.update('ETHUSD', 300, cycle_id, fetch_ts=2000, candles=candles, due_slot=5)

    assert entry.last_fetch_timestamp == 2000
    assert entry.last_complete_candle == candles[-2]
