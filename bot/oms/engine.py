from __future__ import annotations

from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import EXECUTION_EVENT, PORTFOLIO_ACCOUNTED_EVENT, PORTFOLIO_CASH_BOOTSTRAP_REQUEST
from ..telemetry.logger import compute_snapshot_hash, log_event
from ..portfolio.models import Position
from .models import AccountedPortfolioSnapshot, TradeRecord


class OMSEngine:
    def __init__(self, config: Any) -> None:
        self._config = config
        self._ledger_enabled = bool(config.get("OMS_ENABLE_LEDGER", True))
        self._ledger_max = int(config.get("OMS_MAX_LEDGER_SIZE", 10_000))
        initial_cash = float(config.get("INITIAL_CASH_USD", 0.0))
        self.trade_ledger: list[TradeRecord] = []
        self.portfolio_version = 0
        self.snapshot = self._build_snapshot(cash_usd=initial_cash, positions={}, last_trade_txid=None)

    def handle_execution_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXECUTION_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        direction = str(payload.get("direction", "FLAT")).upper()
        cluster = str(payload.get("cluster", "other"))
        side = _resolve_side(payload, direction)
        ok = bool(payload.get("ok", False))

        log_event(
            "OMS_RECEIVED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            pair=pair,
            side=side,
            cluster=cluster,
            portfolio_version=self.portfolio_version,
        )

        prior_snapshot = self.snapshot
        if not ok:
            log_event(
                "OMS_SKIPPED",
                module="oms",
                cycle_id=event.cycle_id,
                snapshot_hash=prior_snapshot.snapshot_hash,
                pair=pair,
                side=side,
                cluster=cluster,
                portfolio_version=self.portfolio_version,
            )
            return [self._accounted_event(event=event, pair=pair, snapshot=prior_snapshot)]

        exec_size = round(float(payload.get("executed_size", 0.0)), 8)
        fill_price = round(float(payload.get("fill_price", 0.0)), 8)
        fee = round(_extract_fee(payload), 8)
        notional = round(float(payload.get("notional_usd", round(exec_size * fill_price, 8))), 8)

        if exec_size <= 0:
            log_event(
                "OMS_SKIPPED",
                module="oms",
                cycle_id=event.cycle_id,
                snapshot_hash=prior_snapshot.snapshot_hash,
                pair=pair,
                side=side,
                cluster=cluster,
                portfolio_version=self.portfolio_version,
            )
            return [self._accounted_event(event=event, pair=pair, snapshot=prior_snapshot)]

        positions = {k: v for k, v in prior_snapshot.positions.items()}
        current = positions.get(pair)
        current_size = current.size if current else 0.0
        current_avg = current.avg_price if current else 0.0

        if side == "buy":
            new_size = round(current_size + exec_size, 8)
            weighted_notional = round(current_size * current_avg + exec_size * fill_price, 8)
            new_avg = round(weighted_notional / new_size, 8) if new_size > 0 else 0.0
            new_cash = round(prior_snapshot.cash_usd - notional - fee, 8)
        else:
            new_size = round(current_size - exec_size, 8)
            new_avg = current_avg
            new_cash = round(prior_snapshot.cash_usd + notional - fee, 8)

        log_event(
            "OMS_POSITION_UPDATED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=prior_snapshot.snapshot_hash,
            pair=pair,
            side=side,
            cluster=cluster,
            portfolio_version=self.portfolio_version,
        )
        log_event(
            "OMS_CASH_UPDATED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=prior_snapshot.snapshot_hash,
            pair=pair,
            side=side,
            cluster=cluster,
            portfolio_version=self.portfolio_version,
        )

        if abs(new_size) <= 1e-8:
            positions.pop(pair, None)
        else:
            positions[pair] = Position(
                pair=pair,
                side="LONG" if new_size > 0 else "SHORT",
                size=new_size,
                avg_price=new_avg,
                opened_cycle_id=event.cycle_id,
                metadata={"cluster": cluster},
                snapshot_hash=compute_snapshot_hash({"pair": pair, "size": new_size, "avg_price": new_avg}),
            )

        txid = _extract_txid(payload)
        next_snapshot = self._build_snapshot(cash_usd=new_cash, positions=positions, last_trade_txid=txid)

        trade = TradeRecord(
            pair=pair,
            side=side,
            size=exec_size,
            fill_price=fill_price,
            notional=notional,
            fee=fee,
            txid=txid,
            snapshot_hash=next_snapshot.snapshot_hash,
            cluster=cluster,
            metadata={"cycle_id": event.cycle_id, "source_snapshot_hash": str(payload.get("snapshot_hash", event.snapshot_hash or ""))},
        )
        if self._ledger_enabled:
            self.trade_ledger.append(trade)
            if len(self.trade_ledger) > self._ledger_max:
                self.trade_ledger = self.trade_ledger[-self._ledger_max :]

        log_event(
            "OMS_TRADE_RECORDED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=next_snapshot.snapshot_hash,
            pair=pair,
            side=side,
            cluster=cluster,
            portfolio_version=next_snapshot.portfolio_version,
        )
        log_event(
            "OMS_APPLIED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=next_snapshot.snapshot_hash,
            pair=pair,
            side=side,
            cluster=cluster,
            portfolio_version=next_snapshot.portfolio_version,
        )
        log_event(
            "OMS_BATCH_COMPLETE",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=next_snapshot.snapshot_hash,
            pair=pair,
            side=side,
            cluster=cluster,
            portfolio_version=next_snapshot.portfolio_version,
        )

        self.snapshot = next_snapshot
        self.portfolio_version = next_snapshot.portfolio_version
        return [self._accounted_event(event=event, pair=pair, snapshot=next_snapshot)]

    def handle_portfolio_cash_bootstrap_request(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_CASH_BOOTSTRAP_REQUEST:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        requested_cash = round(float(payload.get("cash_usd", 0.0)), 8)
        if requested_cash <= 0.0:
            return []
        if abs(self.snapshot.cash_usd) > 0.00000001 or bool(self.snapshot.positions):
            log_event(
                "OMS_CASH_BOOTSTRAP_SKIPPED",
                module="oms",
                cycle_id=event.cycle_id,
                snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
                pair="USD",
                side="FLAT",
                cluster="cash",
                portfolio_version=self.portfolio_version,
            )
            return []

        next_snapshot = self._build_snapshot(cash_usd=requested_cash, positions={}, last_trade_txid=self.snapshot.last_trade_txid)
        self.snapshot = next_snapshot
        self.portfolio_version = next_snapshot.portfolio_version

        log_event(
            "OMS_CASH_BOOTSTRAP_APPLIED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=next_snapshot.snapshot_hash,
            pair="USD",
            side="FLAT",
            cluster="cash",
            portfolio_version=next_snapshot.portfolio_version,
            cash_usd=requested_cash,
        )
        return [self._accounted_event(event=event, pair="USD", snapshot=next_snapshot)]

    def handle_portfolio_accounted_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_ACCOUNTED_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        log_event(
            "PORTFOLIO_ACCOUNTED_CONSUMED",
            module="oms",
            cycle_id=event.cycle_id,
            snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")),
            pair=str(payload.get("pair", "")),
            side=str(payload.get("side", "")),
            cluster=str(payload.get("cluster", "other")),
            portfolio_version=int(payload.get("portfolio_version", self.portfolio_version)),
        )
        return []

    def _build_snapshot(self, *, cash_usd: float, positions: dict[str, Position], last_trade_txid: str | None) -> AccountedPortfolioSnapshot:
        next_version = self.portfolio_version + 1
        payload = {
            "cash_usd": round(cash_usd, 8),
            "positions": {k: asdict(positions[k]) for k in sorted(positions)},
            "last_trade_txid": last_trade_txid,
            "portfolio_version": next_version,
        }
        return AccountedPortfolioSnapshot(
            cash_usd=payload["cash_usd"],
            positions=positions,
            last_trade_txid=last_trade_txid,
            portfolio_version=next_version,
            snapshot_hash=compute_snapshot_hash(payload),
        )

    def _accounted_event(self, *, event: BaseEvent, pair: str, snapshot: AccountedPortfolioSnapshot) -> BaseEvent:
        position = snapshot.positions.get(pair)
        payload = {
            "pair": pair,
            "new_position_size": round(position.size, 8) if position else 0.0,
            "cash_usd": snapshot.cash_usd,
            "portfolio_version": snapshot.portfolio_version,
            "snapshot_hash": snapshot.snapshot_hash,
            "side": position.side if position else "FLAT",
            "cluster": position.metadata.get("cluster", "other") if position else "other",
        }
        return BaseEvent(
            event_id="",
            event_type=PORTFOLIO_ACCOUNTED_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot.snapshot_hash,
            payload=payload,
        )


    def export_state(self) -> dict[str, Any]:
        return {
            "portfolio_version": self.portfolio_version,
            "snapshot": {
                "cash_usd": self.snapshot.cash_usd,
                "positions": {k: asdict(v) for k, v in sorted(self.snapshot.positions.items())},
                "last_trade_txid": self.snapshot.last_trade_txid,
                "portfolio_version": self.snapshot.portfolio_version,
                "snapshot_hash": self.snapshot.snapshot_hash,
            },
            "trade_ledger": [asdict(item) for item in self.trade_ledger],
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        snapshot = dict(state.get("snapshot", {}))
        positions_raw = dict(snapshot.get("positions", {}))
        positions = {
            pair: Position(**payload)
            for pair, payload in sorted(positions_raw.items())
            if isinstance(payload, dict)
        }
        self.snapshot = AccountedPortfolioSnapshot(
            cash_usd=float(snapshot.get("cash_usd", self.snapshot.cash_usd)),
            positions=positions,
            last_trade_txid=snapshot.get("last_trade_txid"),
            portfolio_version=int(snapshot.get("portfolio_version", self.snapshot.portfolio_version)),
            snapshot_hash=str(snapshot.get("snapshot_hash", self.snapshot.snapshot_hash)),
        )
        self.portfolio_version = int(state.get("portfolio_version", self.snapshot.portfolio_version))
        ledger = list(state.get("trade_ledger", []))
        self.trade_ledger = [TradeRecord(**item) for item in ledger if isinstance(item, dict)]

def _resolve_side(payload: dict[str, Any], direction: str) -> str:
    broker = payload.get("broker")
    if isinstance(broker, Mapping):
        order = broker.get("order")
        if isinstance(order, Mapping) and str(order.get("side", "")).lower() in {"buy", "sell"}:
            return str(order.get("side", "")).lower()
    if direction == "LONG":
        return "buy"
    if direction == "SHORT":
        return "sell"
    return "buy"


def _extract_fee(payload: dict[str, Any]) -> float:
    broker = payload.get("broker")
    if isinstance(broker, Mapping):
        fills = broker.get("fills")
        if isinstance(fills, (list, tuple)) and fills:
            first = fills[0]
            if isinstance(first, Mapping):
                try:
                    return float(first.get("fee_usd", 0.0))
                except (TypeError, ValueError):
                    return 0.0
    return 0.0


def _extract_txid(payload: dict[str, Any]) -> str:
    broker = payload.get("broker")
    if isinstance(broker, Mapping):
        fills = broker.get("fills")
        if isinstance(fills, (list, tuple)) and fills:
            first = fills[0]
            if isinstance(first, Mapping):
                txid = str(first.get("txid", ""))
                if txid:
                    return txid
    return ""
