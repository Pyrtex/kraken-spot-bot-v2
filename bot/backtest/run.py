from __future__ import annotations

import json

from ..config import BotConfig, ConfigValidationError
from .engine import BacktestRunner


def main() -> int:
    try:
        config = BotConfig.load()
    except ConfigValidationError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1

    if not bool(config.get("BACKTEST_ENABLE", False)):
        print(json.dumps({"error": "BACKTEST_ENABLE must be true"}))
        return 1

    result = BacktestRunner(config).run()
    summary = {
        "trades_count": len(result.trades),
        "final_equity": result.equity_curve[-1] if result.equity_curve else round(float(config.get("BACKTEST_INITIAL_EQUITY", 1000.0)), 8),
        "max_dd": result.max_drawdown,
        "pf": result.profit_factor,
        "winrate": result.winrate,
        "expectancy": result.expectancy,
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
