from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from typing import Any, Mapping

from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import Signal


class StrategyEngine:
    def evaluate(
        self,
        *,
        active_pairs: list[str],
        timeframe: int,
        cache,
        cluster_by_pair: Mapping[str, str],
        cycle_id: str | None = None,
    ) -> list[Signal]:
        signals: list[Signal] = []

        for pair in sorted(active_pairs):
            entry = cache.get(pair, timeframe)
            cluster = cluster_by_pair.get(pair, "other")

            if entry is None or entry.last_close is None or entry.prev_close is None:
                signal = Signal(
                    pair=pair,
                    direction="FLAT",
                    strength=0.0,
                    timeframe=timeframe,
                    cluster=cluster,
                    metadata={"reason": "insufficient_candles"},
                )
            else:
                prev_close = entry.prev_close
                last_close = entry.last_close

                if last_close > prev_close:
                    direction = "LONG"
                elif last_close < prev_close:
                    direction = "SHORT"
                else:
                    direction = "FLAT"

                base = abs(prev_close) if prev_close != 0 else 1.0
                strength = round(min(1.0, abs(last_close - prev_close) / base), 8)
                signal = Signal(
                    pair=pair,
                    direction=direction,
                    strength=strength,
                    timeframe=timeframe,
                    cluster=cluster,
                    metadata={"prev_close": prev_close, "last_close": last_close},
                )

            signals.append(signal)
            log_event(
                "SIGNAL_GENERATED",
                module="strategy",
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash(asdict(signal)),
                signal=asdict(signal),
                cluster_counts={cluster: 1},
                total_signals=1,
            )

        cluster_counts = Counter(sig.cluster for sig in signals)
        evaluated_payload: dict[str, Any] = {
            "pairs": sorted(active_pairs),
            "timeframe": timeframe,
            "cluster_counts": dict(cluster_counts),
            "total_signals": len(signals),
        }
        log_event(
            "STRATEGY_EVALUATED",
            module="strategy",
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(evaluated_payload),
            **evaluated_payload,
        )

        batch_payload = {
            "signals": [asdict(s) for s in signals],
            "cluster_counts": dict(cluster_counts),
            "total_signals": len(signals),
        }
        log_event(
            "SIGNAL_BATCH_COMPLETE",
            module="strategy",
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(batch_payload),
            **batch_payload,
        )

        return signals
