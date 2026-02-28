from __future__ import annotations


def _n8(value: float) -> float:
    return round(float(value), 8)


def compute_max_drawdown(equity_curve: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for equity in equity_curve:
        eq = float(equity)
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = (peak - eq) / peak
            if dd > max_dd:
                max_dd = dd
    return _n8(max_dd)


def compute_profit_factor(trades: list[dict]) -> float:
    gross_profit = sum(max(0.0, float(item.get("pnl", 0.0))) for item in trades)
    gross_loss = sum(abs(min(0.0, float(item.get("pnl", 0.0)))) for item in trades)
    if gross_loss == 0:
        return _n8(gross_profit if gross_profit > 0 else 0.0)
    return _n8(gross_profit / gross_loss)


def compute_winrate(trades: list[dict]) -> float:
    if not trades:
        return 0.0
    wins = sum(1 for item in trades if float(item.get("pnl", 0.0)) > 0)
    return _n8(wins / len(trades))


def compute_expectancy(trades: list[dict]) -> float:
    if not trades:
        return 0.0
    avg = sum(float(item.get("pnl", 0.0)) for item in trades) / len(trades)
    return _n8(avg)
