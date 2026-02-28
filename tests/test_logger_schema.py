from bot.telemetry.logger import validate_log_schema


def test_logger_schema():
    event = {
        'event': 'TEST_EVENT',
        'timestamp': '2026-01-01T00:00:00+00:00',
        'level': 'INFO',
        'environment': 'dev',
        'module': 'tests',
        'cycle_id': '1-1',
        'snapshot_hash': None,
        'payload': {},
    }
    assert validate_log_schema(event)
