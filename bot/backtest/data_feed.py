from __future__ import annotations

import csv
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..events import BaseEvent, MARKET_EVENT
from ..telemetry.logger import compute_snapshot_hash

_REQUIRED = ("timestamp", "open", "high", "low", "close")


class HistoricalMarketFeeder:
    def __init__(self, *, config: Any) -> None:
        self._config = config
        self._path = Path(str(config.require("BACKTEST_DATA_PATH")))
        self._start = int(config.get("BACKTEST_START_INDEX", 0))
        self._end = config.get("BACKTEST_END_INDEX")
        self._pair = str(config.get("TRADING_PAIR", "") or (list(config.get("CORE_PAIRS", ["BTCUSD"]))[0]))
        self._rows = self._load_rows()

    def _load_rows(self) -> list[dict[str, float | int]]:
        with self._path.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise ValueError("backtest csv missing header")
            missing = [k for k in _REQUIRED if k not in reader.fieldnames]
            if missing:
                raise ValueError(f"backtest csv missing columns: {missing}")

            parsed: list[dict[str, float | int]] = []
            for row in reader:
                parsed.append(
                    {
                        "timestamp": int(float(row["timestamp"])),
                        "open": round(float(row["open"]), 8),
                        "high": round(float(row["high"]), 8),
                        "low": round(float(row["low"]), 8),
                        "close": round(float(row["close"]), 8),
                    }
                )

        parsed.sort(key=lambda item: int(item["timestamp"]))
        if self._end is None:
            return parsed[self._start :]
        return parsed[self._start : int(self._end)]

    def stream(self) -> Iterable[BaseEvent]:
        previous_close = None
        for index, row in enumerate(self._rows):
            candle_prev_close = row["close"] if previous_close is None else previous_close
            candles = [{"close": candle_prev_close}, {"close": row["close"]}]
            payload = {
                "pair": self._pair,
                "timeframe": 60,
                "cluster": "backtest",
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "close": row["close"],
                "price": row["close"],
                "candles": candles,
                "timestamp_index": index,
            }
            payload["snapshot_hash"] = compute_snapshot_hash(payload)
            previous_close = row["close"]
            yield BaseEvent(
                event_id="",
                event_type=MARKET_EVENT,
                timestamp=index,
                cycle_id=f"backtest-{index}",
                snapshot_hash=str(payload["snapshot_hash"]),
                payload=payload,
            )
