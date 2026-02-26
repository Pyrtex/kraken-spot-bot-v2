import json

from bot.telemetry.logging import validate_log_payload_shape


def test_log_schema_shape_for_main_events(monkeypatch, capsys):
    monkeypatch.setenv("STRATEGY_PRESET", "AUTO")

    from bot.main import main

    code = main()
    out = capsys.readouterr().out.strip().splitlines()

    assert code == 0
    events = [json.loads(line) for line in out]
    assert any(item["event"] == "ENV_BOOTSTRAP" for item in events)
    assert any(item["event"] == "CONFIG_FINAL" for item in events)
    assert any(item["event"] == "CONTROL_FINAL" for item in events)
    for event in events:
        assert validate_log_payload_shape(event)
