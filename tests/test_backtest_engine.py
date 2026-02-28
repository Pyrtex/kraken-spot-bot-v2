from __future__ import annotations

from pathlib import Path

from bot.backtest.engine import BacktestRunner
from bot.backtest.metrics import compute_expectancy, compute_max_drawdown, compute_profit_factor, compute_winrate
from bot.config import BotConfig
from bot.telemetry.logger import compute_snapshot_hash


def _write_env_and_csv(tmp_path: Path, csv_text: str, extra_env: str = "") -> tuple[Path, str, str | None]:
    repo = Path.cwd()
    env_path = repo / ".env"
    backup = env_path.read_text() if env_path.exists() else None
    data_path = tmp_path / "bt.csv"
    data_path.write_text(csv_text)
    env_path.write_text(
        "\n".join(
            [
                "STRICT_CONFIG=true",
                "BACKTEST_ENABLE=true",
                f"BACKTEST_DATA_PATH={data_path}",
                "BACKTEST_INITIAL_EQUITY=1000.0",
                "BOT_MAX_CYCLES=1",
                "MTF_TIMEFRAMES=999999",
                "DRY_RUN=true",
                "KRAKEN_LIVE_ENABLE=false",
                extra_env.strip(),
            ]
        ).strip()
        + "\n"
    )
    return env_path, backup, str(data_path)


def _restore_env(env_path: Path, backup: str | None) -> None:
    if backup is None:
        env_path.unlink(missing_ok=True)
    else:
        env_path.write_text(backup)


def test_backtest_runs_minimal_dataset(tmp_path: Path):
    env_path, backup, _ = _write_env_and_csv(
        tmp_path,
        "timestamp,open,high,low,close\n1,100,101,99,100\n2,100,102,99,101\n",
    )
    try:
        result = BacktestRunner(BotConfig.load()).run()
    finally:
        _restore_env(env_path, backup)

    assert isinstance(result.equity_curve, list)
    assert result.metrics["result_hash"]


def test_equity_curve_monotonic_when_no_trades(tmp_path: Path):
    env_path, backup, _ = _write_env_and_csv(
        tmp_path,
        "timestamp,open,high,low,close\n1,100,100,100,100\n2,100,100,100,100\n3,100,100,100,100\n",
    )
    try:
        result = BacktestRunner(BotConfig.load()).run()
    finally:
        _restore_env(env_path, backup)

    assert result.trades == []
    assert result.equity_curve == sorted(result.equity_curve)


def test_trade_recording_on_close(tmp_path: Path):
    env_path, backup, _ = _write_env_and_csv(
        tmp_path,
        "timestamp,open,high,low,close\n1,100,101,99,100\n2,100,102,99,101\n3,101,101,99,99\n",
    )
    try:
        result = BacktestRunner(BotConfig.load()).run()
    finally:
        _restore_env(env_path, backup)

    assert len(result.trades) >= 1
    assert {"entry_price", "exit_price", "size", "pnl", "fees", "corr_id"}.issubset(result.trades[0])


def test_metrics_calculation_known_sequence():
    equity = [100.0, 120.0, 90.0, 150.0]
    trades = [{"pnl": 10.0}, {"pnl": -5.0}, {"pnl": 15.0}]
    assert compute_max_drawdown(equity) == 0.25
    assert compute_profit_factor(trades) == 5.0
    assert compute_winrate(trades) == 0.66666667
    assert compute_expectancy(trades) == 6.66666667


def test_replay_is_deterministic_twice(tmp_path: Path):
    env_path, backup, _ = _write_env_and_csv(
        tmp_path,
        "timestamp,open,high,low,close\n1,100,101,99,100\n2,100,103,99,102\n3,102,103,100,101\n4,101,101,100,101\n",
    )
    try:
        cfg = BotConfig.load()
        first = BacktestRunner(cfg).run()
        second = BacktestRunner(cfg).run()
    finally:
        _restore_env(env_path, backup)

    h1 = compute_snapshot_hash({"eq": first.equity_curve, "trades": first.trades, "metrics": first.metrics})
    h2 = compute_snapshot_hash({"eq": second.equity_curve, "trades": second.trades, "metrics": second.metrics})
    assert h1 == h2


def test_no_time_usage_in_backtest_modules():
    files = [
        Path("bot/backtest/data_feed.py"),
        Path("bot/backtest/engine.py"),
        Path("bot/backtest/metrics.py"),
        Path("bot/backtest/run.py"),
    ]
    for path in files:
        src = path.read_text()
        assert "time(" not in src
        assert "random" not in src
