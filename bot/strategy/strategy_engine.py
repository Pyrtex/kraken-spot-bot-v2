from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import MARKET_EVENT, SIGNAL_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import Signal


class StrategyEngine:
    def __init__(self, config: Any) -> None:
        self._config = config

    def handle_market_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != MARKET_EVENT:
            return []

        pair = str(event.payload.get("pair", ""))
        timeframe = int(event.payload.get("timeframe", 0))
        cluster = str(event.payload.get("cluster", "other"))
        candles = event.payload.get("candles", ())
        input_snapshot_hash = str(event.payload.get("snapshot_hash", event.snapshot_hash or ""))

        prev_close, last_close = _extract_last_two_closes(candles)
        if last_close > prev_close:
            direction = "LONG"
        elif last_close < prev_close:
            direction = "SHORT"
        else:
            direction = "FLAT"

        pct_move = _safe_pct_move(prev_close=prev_close, last_close=last_close)
        strength = round(min(pct_move, 1.0), 8)

        signal_payload = {
            "pair": pair,
            "direction": direction,
            "strength": strength,
            "timeframe": timeframe,
            "cluster": cluster,
            "source_snapshot_hash": input_snapshot_hash,
            "prev_close": prev_close,
            "last_close": last_close,
        }
        signal_snapshot_hash = compute_snapshot_hash(signal_payload)
        signal = Signal(
            pair=pair,
            direction=direction,
            strength=strength,
            timeframe=timeframe,
            cluster=cluster,
            snapshot_hash=signal_snapshot_hash,
            metadata={
                "source_snapshot_hash": input_snapshot_hash,
                "prev_close": prev_close,
                "last_close": last_close,
            },
        )

        log_event(
            "STRATEGY_EVALUATED",
            module="strategy",
            cycle_id=event.cycle_id,
            snapshot_hash=signal.snapshot_hash,
            pair=pair,
            timeframe=timeframe,
            direction=signal.direction,
            strength=signal.strength,
            cluster=signal.cluster,
        )
        log_event(
            "SIGNAL_GENERATED",
            module="strategy",
            cycle_id=event.cycle_id,
            snapshot_hash=signal.snapshot_hash,
            pair=pair,
            timeframe=timeframe,
            direction=signal.direction,
            strength=signal.strength,
            cluster=signal.cluster,
        )
        log_event(
            "SIGNAL_BATCH_COMPLETE",
            module="strategy",
            cycle_id=event.cycle_id,
            snapshot_hash=signal.snapshot_hash,
            pair=pair,
            timeframe=timeframe,
            direction=signal.direction,
            strength=signal.strength,
            cluster=signal.cluster,
        )

        signal_event = BaseEvent(
            event_id="",
            event_type=SIGNAL_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=signal.snapshot_hash,
            payload={"signal": asdict(signal)},
        )
        return [signal_event]


def _extract_last_two_closes(candles: Any) -> tuple[float, float]:
    if not isinstance(candles, (list, tuple)) or len(candles) < 2:
        return 0.0, 0.0
    prev = candles[-2]
    last = candles[-1]
    return _close(prev), _close(last)


def _close(candle: Any) -> float:
    if isinstance(candle, Mapping):
        value = candle.get("close", 0.0)
    elif isinstance(candle, (list, tuple)) and len(candle) >= 5:
        value = candle[4]
    else:
        value = 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _safe_pct_move(*, prev_close: float, last_close: float) -> float:
    if prev_close == 0:
        return 0.0 if last_close == 0 else 1.0
    return abs(last_close - prev_close) / abs(prev_close)
