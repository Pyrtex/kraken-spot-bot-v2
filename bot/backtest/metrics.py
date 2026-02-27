from __future__ import annotations


def _n8(value: float) -> float:
    return round(float(value), 8)


def compute_max_drawdown(equity_curve: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for equity in equity_curve:
        e = float(equity)
        if e > peak:
            peak = e
        if peak > 0:
            dd = (peak - e) / peak
            if dd > max_dd:
                max_dd = dd
    return _n8(max_dd)


def compute_profit_factor(trades: list[dict]) -> float:
    gross_win = sum(max(0.0, float(t.get("pnl", 0.0))) for t in trades)
    gross_loss = sum(abs(min(0.0, float(t.get("pnl", 0.0)))) for t in trades)
    if gross_loss == 0:
        return _n8(gross_win if gross_win > 0 else 0.0)
    return _n8(gross_win / gross_loss)


def compute_winrate(trades: list[dict]) -> float:
    if not trades:
        return 0.0
    wins = sum(1 for t in trades if float(t.get("pnl", 0.0)) > 0)
    return _n8(wins / len(trades))


def compute_expectancy(trades: list[dict]) -> float:
    if not trades:
        return 0.0
    return _n8(sum(float(t.get("pnl", 0.0)) for t in trades) / len(trades))
