from __future__ import annotations

import json
from pathlib import Path

from bot.main import main


def _write_env(lines: list[str]) -> tuple[Path, str | None]:
    env_path = Path('.env')
    backup = env_path.read_text() if env_path.exists() else None
    env_path.write_text("\n".join(lines) + "\n")
    return env_path, backup


def _restore_env(env_path: Path, backup: str | None) -> None:
    if backup is None:
        env_path.unlink(missing_ok=True)
    else:
        env_path.write_text(backup)


def test_preflight_fail_no_creds_live_strict_exits(monkeypatch, capsys):
    from bot import main as main_mod

    monkeypatch.setattr(main_mod.KrakenClient, "get_asset_pairs", lambda self, cycle_id=None: {}, raising=True)

    env_path, backup = _write_env([
        "STRICT_CONFIG=false",
        "TRADING_MODE=LIVE_STRICT",
        "BOT_MAX_CYCLES=1",
        "MTF_TIMEFRAMES=999999",
    ])
    try:
        code = main()
        out = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines() if line.strip()]
    finally:
        _restore_env(env_path, backup)

    assert code != 0
    pref = [r for r in out if r["event"] == "CAPITAL_PREFLIGHT"][-1]
    assert pref["payload"]["preflight_status"] == "FAIL"
    assert "NO_API_CREDS" in pref["payload"]["fail_reasons"]


def test_preflight_fail_cash_key_missing_live_strict_exits(monkeypatch):
    from bot import main as main_mod

    monkeypatch.setattr(main_mod.KrakenClient, "get_asset_pairs", lambda self, cycle_id=None: {}, raising=True)
    monkeypatch.setattr(main_mod.BrokerEngine, "get_auth_state", lambda self, cycle_id: {"api_key_present": True, "api_secret_present": True, "auth_ok": True, "last_auth_error": None}, raising=True)
    monkeypatch.setattr(main_mod.BrokerEngine, "get_balances", lambda self, cycle_id: {}, raising=True)

    env_path, backup = _write_env([
        "STRICT_CONFIG=false",
        "TRADING_MODE=LIVE_STRICT",
        "KRAKEN_API_KEY=x",
        "KRAKEN_API_SECRET=y",
        "BOT_MAX_CYCLES=1",
        "MTF_TIMEFRAMES=999999",
    ])
    try:
        code = main()
    finally:
        _restore_env(env_path, backup)

    assert code != 0


def test_preflight_fail_zero_cash_live_strict_exits(monkeypatch):
    from bot import main as main_mod

    monkeypatch.setattr(main_mod.KrakenClient, "get_asset_pairs", lambda self, cycle_id=None: {"BTCUSD": {"altname": "BTCUSD", "wsname": "BTC/USD", "status": "online", "quote": "USD", "type": "spot"}}, raising=True)
    monkeypatch.setattr(main_mod.BrokerEngine, "get_auth_state", lambda self, cycle_id: {"api_key_present": True, "api_secret_present": True, "auth_ok": True, "last_auth_error": None}, raising=True)
    monkeypatch.setattr(main_mod.BrokerEngine, "get_balances", lambda self, cycle_id: {"ZUSD": 0.0}, raising=True)

    env_path, backup = _write_env([
        "STRICT_CONFIG=false",
        "TRADING_MODE=LIVE_STRICT",
        "KRAKEN_API_KEY=x",
        "KRAKEN_API_SECRET=y",
        "CORE_PAIRS=BTCUSD",
        "BOT_MAX_CYCLES=1",
        "MTF_TIMEFRAMES=999999",
    ])
    try:
        code = main()
    finally:
        _restore_env(env_path, backup)

    assert code != 0


def test_live_non_strict_does_not_exit_but_halts(monkeypatch, capsys):
    from bot import main as main_mod

    monkeypatch.setattr(main_mod.KrakenClient, "get_asset_pairs", lambda self, cycle_id=None: {"BTCUSD": {"altname": "BTCUSD", "wsname": "BTC/USD", "status": "online", "quote": "USD", "type": "spot"}}, raising=True)
    monkeypatch.setattr(main_mod.BrokerEngine, "get_auth_state", lambda self, cycle_id: {"api_key_present": True, "api_secret_present": True, "auth_ok": True, "last_auth_error": None}, raising=True)
    monkeypatch.setattr(main_mod.BrokerEngine, "get_balances", lambda self, cycle_id: {"ZUSD": 0.0}, raising=True)

    env_path, backup = _write_env([
        "STRICT_CONFIG=false",
        "TRADING_MODE=LIVE",
        "KRAKEN_API_KEY=x",
        "KRAKEN_API_SECRET=y",
        "CORE_PAIRS=BTCUSD",
        "BOT_MAX_CYCLES=1",
        "MTF_TIMEFRAMES=999999",
    ])
    try:
        code = main()
        out = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines() if line.strip()]
    finally:
        _restore_env(env_path, backup)

    assert code == 0
    pre = [r for r in out if r["event"] == "PREFLIGHT_FAILED"]
    assert pre


def test_mode_effective_emitted(monkeypatch, capsys):
    from bot import main as main_mod

    monkeypatch.setattr(main_mod.KrakenClient, "get_asset_pairs", lambda self, cycle_id=None: {}, raising=True)

    env_path, backup = _write_env([
        "STRICT_CONFIG=false",
        "TRADING_MODE=LIVE_STRICT",
        "BOT_MAX_CYCLES=1",
        "MTF_TIMEFRAMES=999999",
    ])
    try:
        _ = main()
        out = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines() if line.strip()]
    finally:
        _restore_env(env_path, backup)

    mode = [r for r in out if r["event"] == "MODE_EFFECTIVE"][-1]
    assert mode["payload"]["trading_mode"] == "LIVE_STRICT"
    assert mode["payload"]["strict"] is True
    assert mode["payload"]["forced_overlay_applied"]
