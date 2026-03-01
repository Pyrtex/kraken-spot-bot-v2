from __future__ import annotations

import hashlib
import time
from dataclasses import asdict
from typing import Any
from collections.abc import Mapping

from ..events.base import BaseEvent
from ..events.types import BROKER_ORDER_EVENT, EXECUTION_EVENT, EXPOSURE_VALIDATED_EVENT, ORDER_INTENT_EVENT, SIZED_ORDER_INTENT_EVENT
from ..exchange.kraken_client import KrakenClient
from ..telemetry.logger import compute_snapshot_hash, log_event
from .errors import BalanceUnavailable
from .exec_sim import ExecSimConfig, simulate_dry_run
from .kraken_adapter import KrakenBrokerAdapter
from .models import BrokerFill, BrokerOrder, BrokerResult
from ..risk_guard.state import RiskGuardState
from ..global_state.state import GlobalTradingStateRef


_REQUIRED_LIVE_TOKEN = "I_UNDERSTAND_LIVE_TRADING"

_BALANCE_CACHE_MAX = 5    # max distinct cycle_ids retained in LRU cycle cache
_BALANCE_TTL_S    = 0.8   # seconds: time-based backstop across different cycle_ids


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
        self._last_reference_prices: dict[str, float] = {}
        self._idempotency_enabled = bool(config.get("KRAKEN_IDEMPOTENCY_ENABLE", True))
        self._idempotency_store: dict[str, dict[str, Any]] = {}

        self._balance_cache: dict[str, dict[str, float]] = {}
        self._balance_cache_keys: list[str] = []
        self._balance_last_ts: float = 0.0
        self._balance_last_copy: dict[str, float] = {}
        self._balance_dirty: bool = False

        self._exec_sim_cfg = ExecSimConfig(
            enable=bool(config.get("EXEC_SIM_ENABLE", True)),
            spread_bps=float(config.get("EXEC_SIM_SPREAD_BPS", 8.0)),
            slippage_bps=float(config.get("EXEC_SIM_SLIPPAGE_BPS", 5.0)),
            partial_fills=bool(config.get("EXEC_SIM_PARTIAL_FILLS", True)),
            partial_fill_count=int(config.get("EXEC_SIM_PARTIAL_FILL_COUNT", 2)),
            partial_fill_splits=str(config.get("EXEC_SIM_PARTIAL_FILL_SPLITS", "60/40")),
            fee_mode=str(config.get("EXEC_SIM_FEE_MODE", "TAKER")).upper(),
            taker_fee_rate=float(config.get("EXEC_SIM_TAKER_FEE_RATE", config.get("TAKER_FEE_RATE", 0.004))),
            maker_fee_rate=float(config.get("EXEC_SIM_MAKER_FEE_RATE", config.get("MAKER_FEE_RATE", 0.0025))),
            min_tick=float(config.get("EXEC_SIM_MIN_TICK", 0.00000001)),
            min_size=float(config.get("EXEC_SIM_MIN_SIZE", 0.00000001)),
        )

        self._adapter = KrakenBrokerAdapter(
            KrakenClient(
                max_rps=int(config.get("KRAKEN_MAX_RPS", 2)),
                timeout_seconds=int(config.get("KRAKEN_TIMEOUT_SECONDS", 10)),
                api_key=str(config.get("KRAKEN_API_KEY", "") or ""),
                api_secret=str(config.get("KRAKEN_API_SECRET", "") or ""),
            ),
            config=config,
        )
        log_event(
            "EXCHANGE_INIT",
            module="broker",
            adapter_class=type(self._adapter).__name__,
            client_class=type(self._adapter._client).__name__,
            trading_mode=self._mode,
            environment=str(config.get("BOT_ENV", "dev")),
            has_api_key=bool(str(config.get("KRAKEN_API_KEY", "")).strip()),
            has_api_secret=bool(str(config.get("KRAKEN_API_SECRET", "")).strip()),
            private_balance_capable=hasattr(self._adapter._client, "request_private"),
        )

    def validate_startup(self) -> None:
        if self._mode != "LIVE":
            return
        if not bool(self._config.get("KRAKEN_LIVE_ENABLE", False)):
            raise RuntimeError("LIVE broker mode requires KRAKEN_LIVE_ENABLE=true")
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
        order_id = self._derive_order_id(pair=pair, side=side, requested_notional=notional_usd, requested_size=order_size, order_type="market", cycle_id=event.cycle_id, snapshot_hash=source_snapshot_hash)
        order = BrokerOrder(
            pair=pair,
            side=side,
            size=order_size,
            order_type="market",
            client_order_id=order_id,
            metadata={"cluster": cluster, "direction": direction},
        )

        log_event("BROKER_RECEIVED", module="broker", cycle_id=event.cycle_id, snapshot_hash=source_snapshot_hash, pair=pair, side=side, size=order.size, mode=self._mode)

        broker_status = "FAILED"
        txids: list[str] = []
        error_detail: str | None = None
        exchange = "kraken"

        if self._is_flat(payload):
            result = self._flat_noop_result(order=order, cycle_id=event.cycle_id, cluster=cluster, source_snapshot_hash=source_snapshot_hash)
            broker_status = "FILLED"
            log_event("BROKER_FLAT_NOOP", module="broker", cycle_id=event.cycle_id, snapshot_hash=result.snapshot_hash, order_id=order_id, pair=pair, side=side, status=broker_status)
        else:
            blocked_code = self._gate_block_reason(pair=pair, direction=direction, size=order.size, notional_usd=notional_usd, risk_allowed=risk_allowed, blocked_reason=blocked_reason)
            if blocked_code is not None:
                broker_status = "BLOCKED"
                result = BrokerResult(ok=False, mode=self._mode if self._mode in {"DRY_RUN", "LIVE"} else "DRY_RUN", order=order, fills=[], error_code=blocked_code, error_message=blocked_code, snapshot_hash=compute_snapshot_hash({"blocked": blocked_code, "order": asdict(order), "cycle_id": event.cycle_id}), cycle_id=event.cycle_id, cluster=cluster)
                log_event("BROKER_BLOCKED", module="broker", cycle_id=event.cycle_id, snapshot_hash=result.snapshot_hash, order_id=order_id, pair=pair, side=side, status=broker_status, error_code=blocked_code)
            else:
                if self._mode == "LIVE":
                    if (not bool(self._config.get("KRAKEN_LIVE_ENABLE", False))) or str(self._config.get("BROKER_LIVE_CONFIRMATION_TOKEN", "")) != _REQUIRED_LIVE_TOKEN:
                        broker_status = "BLOCKED"
                        result = BrokerResult(ok=False, mode="LIVE", order=order, fills=[], error_code="live_not_confirmed", error_message="live_not_confirmed", snapshot_hash=compute_snapshot_hash({"live_not_confirmed": True, "order": asdict(order), "cycle_id": event.cycle_id}), cycle_id=event.cycle_id, cluster=cluster)
                    elif self._idempotency_enabled and order_id in self._idempotency_store:
                        record = self._idempotency_store[order_id]
                        broker_status = "DUPLICATE_SUPPRESSED"
                        txids = list(record.get("txids", []))
                        result = BrokerResult(ok=True, mode="LIVE", order=order, fills=[], error_code=None, error_message=None, snapshot_hash=str(record.get("snapshot_hash", compute_snapshot_hash(record))), cycle_id=event.cycle_id, cluster=cluster)
                        log_event("BROKER_LIVE_IDEMPOTENCY_HIT", module="broker", cycle_id=event.cycle_id, snapshot_hash=result.snapshot_hash, order_id=order_id, pair=pair, side=side, status=broker_status)
                    else:
                        live = self._live_execute(order=order, cycle_id=event.cycle_id, cluster=cluster, source_snapshot_hash=source_snapshot_hash, order_id=order_id)
                        result = live["result"]
                        broker_status = str(live["status"])
                        txids = list(live.get("txids", []))
                        error_detail = live.get("error_detail")
                        if self._idempotency_enabled and broker_status in {"SUBMITTED", "OPEN", "FILLED", "CANCELED"}:
                            self._idempotency_store[order_id] = {
                                "status": broker_status,
                                "txids": txids,
                                "snapshot_hash": result.snapshot_hash,
                                "request_fingerprint_hash": compute_snapshot_hash({"pair": pair, "side": side, "notional": notional_usd, "size": order_size, "cycle_id": event.cycle_id, "snapshot_hash": source_snapshot_hash}),
                            }
                else:
                    result = self._dry_run_execute(order=order, cycle_id=event.cycle_id, cluster=cluster, direction=direction, source_snapshot_hash=source_snapshot_hash, notional_usd=notional_usd, payload=payload)
                    broker_status = "FILLED" if result.ok else "FAILED"

        if not txids and result.fills:
            txids = sorted({fill.txid for fill in result.fills})

        broker_order_payload = {
            "order_id": order.client_order_id,
            "exchange": exchange,
            "pair": pair,
            "side": side,
            "order_type": order.order_type,
            "requested_notional": notional_usd,
            "requested_size": order.size,
            "direction": direction,
            "cluster": cluster,
            "mode": result.mode,
            "ok": result.ok,
            "status": broker_status,
            "txids": txids,
            "original_size": order.size,
            "fills": [asdict(fill) for fill in result.fills],
            "error_code": result.error_code,
            "error_detail": error_detail,
            "error_message": result.error_message,
            "snapshot_hash": result.snapshot_hash,
            "cycle_id": event.cycle_id,
            "metadata": {
                "cluster": cluster,
                "order_id": order.client_order_id,
            },
            "broker": asdict(result),
        }
        broker_order_event = BaseEvent(event_id="", event_type=BROKER_ORDER_EVENT, timestamp=event.timestamp, cycle_id=event.cycle_id, snapshot_hash=result.snapshot_hash, payload=broker_order_payload)

        log_event("BROKER_ORDER_EMITTED", module="broker", cycle_id=event.cycle_id, snapshot_hash=result.snapshot_hash, order_id=order_id, pair=pair, side=side, status=broker_status, ok=result.ok, fills_count=len(result.fills), queue_size_after=0)
        log_event("BROKER_BATCH_COMPLETE", module="broker", cycle_id=event.cycle_id, snapshot_hash=result.snapshot_hash, order_id=order_id, pair=pair, side=side, status=broker_status)
        return [broker_order_event]


    def get_balances(self, *, cycle_id: str) -> dict[str, float]:
        if self._mode != "LIVE":
            return {}

        # Layer 1 — per-cycle dedup: same cycle_id called multiple times in one event batch
        if cycle_id in self._balance_cache:
            log_event("BALANCE_CYCLE_CACHE_HIT", module="broker", cycle_id=cycle_id)
            return dict(self._balance_cache[cycle_id])

        # Layer 2 — TTL backstop: different cycle_ids arriving faster than TTL window
        now = time.monotonic()
        if (
            not self._balance_dirty
            and self._balance_last_ts > 0.0
            and (now - self._balance_last_ts) < _BALANCE_TTL_S
        ):
            log_event("BALANCE_TTL_CACHE_HIT", module="broker", cycle_id=cycle_id,
                      age_ms=int((now - self._balance_last_ts) * 1000))
            self._balance_cache[cycle_id] = dict(self._balance_last_copy)
            self._balance_cache_keys.append(cycle_id)
            if len(self._balance_cache_keys) > _BALANCE_CACHE_MAX:
                evict = self._balance_cache_keys.pop(0)
                self._balance_cache.pop(evict, None)
            return dict(self._balance_last_copy)

        # Cache miss — real adapter call with metadata check
        log_event("BALANCE_FETCH_START", module="broker", cycle_id=cycle_id,
                  exchange="kraken", mode=self._mode)
        try:
            if hasattr(self._adapter, "get_balances_with_meta"):
                meta = self._adapter.get_balances_with_meta(cycle_id=cycle_id)
                if not meta.get("balance_call_ok", False):
                    auth_ok = meta.get("auth_ok")
                    raw_error = str(meta.get("last_balance_error", "unknown"))
                    reason = (
                        BalanceUnavailable.REASON_AUTH
                        if auth_ok is False
                        else BalanceUnavailable.REASON_TRANSPORT
                    )
                    log_event(
                        "BALANCE_FETCH_FAILED", module="broker", cycle_id=cycle_id,
                        reason_code=reason,
                        error_class="KrakenAPIError",
                        message_sanitized=raw_error[:120],
                    )
                    raise BalanceUnavailable(reason=reason, details=raw_error[:120])
                result = dict(meta.get("balances", {}))
            else:
                # Legacy adapter: no rich metadata
                result = self._adapter.get_balances(cycle_id=cycle_id)
                if not result:
                    log_event("BALANCE_FETCH_SUSPECT_EMPTY", module="broker", cycle_id=cycle_id)
                    # Do not raise; allow preflight to detect deterministically
        except BalanceUnavailable:
            raise   # propagate typed error; do not swallow
        except Exception as exc:
            raw_error = str(exc)[:120]
            log_event(
                "BALANCE_FETCH_FAILED", module="broker", cycle_id=cycle_id,
                reason_code=BalanceUnavailable.REASON_TRANSPORT,
                error_class=type(exc).__name__,
                message_sanitized=raw_error,
            )
            raise BalanceUnavailable(
                reason=BalanceUnavailable.REASON_TRANSPORT, details=raw_error
            )

        # BALANCE_FETCH_OK only when result is non-empty (A5)
        if result:
            log_event(
                "BALANCE_FETCH_OK", module="broker", cycle_id=cycle_id,
                assets_count=len(result),
                has_cash=("ZUSD" in result or "USD" in result),
                cash_key=next((k for k in ("ZUSD", "USD") if k in result), None),
                source_endpoint="Balance",
            )

        self._balance_cache[cycle_id] = dict(result)
        self._balance_cache_keys.append(cycle_id)
        if len(self._balance_cache_keys) > _BALANCE_CACHE_MAX:
            evict = self._balance_cache_keys.pop(0)
            self._balance_cache.pop(evict, None)
        self._balance_last_ts = time.monotonic()
        self._balance_last_copy = dict(result)
        self._balance_dirty = False
        return dict(result)

    def invalidate_balance_cache(self, *, reason: str | None = None) -> None:
        """Force the next get_balances() call to bypass the TTL cache."""
        self._balance_dirty = True
        log_event("BALANCE_CACHE_INVALIDATED", module="broker", reason=reason)

    def get_open_orders(self, *, cycle_id: str) -> list[dict[str, Any]]:
        if self._mode != "LIVE":
            return []
        return self._adapter.get_open_orders(cycle_id=cycle_id)

    def get_trades(self, *, cycle_id: str) -> list[dict[str, Any]]:
        if self._mode != "LIVE":
            return []
        return self._adapter.get_trades(cycle_id=cycle_id)


    def get_auth_state(self, *, cycle_id: str, force_balance_call: bool = False) -> dict[str, Any]:
        api_key_present = bool(str(self._config.get("KRAKEN_API_KEY", "")).strip())
        api_secret_present = bool(str(self._config.get("KRAKEN_API_SECRET", "")).strip())
        if self._mode != "LIVE" and not force_balance_call:
            return {
                "api_key_present": api_key_present,
                "api_secret_present": api_secret_present,
                "auth_ok": None,
                "last_auth_error": None,
                "balance_call_attempted": False,
                "balance_call_ok": None,
                "last_balance_error": None,
                "balances": {},
            }
        if hasattr(self._adapter, "get_balances_with_meta"):
            info = dict(self._adapter.get_balances_with_meta(cycle_id=cycle_id))
            return {
                "api_key_present": api_key_present,
                "api_secret_present": api_secret_present,
                "auth_ok": info.get("auth_ok"),
                "last_auth_error": info.get("last_auth_error"),
                "balance_call_attempted": bool(info.get("balance_call_attempted", True)),
                "balance_call_ok": info.get("balance_call_ok"),
                "last_balance_error": info.get("last_balance_error"),
                "balances": dict(info.get("balances", {})),
                "balance_result_empty": bool(info.get("balance_result_empty", False)),
            }
        return {
            "api_key_present": api_key_present,
            "api_secret_present": api_secret_present,
            "auth_ok": None,
            "last_auth_error": None,
            "balance_call_attempted": False,
            "balance_call_ok": None,
            "last_balance_error": None,
            "balances": {},
            "balance_result_empty": False,
        }

    def get_ticker_price(self, *, pair: str, cycle_id: str) -> float:
        if self._mode != "LIVE":
            return 0.0
        if hasattr(self._adapter, "_client") and hasattr(self._adapter._client, "get_ticker"):
            ticker = self._adapter._client.get_ticker(pair=pair, cycle_id=cycle_id)
            if isinstance(ticker, Mapping):
                for key in ("c", "p", "a", "b"):
                    value = ticker.get(key)
                    if isinstance(value, (list, tuple)) and value:
                        try:
                            px = round(float(value[0]), 8)
                        except (TypeError, ValueError):
                            continue
                        if px > 0:
                            return px
            return 0.0
        return 0.0

    def handle_execution_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != EXECUTION_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
        log_event("EXECUTION_CONSUMED", module="broker", cycle_id=event.cycle_id, snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")), pair=str(payload.get("pair", "")), direction=str(payload.get("direction", "FLAT")), cluster=str(payload.get("cluster", "other")))
        return []

    def _derive_order_id(self, *, pair: str, side: str, requested_notional: float, requested_size: float, order_type: str, cycle_id: str, snapshot_hash: str) -> str:
        raw = "|".join([
            "kraken",
            pair,
            side,
            f"{round(float(requested_notional), 8):.8f}",
            f"{round(float(requested_size), 8):.8f}",
            order_type,
            cycle_id,
            snapshot_hash,
        ])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _is_flat(self, payload: dict[str, Any]) -> bool:
        direction = str(payload.get("direction", "FLAT")).upper()
        size = abs(round(float(payload.get("target_size", 0.0)), 8))
        notional = abs(round(float(payload.get("approved_notional", payload.get("notional_usd", 0.0))), 8))
        return direction == "FLAT" or size == 0.0 or notional == 0.0

    def _flat_noop_result(self, *, order: BrokerOrder, cycle_id: str, cluster: str, source_snapshot_hash: str) -> BrokerResult:
        snapshot_hash = compute_snapshot_hash({"flat_noop": True, "order": asdict(order), "cycle_id": cycle_id, "source_snapshot_hash": source_snapshot_hash, "cluster": cluster})
        return BrokerResult(ok=True, mode="DRY_RUN" if self._mode != "LIVE" else "LIVE", order=order, fills=[], error_code=None, error_message=None, snapshot_hash=snapshot_hash, cycle_id=cycle_id, cluster=cluster)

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

    def _dry_run_execute(self, *, order: BrokerOrder, cycle_id: str, cluster: str, direction: str, source_snapshot_hash: str, notional_usd: float, payload: dict[str, Any]) -> BrokerResult:
        reference_price = self._resolve_reference_price(pair=order.pair, payload=payload)
        equity_reference = round(float(payload.get("equity_reference", payload.get("total_equity", 0.0))), 8)
        log_event("EXEC_SIM_RECEIVED", module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order.client_order_id, pair=order.pair, side=order.side, status="RECEIVED", mid=reference_price, executed_size=order.size, executed_notional=notional_usd, fill_count=0)

        sim = simulate_dry_run(cfg=self._exec_sim_cfg, order=order, cycle_id=cycle_id, source_snapshot_hash=source_snapshot_hash, direction=direction, mid_price=reference_price, notional_usd=notional_usd, equity_reference=equity_reference)

        if not sim.ok:
            return BrokerResult(ok=False, mode="DRY_RUN", order=order, fills=[], error_code=sim.error_code, error_message=sim.error_message, snapshot_hash=compute_snapshot_hash({"sim_error": sim.error_code, "order": asdict(order), "cycle_id": cycle_id}), cycle_id=cycle_id, cluster=cluster)

        for event_name in ["EXEC_SIM_PRICED", "EXEC_SIM_SLIPPAGE_APPLIED", "EXEC_SIM_FEES_COMPUTED"]:
            log_event(event_name, module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order.client_order_id, pair=order.pair, side=order.side, status="FILLED", mid=sim.mid, bid=sim.bid, ask=sim.ask, final_price=sim.final_price, executed_size=sim.executed_size, executed_notional=sim.executed_notional, fee_usd=sim.fee_usd, txid=sim.txid, fill_count=len(sim.fills))
        if self._exec_sim_cfg.partial_fills:
            log_event("EXEC_SIM_PARTIAL_FILLS_APPLIED", module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order.client_order_id, pair=order.pair, side=order.side, status="FILLED", mid=sim.mid, bid=sim.bid, ask=sim.ask, final_price=sim.final_price, executed_size=sim.executed_size, executed_notional=sim.executed_notional, fee_usd=sim.fee_usd, txid=sim.txid, fill_count=len(sim.fills))

        snapshot_hash = compute_snapshot_hash({"order": asdict(order), "fills": [asdict(fill) for fill in sim.fills], "cycle_id": cycle_id, "cluster": cluster})
        log_event("EXEC_SIM_EMITTED", module="broker", cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order.client_order_id, pair=order.pair, side=order.side, status="FILLED", mid=sim.mid, bid=sim.bid, ask=sim.ask, final_price=sim.final_price, executed_size=sim.executed_size, executed_notional=sim.executed_notional, fee_usd=sim.fee_usd, txid=sim.txid, fill_count=len(sim.fills))
        return BrokerResult(ok=True, mode="DRY_RUN", order=order, fills=sim.fills, error_code=None, error_message=None, snapshot_hash=snapshot_hash, cycle_id=cycle_id, cluster=cluster)

    def _resolve_reference_price(self, *, pair: str, payload: dict[str, Any]) -> float:
        for key in ("mark_price", "reference_price", "mid_price", "price"):
            if key in payload:
                value = round(float(payload.get(key, 0.0)), 8)
                if value > 0:
                    self._last_reference_prices[pair] = value
                    return value
        return round(float(self._last_reference_prices.get(pair, 0.0)), 8)

    def _live_execute(self, *, order: BrokerOrder, cycle_id: str, cluster: str, source_snapshot_hash: str, order_id: str) -> dict[str, Any]:
        response = self._adapter.place_order_live(order_request={"pair": order.pair, "side": order.side, "order_type": order.order_type, "requested_size": order.size}, cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order_id)
        status = str(response.get("status", "FAILED"))
        txids = sorted(str(item) for item in list(response.get("txids", [])))
        fills = [BrokerFill(**item) for item in list(response.get("fills", [])) if isinstance(item, dict)]

        if bool(self._config.get("KRAKEN_ORDER_POLL_ENABLE", True)) and txids and status in {"SUBMITTED", "OPEN"}:
            max_rounds = max(1, int(self._config.get("KRAKEN_ORDER_POLL_MAX_ROUNDS", 8)))
            sleep_ms = max(1, int(self._config.get("KRAKEN_ORDER_POLL_SLEEP_MS", 250)))
            for round_idx in range(1, max_rounds + 1):
                poll = self._adapter.get_order(txid=txids[0], cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order_id, pair=order.pair, side=order.side)
                status = str(poll.get("status", status))
                log_event("KRAKEN_LIVE_POLL_ROUND", module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order_id, pair=order.pair, side=order.side, status=status, attempt=round_idx)
                if status in {"FILLED", "CANCELED"}:
                    log_event("KRAKEN_LIVE_POLL_TERMINAL", module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order_id, pair=order.pair, side=order.side, status=status, attempt=round_idx)
                    fills = self._adapter.get_fills(txids=txids, pair=order.pair, side=order.side)
                    break
                self._adapter._sleep(sleep_ms / 1000.0)

        valid_fills = [fill for fill in fills if (round(float(fill.size), 8) > 0 and round(float(fill.price), 8) > 0)]
        if status == "FILLED" and not valid_fills:
            log_event("BROKER_FILL_REJECTED", level="WARNING", module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order_id, pair=order.pair, side=order.side, status=status, reason="missing_fill_size_or_price")
            status = "OPEN"
            fills = []
        elif status == "FILLED":
            fills = valid_fills
            log_event("BROKER_FILL_NORMALIZED", module="broker", cycle_id=cycle_id, snapshot_hash=source_snapshot_hash, order_id=order_id, pair=order.pair, side=order.side, status=status, fills_count=len(fills), executed_size=round(sum(float(f.size) for f in fills), 8), avg_fill_price=round(sum(float(f.size) * float(f.price) for f in fills) / sum(float(f.size) for f in fills), 8) if fills else 0.0)

        snapshot_hash = compute_snapshot_hash({"order": asdict(order), "fills": [asdict(fill) for fill in fills], "cycle_id": cycle_id, "cluster": cluster, "status": status, "txids": txids})
        result = BrokerResult(ok=status in {"SUBMITTED", "OPEN", "CANCELED", "DUPLICATE_SUPPRESSED", "FILLED"}, mode="LIVE", order=order, fills=fills, error_code=response.get("error_code"), error_message=response.get("error_detail"), snapshot_hash=snapshot_hash, cycle_id=cycle_id, cluster=cluster)
        if result.ok:
            self.invalidate_balance_cache(reason="order_executed")
        return {"result": result, "status": status, "txids": txids, "error_detail": response.get("error_detail")}
