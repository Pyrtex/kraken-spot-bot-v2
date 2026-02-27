from bot.universe.universe_builder import build_universe


def test_usd_only_filter():
    asset_pairs = {
        'A': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online'},
        'B': {'altname': 'ETHUSDT', 'wsname': 'ETH/USDT', 'status': 'online'},
        'C': {'altname': 'XRPUSD.D', 'wsname': 'XRP/USD.D', 'status': 'online'},
        'D': {'altname': 'SOLUSD', 'wsname': 'SOL/USD', 'status': 'online'},
    }

    universe = build_universe(asset_pairs, exclude_pairs=[], target_size=30, cycle_id='t1')
    symbols = [p['symbol'] for p in universe['pairs']]
    assert symbols == ['BTCUSD', 'SOLUSD']


def test_exclude_pairs():
    asset_pairs = {
        'A': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online'},
        'B': {'altname': 'ETHUSD', 'wsname': 'ETH/USD', 'status': 'online'},
    }

    universe = build_universe(asset_pairs, exclude_pairs=['ETHUSD'], target_size=30, cycle_id='t2')
    symbols = [p['symbol'] for p in universe['pairs']]
    assert symbols == ['BTCUSD']
