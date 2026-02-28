import json
from pathlib import Path

from bot.data.candle_cache import CandleCache
from bot.scheduler.mtf_scheduler import MTFScheduler


def test_due_exact_boundary():
    scheduler = MTFScheduler(
        timeframes=[60, 300, 900],
        primary_timeframe=300,
        due_margin_seconds=2,
        scheduler_margin_seconds=1,
    )

    not_due = scheduler.due(now_ts=300, pairs=['BTCUSD'])
    assert not_due == []

    due = scheduler.due(now_ts=302, pairs=['BTCUSD'])
    timeframes = [item.timeframe for item in due]
    assert 60 in timeframes and 300 in timeframes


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


def test_no_duplicate_fetch_same_window(tmp_path):
    cache = CandleCache(state_path=tmp_path / 'candle_state.json')
    pair = 'BTCUSD'
    timeframe = 60
    due_start = 120

    assert cache.should_fetch(pair, timeframe, due_start)
    cache.update(pair, timeframe, fetch_ts=121, candles=[[60], [120], [180]])
    assert not cache.should_fetch(pair, timeframe, due_start)


def test_cache_persistence(tmp_path):
    state_path = tmp_path / 'candle_state.json'
    cache = CandleCache(state_path=state_path)
    cache.update('ETHUSD', 300, fetch_ts=1000, candles=[[300], [600], [900]])

    payload = json.loads(state_path.read_text())
    assert 'ETHUSD:300' in payload
    assert payload['ETHUSD:300']['last_fetch_ts'] == 1000


def test_restart_state_recovery(tmp_path):
    state_path = tmp_path / 'candle_state.json'
    cache1 = CandleCache(state_path=state_path)
    cache1.update('SOLUSD', 900, fetch_ts=1800, candles=[[900], [1800], [2700]])

    cache2 = CandleCache(state_path=state_path)
    entry = cache2.get('SOLUSD', 900)

    assert entry is not None
    assert entry.last_fetch_ts == 1800
    assert not cache2.should_fetch('SOLUSD', 900, due_start_ts=1700)
