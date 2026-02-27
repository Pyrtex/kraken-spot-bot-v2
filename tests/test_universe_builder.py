from bot.universe.universe_builder import build_universe


def test_usd_only_filter():
    asset_pairs = {
        'A': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': 'ETHUSDT', 'wsname': 'ETH/USDT', 'status': 'online', 'quote': 'USDT', 'type': 'spot'},
        'C': {'altname': 'XRPUSD.D', 'wsname': 'XRP/USD.D', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'D': {'altname': 'SOLUSD', 'wsname': 'SOL/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }

    universe = build_universe(asset_pairs, exclude_pairs=[], target_size=30, cycle_id='t1')
    symbols = [p['symbol'] for p in universe['pairs']]
    assert symbols == ['BTCUSD', 'SOLUSD']


def test_exclude_pairs():
    asset_pairs = {
        'A': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': 'ETHUSD', 'wsname': 'ETH/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }

    universe = build_universe(asset_pairs, exclude_pairs=['ETHUSD'], target_size=30, cycle_id='t2')
    symbols = [p['symbol'] for p in universe['pairs']]
    assert symbols == ['BTCUSD']


def test_filters_out_digit_prefixed_and_non_usd_quote_symbols():
    asset_pairs = {
        'A': {'altname': '0GUSD', 'wsname': '0G/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': '2ZUSD', 'wsname': '2Z/ZUSD', 'status': 'online', 'quote': 'ZUSD', 'type': 'spot'},
        'C': {'altname': 'AAVEUSD', 'wsname': 'AAVE/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'D': {'altname': 'ADAUSD', 'wsname': 'ADA/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }
    out = build_universe(asset_pairs, exclude_pairs=[], target_size=30, cycle_id='u-1')
    symbols = [p['symbol'] for p in out['pairs']]
    assert symbols == ['AAVEUSD', 'ADAUSD']


def test_allowlist_does_not_override_digit_prefix_without_flag():
    asset_pairs = {
        'A': {'altname': '2ZUSD', 'wsname': '2Z/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }
    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='u-2',
        symbol_allowlist=['2ZUSD'],
        allow_digit_prefix=False,
    )
    assert out['pairs'] == []


def test_allowlist_overrides_quote_when_not_digit_prefixed():
    asset_pairs = {
        'A': {'altname': 'SOMEUSD', 'wsname': 'SOME/ZUSD', 'status': 'online', 'quote': 'ZUSD', 'type': 'spot'},
    }
    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='u-3',
        symbol_allowlist=['SOMEUSD'],
    )
    assert [p['symbol'] for p in out['pairs']] == ['SOMEUSD']


def test_denylist_removes_symbol():
    asset_pairs = {
        'A': {'altname': 'ADAUSD', 'wsname': 'ADA/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
        'B': {'altname': 'BTCUSD', 'wsname': 'BTC/USD', 'status': 'online', 'quote': 'USD', 'type': 'spot'},
    }
    out = build_universe(
        asset_pairs,
        exclude_pairs=[],
        target_size=30,
        cycle_id='u-4',
        symbol_denylist=['ADAUSD'],
    )
    assert [p['symbol'] for p in out['pairs']] == ['BTCUSD']
