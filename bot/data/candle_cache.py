from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CacheEntry:
    last_complete_candle_ts: int | None
    last_fetch_ts: int | None
    prev_close: float | None = None
    last_close: float | None = None


class CandleCache:
    def __init__(self, state_path: str | Path = "data/candle_state.json") -> None:
        self._state_path = Path(state_path)
        self._entries: dict[tuple[str, int], CacheEntry] = {}
        self._load_state()

    def should_fetch(self, pair: str, timeframe: int, due_start_ts: int) -> bool:
        entry = self._entries.get((pair, timeframe))
        if entry is None:
            return True
        if entry.last_fetch_ts is None:
            return True
        return entry.last_fetch_ts < due_start_ts

    def update(self, pair: str, timeframe: int, fetch_ts: int, candles: list[list[Any]]) -> CacheEntry:
        prev_close, last_close = self._extract_last_two_complete_closes(candles)
        entry = CacheEntry(
            last_complete_candle_ts=self._extract_last_complete_candle_ts(candles),
            last_fetch_ts=fetch_ts,
            prev_close=prev_close,
            last_close=last_close,
        )
        self._entries[(pair, timeframe)] = entry
        self._persist_state()
        return entry

    def get(self, pair: str, timeframe: int) -> CacheEntry | None:
        return self._entries.get((pair, timeframe))

    def _persist_state(self) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        serializable = {f"{pair}:{timeframe}": asdict(entry) for (pair, timeframe), entry in self._entries.items()}
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(serializable, sort_keys=True, separators=(",", ":")))
        tmp.replace(self._state_path)

    def _load_state(self) -> None:
        if not self._state_path.exists():
            return
        try:
            payload = json.loads(self._state_path.read_text())
        except json.JSONDecodeError:
            return
        if not isinstance(payload, dict):
            return
        for key, value in payload.items():
            if not isinstance(key, str) or not isinstance(value, dict) or ":" not in key:
                continue
            pair, tf = key.split(":", 1)
            if not tf.isdigit():
                continue
            self._entries[(pair, int(tf))] = CacheEntry(
                last_complete_candle_ts=value.get("last_complete_candle_ts"),
                last_fetch_ts=value.get("last_fetch_ts"),
                prev_close=value.get("prev_close"),
                last_close=value.get("last_close"),
            )

    @staticmethod
    def _extract_last_complete_candle_ts(candles: list[list[Any]]) -> int | None:
        if len(candles) < 2:
            return None
        last_complete = candles[-2]
        if not last_complete:
            return None
        try:
            return int(last_complete[0])
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _extract_last_two_complete_closes(candles: list[list[Any]]) -> tuple[float | None, float | None]:
        if len(candles) < 3:
            return None, None
        prev_candle = candles[-3]
        last_candle = candles[-2]
        try:
            return float(prev_candle[4]), float(last_candle[4])
        except (TypeError, ValueError, IndexError):
            return None, None
