from dataclasses import asdict

from bot.data.candle_cache import CandleCache
from bot.strategy import StrategyEngine
from bot.telemetry.logger import compute_snapshot_hash


def _build_cache() -> CandleCache:
    cache = CandleCache(state_path='data/test_strategy_state.json')
    cache.update('BTCUSD', 300, fetch_ts=1000, candles=[[1,0,0,0,'100'], [2,0,0,0,'110'], [3,0,0,0,'120']])
    cache.update('ETHUSD', 300, fetch_ts=1000, candles=[[1,0,0,0,'200'], [2,0,0,0,'190'], [3,0,0,0,'180']])
    cache.update('SOLUSD', 300, fetch_ts=1000, candles=[[1,0,0,0,'50'], [2,0,0,0,'50'], [3,0,0,0,'50']])
    return cache


def test_signal_deterministic():
    engine = StrategyEngine()
    cache = _build_cache()
    clusters = {'BTCUSD': 'store_of_value', 'ETHUSD': 'smart_contract', 'SOLUSD': 'smart_contract'}

    a = engine.evaluate(active_pairs=['SOLUSD', 'BTCUSD', 'ETHUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c1')
    b = engine.evaluate(active_pairs=['SOLUSD', 'BTCUSD', 'ETHUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c2')

    assert a == b


def test_strength_calculation():
    engine = StrategyEngine()
    cache = _build_cache()
    clusters = {'BTCUSD': 'store_of_value'}

    signals = engine.evaluate(active_pairs=['BTCUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c3')
    assert signals[0].strength == 0.1


def test_direction_logic():
    engine = StrategyEngine()
    cache = _build_cache()
    clusters = {'BTCUSD': 'store_of_value', 'ETHUSD': 'smart_contract', 'SOLUSD': 'smart_contract'}

    signals = engine.evaluate(active_pairs=['BTCUSD', 'ETHUSD', 'SOLUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c4')
    directions = {s.pair: s.direction for s in signals}

    assert directions['BTCUSD'] == 'LONG'
    assert directions['ETHUSD'] == 'SHORT'
    assert directions['SOLUSD'] == 'FLAT'


def test_cluster_metadata_attached():
    engine = StrategyEngine()
    cache = _build_cache()
    clusters = {'BTCUSD': 'store_of_value'}

    signals = engine.evaluate(active_pairs=['BTCUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c5')
    assert signals[0].cluster == 'store_of_value'


def test_default_cluster_when_pair_not_mapped():
    engine = StrategyEngine()
    cache = _build_cache()

    signals = engine.evaluate(active_pairs=['BTCUSD'], timeframe=300, cache=cache, cluster_by_pair={}, cycle_id='c5b')
    assert signals[0].cluster == 'other'


def test_batch_output_stable_order():
    engine = StrategyEngine()
    cache = _build_cache()
    clusters = {'BTCUSD': 'store_of_value', 'ETHUSD': 'smart_contract', 'SOLUSD': 'smart_contract'}

    signals = engine.evaluate(active_pairs=['SOLUSD', 'BTCUSD', 'ETHUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c6')
    assert [s.pair for s in signals] == ['BTCUSD', 'ETHUSD', 'SOLUSD']


def test_snapshot_hash_changes_on_input_change():
    engine = StrategyEngine()
    cache = _build_cache()
    clusters = {'BTCUSD': 'store_of_value'}

    s1 = engine.evaluate(active_pairs=['BTCUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c7')
    h1 = compute_snapshot_hash([asdict(s) for s in s1])

    cache.update('BTCUSD', 300, fetch_ts=2000, candles=[[1,0,0,0,'100'], [2,0,0,0,'130'], [3,0,0,0,'140']])
    s2 = engine.evaluate(active_pairs=['BTCUSD'], timeframe=300, cache=cache, cluster_by_pair=clusters, cycle_id='c8')
    h2 = compute_snapshot_hash([asdict(s) for s in s2])

    assert h1 != h2
