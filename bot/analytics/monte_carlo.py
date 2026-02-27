from __future__ import annotations

import random

from .edge_metrics import compute_max_drawdown


def _n8(value: float) -> float:
    return round(float(value), 8)


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = int((len(sorted_values) - 1) * pct)
    return _n8(sorted_values[idx])


def run_monte_carlo(trades: list[dict], initial_equity: float, simulations: int = 500, seed: int = 42) -> dict[str, float]:
    pnls = [float(item.get("pnl", 0.0)) for item in trades]
    final_equities: list[float] = []
    worst_drawdown = 0.0

    for sim in range(max(1, int(simulations))):
        rng = random.Random(int(seed) + sim)
        sample = list(pnls)
        rng.shuffle(sample)
        curve = [float(initial_equity)]
        for pnl in sample:
            curve.append(curve[-1] + pnl)
        final_eq = curve[-1]
        final_equities.append(final_eq)
        dd = compute_max_drawdown(curve)
        if dd > worst_drawdown:
            worst_drawdown = dd

    ranked = sorted(_n8(v) for v in final_equities)
    mean_final = _n8(sum(ranked) / len(ranked)) if ranked else 0.0
    return {
        "mean_final_equity": mean_final,
        "worst_case_drawdown": _n8(worst_drawdown),
        "percentile_5": _percentile(ranked, 0.05),
        "percentile_95": _percentile(ranked, 0.95),
    }
