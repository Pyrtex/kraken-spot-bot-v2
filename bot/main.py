from __future__ import annotations

import os
import time

from .config import BotConfig, ConfigValidationError
from .control.fsm import resolve_control_state
from .events import BaseEvent, BROKER_ORDER_EVENT, EQUITY_METRICS_EVENT, EXCHANGE_RECONCILIATION_EVENT, EventBus, EXECUTION_EVENT, EXPOSURE_VALIDATED_EVENT, GLOBAL_TRADING_STATE_EVENT, MARKET_EVENT, MTM_PRICE_EVENT, ORDER_INTENT_EVENT, ORDER_LIFECYCLE_EVENT, PERFORMANCE_METRICS_EVENT, PERSISTENCE_STATE_EVENT, PORTFOLIO_ACCOUNTED_EVENT, PORTFOLIO_CASH_BOOTSTRAP_REQUEST, PORTFOLIO_UPDATE_EVENT, RECONCILIATION_STATE_EVENT, RISK_STATE_EVENT, SIGNAL_EVENT, SIZED_ORDER_INTENT_EVENT
from .scheduler.mtf_scheduler import MTFScheduler
from .portfolio import PortfolioEngine
from .risk import RiskEngine
from .broker import BrokerEngine
from .broker.errors import BalanceUnavailable
from .oms import OMSEngine
from .equity import EquityEngine
from .mtm import MTMEngine
from .strategy import StrategyEngine
from .performance import PerformanceEngine
from .risk_guard import RiskGuardEngine, RiskGuardState
from .capital import CapitalAllocationEngine
from .exposure import ExposureControlEngine
from .reconciliation import ReconciliationEngine
from .global_state import GlobalTradingStateEngine, GlobalTradingStateRef
from .order_lifecycle import OrderLifecycleEngine
from .telemetry.logger import compute_snapshot_hash, log_event, new_cycle_id
from .persistence import PersistenceEngine, RuntimeStateSnapshot
from .universe import build_rotation, build_universe
from .exchange.kraken_client import KrakenClient
from .reconciliation.capital_snapshot import compute_capital_snapshot, evaluate_preflight


def main() -> int:
    try:
        config = BotConfig.load()
    except ConfigValidationError as exc:
        log_event("CONFIG_ERROR", level="ERROR", module="config", reason="config_validation_failed", details=str(exc))
        return 1

    environment = str(config.get("BOT_ENV", "dev"))
    os.environ["BOT_ENV"] = environment
    os.environ["BOT_LOG_LEVEL"] = str(config.get("BOT_LOG_LEVEL", "INFO"))

    startup_cycle_id = new_cycle_id()
    bootstrap_payload = {
        "dotenv_loaded": config.meta.dotenv_loaded,
        "env_path": config.meta.env_path,
        "overrides_path": config.meta.overrides_path,
        "strict_config": config.get("STRICT_CONFIG"),
    }
    log_event("ENV_BOOTSTRAP", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash(bootstrap_payload), **bootstrap_payload)

    config_payload = {"effective_config": config.as_dict(redacted=True)}
    log_event("CONFIG_FINAL", module="config", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash(config_payload["effective_config"]), **config_payload)

    timeframes = list(config.require("MTF_TIMEFRAMES"))
    scheduler = MTFScheduler(
        timeframes=timeframes,
        primary_timeframe=int(config.require("PRIMARY_TIMEFRAME")),
        due_margin_seconds=int(config.require("MTF_DUE_MARGIN_SECONDS")),
        scheduler_margin_seconds=int(config.require("CANDLE_SCHEDULER_MARGIN_SECONDS")),
    )
    strict_events = bool(config.require("STRICT_CONFIG")) or bool(config.get("STRICT_EVENTS", False))
    bus = EventBus(
        strict_events=strict_events,
        max_events_per_cycle=int(config.get("MAX_EVENTS_PER_CYCLE", 10_000)),
        halt_on_queue_guard=bool(config.get("HALT_ON_QUEUE_GUARD", True)),
    )
    strategy_engine = StrategyEngine(config)
    portfolio_engine = PortfolioEngine(config)
    risk_engine = RiskEngine(config)

    if bool(config.require("DRY_RUN")):
        asset_pairs = {
            symbol: {"altname": symbol, "wsname": f"{symbol[:-3]}/USD", "status": "online"}
            for symbol in list(config.require("CORE_PAIRS"))
        }
    else:
        client = KrakenClient(max_rps=int(config.require("KRAKEN_MAX_RPS")), timeout_seconds=int(config.require("KRAKEN_TIMEOUT_SECONDS")))
        asset_pairs = client.get_asset_pairs(cycle_id=startup_cycle_id)

    universe_payload = build_universe(
        asset_pairs,
        exclude_pairs=list(config.require("UNIVERSE_EXCLUDE_PAIRS")),
        target_size=int(config.require("UNIVERSE_TARGET_SIZE")),
        cycle_id=startup_cycle_id,
        symbol_allowlist=list(config.get("UNIVERSE_SYMBOL_ALLOWLIST", [])),
        symbol_denylist=list(config.get("UNIVERSE_SYMBOL_DENYLIST", [])),
        allow_digit_prefix=bool(config.get("UNIVERSE_ALLOW_DIGIT_PREFIX", False)),
        allowed_quotes=list(config.get("UNIVERSE_ALLOWED_QUOTES", ["USD"])),
        core_pairs=list(config.require("CORE_PAIRS")),
    )
    rotation = build_rotation(
        universe_payload["pairs"],
        core_pairs=list(config.require("CORE_PAIRS")),
        dynamic_rotation_size=int(config.require("DYNAMIC_ROTATION_SIZE")),
        dynamic_min=int(config.require("DYNAMIC_MIN")),
        cluster_enabled=bool(config.require("CLUSTER_ENABLED")),
        cluster_max_per_cluster=int(config.require("CLUSTER_MAX_PER_CLUSTER")),
        cluster_strict_mode=bool(config.require("CLUSTER_STRICT_MODE")),
        cycle_id=startup_cycle_id,
    )
    pairs = rotation["active_pairs"]
    cluster_by_pair = {item["symbol"]: item["cluster"] for item in universe_payload["pairs"]}

    risk_guard_state = RiskGuardState()
    global_state_ref = GlobalTradingStateRef()
    broker_engine = BrokerEngine(config, allowed_pairs=pairs, risk_guard_state=risk_guard_state, global_state_ref=global_state_ref)
    oms_engine = OMSEngine(config)
    equity_engine = EquityEngine(config)
    mtm_engine = MTMEngine()
    performance_engine = PerformanceEngine(config)
    risk_guard_engine = RiskGuardEngine(config, state=risk_guard_state)
    capital_engine = CapitalAllocationEngine(config)
    exposure_engine = ExposureControlEngine(config)
    reconciliation_engine = ReconciliationEngine(config, exchange_adapter=broker_engine)
    global_state_engine = GlobalTradingStateEngine(config, state=global_state_ref)
    order_lifecycle_engine = OrderLifecycleEngine(config)
    def _build_runtime_snapshot(*, cycle_id: str, source_snapshot_hash: str) -> RuntimeStateSnapshot:
        payload = {
            "portfolio_state": oms_engine.export_state(),
            "equity_state": equity_engine.export_state(),
            "performance_state": performance_engine.export_state(),
            "risk_state": risk_guard_engine.export_state(),
            "global_state": global_state_engine.export_state(),
            "capital_state": capital_engine.export_state(),
            "exposure_state": exposure_engine.export_state(),
            "lifecycle_state": order_lifecycle_engine.export_state(),
            "metadata": {"cycle_id": cycle_id, "source_snapshot_hash": source_snapshot_hash},
        }
        return RuntimeStateSnapshot(snapshot_hash=compute_snapshot_hash(payload), **payload)

    persistence_engine = PersistenceEngine(config, state_provider=_build_runtime_snapshot)
    if bool(config.get("PERSISTENCE_ENABLE", True)):
        loaded_state = persistence_engine.load_state(cycle_id=startup_cycle_id)
        if loaded_state is not None:
            oms_engine.restore_state(loaded_state.portfolio_state)
            equity_engine.restore_state(loaded_state.equity_state)
            performance_engine.restore_state(loaded_state.performance_state)
            risk_guard_engine.restore_state(loaded_state.risk_state)
            global_state_engine.restore_state(loaded_state.global_state)
            capital_engine.restore_state(loaded_state.capital_state)
            exposure_engine.restore_state(loaded_state.exposure_state)
            order_lifecycle_engine.restore_state(loaded_state.lifecycle_state)
    bus.register_handler(MARKET_EVENT, strategy_engine.handle_market_event)
    bus.register_handler(MARKET_EVENT, mtm_engine.handle_market_event)
    bus.register_handler(SIGNAL_EVENT, portfolio_engine.handle_signal_event)
    bus.register_handler(PORTFOLIO_UPDATE_EVENT, risk_engine.handle_portfolio_update_event)
    bus.register_handler(ORDER_INTENT_EVENT, capital_engine.handle_order_intent_event)
    bus.register_handler(SIZED_ORDER_INTENT_EVENT, exposure_engine.handle_sized_order_intent_event)
    bus.register_handler(SIZED_ORDER_INTENT_EVENT, global_state_engine.handle_sized_order_intent_event)
    bus.register_handler(EXPOSURE_VALIDATED_EVENT, broker_engine.handle_exposure_validated_event)
    bus.register_handler(BROKER_ORDER_EVENT, order_lifecycle_engine.handle_broker_event)
    bus.register_handler(BROKER_ORDER_EVENT, reconciliation_engine.handle_broker_order_event)
    bus.register_handler(ORDER_LIFECYCLE_EVENT, order_lifecycle_engine.handle_lifecycle_event)
    bus.register_handler(EXECUTION_EVENT, oms_engine.handle_execution_event)
    bus.register_handler(PORTFOLIO_CASH_BOOTSTRAP_REQUEST, oms_engine.handle_portfolio_cash_bootstrap_request)
    bus.register_handler(PORTFOLIO_ACCOUNTED_EVENT, equity_engine.handle_portfolio_accounted_event)
    bus.register_handler(PORTFOLIO_ACCOUNTED_EVENT, exposure_engine.handle_portfolio_accounted_event)
    bus.register_handler(PORTFOLIO_ACCOUNTED_EVENT, reconciliation_engine.handle_portfolio_accounted_event)
    bus.register_handler(MTM_PRICE_EVENT, equity_engine.handle_mtm_price_event)
    bus.register_handler(EQUITY_METRICS_EVENT, performance_engine.handle_equity_metrics_event)
    bus.register_handler(EQUITY_METRICS_EVENT, exposure_engine.handle_equity_metrics_event)
    bus.register_handler(EQUITY_METRICS_EVENT, reconciliation_engine.handle_equity_metrics_event)
    bus.register_handler(PERFORMANCE_METRICS_EVENT, capital_engine.handle_performance_metrics_event)
    bus.register_handler(PERFORMANCE_METRICS_EVENT, risk_guard_engine.handle_performance_metrics_event)
    bus.register_handler(PERFORMANCE_METRICS_EVENT, reconciliation_engine.handle_performance_metrics_event)
    bus.register_handler(PERFORMANCE_METRICS_EVENT, global_state_engine.handle_performance_event)
    bus.register_handler(RISK_STATE_EVENT, capital_engine.handle_risk_state_event)
    bus.register_handler(RISK_STATE_EVENT, risk_guard_engine.handle_risk_state_event)
    bus.register_handler(RISK_STATE_EVENT, global_state_engine.handle_risk_state_event)
    bus.register_handler(RECONCILIATION_STATE_EVENT, reconciliation_engine.handle_reconciliation_event)
    if bool(config.get("PERSISTENCE_ENABLE", True)):
        bus.register_handler(RECONCILIATION_STATE_EVENT, persistence_engine.handle_reconciliation_event)
    bus.register_handler(RECONCILIATION_STATE_EVENT, global_state_engine.handle_reconciliation_event)
    bus.register_handler(EXCHANGE_RECONCILIATION_EVENT, reconciliation_engine.handle_exchange_reconciliation_event)
    bus.register_handler(EXCHANGE_RECONCILIATION_EVENT, global_state_engine.handle_exchange_reconciliation_event)
    bus.register_handler(GLOBAL_TRADING_STATE_EVENT, global_state_engine.handle_global_state_event)
    if bool(config.get("PERSISTENCE_ENABLE", True)):
        bus.register_handler(PERSISTENCE_STATE_EVENT, persistence_engine.handle_persistence_state_event)


    trading_mode = str(config.get("TRADING_MODE", "PAPER")).upper()
    strict_mode = trading_mode == "LIVE_STRICT"
    forced_overlay = []
    if strict_mode:
        forced_overlay = [
            "RECONCILIATION_MISSING_CASH_KEY_CRITICAL=true",
            "STARTUP_FAILFAST_ON_CREDS_MISSING=true",
            "STARTUP_FAILFAST_ON_AUTH_FAILED=true",
            "STARTUP_FAILFAST_ON_PREFLIGHT_FAIL=true",
        ]

    # Always attempt Balance fetch when TRADING_MODE is LIVE/LIVE_STRICT so
    # CAPITAL_PREFLIGHT has accurate balance diagnostics regardless of universe state.
    force_balance = trading_mode in {"LIVE", "LIVE_STRICT"}
    auth_state = broker_engine.get_auth_state(cycle_id=startup_cycle_id, force_balance_call=force_balance)
    balance_call_attempted = bool(auth_state.get("balance_call_attempted", False))
    balance_call_ok = auth_state.get("balance_call_ok")  # True / False / None
    last_balance_error = auth_state.get("last_balance_error")
    balance_result_empty = bool(auth_state.get("balance_result_empty", False))

    # Use balances captured during the preflight Balance call when successful;
    # fall back to broker get_balances() for non-LIVE modes (returns {} there).
    if balance_call_attempted and balance_call_ok:
        balances: dict[str, float] = dict(auth_state.get("balances", {}))
    else:
        try:
            balances = broker_engine.get_balances(cycle_id=startup_cycle_id)
        except BalanceUnavailable as exc:
            log_event(
                "STARTUP_BALANCE_UNAVAILABLE", level="WARNING", module="main",
                cycle_id=startup_cycle_id,
                reason_code=exc.reason,
                details=exc.details[:120],
            )
            balances = {}

    capital_snapshot = compute_capital_snapshot(exchange_balances=balances, config=config)
    balance_keys_sample = list(balances.keys())[:5]
    required_cores = {str(p).upper() for p in list(config.require("CORE_PAIRS"))}
    core_ready = bool(config.get("STARTUP_ALLOW_CORE_EMPTY", False)) or required_cores.issubset(set(rotation.get("core", [])))
    min_cash = round(float(config.get("STARTUP_PREFLIGHT_MIN_CASH_USD", config.get("STARTUP_BOOTSTRAP_MIN_CASH_USD", 10.0))), 8)
    preflight_status, fail_reasons = evaluate_preflight(
        config=config,
        trading_mode=trading_mode,
        api_key_present=bool(auth_state.get("api_key_present", False)),
        api_secret_present=bool(auth_state.get("api_secret_present", False)),
        auth_ok=auth_state.get("auth_ok"),
        snapshot=capital_snapshot,
        require_auth=trading_mode in {"LIVE", "LIVE_STRICT"},
        require_creds=trading_mode in {"LIVE", "LIVE_STRICT"},
        min_cash_usd=min_cash,
        core_ready=core_ready,
        balance_call_attempted=balance_call_attempted,
        balance_call_ok=balance_call_ok,
        balance_empty_response=balance_result_empty,
    )

    log_event(
        "CAPITAL_PREFLIGHT",
        module="main",
        cycle_id=startup_cycle_id,
        snapshot_hash=compute_snapshot_hash({"status": preflight_status, "reasons": fail_reasons, "mode": trading_mode}),
        trading_mode=trading_mode,
        environment=environment,
        exchange_name="kraken",
        api_key_present=bool(auth_state.get("api_key_present", False)),
        api_secret_present=bool(auth_state.get("api_secret_present", False)),
        auth_ok=("unknown" if auth_state.get("auth_ok") is None else bool(auth_state.get("auth_ok"))),
        last_auth_error=auth_state.get("last_auth_error"),
        balance_call_attempted=balance_call_attempted,
        balance_call_ok=(balance_call_ok if balance_call_attempted else None),
        last_balance_error=last_balance_error,
        balance_keys_sample=balance_keys_sample,
        cash_key_resolved=capital_snapshot.cash_key_resolved,
        cash_key_candidates=capital_snapshot.cash_key_candidates,
        cash_key_reason=capital_snapshot.cash_key_reason,
        balance_snapshot={
            "total_equity_usd": capital_snapshot.total_equity_usd,
            "cash_available_usd": capital_snapshot.cash_available_usd,
            "notional_usd": capital_snapshot.notional_usd,
            "dust_usd": capital_snapshot.dust_usd,
        },
        capital_state={
            "risk_halt": bool(fail_reasons),
            "halt_reason": fail_reasons[0] if fail_reasons else "",
        },
        preflight_status=preflight_status,
        fail_reasons=fail_reasons,
    )

    log_event(
        "MODE_EFFECTIVE",
        module="main",
        cycle_id=startup_cycle_id,
        snapshot_hash=compute_snapshot_hash({"trading_mode": trading_mode, "strict": strict_mode, "status": preflight_status}),
        trading_mode=trading_mode,
        strict=strict_mode,
        forced_overlay_applied=forced_overlay,
        preflight_status=preflight_status,
    )

    if preflight_status == "FAIL":
        if trading_mode == "LIVE_STRICT" and bool(config.get("STARTUP_FAILFAST_ON_PREFLIGHT_FAIL", True)):
            log_event("PREFLIGHT_ABORTED", level="CRITICAL", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash({"reasons": fail_reasons}), reasons=fail_reasons)
            return 2
        if trading_mode == "LIVE":
            log_event("PREFLIGHT_FAILED", level="WARNING", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash({"reasons": fail_reasons}), reasons=fail_reasons)
        _BALANCE_HALT_REASONS = {
            "NO_API_CREDS", "AUTH_FAILED", "BALANCE_EMPTY_RESPONSE",
            "BALANCE_CALL_FAILED", "CASH_KEY_MISSING", "CASH_BALANCE_ZERO", "EQUITY_ZERO",
        }
        halt_reason = (
            "BALANCE_UNAVAILABLE"
            if any(r in _BALANCE_HALT_REASONS for r in fail_reasons)
            else "CAPITAL"
        )
        global_state_ref.apply(
            trading_enabled=False,
            halt_reason=halt_reason,
            snapshot_hash=compute_snapshot_hash({"reason": halt_reason, "reasons": fail_reasons}),
        )

    if bool(config.get("STARTUP_BOOTSTRAP_ENABLE", False)) and (not bool(config.require("DRY_RUN"))):
        bootstrap_payload = {"pairs": pairs, "mode": "LIVE"}
        log_event("STARTUP_BOOTSTRAP_BEGIN", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash(bootstrap_payload), **bootstrap_payload)

        exchange_cash = capital_snapshot.cash_available_usd
        exchange_key = capital_snapshot.cash_key_resolved

        min_cash_bootstrap = round(float(config.get("STARTUP_BOOTSTRAP_MIN_CASH_USD", 10.0)), 8)
        if exchange_cash >= min_cash_bootstrap:
            bus.publish(
                BaseEvent(
                    event_id="",
                    event_type=PORTFOLIO_CASH_BOOTSTRAP_REQUEST,
                    timestamp=0,
                    cycle_id=startup_cycle_id,
                    snapshot_hash=compute_snapshot_hash({"cash_usd": exchange_cash, "source": "startup_bootstrap"}),
                    payload={"cash_usd": exchange_cash, "source": "startup_bootstrap", "snapshot_hash": compute_snapshot_hash({"cash_usd": exchange_cash, "source": "startup_bootstrap"})},
                )
            )

        if bool(config.get("PRICE_FEED_ENABLE", False)):
            for pair in pairs:
                ticker_price = broker_engine.get_ticker_price(pair=pair, cycle_id=startup_cycle_id)
                if ticker_price <= 0:
                    log_event("PRICE_FEED_STALE", level="WARNING", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash({"pair": pair, "reason": "missing_ticker"}), pair=pair, age_seconds=int(config.get("PRICE_FEED_STALE_MAX_SECONDS", 120)))
                    continue
                mtm_payload = {"pair": pair, "price": ticker_price, "timeframe": 0, "snapshot_hash": compute_snapshot_hash({"pair": pair, "price": ticker_price, "source": "startup_ticker"})}
                bus.publish(BaseEvent(event_id="", event_type=MTM_PRICE_EVENT, timestamp=0, cycle_id=startup_cycle_id, snapshot_hash=mtm_payload["snapshot_hash"], payload=mtm_payload))
                log_event("PRICE_FEED_UPDATED", module="main", cycle_id=startup_cycle_id, snapshot_hash=mtm_payload["snapshot_hash"], pair=pair, price=ticker_price, price_source="ticker")

        bus.process_queue()
        log_event("STARTUP_BOOTSTRAP_APPLIED", module="main", cycle_id=startup_cycle_id, snapshot_hash=compute_snapshot_hash({"exchange_cash": exchange_cash, "exchange_key": exchange_key}), exchange_cash=exchange_cash, exchange_key=exchange_key)

    if bool(config.require("STRICT_CONFIG")):
        broker_engine.validate_startup()
        required = [MARKET_EVENT, SIGNAL_EVENT, PORTFOLIO_UPDATE_EVENT, ORDER_INTENT_EVENT, SIZED_ORDER_INTENT_EVENT, EXPOSURE_VALIDATED_EVENT, BROKER_ORDER_EVENT, ORDER_LIFECYCLE_EVENT, EXECUTION_EVENT, RECONCILIATION_STATE_EVENT, EXCHANGE_RECONCILIATION_EVENT, GLOBAL_TRADING_STATE_EVENT]
        if bool(config.get("PERSISTENCE_ENABLE", True)):
            required.extend([PERSISTENCE_STATE_EVENT])
        if bool(config.get("STRICT_EVENTS", False)):
            required.extend([PORTFOLIO_ACCOUNTED_EVENT, MTM_PRICE_EVENT, EQUITY_METRICS_EVENT, PERFORMANCE_METRICS_EVENT, RISK_STATE_EVENT, EXPOSURE_VALIDATED_EVENT, BROKER_ORDER_EVENT, ORDER_LIFECYCLE_EVENT, RECONCILIATION_STATE_EVENT, EXCHANGE_RECONCILIATION_EVENT, GLOBAL_TRADING_STATE_EVENT])
            if bool(config.get("PERSISTENCE_ENABLE", True)):
                required.extend([PERSISTENCE_STATE_EVENT])
        bus.ensure_handlers(required)

    poll_interval = max(1, min(timeframes))
    max_cycles = int(config.require("BOT_MAX_CYCLES"))
    cycles_done = 0

    while max_cycles <= 0 or cycles_done < max_cycles:
        cycle_id = new_cycle_id()
        now_ts = int(time.time())

        log_event("MTF_CYCLE_START", module="scheduler", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash({"pairs": pairs, "timeframes": timeframes}), pair="*", timeframe=0)

        runtime_flags = {"manual_override": None, "emergency_halt": False}
        control_inputs_payload = {
            "strategy_preset": config.require("STRATEGY_PRESET"),
            "manual_override": runtime_flags["manual_override"],
            "emergency_halt": runtime_flags["emergency_halt"],
        }
        log_event("CONTROL_INPUTS", module="control", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(control_inputs_payload), **control_inputs_payload)

        control = resolve_control_state(config, runtime_flags)
        control_final_payload = {
            "effective_state": control.effective_state.value,
            "effective_preset": control.effective_preset,
            "source": control.source,
        }
        log_event("CONTROL_FINAL", module="control", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(control_final_payload), **control_final_payload)

        due_items = scheduler.due(now_ts=now_ts, pairs=pairs)
        for due in due_items:
            due_payload = {
                "pair": due.pair,
                "timeframe": due.timeframe,
                "due_start_ts": due.due_start_ts,
                "due_close_ts": due.due_close_ts,
            }
            log_event("MTF_DUE", module="scheduler", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(due_payload), **due_payload)
            fetch_payload = {"pair": due.pair, "timeframe": due.timeframe}
            log_event("MTF_FETCH", module="scheduler", cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(fetch_payload), **fetch_payload)
            if bool(config.require("DRY_RUN")):
                candles = [
                    {"close": "100.0"},
                    {"close": "100.0"},
                ]
            else:
                candles = client.get_ohlc(pair=due.pair, interval=max(1, due.timeframe // 60), cycle_id=cycle_id)

            market_payload = {
                "pair": due.pair,
                "timeframe": due.timeframe,
                "due_start_ts": due.due_start_ts,
                "due_close_ts": due.due_close_ts,
                "cluster": cluster_by_pair.get(due.pair, "other"),
                "candles": candles[-2:] if len(candles) >= 2 else candles,
            }
            market_payload["snapshot_hash"] = compute_snapshot_hash(market_payload)
            bus.publish(
                BaseEvent(
                    event_id="",
                    event_type=MARKET_EVENT,
                    timestamp=due.due_close_ts,
                    cycle_id=cycle_id,
                    snapshot_hash=market_payload["snapshot_hash"],
                    payload=market_payload,
                )
            )

        bus.process_queue()

        cycles_done += 1
        if max_cycles <= 0 or cycles_done < max_cycles:
            next_tick = ((now_ts // poll_interval) + 1) * poll_interval
            sleep_for = max(0, next_tick - int(time.time()))
            time.sleep(sleep_for)

    return 0



if __name__ == "__main__":
    raise SystemExit(main())
