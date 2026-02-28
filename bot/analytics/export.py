from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def _fmt(value: Any) -> Any:
    if isinstance(value, float):
        return f"{value:.8f}"
    return value


def export_trades_csv(path: str, trades: list[dict]) -> None:
    target = Path(path)
    rows = sorted((dict(item) for item in trades), key=lambda row: int(row.get("timestamp_index", 0)))
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _fmt(row.get(k)) for k in fieldnames})


def export_equity_csv(path: str, equity_curve: list[float]) -> None:
    target = Path(path)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp_index", "equity"])
        writer.writeheader()
        for idx, equity in enumerate(equity_curve):
            writer.writerow({"timestamp_index": idx, "equity": _fmt(float(equity))})


def export_summary_json(path: str, summary: dict[str, Any]) -> None:
    target = Path(path)
    payload = json.dumps(summary, sort_keys=True, separators=(",", ":"), default=str)
    target.write_text(payload + "\n", encoding="utf-8")
