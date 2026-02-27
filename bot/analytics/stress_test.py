from __future__ import annotations

from .edge_metrics import compute_expectancy, compute_profit_factor, compute_winrate


def _n8(value: float) -> float:
    return round(float(value), 8)


def run_stress_test(trades: list[dict], fee_multiplier: float = 1.0, slippage_multiplier: float = 1.0) -> dict:
    fm = max(0.0, float(fee_multiplier))
    sm = max(0.0, float(slippage_multiplier))
    adjusted: list[dict] = []

    for trade in trades:
        item = dict(trade)
        pnl = float(item.get("pnl", 0.0))
        fees = abs(float(item.get("fees", item.get("fee", 0.0))))
        size = abs(float(item.get("size", 0.0)))
        entry = float(item.get("entry_price", 0.0))
        exit_price = float(item.get("exit_price", 0.0))

        extra_fee = fees * max(0.0, fm - 1.0)
        slippage_cost = abs(exit_price - entry) * size * max(0.0, sm - 1.0)
        item["pnl"] = _n8(pnl - extra_fee - slippage_cost)
        adjusted.append(item)

    return {
        "fee_multiplier": _n8(fm),
        "slippage_multiplier": _n8(sm),
        "trades": len(adjusted),
        "profit_factor": compute_profit_factor(adjusted),
        "expectancy": compute_expectancy(adjusted),
        "winrate": compute_winrate(adjusted),
    }
