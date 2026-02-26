import json
from pathlib import Path

from bot.main import main


def test_redaction_in_config_final(monkeypatch, capsys):
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text('BOT_ENV=test\nSTRATEGY_PRESET=AUTO\nAPI_SECRET=do_not_log\nSTRICT_CONFIG=false\n')

    try:
        code = main()
        out = capsys.readouterr().out.strip().splitlines()
    finally:
        if backup is None:
            env_path.unlink(missing_ok=True)
        else:
            env_path.write_text(backup)

    assert code == 0
    config_final = [json.loads(line) for line in out if json.loads(line)['event'] == 'CONFIG_FINAL'][0]
    effective = config_final['payload']['effective_config']
    assert effective['STRATEGY_PRESET'] == 'AUTO'
    assert effective['DRY_RUN'] is True
    assert 'API_SECRET' not in effective
