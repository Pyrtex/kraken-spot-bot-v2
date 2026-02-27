from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import ORDER_INTENT_EVENT, PORTFOLIO_UPDATE_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import RiskDecision


class RiskEngine:
    def __init__(self, config: Any) -> None:
        self._config = config

    def handle_portfolio_update_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_UPDATE_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", ""))
        direction = str(payload.get("side", payload.get("direction", "FLAT")))
        cluster = str(payload.get("cluster", "other"))

        min_notional = float(getattr(self._config, "require", lambda *_args, **_kwargs: 0.0)("MIN_NOTIONAL_USD"))
        if direction == "FLAT":
            target_size = 0.0
            allowed = True
            reason = "flat_position"
            notional_usd = 0.0
        else:
            target_size = 1.0
            notional_usd = min_notional
            if min_notional <= 0:
                allowed = False
                reason = "invalid_min_notional"
            else:
                allowed = True
                reason = "ok"

        decision_payload = {
            "pair": pair,
            "direction": direction,
            "target_size": target_size,
            "notional_usd": notional_usd,
            "allowed": allowed,
            "reason": reason,
            "cluster": cluster,
            "source_snapshot_hash": str(payload.get("snapshot_hash", event.snapshot_hash or "")),
        }
        decision_hash = compute_snapshot_hash(decision_payload)
        decision = RiskDecision(
            pair=pair,
            direction=direction,
            target_size=target_size,
            notional_usd=notional_usd,
            allowed=allowed,
            reason=reason,
            snapshot_hash=decision_hash,
            metadata={
                "cluster": cluster,
                "source_snapshot_hash": str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            },
        )

        log_event(
            "RISK_EVALUATED",
            module="risk",
            cycle_id=event.cycle_id,
            snapshot_hash=decision.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )
        log_event(
            "RISK_ALLOWED" if decision.allowed else "RISK_BLOCKED",
            module="risk",
            cycle_id=event.cycle_id,
            snapshot_hash=decision.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        intent_payload = {
            "pair": decision.pair,
            "direction": decision.direction,
            "target_size": decision.target_size,
            "notional_usd": decision.notional_usd,
            "risk_allowed": decision.allowed,
            "reason": decision.reason,
            "cluster": cluster,
            "snapshot_hash": decision.snapshot_hash,
            "risk": asdict(decision),
        }
        intent_event = BaseEvent(
            event_id="",
            event_type=ORDER_INTENT_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=decision.snapshot_hash,
            payload=intent_payload,
        )

        log_event(
            "ORDER_INTENT_EMITTED",
            module="risk",
            cycle_id=event.cycle_id,
            snapshot_hash=decision.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )
        log_event(
            "RISK_BATCH_COMPLETE",
            module="risk",
            cycle_id=event.cycle_id,
            snapshot_hash=decision.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        return [intent_event]

    def handle_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != ORDER_INTENT_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        log_event(
            "ORDER_INTENT_CONSUMED",
            module="risk",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            pair=str(payload.get("pair", "")),
            direction=str(payload.get("direction", "FLAT")),
            cluster=str(payload.get("cluster", "other")),
        )
        return []
