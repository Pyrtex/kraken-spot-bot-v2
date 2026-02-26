import json

from bot.main import main


def test_config_final_logs_normalized_preset(monkeypatch, capsys):
    monkeypatch.setenv("STRATEGY_PRESET", "scalping")

    code = main()
    out = capsys.readouterr().out.strip().splitlines()

    assert code == 0
    config_lines = [json.loads(line) for line in out if json.loads(line)["event"] == "CONFIG_FINAL"]
    assert config_lines
    assert config_lines[0]["payload"]["strategy_preset"] == "SCALPING"
    assert config_lines[0]["payload"]["legacy_preset_detected"] is False


def test_invalid_preset_logs_config_error(monkeypatch, capsys):
    monkeypatch.setenv("STRATEGY_PRESET", "SAFE")

    code = main()
    out = capsys.readouterr().out.strip().splitlines()

    assert code == 1
    events = [json.loads(line) for line in out]
    assert events[-1]["event"] == "CONFIG_ERROR"
