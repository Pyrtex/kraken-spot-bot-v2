import json
from pathlib import Path

from bot.main import main
from bot.telemetry.logger import validate_log_schema


def test_config_final_logs_normalized_preset(capsys):
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text('STRATEGY_PRESET=scalping\nBOT_MAX_CYCLES=1\nMTF_TIMEFRAMES=999999\n')

    try:
        code = main()
        out = capsys.readouterr().out.strip().splitlines()
    finally:
        if backup is None:
            env_path.unlink(missing_ok=True)
        else:
            env_path.write_text(backup)

    assert code == 0
    events = [json.loads(line) for line in out]
    config_final = [item for item in events if item['event'] == 'CONFIG_FINAL'][0]
    assert config_final['payload']['effective_config']['STRATEGY_PRESET'] == 'SCALPING'
    assert config_final['payload']['effective_config']['MTF_TIMEFRAMES'] == [999999]
    assert isinstance(config_final['payload']['effective_config']['KRAKEN_MAX_RPS'], int)
    assert isinstance(config_final['payload']['effective_config']['MIN_NOTIONAL_USD'], float)


def test_log_schema_shape_for_main_events(capsys):
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text('STRATEGY_PRESET=AUTO\nBOT_MAX_CYCLES=1\nMTF_TIMEFRAMES=999999\n')

    try:
        code = main()
        out = capsys.readouterr().out.strip().splitlines()
    finally:
        if backup is None:
            env_path.unlink(missing_ok=True)
        else:
            env_path.write_text(backup)

    assert code == 0
    events = [json.loads(line) for line in out]
    assert any(item['event'] == 'ENV_BOOTSTRAP' for item in events)
    assert any(item['event'] == 'CONFIG_FINAL' for item in events)
    assert any(item['event'] == 'CONTROL_INPUTS' for item in events)
    assert any(item['event'] == 'CONTROL_FINAL' for item in events)
    assert any(item['event'] == 'EVENT_DISPATCHED' for item in events)

    cycle_ids = {event['cycle_id'] for event in events}
    assert len(cycle_ids) >= 1

    required_hash_events = {'ENV_BOOTSTRAP', 'CONFIG_FINAL', 'CONTROL_INPUTS', 'CONTROL_FINAL', 'MTF_CYCLE_START', 'MTF_DUE', 'EVENT_ENQUEUED', 'EVENT_DISPATCHED'}
    for event in events:
        assert validate_log_schema(event)
        if event['event'] in required_hash_events:
            assert event['snapshot_hash'] is not None

from bot.telemetry.logging import build_bootstrap_event, to_json_line, validate_log_payload_shape


def test_log_schema_shape_for_bootstrap_event():
    event = build_bootstrap_event("dev", payload={"exchange": "kraken"})
    serialized = to_json_line(event)
    payload = json.loads(serialized)

    assert validate_log_payload_shape(payload)
    assert payload["event"] == "ENV_BOOTSTRAP"
    assert isinstance(payload["payload"], dict)
