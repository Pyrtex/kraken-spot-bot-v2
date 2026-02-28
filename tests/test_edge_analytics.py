from __future__ import annotations

import json
from pathlib import Path

from bot.analytics.edge_metrics import compute_expectancy, compute_profit_factor
from bot.analytics.export import export_equity_csv, export_summary_json, export_trades_csv
from bot.analytics.monte_carlo import run_monte_carlo
from bot.analytics.regime_breakdown import compute_regime_breakdown
from bot.analytics.stress_test import run_stress_test
from bot.analytics.walk_forward import run_walk_forward
from bot.backtest.engine import BacktestRunner
from bot.config import BotConfig
from bot.telemetry.logger import compute_snapshot_hash


def _sample_trades() -> list[dict]:
    return [
        {"timestamp_index": 2, "pnl": 10.0, "fees": 1.0, "entry_price": 100.0, "exit_price": 110.0, "size": 1.0, "cluster": "TREND"},
        {"timestamp_index": 1, "pnl": -5.0, "fees": 1.0, "entry_price": 100.0, "exit_price": 95.0, "size": 1.0, "cluster": "RANGE"},
        {"timestamp_index": 3, "pnl": 15.0, "fees": 1.0, "entry_price": 100.0, "exit_price": 115.0, "size": 1.0, "cluster": "TREND"},
    ]


def _write_env_and_csv(tmp_path: Path, csv_text: str) -> tuple[Path, str | None]:
    env = Path(".env")
    backup = env.read_text() if env.exists() else None
    dataset = tmp_path / "edge_bt.csv"
    dataset.write_text(csv_text)
    env.write_text(
        "\n".join(
            [
                "STRICT_CONFIG=true",
                "BACKTEST_ENABLE=true",
                f"BACKTEST_DATA_PATH={dataset}",
                "BACKTEST_INITIAL_EQUITY=1000.0",
                "BOT_MAX_CYCLES=1",
                "MTF_TIMEFRAMES=999999",
                "DRY_RUN=true",
                "KRAKEN_LIVE_ENABLE=false",
            ]
        )
        + "\n"
    )
    return env, backup


def _restore_env(env: Path, backup: str | None) -> None:
    if backup is None:
        env.unlink(missing_ok=True)
    else:
        env.write_text(backup)


def test_expectancy_known_sequence():
    assert compute_expectancy(_sample_trades()) == 6.66666667


def test_profit_factor_known_sequence():
    assert compute_profit_factor(_sample_trades()) == 5.0


def test_regime_breakdown_counts():
    result = compute_regime_breakdown(_sample_trades())
    assert result["TREND"]["trades"] == 2
    assert result["RANGE"]["trades"] == 1
    assert result["BREAKOUT"]["trades"] == 0
    assert result["CHAOP"]["trades"] == 0


def test_monte_carlo_deterministic():
    a = run_monte_carlo(_sample_trades(), initial_equity=1000.0, simulations=100, seed=42)
    b = run_monte_carlo(_sample_trades(), initial_equity=1000.0, simulations=100, seed=42)
    assert a == b


def test_walk_forward_windowing():
    trades = [{"pnl": float(i)} for i in [1, -1, 2, -2, 3, -3, 4, -4]]
    result = run_walk_forward(trades, window_size=2, step_size=2)
    assert len(result["windows"]) == 3
    assert "avg_degradation" in result


def test_stress_test_fee_multiplier():
    base = _sample_trades()
    stressed = run_stress_test(base, fee_multiplier=2.0, slippage_multiplier=1.0)
    assert stressed["expectancy"] <= compute_expectancy(base)


def test_export_sorted_output(tmp_path: Path):
    trades_path = tmp_path / "trades.csv"
    equity_path = tmp_path / "equity.csv"
    summary_path = tmp_path / "summary.json"
    export_trades_csv(str(trades_path), _sample_trades())
    export_equity_csv(str(equity_path), [1000.0, 1001.0])
    export_summary_json(str(summary_path), {"b": 1, "a": 2})

    trades_lines = trades_path.read_text().splitlines()
    assert trades_lines[1].split(",")[0] == "RANGE"
    assert equity_path.read_text().splitlines()[1].startswith("0,")
    assert json.loads(summary_path.read_text()) == {"a": 2, "b": 1}


def test_analytics_deterministic_twice(tmp_path: Path):
    env, backup = _write_env_and_csv(
        tmp_path,
        "timestamp,open,high,low,close\n1,100,101,99,100\n2,100,103,99,102\n3,102,103,100,101\n4,101,101,100,101\n",
    )
    try:
        cfg = BotConfig.load()
        first = BacktestRunner(cfg).run(include_analytics=True)
        second = BacktestRunner(cfg).run(include_analytics=True)
    finally:
        _restore_env(env, backup)

    h1 = compute_snapshot_hash(first.analytics)
    h2 = compute_snapshot_hash(second.analytics)
    assert h1 == h2
