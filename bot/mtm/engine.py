from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict

from ..events import BaseEvent
from ..events.types import MARKET_EVENT, MTM_PRICE_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import MarkPrice


class MTMEngine:
    def __init__(self) -> None:
        self._prices: dict[str, float] = {}

    def handle_market_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != MARKET_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        timeframe = int(payload.get("timeframe", 0))
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        candles = list(payload.get("candles", []))

        if not candles:
            return []

        last = candles[-1]
        if isinstance(last, Mapping):
            last_close = last.get("close", 0.0)
        else:
            last_close = last[4] if isinstance(last, (list, tuple)) and len(last) > 4 else 0.0
        price = round(float(last_close), 8)
        self._prices[pair] = price

        log_event(
            "MTM_RECEIVED",
            module="mtm",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            price=price,
        )

        mark_price = MarkPrice(
            pair=pair,
            price=price,
            snapshot_hash=snapshot_hash,
            metadata={"timeframe": timeframe},
        )

        log_event(
            "MTM_PRICE_UPDATED",
            module="mtm",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            price=mark_price.price,
        )

        mtm_payload = {
            "pair": pair,
            "price": mark_price.price,
            "timeframe": timeframe,
            "snapshot_hash": mark_price.snapshot_hash,
            "mark_price": asdict(mark_price),
        }
        mtm_event = BaseEvent(
            event_id="",
            event_type=MTM_PRICE_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=compute_snapshot_hash(mtm_payload),
            payload=mtm_payload,
        )

        log_event(
            "MTM_EVENT_EMITTED",
            module="mtm",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            price=mark_price.price,
        )
        log_event(
            "MTM_BATCH_COMPLETE",
            module="mtm",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            pair=pair,
            price=mark_price.price,
        )
        return [mtm_event]
