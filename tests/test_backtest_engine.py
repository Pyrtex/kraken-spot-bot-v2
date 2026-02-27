from __future__ import annotations

import ast
from pathlib import Path

from bot.backtest.engine import BacktestRunner
from bot.backtest.metrics import compute_expectancy, compute_max_drawdown, compute_profit_factor, compute_winrate
from bot.config import BotConfig


def _write_env_and_csv(tmp_path: Path, closes: list[float], *, backtest_enable: bool = True) -> tuple[Path, Path, str | None, str | None]:
    env_path = Path('.env')
    overrides_path = Path('data/overrides.json')
    env_backup = env_path.read_text() if env_path.exists() else None
    overrides_backup = overrides_path.read_text() if overrides_path.exists() else None

    csv_path = tmp_path / 'prices.csv'
    rows = ['timestamp,open,high,low,close']
    for idx, close in enumerate(closes):
        rows.append(f"{idx},{close},{close},{close},{close}")
    csv_path.write_text('\n'.join(rows) + '\n')

    env_lines = [
        f"BACKTEST_ENABLE={'true' if backtest_enable else 'false'}",
        f"BACKTEST_DATA_PATH={csv_path}",
        'BACKTEST_INITIAL_EQUITY=1000',
        'BACKTEST_START_INDEX=0',
        'BACKTEST_END_INDEX=',
        'BOT_MAX_CYCLES=1',
        'STRICT_CONFIG=true',
        'DRY_RUN=true',
        'BROKER_MODE=DRY_RUN',
        'CORE_PAIRS=BTCUSD',
        'MTF_TIMEFRAMES=60',
        'PRIMARY_TIMEFRAME=60',
        'MIN_NOTIONAL_USD=10',
        'CAPITAL_MIN_NOTIONAL_USD=10',
        'PERSISTENCE_ENABLE=false',
    ]
    env_path.write_text('\n'.join(env_lines) + '\n')
    overrides_path.unlink(missing_ok=True)
    return env_path, overrides_path, env_backup, overrides_backup


def _restore(env_path: Path, overrides_path: Path, env_backup: str | None, overrides_backup: str | None) -> None:
    if env_backup is None:
        env_path.unlink(missing_ok=True)
    else:
        env_path.write_text(env_backup)
    if overrides_backup is None:
        overrides_path.unlink(missing_ok=True)
    else:
        overrides_path.write_text(overrides_backup)


def test_backtest_runs_minimal_dataset(tmp_path: Path):
    env_path, overrides_path, env_backup, overrides_backup = _write_env_and_csv(tmp_path, [100.0, 101.0, 102.0])
    try:
        cfg = BotConfig.load()
        result = BacktestRunner(cfg).run()
        assert len(result.equity_curve) > 0
        assert isinstance(result.metrics, dict)
    finally:
        _restore(env_path, overrides_path, env_backup, overrides_backup)


def test_equity_curve_monotonic_when_no_trades(tmp_path: Path):
    env_path, overrides_path, env_backup, overrides_backup = _write_env_and_csv(tmp_path, [100.0, 100.0, 100.0, 100.0])
    try:
        cfg = BotConfig.load()
        result = BacktestRunner(cfg).run()
        assert len(result.trades) == 0
        assert result.equity_curve == sorted(result.equity_curve)
    finally:
        _restore(env_path, overrides_path, env_backup, overrides_backup)


def test_trade_recording_on_close(tmp_path: Path):
    env_path, overrides_path, env_backup, overrides_backup = _write_env_and_csv(tmp_path, [100.0, 101.0])
    try:
        cfg = BotConfig.load()
        runner = BacktestRunner(cfg)

        class _E:
            def __init__(self, payload):
                self.payload = payload

        runner._capture_execution(_E({"ok": True, "pair": "BTCUSD", "direction": "LONG", "executed_size": 1.0, "fill_price": 100.0}))
        runner._capture_execution(_E({"ok": True, "pair": "BTCUSD", "direction": "SHORT", "executed_size": 1.0, "fill_price": 105.0}))
        assert len(runner._trades) == 1
        assert runner._trades[0]["entry_price"] == 100.0
        assert runner._trades[0]["exit_price"] == 105.0
    finally:
        _restore(env_path, overrides_path, env_backup, overrides_backup)


def test_metrics_calculation_known_sequence():
    curve = [100.0, 110.0, 105.0, 120.0, 90.0]
    trades = [{"pnl": 10.0}, {"pnl": -5.0}, {"pnl": 5.0}]
    assert compute_max_drawdown(curve) == 0.25
    assert compute_profit_factor(trades) == 3.0
    assert compute_winrate(trades) == 0.66666667
    assert compute_expectancy(trades) == 3.33333333


def test_replay_is_deterministic_twice(tmp_path: Path):
    env_path, overrides_path, env_backup, overrides_backup = _write_env_and_csv(tmp_path, [100.0, 101.0, 102.0, 101.0])
    try:
        cfg = BotConfig.load()
        first = BacktestRunner(cfg).run()
        second = BacktestRunner(cfg).run()
        assert first.equity_curve == second.equity_curve
        assert first.trades == second.trades
        assert first.metrics == second.metrics
    finally:
        _restore(env_path, overrides_path, env_backup, overrides_backup)


def test_no_time_usage_in_backtest_modules():
    for path in [Path('bot/backtest/data_feed.py'), Path('bot/backtest/engine.py'), Path('bot/backtest/metrics.py'), Path('bot/backtest/run.py')]:
        module = ast.parse(path.read_text())
        for node in ast.walk(module):
            if isinstance(node, ast.Name):
                assert node.id not in {'time', 'random'}
