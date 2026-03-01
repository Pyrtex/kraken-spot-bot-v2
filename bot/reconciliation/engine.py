from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from ..events.base import BaseEvent
from ..events.types import (
    BROKER_ORDER_EVENT,
    EQUITY_METRICS_EVENT,
    EXCHANGE_RECONCILIATION_EVENT,
    PERFORMANCE_METRICS_EVENT,
    PORTFOLIO_ACCOUNTED_EVENT,
    PORTFOLIO_CASH_BOOTSTRAP_REQUEST,
    RECONCILIATION_STATE_EVENT,
)
from ..broker.errors import BalanceUnavailable
from ..broker.normalization import FIAT_ASSETS, normalize_kraken_asset
from ..telemetry.logger import compute_snapshot_hash, log_event
from .capital_snapshot import compute_capital_snapshot, evaluate_preflight
from .cash_key import resolve_cash_key
from .models import ReconciliationReport, ReconciliationState


class ReconciliationEngine:
    def __init__(self, config: Any, *, exchange_adapter: Any | None = None) -> None:
        self._config = config
        self._enable = bool(config.get("RECONCILIATION_ENABLE", True))
        self._strict = bool(config.get("RECONCILIATION_STRICT", False))
        self._tolerance = round(float(config.get("RECONCILIATION_TOLERANCE", 0.00000001)), 8)

        self._mode = str(config.get("RECONCILIATION_MODE", "PASSIVE")).upper()
        self._interval_cycles = max(1, int(config.get("RECONCILIATION_INTERVAL_CYCLES", 10)))
        self._balance_tolerance = round(float(config.get("RECONCILIATION_BALANCE_TOLERANCE", 0.00000001)), 8)
        self._position_tolerance = round(float(config.get("RECONCILIATION_POSITION_TOLERANCE", 0.00000001)), 8)
        self._order_tolerance = round(float(config.get("RECONCILIATION_ORDER_TOLERANCE", 0.00000001)), 8)
        self._halt_on_critical = bool(config.get("RECONCILIATION_HALT_ON_CRITICAL", True))
        self._bootstrap_cash_enable = bool(config.get("RECONCILIATION_BOOTSTRAP_CASH_ENABLE", False))
        self._bootstrap_cash_min_usd = round(float(config.get("RECONCILIATION_BOOTSTRAP_CASH_MIN_USD", 1.0)), 8)
        self._missing_cash_key_critical = bool(config.get("RECONCILIATION_MISSING_CASH_KEY_CRITICAL", False))
        self._trading_mode = str(config.get("TRADING_MODE", "PAPER")).upper()

        self._last_portfolio_cash = 0.0
        self._last_positions_snapshot: dict[str, float] = {}
        self._last_equity_total = 0.0
        self._last_gross_position_value = 0.0
        self._last_exposure_ratio = 0.0
        self._open_orders: dict[str, dict[str, Any]] = {}
        self._filled_order_ids: set[str] = set()
        self._performance_counter = 0
        self._exchange_adapter = exchange_adapter
        self._cash_bootstrapped = False
        self._bootstrap_attempted = False

    def handle_portfolio_accounted_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PORTFOLIO_ACCOUNTED_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        pair = str(payload.get("pair", "")).upper()
        size = round(float(payload.get("new_position_size", 0.0)), 8)
        if size == 0.0:
            self._last_positions_snapshot.pop(pair, None)
        else:
            self._last_positions_snapshot[pair] = size
        self._last_portfolio_cash = round(float(payload.get("cash_usd", self._last_portfolio_cash)), 8)
        return []

    def handle_broker_order_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != BROKER_ORDER_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        order_id = str(payload.get("order_id", ""))
        status = str(payload.get("status", "")).upper()
        pair = str(payload.get("pair", "")).upper()
        side = str(payload.get("side", "buy")).lower()
        size = round(float(payload.get("requested_size", payload.get("original_size", 0.0))), 8)

        if status in {"OPEN", "SUBMITTED", "PENDING"}:
            self._open_orders[order_id] = {"pair": pair, "side": side, "size": size}
        elif status in {"FILLED", "CANCELED", "FAILED", "BLOCKED", "DUPLICATE_SUPPRESSED", "REJECTED"}:
            self._open_orders.pop(order_id, None)
        if status == "FILLED":
            self._filled_order_ids.add(order_id)
        return []

    def handle_equity_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EQUITY_METRICS_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        self._last_equity_total = round(float(payload.get("total_equity", self._last_equity_total)), 8)
        self._last_gross_position_value = round(float(payload.get("gross_position_value", self._last_gross_position_value)), 8)
        self._last_exposure_ratio = round(float(payload.get("exposure_ratio", self._last_exposure_ratio)), 8)
        return []

    def handle_performance_metrics_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERFORMANCE_METRICS_EVENT:
            return []

        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        cycle_id = event.cycle_id
        snapshot_hash = str(payload.get("snapshot_hash", event.snapshot_hash or ""))

        calculated_total_equity = round(self._last_portfolio_cash + self._last_gross_position_value, 8)
        drift_abs = round(abs(calculated_total_equity - self._last_equity_total), 8)
        log_event(
            "RECONCILIATION_RECEIVED",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            balance_drift=0.0,
            position_drift=0.0,
            order_drift=0,
            classification="INTERNAL",
            equity_total=self._last_equity_total,
            calculated_total_equity=calculated_total_equity,
            drift_abs=drift_abs,
        )

        equity_match = drift_abs <= self._tolerance
        cash_match = self._last_portfolio_cash >= 0.0
        exposure_consistent = self._last_exposure_ratio >= 0.0

        state = ReconciliationState(
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            portfolio_cash=self._last_portfolio_cash,
            equity_total=self._last_equity_total,
            equity_gross_position_value=self._last_gross_position_value,
            calculated_total_equity=calculated_total_equity,
            cash_match=cash_match,
            equity_match=equity_match,
            exposure_consistent=exposure_consistent,
            drift_abs=drift_abs,
            metadata={
                "reconciliation_enable": self._enable,
                "positions_count": len(self._last_positions_snapshot),
                "last_exposure_ratio": self._last_exposure_ratio,
                "tolerance": self._tolerance,
            },
        )

        if self._enable and (not state.equity_match):
            log_event(
                "RECONCILIATION_DRIFT_DETECTED",
                level="ERROR" if self._strict else "WARNING",
                module="reconciliation",
                cycle_id=cycle_id,
                snapshot_hash=snapshot_hash,
                balance_drift=0.0,
                position_drift=0.0,
                order_drift=0,
                classification="INTERNAL",
                drift_abs=state.drift_abs,
            )
            if self._strict:
                raise RuntimeError("RECONCILIATION_DRIFT_DETECTED")

        out_payload = {
            "cycle_id": state.cycle_id,
            "snapshot_hash": state.snapshot_hash,
            "portfolio_cash": state.portfolio_cash,
            "equity_total": state.equity_total,
            "equity_gross_position_value": state.equity_gross_position_value,
            "calculated_total_equity": state.calculated_total_equity,
            "cash_match": state.cash_match,
            "equity_match": state.equity_match,
            "exposure_consistent": state.exposure_consistent,
            "drift_abs": state.drift_abs,
            "reconciliation_state": asdict(state),
        }
        emitted: list[BaseEvent] = [
            BaseEvent(
                event_id="",
                event_type=RECONCILIATION_STATE_EVENT,
                timestamp=event.timestamp,
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash(out_payload),
                payload=out_payload,
            )
        ]

        bootstrap_event = self._maybe_bootstrap_cash(event=event, snapshot_hash=snapshot_hash)
        if bootstrap_event is not None:
            emitted.append(bootstrap_event)

        self._performance_counter += 1
        if self._enable and (self._performance_counter % self._interval_cycles == 0) and str(self._mode).upper() in {"PASSIVE", "STRICT", "EXCHANGE"}:
            report_event = self._build_exchange_reconciliation_event(event=event, snapshot_hash=snapshot_hash)
            emitted.append(report_event)

        log_event(
            "RECONCILIATION_EVENT_EMITTED",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            balance_drift=0.0,
            position_drift=0.0,
            order_drift=0,
            classification="INTERNAL",
        )
        log_event(
            "RECONCILIATION_BATCH_COMPLETE",
            module="reconciliation",
            cycle_id=cycle_id,
            snapshot_hash=snapshot_hash,
            balance_drift=0.0,
            position_drift=0.0,
            order_drift=0,
            classification="INTERNAL",
        )

        return emitted

    def _build_exchange_reconciliation_event(self, *, event: BaseEvent, snapshot_hash: str) -> BaseEvent:
        (exchange_balances, exchange_holdings,
         exchange_orders, exchange_trades,
         balance_unavailable) = self._exchange_truth(event.cycle_id)

        if balance_unavailable:
            payload = {
                "cycle_id": event.cycle_id,
                "snapshot_hash": snapshot_hash,
                "exchange_truth_status": "UNAVAILABLE",
                "comparison_skipped": True,
                "balances_match": False,
                "positions_match": False,
                "open_orders_match": False,
                "balance_drift": None,
                "position_drift": None,
                "order_drift": None,
                "drift_classification": "CRITICAL",
                "critical_halt": True,
                "halt_reason": "BALANCE_UNAVAILABLE",
                "reconciliation_report": {},
            }
            log_event(
                "RECONCILIATION_CLASSIFIED", module="reconciliation",
                cycle_id=event.cycle_id, snapshot_hash=snapshot_hash,
                balance_drift=None, position_drift=None, order_drift=None,
                classification="CRITICAL",
            )
            return BaseEvent(
                event_id="",
                event_type=EXCHANGE_RECONCILIATION_EVENT,
                timestamp=event.timestamp,
                cycle_id=event.cycle_id,
                snapshot_hash=compute_snapshot_hash(payload),
                payload=payload,
            )

        internal_cash = round(self._last_portfolio_cash, 8)
        capital_snapshot = compute_capital_snapshot(exchange_balances=exchange_balances, config=self._config)
        exchange_cash = round(float(capital_snapshot.cash_available_usd), 8)
        exchange_cash_key_used = capital_snapshot.cash_key_resolved
        log_event(
            "RECONCILIATION_CASH_KEY_RESOLVED",
            module="reconciliation",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            mode=self._mode,
            cash_key_used=exchange_cash_key_used,
            exchange_cash=exchange_cash,
            internal_cash=internal_cash,
            candidates_present=capital_snapshot.cash_key_candidates,
            preference=list(self._config.get("CASH_KEY_PREFERENCE", ["ZUSD", "USD"])),
            allowlist=list(self._config.get("CASH_KEY_ALLOWLIST", ["ZUSD", "USD"])),
            denylist=list(self._config.get("CASH_KEY_DENYLIST", [])),
            reason=capital_snapshot.cash_key_reason,
        )
        preflight_status, preflight_reasons = evaluate_preflight(
            config=self._config,
            trading_mode=self._trading_mode,
            api_key_present=bool(str(self._config.get("KRAKEN_API_KEY", "")).strip()),
            api_secret_present=bool(str(self._config.get("KRAKEN_API_SECRET", "")).strip()),
            auth_ok=None,
            snapshot=capital_snapshot,
            require_auth=False,
            require_creds=self._trading_mode in {"LIVE", "LIVE_STRICT"},
            min_cash_usd=float(self._config.get("STARTUP_PREFLIGHT_MIN_CASH_USD", 10.0)),
            core_ready=True,
        )
        log_event(
            "CAPITAL_PREFLIGHT",
            module="reconciliation",
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            trading_mode=self._trading_mode,
            environment=str(self._config.get("BOT_ENV", "dev")),
            exchange_name="kraken",
            api_key_present=bool(str(self._config.get("KRAKEN_API_KEY", "")).strip()),
            api_secret_present=bool(str(self._config.get("KRAKEN_API_SECRET", "")).strip()),
            auth_ok="unknown",
            last_auth_error=None,
            cash_key_resolved=capital_snapshot.cash_key_resolved,
            cash_key_candidates=capital_snapshot.cash_key_candidates,
            cash_key_reason=capital_snapshot.cash_key_reason,
            balance_snapshot={
                "total_equity_usd": capital_snapshot.total_equity_usd,
                "cash_available_usd": capital_snapshot.cash_available_usd,
                "notional_usd": capital_snapshot.notional_usd,
                "dust_usd": capital_snapshot.dust_usd,
            },
            capital_state={"risk_halt": self._strict, "halt_reason": ""},
            preflight_status=preflight_status,
            fail_reasons=preflight_reasons,
        )

        balance_drift = round(abs(internal_cash - exchange_cash), 8)
        log_event("RECONCILIATION_BALANCES_CHECKED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=0.0, order_drift=0, classification="PENDING", internal_cash=internal_cash, exchange_cash=exchange_cash, exchange_cash_key_used=exchange_cash_key_used, mode=self._mode)

        # Map internal pair-keyed positions to asset keys for comparison with exchange_holdings.
        # e.g. "XBTUSD" -> "XBT", "ETHUSD" -> "ETH"
        internal_assets: dict[str, float] = {
            pair[:-3]: size
            for pair, size in self._last_positions_snapshot.items()
            if pair.endswith("USD")
        }
        all_assets = sorted(set(internal_assets) | set(exchange_holdings))
        position_drift = round(
            sum(
                abs(round(float(internal_assets.get(asset, 0.0)), 8)
                    - round(float(exchange_holdings.get(asset, 0.0)), 8))
                for asset in all_assets
            ),
            8,
        )
        log_event("RECONCILIATION_POSITIONS_CHECKED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=position_drift, order_drift=0, classification="PENDING")

        internal_orders = sorted((str(v.get("pair", "")), str(v.get("side", "")), round(float(v.get("size", 0.0)), 8)) for v in self._open_orders.values())
        exchange_orders_norm = sorted((str(v.get("pair", "")).upper(), str(v.get("side", "")).lower(), round(float(v.get("size", 0.0)), 8)) for v in exchange_orders)
        order_drift = abs(len(internal_orders) - len(exchange_orders_norm))
        if order_drift == 0 and internal_orders != exchange_orders_norm:
            order_drift = sum(1 for idx in range(len(internal_orders)) if internal_orders[idx] != exchange_orders_norm[idx])
        log_event("RECONCILIATION_ORDERS_CHECKED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=position_drift, order_drift=order_drift, classification="PENDING")

        balances_match = balance_drift <= self._balance_tolerance
        positions_match = position_drift <= self._position_tolerance
        open_orders_match = float(order_drift) <= self._order_tolerance

        classification = self._classify_drift(balance_drift=balance_drift, position_drift=position_drift, order_drift=order_drift, exchange_trades=exchange_trades)
        if self._mode == "EXCHANGE" and self._strict and self._missing_cash_key_critical and exchange_cash_key_used is None:
            classification = "CRITICAL"
        log_event("RECONCILIATION_CLASSIFIED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=position_drift, order_drift=order_drift, classification=classification)

        critical = classification == "CRITICAL"
        if critical:
            log_event("RECONCILIATION_CRITICAL", level="ERROR" if self._mode == "STRICT" else "WARNING", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=position_drift, order_drift=order_drift, classification=classification)
            if self._mode == "STRICT":
                raise RuntimeError("RECONCILIATION_DRIFT_DETECTED")

        report = ReconciliationReport(
            cycle_id=event.cycle_id,
            snapshot_hash=snapshot_hash,
            balances_match=balances_match,
            positions_match=positions_match,
            open_orders_match=open_orders_match,
            balance_drift=balance_drift,
            position_drift=position_drift,
            order_drift=order_drift,
            drift_classification=classification,
            metadata={
                "mode": self._mode,
                "halt_on_critical": self._halt_on_critical,
                "internal_orders": internal_orders,
                "exchange_orders": exchange_orders_norm,
                "halt_reason": "reconciliation_critical" if (critical and self._halt_on_critical) else "",
                "critical_halt": bool(critical and self._halt_on_critical),
            },
        )

        payload = {
            "cycle_id": report.cycle_id,
            "snapshot_hash": report.snapshot_hash,
            "exchange_truth_status": "OK",
            "comparison_skipped": False,
            "balances_match": report.balances_match,
            "positions_match": report.positions_match,
            "open_orders_match": report.open_orders_match,
            "balance_drift": report.balance_drift,
            "position_drift": report.position_drift,
            "order_drift": report.order_drift,
            "drift_classification": report.drift_classification,
            "critical_halt": bool(critical and self._halt_on_critical),
            "halt_reason": "reconciliation_critical" if (critical and self._halt_on_critical) else "",
            "reconciliation_report": asdict(report),
        }
        out_event = BaseEvent(
            event_id="",
            event_type=EXCHANGE_RECONCILIATION_EVENT,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=compute_snapshot_hash(payload),
            payload=payload,
        )
        log_event("RECONCILIATION_EVENT_EMITTED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=position_drift, order_drift=order_drift, classification=classification)
        log_event("RECONCILIATION_BATCH_COMPLETE", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, balance_drift=balance_drift, position_drift=position_drift, order_drift=order_drift, classification=classification)
        return out_event

    def _exchange_truth(self, cycle_id: str) -> tuple[dict[str, float], dict[str, float], list[dict[str, Any]], list[dict[str, Any]], bool]:
        adapter = self._exchange_adapter
        if adapter is None:
            return ({"USD": 0.0}, {}, [], [], False)

        balance_unavailable = False
        if adapter is not None and hasattr(adapter, "get_balances"):
            try:
                balances_raw = adapter.get_balances(cycle_id=cycle_id)
            except BalanceUnavailable as exc:
                log_event(
                    "BALANCE_FETCH_FAILED", module="reconciliation", cycle_id=cycle_id,
                    reason_code=exc.reason,
                    message_sanitized=str(exc.details)[:120],
                )
                balance_unavailable = True
                balances_raw = {}
            except Exception as exc:
                log_event(
                    "BALANCE_FETCH_FAILED", module="reconciliation", cycle_id=cycle_id,
                    reason_code="unexpected",
                    error_class=type(exc).__name__,
                    message_sanitized=str(exc)[:120],
                )
                balance_unavailable = True
                balances_raw = {}
        else:
            balances_raw = {}

        open_orders_raw = adapter.get_open_orders(cycle_id=cycle_id) if hasattr(adapter, "get_open_orders") else []
        trades_raw = adapter.get_trades(cycle_id=cycle_id) if hasattr(adapter, "get_trades") else []

        balances = {str(k).upper(): round(float(v), 8) for k, v in sorted(dict(balances_raw).items())} if isinstance(balances_raw, Mapping) else {}

        # Normalize all Kraken X/Z-prefix asset codes to canonical form
        _before_keys = sorted(balances)
        normalized: dict[str, float] = {}
        for raw_key, val in balances.items():
            canonical = normalize_kraken_asset(raw_key)
            normalized.setdefault(canonical, val)   # first occurrence wins
        balances = normalized
        _after_keys = sorted(balances)
        if _before_keys != _after_keys:
            log_event(
                "BALANCE_NORMALIZED", module="reconciliation", cycle_id=cycle_id,
                sample_keys_before=_before_keys[:5],
                sample_keys_after=_after_keys[:5],
                mapping_applied=True,
            )

        # exchange_holdings: non-fiat asset amounts, canonical keys.
        # NEVER construct f"{asset}USD" here; holdings ≠ open positions.
        holdings: dict[str, float] = {}
        for key, value in balances.items():
            if key in FIAT_ASSETS:
                continue
            amount = round(float(value), 8)
            if amount != 0.0:
                holdings[key] = amount

        open_orders: list[dict[str, Any]] = []
        for item in list(open_orders_raw) if isinstance(open_orders_raw, list) else []:
            if not isinstance(item, Mapping):
                continue
            open_orders.append(
                {
                    "pair": str(item.get("pair", "")).upper(),
                    "side": str(item.get("side", "buy")).lower(),
                    "size": round(float(item.get("size", item.get("vol", 0.0))), 8),
                }
            )
        open_orders = sorted(open_orders, key=lambda x: (x["pair"], x["side"], x["size"]))

        trades: list[dict[str, Any]] = []
        for item in list(trades_raw) if isinstance(trades_raw, list) else []:
            if not isinstance(item, Mapping):
                continue
            trades.append({str(k): item[k] for k in sorted(item)})
        return balances, holdings, open_orders, trades, balance_unavailable

    def _get_exchange_cash_usd(self, balances: dict[str, float]) -> tuple[float, str | None]:
        resolution = resolve_cash_key(exchange_balances=balances, config=self._config)
        return round(float(resolution.exchange_cash), 8), resolution.cash_key_used

    def _maybe_bootstrap_cash(self, *, event: BaseEvent, snapshot_hash: str) -> BaseEvent | None:
        if not self._bootstrap_attempted:
            self._bootstrap_attempted = True
            log_event("STARTUP_BOOTSTRAP_BEGIN", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash)
        if self._exchange_adapter is None:
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="no_exchange_adapter")
            return None
        if not self._bootstrap_cash_enable:
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="bootstrap_disabled")
            return None
        if self._cash_bootstrapped:
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="already_bootstrapped")
            return None
        if abs(self._last_portfolio_cash) > 0.00000001:
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="internal_cash_nonzero", internal_cash=self._last_portfolio_cash)
            return None
        if bool(self._last_positions_snapshot):
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="has_positions")
            return None
        if bool(self._open_orders):
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="has_open_orders")
            return None

        exchange_balances, _, _, _, balance_unavailable = self._exchange_truth(event.cycle_id)
        if balance_unavailable:
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation",
                      cycle_id=event.cycle_id, snapshot_hash=snapshot_hash,
                      reason="balance_unavailable")
            return None
        exchange_cash, key_used = self._get_exchange_cash_usd(exchange_balances)
        if exchange_cash < self._bootstrap_cash_min_usd:
            log_event("STARTUP_BOOTSTRAP_SKIPPED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, reason="exchange_cash_below_min", exchange_cash=exchange_cash, min_usd=self._bootstrap_cash_min_usd, key_used=key_used)
            return None

        payload = {
            "cash_usd": exchange_cash,
            "source": "reconciliation_bootstrap",
            "snapshot_hash": snapshot_hash,
            "pair": "USD",
            "new_position_size": 0.0,
            "side": "FLAT",
            "cluster": "cash",
        }
        self._cash_bootstrapped = True
        log_event("STARTUP_BOOTSTRAP_APPLIED", module="reconciliation", cycle_id=event.cycle_id, snapshot_hash=snapshot_hash, internal_cash_before=self._last_portfolio_cash, exchange_cash=exchange_cash, key_used=key_used)
        return BaseEvent(
            event_id="",
            event_type=PORTFOLIO_CASH_BOOTSTRAP_REQUEST,
            timestamp=event.timestamp,
            cycle_id=event.cycle_id,
            snapshot_hash=compute_snapshot_hash(payload),
            payload=payload,
        )

    def _classify_drift(self, *, balance_drift: float, position_drift: float, order_drift: int, exchange_trades: list[dict[str, Any]]) -> str:
        if balance_drift <= self._balance_tolerance and position_drift <= self._position_tolerance and float(order_drift) <= self._order_tolerance:
            return "NONE"
        if balance_drift <= (self._balance_tolerance * 10) and position_drift <= self._position_tolerance and order_drift == 0:
            return "FEE_ROUNDING"
        if position_drift <= (self._position_tolerance * 10) and balance_drift <= (self._balance_tolerance * 10):
            return "DUST"
        if self._filled_order_ids and not exchange_trades:
            return "MISSING_FILL"
        return "CRITICAL"

    def handle_reconciliation_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RECONCILIATION_STATE_EVENT:
            return []
        return []

    def handle_exchange_reconciliation_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXCHANGE_RECONCILIATION_EVENT:
            return []
        return []
