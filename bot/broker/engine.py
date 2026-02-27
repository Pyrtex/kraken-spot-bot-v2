from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import BROKER_ORDER_EVENT, EXECUTION_EVENT, EXPOSURE_VALIDATED_EVENT, ORDER_INTENT_EVENT, SIZED_ORDER_INTENT_EVENT
from ..exchange.kraken_client import KrakenClient
from ..telemetry.logger import compute_snapshot_hash, log_event
from .kraken_adapter import KrakenBrokerAdapter
from .models import BrokerFill, BrokerOrder, BrokerResult
from ..risk_guard.state import RiskGuardState
from ..global_state.state import GlobalTradingStateRef


_REQUIRED_LIVE_TOKEN = "I_UNDERSTAND_LIVE_TRADING"


class BrokerEngine:
    def __init__(self, config: Any, *, allowed_pairs: list[str] | None = None, risk_guard_state: RiskGuardState | None = None, global_state_ref: GlobalTradingStateRef | None = None) -> None:
        self._config = config
        self._mode = str(config.get("BROKER_MODE", "DRY_RUN")).upper()
        self._order_type = str(config.get("BROKER_ORDER_TYPE", "market")).lower()
        self._use_taker_fee = bool(config.get("BROKER_USE_TAKER_FEE", True))
        self._allowed_pairs = sorted(allowed_pairs or [])
        self._allowlist_override = [str(x).upper() for x in list(config.get("BROKER_PAIR_ALLOWLIST", []))]
        self._require_allowlist = bool(config.get("BROKER_REQUIRE_ALLOWLIST", self._mode == "LIVE"))
        self._risk_guard_state = risk_guard_state if risk_guard_state is not None else RiskGuardState()
        self._global_state_ref = global_state_ref if global_state_ref is not None else GlobalTradingStateRef()

        self._adapter = KrakenBrokerAdapter(
            KrakenClient(
                max_rps=int(config.get("KRAKEN_MAX_RPS", 2)),
                timeout_seconds=int(config.get("KRAKEN_TIMEOUT_SECONDS", 10)),
            )
        )

    def validate_startup(self) -> None:
        if self._mode != "LIVE":
            return
        confirmation = str(self._config.get("BROKER_LIVE_CONFIRMATION_TOKEN", ""))
        if confirmation != _REQUIRED_LIVE_TOKEN:
            raise RuntimeError("LIVE broker mode requires BROKER_LIVE_CONFIRMATION_TOKEN=I_UNDERSTAND_LIVE_TRADING")

    def handle_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != ORDER_INTENT_EVENT:
            return []
        return self._handle_intent_event(event)

    def handle_sized_order_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != SIZED_ORDER_INTENT_EVENT:
            return []
        return self._handle_intent_event(event)

    def handle_exposure_validated_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXPOSURE_VALIDATED_EVENT:
            return []
        return self._handle_intent_event(event)

    def _handle_intent_event(self, event: BaseEvent) -> list[BaseEvent]:
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        direction = str(payload.get("direction", "FLAT")).upper()
        cluster = str(payload.get("cluster", "other"))
        target_size = round(float(payload.get("target_size", 0.0)), 8)
        notional_usd = round(float(payload.get("approved_notional", payload.get("notional_usd", 0.0))), 8)
        risk_allowed = bool(payload.get("risk_allowed", False))
        blocked_reason = payload.get("blocked_reason")
        source_snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))

        side = "buy" if direction == "LONG" else "sell"
        order_size = abs(target_size)
        client_order_id = f"CID-{compute_snapshot_hash({'h': source_snapshot_hash, 'pair': pair, 'side': side, 'size': order_size})[:20]}"
        order = BrokerOrder(
            pair=pair,
            side=side,
            size=order_size,
            order_type="market",
            client_order_id=client_order_id,
            metadata={"cluster": cluster, "direction": direction},
        )

        log_event(
            "BROKER_RECEIVED",
            module="broker",
            cycle_id=event.cycle_id,
            snapshot_hash=source_snapshot_hash,
            pair=pair,
            side=side,
            size=order.size,
            mode=self._mode,
        )

        blocked_code = self._gate_block_reason(pair=pair, direction=direction, size=order.size, notional_usd=notional_usd, risk_allowed=risk_allowed, blocked_reason=blocked_reason)
        if blocked_code is not None:
            result = BrokerResult(
                ok=False,
                mode=self._mode if self._mode in {"DRY_RUN", "LIVE"} else "DRY_RUN",
                order=order,
                fills=[],
                error_code=blocked_code,
                error_message=blocked_code,
                snapshot_hash=compute_snapshot_hash({"blocked": blocked_code, "order": asdict(order), "cycle_id": event.cycle_id}),
                cycle_id=event.cycle_id,
                cluster=cluster,
            )
            log_event(
                "BROKER_BLOCKED",
                module="broker",
                cycle_id=event.cycle_id,
                snapshot_hash=result.snapshot_hash,
                pair=pair,
                direction=direction,
                cluster=cluster,
                reason=blocked_code,
                error_code=blocked_code,
            )
        else:
            if self._mode == "LIVE":
                result = self._live_execute(order=order, cycle_id=event.cycle_id, cluster=cluster, source_snapshot_hash=source_snapshot_hash)
            else:
                result = self._dry_run_execute(
                    order=order,
                    cycle_id=event.cycle_id,
                    cluster=cluster,
                    source_snapshot_hash=source_snapshot_hash,
                    reference_price=float(payload.get("reference_price", 1.0)),
                    notional_usd=notional_usd,
                )

        broker_order_payload = {
            "order_id": order.client_order_id,
            "pair": pair,
            "direction": direction,
            "cluster": cluster,
            "mode": result.mode,
            "ok": result.ok,
            "status": "FILLED" if result.ok else ("CANCELED" if direction == "FLAT" else "REJECTED"),
            "original_size": order.size,
            "fills": [asdict(fill) for fill in result.fills],
            "error_code": result.error_code,
            "error_message": result.error_message,
            "snapshot_hash": result.snapshot_hash,
            "broker": asdict(result),
        }
        broker_order_event = BaseEvent(
            event_id="",
            event_type=BROKER_ORDER_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            payload=broker_order_payload,
        )

        log_event(
            "BROKER_ORDER_EMITTED",
            module="broker",
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
            ok=result.ok,
            fills_count=len(result.fills),
            queue_size_after=0,
        )
        log_event(
            "BROKER_BATCH_COMPLETE",
            module="broker",
            cycle_id=event.cycle_id,
            snapshot_hash=result.snapshot_hash,
            pair=pair,
            direction=direction,
            cluster=cluster,
        )

        return [broker_order_event]

    def handle_execution_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXECUTION_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        log_event(
            "EXECUTION_CONSUMED",
            module="broker",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            pair=str(payload.get("pair", "")),
            direction=str(payload.get("direction", "FLAT")),
            cluster=str(payload.get("cluster", "other")),
        )
        return []

    def _gate_block_reason(self, *, pair: str, direction: str, size: float, notional_usd: float, risk_allowed: bool, blocked_reason: str | None = None) -> str | None:
        if direction == "FLAT":
            return None
        if blocked_reason:
            return str(blocked_reason)
        if (not self._global_state_ref.trading_enabled) and direction != "FLAT":
            return "global_trading_halt"
        if (not self._risk_guard_state.trading_allowed) and direction != "FLAT":
            return "risk_guard_halt"
        if not risk_allowed:
            return "risk_disallowed"
        if size < 0:
            return "invalid_size"
        min_notional = float(self._config.get("MIN_NOTIONAL_USD", 0.0))
        if notional_usd < min_notional:
            return "below_min_notional"
        allowed = self._effective_allowlist()
        if self._require_allowlist and pair not in allowed:
            return "pair_not_allowed"
        return None

    def _effective_allowlist(self) -> list[str]:
        if self._allowlist_override:
            return sorted(set(self._allowlist_override))
        return sorted(set(self._allowed_pairs))

    def _dry_run_execute(self, *, order: BrokerOrder, cycle_id: str, cluster: str, source_snapshot_hash: str, reference_price: float, notional_usd: float) -> BrokerResult:
        price = round(reference_price if reference_price > 0 else 1.0, 8)
        fee_rate = float(self._config.get("TAKER_FEE_RATE", 0.0) if self._use_taker_fee else self._config.get("MAKER_FEE_RATE", 0.0))
        cost_usd = round(order.size * price if notional_usd <= 0 else notional_usd, 8)
        fee_usd = round(cost_usd * fee_rate, 8)
        fill = BrokerFill(
            pair=order.pair,
            side=order.side,
            size=order.size,
            price=price,
            fee_usd=fee_usd,
            cost_usd=cost_usd,
            txid=f"DRY-{source_snapshot_hash[:12]}-{order.pair}",
            raw={"mode": "DRY_RUN"},
        )
        snapshot_hash = compute_snapshot_hash({"order": asdict(order), "fills": [asdict(fill)], "cycle_id": cycle_id, "cluster": cluster})
        log_event(
            "BROKER_SIMULATED_FILL",
            module="broker",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            pair=order.pair,
            direction="LONG" if order.side == "buy" else "SHORT",
            cluster=cluster,
            price=fill.price,
            fee_usd=fill.fee_usd,
        )
        return BrokerResult(
            ok=True,
            mode="DRY_RUN",
            order=order,
            fills=[fill],
            error_code=None,
            error_message=None,
            snapshot_hash=snapshot_hash,
            cycle_id=cycle_id,
            cluster=cluster,
        )

    def _live_execute(self, *, order: BrokerOrder, cycle_id: str, cluster: str, source_snapshot_hash: str) -> BrokerResult:
        response = self._adapter.place_market_order(order=order, cycle_id=cycle_id, snapshot_hash=source_snapshot_hash)
        fills = [BrokerFill(**fill_payload) for fill_payload in list(response.get("fills", []))]
        snapshot_hash = compute_snapshot_hash({"order": asdict(order), "fills": [asdict(fill) for fill in fills], "cycle_id": cycle_id, "cluster": cluster, "ok": bool(response.get("ok", False))})
        if response.get("ok", False):
            first_txid = fills[0].txid if fills else ""
            log_event(
                "BROKER_ORDER_PLACED",
                module="broker",
                cycle_id=cycle_id,
                snapshot_hash=snapshot_hash,
                pair=order.pair,
                direction="LONG" if order.side == "buy" else "SHORT",
                cluster=cluster,
                txid=first_txid,
                order_id=order.client_order_id,
            )
        return BrokerResult(
            ok=bool(response.get("ok", False)),
            mode="LIVE",
            order=order,
            fills=fills,
            error_code=response.get("error_code"),
            error_message=response.get("error_message"),
            snapshot_hash=snapshot_hash,
            cycle_id=cycle_id,
            cluster=cluster,
        )
