from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..events import BaseEvent, MARKET_EVENT
from ..telemetry.logger import compute_snapshot_hash


@dataclass(frozen=True)
class HistoricalRow:
    timestamp: int
    open: float
    high: float
    low: float
    close: float


class HistoricalMarketFeeder:
    def __init__(self, *, data_path: str, pair: str, start_index: int = 0, end_index: int | None = None) -> None:
        self._data_path = Path(data_path)
        self._pair = pair.upper()
        self._start_index = max(0, int(start_index))
        self._end_index = end_index if end_index is None else max(0, int(end_index))
        self._rows = self._load_rows()

    def _load_rows(self) -> list[HistoricalRow]:
        if not self._data_path.exists():
            raise FileNotFoundError(f"backtest data path not found: {self._data_path}")

        rows: list[HistoricalRow] = []
        with self._data_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"timestamp", "open", "high", "low", "close"}
            if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
                raise ValueError("historical csv must include: timestamp, open, high, low, close")
            for item in reader:
                rows.append(
                    HistoricalRow(
                        timestamp=int(item["timestamp"]),
                        open=round(float(item["open"]), 8),
                        high=round(float(item["high"]), 8),
                        low=round(float(item["low"]), 8),
                        close=round(float(item["close"]), 8),
                    )
                )

        rows.sort(key=lambda row: row.timestamp)
        if self._end_index is None:
            return rows[self._start_index :]
        return rows[self._start_index : self._end_index]

    def stream(self) -> Iterable[BaseEvent]:
        previous_close = self._rows[0].close if self._rows else 0.0
        for index, row in enumerate(self._rows):
            candles: list[dict[str, Any]] = [
                {"close": f"{previous_close:.8f}"},
                {"close": f"{row.close:.8f}"},
            ]
            payload = {
                "pair": self._pair,
                "timeframe": 0,
                "open": row.open,
                "high": row.high,
                "low": row.low,
                "close": row.close,
                "price": row.close,
                "timestamp_index": index,
                "cluster": "backtest",
                "candles": candles,
            }
            payload["snapshot_hash"] = compute_snapshot_hash(payload)
            yield BaseEvent(
                event_id="",
                event_type=MARKET_EVENT,
                timestamp=index,
                cycle_id=f"backtest-{index}",
                snapshot_hash=payload["snapshot_hash"],
                payload=payload,
            )
            previous_close = row.close
