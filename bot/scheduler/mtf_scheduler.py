from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DueItem:
    pair: str
    timeframe: int
    due_slot: int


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
        self._last_emitted_slot: dict[tuple[str, int], int] = {}

    def due(self, now_ts: int, pairs: list[str]) -> list[DueItem]:
        due_items: list[DueItem] = []
        effective_now = now_ts - self.due_margin_seconds

        for pair in pairs:
            for timeframe in self.timeframes:
                slot = effective_now // timeframe
                if slot < 0:
                    continue

                key = (pair, timeframe)
                last_slot = self._last_emitted_slot.get(key)
                first_due_at = timeframe + self.due_margin_seconds
                if last_slot is None and now_ts < first_due_at:
                    continue
                if last_slot is not None and slot <= last_slot:
                    continue

                # Guard against overly eager re-emits around boundaries.
                if last_slot is not None and (slot - last_slot) == 1:
                    prev_due_at = (last_slot + 1) * timeframe + self.due_margin_seconds
                    if now_ts < prev_due_at + self.scheduler_margin_seconds:
                        continue

                self._last_emitted_slot[key] = slot
                due_items.append(DueItem(pair=pair, timeframe=timeframe, due_slot=slot))

        due_items.sort(key=lambda x: (x.pair, x.timeframe))
        return due_items
