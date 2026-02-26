import json
from pathlib import Path

from bot.main import main
from bot.telemetry.logging import validate_log_payload_shape


def test_config_final_logs_normalized_preset(capsys):
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text('STRATEGY_PRESET=scalping\n')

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


def test_log_schema_shape_for_main_events(capsys):
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text('STRATEGY_PRESET=AUTO\n')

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

    control_inputs = next(item for item in events if item['event'] == 'CONTROL_INPUTS')
    assert control_inputs['payload']['strategy_preset'] == 'AUTO'
    assert control_inputs['payload']['manual_override'] is None
    assert control_inputs['payload']['emergency_halt'] is False

    control_final = next(item for item in events if item['event'] == 'CONTROL_FINAL')
    assert control_final['payload']['effective_state'] == 'RUNNING_AUTO'
    assert control_final['payload']['effective_preset'] == 'AUTO'
    assert control_final['payload']['source'] == 'BASE'

    for event in events:
        assert validate_log_payload_shape(event)
