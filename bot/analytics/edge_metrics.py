from __future__ import annotations

import math


def _n8(value: float) -> float:
    return round(float(value), 8)


def _pnls(trades: list[dict]) -> list[float]:
    return [_n8(float(item.get("pnl", 0.0))) for item in trades]


def compute_winrate(trades: list[dict]) -> float:
    if not trades:
        return 0.0
    wins = sum(1 for pnl in _pnls(trades) if pnl > 0)
    return _n8(wins / len(trades))


def compute_avg_win_loss(trades: list[dict]) -> dict[str, float]:
    pnls = _pnls(trades)
    wins = [p for p in pnls if p > 0]
    losses = [abs(p) for p in pnls if p < 0]
    avg_win = _n8(sum(wins) / len(wins)) if wins else 0.0
    avg_loss = _n8(sum(losses) / len(losses)) if losses else 0.0
    return {"avg_win": avg_win, "avg_loss": avg_loss}


def compute_expectancy(trades: list[dict]) -> float:
    pnls = _pnls(trades)
    if not pnls:
        return 0.0
    wins = [p for p in pnls if p > 0]
    losses = [abs(p) for p in pnls if p < 0]
    winrate = (len(wins) / len(pnls)) if pnls else 0.0
    avg_win = (sum(wins) / len(wins)) if wins else 0.0
    avg_loss = (sum(losses) / len(losses)) if losses else 0.0
    expectancy = (winrate * avg_win) - ((1.0 - winrate) * avg_loss)
    return _n8(expectancy)


def compute_profit_factor(trades: list[dict]) -> float:
    pnls = _pnls(trades)
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))
    if gross_loss == 0:
        return _n8(gross_profit if gross_profit > 0 else 0.0)
    return _n8(gross_profit / gross_loss)


def compute_max_drawdown(equity_curve: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for value in equity_curve:
        equity = float(value)
        if equity > peak:
            peak = equity
        if peak > 0:
            drawdown = (peak - equity) / peak
            if drawdown > max_dd:
                max_dd = drawdown
    return _n8(max_dd)


def compute_sharpe_like_ratio(equity_curve: list[float]) -> float:
    if len(equity_curve) < 2:
        return 0.0
    returns = [float(equity_curve[idx]) - float(equity_curve[idx - 1]) for idx in range(1, len(equity_curve))]
    if not returns:
        return 0.0
    mean_r = sum(returns) / len(returns)
    variance = sum((r - mean_r) ** 2 for r in returns) / len(returns)
    std_r = math.sqrt(variance)
    if std_r == 0:
        return 0.0
    return _n8(mean_r / std_r)


def compute_trade_frequency(trades: list[dict], bars_count: int) -> float:
    if bars_count <= 0:
        return 0.0
    return _n8(len(trades) / float(bars_count))
