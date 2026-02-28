from __future__ import annotations

import argparse
import json

from ..config import BotConfig, ConfigValidationError
from .engine import BacktestRunner


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run deterministic backtest")
    parser.add_argument("--analytics", action="store_true", help="include extended analytics output")
    args = parser.parse_args(argv)

    try:
        config = BotConfig.load()
    except ConfigValidationError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1

    if not bool(config.get("BACKTEST_ENABLE", False)):
        print(json.dumps({"error": "BACKTEST_ENABLE must be true"}))
        return 1

    result = BacktestRunner(config).run(include_analytics=bool(args.analytics))
    summary = {
        "trades_count": len(result.trades),
        "final_equity": result.equity_curve[-1] if result.equity_curve else 0.0,
        "max_dd": result.max_drawdown,
        "pf": result.profit_factor,
        "winrate": result.winrate,
        "expectancy": result.expectancy,
    }
    if args.analytics:
        summary["analytics"] = result.analytics
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
