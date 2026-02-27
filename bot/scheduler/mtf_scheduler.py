from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DueItem:
    pair: str
    timeframe: int
    due_start_ts: int
    due_close_ts: int


class MTFScheduler:
    def __init__(
        self,
        timeframes: list[int],
        primary_timeframe: int,
        due_margin_seconds: int,
        scheduler_margin_seconds: int,
    ) -> None:
        self.timeframes = sorted(timeframes)
        self.primary_timeframe = primary_timeframe
        self.due_margin_seconds = due_margin_seconds
        self.scheduler_margin_seconds = scheduler_margin_seconds
        self._last_due_close: dict[tuple[str, int], int] = {}

    def due(self, now_ts: int, pairs: list[str]) -> list[DueItem]:
        items: list[DueItem] = []
        for pair in pairs:
            for timeframe in self.timeframes:
                due_close_ts = (now_ts // timeframe) * timeframe
                due_start_ts = due_close_ts - timeframe
                if due_start_ts < 0:
                    continue

                if now_ts < due_close_ts + self.due_margin_seconds:
                    continue

                key = (pair, timeframe)
                last_due = self._last_due_close.get(key)
                if last_due is not None and due_close_ts <= last_due:
                    continue

                if last_due is not None and now_ts < (last_due + timeframe + self.scheduler_margin_seconds):
                    continue

                self._last_due_close[key] = due_close_ts
                items.append(
                    DueItem(
                        pair=pair,
                        timeframe=timeframe,
                        due_start_ts=due_start_ts,
                        due_close_ts=due_close_ts,
                    )
                )

        items.sort(key=lambda x: (x.pair, x.timeframe))
        return items
