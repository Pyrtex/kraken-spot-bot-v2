import json
import re

from bot.telemetry.logger import compute_snapshot_hash, log_event, new_cycle_id


def test_cycle_id_uniqueness():
    a = new_cycle_id()
    b = new_cycle_id()
    assert a != b
    assert re.match(r'^\d{13}-\d+$', a)
    assert re.match(r'^\d{13}-\d+$', b)


def test_snapshot_hash_stability():
    x = {'a': 1, 'b': [2, 3]}
    y = {'b': [2, 3], 'a': 1}
    assert compute_snapshot_hash(x) == compute_snapshot_hash(y)


def test_log_level_filtering(monkeypatch, capsys):
    monkeypatch.setenv('BOT_LOG_LEVEL', 'ERROR')

    log_event('WONT_EMIT', level='INFO', module='test', value=1)
    log_event('WILL_EMIT', level='ERROR', module='test', value=2)

    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1
    payload = json.loads(out[0])
    assert payload['event'] == 'WILL_EMIT'
