from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CacheEntry:
    last_complete_candle: list[Any] | None
    last_fetch_timestamp: int | None
    last_fetch_slot: int | None


class CandleCache:
    def __init__(self) -> None:
        self._entries: dict[tuple[str, int], CacheEntry] = {}
        self._fetched_in_cycle: set[tuple[str, int, str]] = set()

    def begin_cycle(self, cycle_id: str) -> None:
        self._fetched_in_cycle = {item for item in self._fetched_in_cycle if item[2] == cycle_id}

    def should_fetch(self, pair: str, timeframe: int, cycle_id: str, due_slot: int) -> bool:
        if (pair, timeframe, cycle_id) in self._fetched_in_cycle:
            return False
        entry = self._entries.get((pair, timeframe))
        if entry is None:
            return True
        if entry.last_fetch_slot == due_slot:
            return False
        return True

    def update(self, pair: str, timeframe: int, cycle_id: str, fetch_ts: int, candles: list[list[Any]], due_slot: int) -> CacheEntry:
        complete = self._extract_last_complete(candles)
        entry = CacheEntry(
            last_complete_candle=complete,
            last_fetch_timestamp=fetch_ts,
            last_fetch_slot=due_slot,
        )
        self._entries[(pair, timeframe)] = entry
        self._fetched_in_cycle.add((pair, timeframe, cycle_id))
        return entry

    def get(self, pair: str, timeframe: int) -> CacheEntry | None:
        return self._entries.get((pair, timeframe))

    @staticmethod
    def _extract_last_complete(candles: list[list[Any]]) -> list[Any] | None:
        if len(candles) < 2:
            return None
        return candles[-2]
