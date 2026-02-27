from bot.telemetry.logger import compute_snapshot_hash
from bot.universe.rotation_engine import build_rotation, rotation_snapshot


def _universe():
    return [
        {'symbol': 'ADAUSD', 'cluster': 'smart_contract'},
        {'symbol': 'BTCUSD', 'cluster': 'store_of_value'},
        {'symbol': 'ETHUSD', 'cluster': 'smart_contract'},
        {'symbol': 'LINKUSD', 'cluster': 'oracle'},
        {'symbol': 'SOLUSD', 'cluster': 'smart_contract'},
        {'symbol': 'XRPUSD', 'cluster': 'payments'},
    ]


def test_core_always_present():
    result = build_rotation(_universe(), core_pairs=['BTCUSD', 'ETHUSD'], dynamic_rotation_size=2, dynamic_min=0, cluster_enabled=False, cluster_max_per_cluster=2, cluster_strict_mode=False, cycle_id='r1')
    assert 'BTCUSD' in result['core'] and 'ETHUSD' in result['core']


def test_no_duplicate_pairs():
    result = build_rotation(_universe(), core_pairs=['BTCUSD', 'BTCUSD'], dynamic_rotation_size=3, dynamic_min=0, cluster_enabled=False, cluster_max_per_cluster=2, cluster_strict_mode=False, cycle_id='r2')
    assert len(result['active_pairs']) == len(set(result['active_pairs']))


def test_dynamic_respects_size():
    result = build_rotation(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=2, dynamic_min=0, cluster_enabled=False, cluster_max_per_cluster=2, cluster_strict_mode=False, cycle_id='r3')
    assert len(result['dynamic']) == 2


def test_cluster_limit_enforced():
    result = build_rotation(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=4, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=1, cluster_strict_mode=True, cycle_id='r4')
    sc = [s for s in result['active_pairs'] if s in {'ETHUSD', 'SOLUSD', 'ADAUSD'}]
    assert len(sc) <= 1


def test_cluster_overflow_when_non_strict():
    universe = [
        {'symbol': 'ADAUSD', 'cluster': 'smart_contract'},
        {'symbol': 'ETHUSD', 'cluster': 'smart_contract'},
        {'symbol': 'SOLUSD', 'cluster': 'smart_contract'},
    ]
    result = build_rotation(universe, core_pairs=[], dynamic_rotation_size=2, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=1, cluster_strict_mode=False, cycle_id='r5')
    assert len(result['dynamic']) == 2


def test_deterministic_output():
    a = build_rotation(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=3, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=2, cluster_strict_mode=True, cycle_id='r6')
    b = build_rotation(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=3, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=2, cluster_strict_mode=True, cycle_id='r7')
    assert a == b


def test_snapshot_stability():
    result = build_rotation(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=3, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=2, cluster_strict_mode=False, cycle_id='r8')
    snap1 = rotation_snapshot(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=3, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=2, cluster_strict_mode=False, result=result)
    snap2 = rotation_snapshot(_universe(), core_pairs=['BTCUSD'], dynamic_rotation_size=3, dynamic_min=0, cluster_enabled=True, cluster_max_per_cluster=2, cluster_strict_mode=False, result=result)
    assert compute_snapshot_hash(snap1) == compute_snapshot_hash(snap2)
