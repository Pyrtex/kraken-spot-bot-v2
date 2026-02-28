from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import EQUITY_METRICS_EVENT, PERFORMANCE_METRICS_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import PerformanceMetrics


class PerformanceEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._rolling_window = max(1, int(config.get("PERFORMANCE_ROLLING_WINDOW", 50)))
        self._equity_peak = 0.0
        self._last_equity = 0.0
        self._rolling_returns: list[float] = []

    def handle_equity_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EQUITY_METRICS_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        cycle_id = event.cycle_id
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))
        total_equity = round(float(payload.get("total_equity", 0.0)), 8)
        exposure_ratio = round(float(payload.get("exposure_ratio", 0.0)), 8)

        log_event(
            "PERFORMANCE_RECEIVED",
            module="performance",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=total_equity,
            drawdown_pct=0.0,
            exposure_ratio=exposure_ratio,
        )

        if total_equity > self._equity_peak:
            self._equity_peak = total_equity

        drawdown_abs = round(self._equity_peak - total_equity, 8)
        drawdown_pct = round((drawdown_abs / self._equity_peak) if self._equity_peak > 0 else 0.0, 8)

        rolling_return = round(total_equity - self._last_equity, 8)
        self._last_equity = total_equity

        self._rolling_returns.append(rolling_return)
        if len(self._rolling_returns) > self._rolling_window:
            self._rolling_returns = self._rolling_returns[-self._rolling_window :]

        mean_abs_return = 0.0
        if self._rolling_returns:
            mean_abs_return = sum(abs(item) for item in self._rolling_returns) / len(self._rolling_returns)
        rolling_volatility_proxy = round(mean_abs_return, 8)

        metrics = PerformanceMetrics(
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=total_equity,
            equity_peak=self._equity_peak,
            drawdown_abs=drawdown_abs,
            drawdown_pct=drawdown_pct,
            exposure_ratio=exposure_ratio,
            rolling_return=rolling_return,
            rolling_volatility_proxy=rolling_volatility_proxy,
            metadata={
                "rolling_window": self._rolling_window,
                "returns_count": len(self._rolling_returns),
            },
        )

        log_event(
            "PERFORMANCE_CALCULATED",
            module="performance",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=metrics.total_equity,
            drawdown_pct=metrics.drawdown_pct,
            exposure_ratio=metrics.exposure_ratio,
        )

        perf_payload = {
            "cycle_id": metrics.cycle_id,
            "snapshot_hash": metrics.snapshot_hash,
            "total_equity": metrics.total_equity,
            "equity_peak": metrics.equity_peak,
            "drawdown_abs": metrics.drawdown_abs,
            "drawdown_pct": metrics.drawdown_pct,
            "exposure_ratio": metrics.exposure_ratio,
            "rolling_return": metrics.rolling_return,
            "rolling_volatility_proxy": metrics.rolling_volatility_proxy,
            "performance": asdict(metrics),
        }
        perf_event = BaseEvent(
            event_id="",
            event_type=PERFORMANCE_METRICS_EVENT,
            timestamp=event.timestamp,
            cycle_id=cycle_id,
            snapshot_hash=compute_snapshot_hash(perf_payload),
            payload=perf_payload,
        )

        log_event(
            "PERFORMANCE_EVENT_EMITTED",
            module="performance",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=metrics.total_equity,
            drawdown_pct=metrics.drawdown_pct,
            exposure_ratio=metrics.exposure_ratio,
        )
        log_event(
            "PERFORMANCE_BATCH_COMPLETE",
            module="performance",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            total_equity=metrics.total_equity,
            drawdown_pct=metrics.drawdown_pct,
            exposure_ratio=metrics.exposure_ratio,
        )

        return [perf_event]

    def export_state(self) -> dict[str, Any]:
        return {
            "equity_peak": self._equity_peak,
            "last_equity": self._last_equity,
            "rolling_returns": list(self._rolling_returns),
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        self._equity_peak = round(float(state.get("equity_peak", 0.0)), 8)
        self._last_equity = round(float(state.get("last_equity", 0.0)), 8)
        self._rolling_returns = [round(float(v), 8) for v in list(state.get("rolling_returns", []))]

    def handle_performance_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERFORMANCE_METRICS_EVENT:
            return []
        return []
