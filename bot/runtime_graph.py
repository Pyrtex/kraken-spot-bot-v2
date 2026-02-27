from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .broker import BrokerEngine
from .capital import CapitalAllocationEngine
from .equity import EquityEngine
from .events import (
    BROKER_ORDER_EVENT,
    EQUITY_METRICS_EVENT,
    EXCHANGE_RECONCILIATION_EVENT,
    EXECUTION_EVENT,
    EXPOSURE_VALIDATED_EVENT,
    GLOBAL_TRADING_STATE_EVENT,
    MARKET_EVENT,
    MTM_PRICE_EVENT,
    ORDER_INTENT_EVENT,
    ORDER_LIFECYCLE_EVENT,
    PERFORMANCE_METRICS_EVENT,
    PERSISTENCE_STATE_EVENT,
    PORTFOLIO_ACCOUNTED_EVENT,
    PORTFOLIO_UPDATE_EVENT,
    RECONCILIATION_STATE_EVENT,
    RISK_STATE_EVENT,
    SIGNAL_EVENT,
    SIZED_ORDER_INTENT_EVENT,
    EventBus,
)
from .exposure import ExposureControlEngine
from .global_state import GlobalTradingStateEngine, GlobalTradingStateRef
from .mtm import MTMEngine
from .oms import OMSEngine
from .order_lifecycle import OrderLifecycleEngine
from .performance import PerformanceEngine
from .persistence import PersistenceEngine, RuntimeStateSnapshot
from .reconciliation import ReconciliationEngine
from .risk import RiskEngine
from .risk_guard import RiskGuardEngine, RiskGuardState
from .strategy import StrategyEngine
from .telemetry.logger import compute_snapshot_hash


@dataclass
class RuntimeGraph:
    bus: EventBus
    strategy_engine: StrategyEngine
    portfolio_engine: Any
    risk_engine: RiskEngine
    broker_engine: BrokerEngine
    oms_engine: OMSEngine
    equity_engine: EquityEngine
    mtm_engine: MTMEngine
    performance_engine: PerformanceEngine
    risk_guard_engine: RiskGuardEngine
    capital_engine: CapitalAllocationEngine
    exposure_engine: ExposureControlEngine
    reconciliation_engine: ReconciliationEngine
    global_state_engine: GlobalTradingStateEngine
    order_lifecycle_engine: OrderLifecycleEngine
    persistence_engine: PersistenceEngine
    risk_guard_state: RiskGuardState
    global_state_ref: GlobalTradingStateRef


def build_runtime_graph(*, config: Any, pairs: list[str], strict_events: bool, bootstrap_cycle_id: str = "runtime-bootstrap") -> RuntimeGraph:
    from .portfolio import PortfolioEngine

    bus = EventBus(
        strict_events=strict_events,
        max_events_per_cycle=int(config.get("MAX_EVENTS_PER_CYCLE", 10_000)),
        halt_on_queue_guard=bool(config.get("HALT_ON_QUEUE_GUARD", True)),
    )

    risk_guard_state = RiskGuardState()
    global_state_ref = GlobalTradingStateRef()

    strategy_engine = StrategyEngine(config)
    portfolio_engine = PortfolioEngine(config)
    risk_engine = RiskEngine(config)
    broker_engine = BrokerEngine(config, allowed_pairs=pairs, risk_guard_state=risk_guard_state, global_state_ref=global_state_ref)
    oms_engine = OMSEngine(config)
    equity_engine = EquityEngine(config)
    mtm_engine = MTMEngine()
    performance_engine = PerformanceEngine(config)
    risk_guard_engine = RiskGuardEngine(config, state=risk_guard_state)
    capital_engine = CapitalAllocationEngine(config)
    exposure_engine = ExposureControlEngine(config)
    reconciliation_engine = ReconciliationEngine(config)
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
        loaded_state = persistence_engine.load_state(cycle_id=bootstrap_cycle_id)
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

    return RuntimeGraph(
        bus=bus,
        strategy_engine=strategy_engine,
        portfolio_engine=portfolio_engine,
        risk_engine=risk_engine,
        broker_engine=broker_engine,
        oms_engine=oms_engine,
        equity_engine=equity_engine,
        mtm_engine=mtm_engine,
        performance_engine=performance_engine,
        risk_guard_engine=risk_guard_engine,
        capital_engine=capital_engine,
        exposure_engine=exposure_engine,
        reconciliation_engine=reconciliation_engine,
        global_state_engine=global_state_engine,
        order_lifecycle_engine=order_lifecycle_engine,
        persistence_engine=persistence_engine,
        risk_guard_state=risk_guard_state,
        global_state_ref=global_state_ref,
    )
