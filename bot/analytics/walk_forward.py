from __future__ import annotations

from .edge_metrics import compute_profit_factor


def _n8(value: float) -> float:
    return round(float(value), 8)


def run_walk_forward(trades: list[dict], window_size: int = 20, step_size: int = 10) -> dict:
    w = max(1, int(window_size))
    s = max(1, int(step_size))
    windows: list[dict[str, float]] = []

    for start in range(0, len(trades), s):
        train = trades[start : start + w]
        test = trades[start + w : start + (2 * w)]
        if not train or not test:
            break
        train_pf = compute_profit_factor(train)
        test_pf = compute_profit_factor(test)
        if train_pf == 0:
            degradation = 0.0
        else:
            degradation = _n8((train_pf - test_pf) / train_pf)
        windows.append({"train_pf": train_pf, "test_pf": test_pf, "degradation_pct": degradation})

    avg_deg = _n8(sum(item["degradation_pct"] for item in windows) / len(windows)) if windows else 0.0
    return {"windows": windows, "avg_degradation": avg_deg}
