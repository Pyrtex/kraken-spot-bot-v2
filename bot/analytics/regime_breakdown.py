from __future__ import annotations

from .edge_metrics import compute_expectancy, compute_profit_factor, compute_winrate

_REGIMES = ("TREND", "RANGE", "BREAKOUT", "CHAOP")


def compute_regime_breakdown(trades: list[dict]) -> dict[str, dict[str, float | int]]:
    grouped: dict[str, list[dict]] = {name: [] for name in _REGIMES}
    grouped["UNKNOWN"] = []

    for trade in trades:
        regime = str(trade.get("cluster", trade.get("regime", "UNKNOWN"))).upper().strip() or "UNKNOWN"
        if regime not in grouped:
            grouped[regime] = []
        grouped[regime].append(trade)

    result: dict[str, dict[str, float | int]] = {}
    for regime in sorted(grouped):
        items = grouped[regime]
        result[regime] = {
            "trades": len(items),
            "pf": compute_profit_factor(items),
            "expectancy": compute_expectancy(items),
            "winrate": compute_winrate(items),
        }
    return result
