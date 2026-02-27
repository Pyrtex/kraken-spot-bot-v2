from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..analytics.edge_metrics import (
    compute_avg_win_loss,
    compute_expectancy,
    compute_max_drawdown,
    compute_profit_factor,
    compute_sharpe_like_ratio,
    compute_trade_frequency,
    compute_winrate,
)
from ..analytics.monte_carlo import run_monte_carlo
from ..analytics.regime_breakdown import compute_regime_breakdown
from ..analytics.stress_test import run_stress_test
from ..analytics.walk_forward import run_walk_forward
from ..broker import BrokerEngine
from ..capital import CapitalAllocationEngine
from ..config import BotConfig
from ..equity import EquityEngine
from ..events import (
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
    PORTFOLIO_ACCOUNTED_EVENT,
    PORTFOLIO_CASH_BOOTSTRAP_REQUEST,
    PORTFOLIO_UPDATE_EVENT,
    RECONCILIATION_STATE_EVENT,
    RISK_STATE_EVENT,
    SIGNAL_EVENT,
    SIZED_ORDER_INTENT_EVENT,
    BaseEvent,
    EventBus,
)
from ..exposure import ExposureControlEngine
from ..global_state import GlobalTradingStateEngine, GlobalTradingStateRef
from ..mtm import MTMEngine
from ..oms import OMSEngine
from ..order_lifecycle import OrderLifecycleEngine
from ..performance import PerformanceEngine
from ..portfolio import PortfolioEngine
from ..reconciliation import ReconciliationEngine
from ..risk import RiskEngine
from ..risk_guard import RiskGuardEngine, RiskGuardState
from ..strategy import StrategyEngine
from ..telemetry.logger import compute_snapshot_hash
from .data_feed import HistoricalMarketFeeder


@dataclass(frozen=True)
class BacktestResult:
    equity_curve: list[float]
    trades: list[dict[str, Any]]
    metrics: dict[str, Any]
    max_drawdown: float
    profit_factor: float
    winrate: float
    expectancy: float
    analytics: dict[str, Any]


class _ConfigOverlay:
    def __init__(self, base: BotConfig, overrides: dict[str, Any]) -> None:
        self._base = base
        self._overrides = dict(overrides)

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._overrides:
            return self._overrides[key]
        return self._base.get(key, default)

    def require(self, key: str) -> Any:
        if key in self._overrides:
            return self._overrides[key]
        return self._base.require(key)


class BacktestRunner:
    def __init__(self, config: BotConfig) -> None:
        self._raw_config = config
        initial_equity = round(float(config.get("BACKTEST_INITIAL_EQUITY", 1000.0)), 8)
        fee_override = config.get("BACKTEST_FEE_OVERRIDE")
        slippage_override = config.get("BACKTEST_SLIPPAGE_OVERRIDE")
        overrides: dict[str, Any] = {
            "DRY_RUN": True,
            "KRAKEN_LIVE_ENABLE": False,
            "PERSISTENCE_ENABLE": False,
            "INITIAL_CASH_USD": initial_equity,
        }
        if fee_override is not None:
            overrides["EXEC_SIM_TAKER_FEE_RATE"] = float(fee_override)
            overrides["EXEC_SIM_MAKER_FEE_RATE"] = float(fee_override)
        if slippage_override is not None:
            overrides["EXEC_SIM_SLIPPAGE_BPS"] = float(slippage_override)
        self._config = _ConfigOverlay(config, overrides)

    def run(self, *, include_analytics: bool = False) -> BacktestResult:
        bus = EventBus(
            strict_events=bool(self._config.require("STRICT_CONFIG")) or bool(self._config.get("STRICT_EVENTS", False)),
            max_events_per_cycle=int(self._config.get("MAX_EVENTS_PER_CYCLE", 10_000)),
            halt_on_queue_guard=bool(self._config.get("HALT_ON_QUEUE_GUARD", True)),
        )

        pair = self._resolve_pair()

        strategy_engine = StrategyEngine(self._config)
        portfolio_engine = PortfolioEngine(self._config)
        risk_engine = RiskEngine(self._config)
        risk_guard_state = RiskGuardState()
        global_state_ref = GlobalTradingStateRef()
        broker_engine = BrokerEngine(self._config, allowed_pairs=[pair], risk_guard_state=risk_guard_state, global_state_ref=global_state_ref)
        oms_engine = OMSEngine(self._config)
        equity_engine = EquityEngine(self._config)
        mtm_engine = MTMEngine()
        performance_engine = PerformanceEngine(self._config)
        risk_guard_engine = RiskGuardEngine(self._config, state=risk_guard_state)
        capital_engine = CapitalAllocationEngine(self._config)
        exposure_engine = ExposureControlEngine(self._config)
        reconciliation_engine = ReconciliationEngine(self._config)
        global_state_engine = GlobalTradingStateEngine(self._config, state=global_state_ref)
        order_lifecycle_engine = OrderLifecycleEngine(self._config)

        capital_engine.restore_state({"last_equity": float(self._config.get("INITIAL_CASH_USD", 0.0)), "last_exposure_ratio": 0.0, "risk_halt": False})

        equity_curve: list[float] = []
        perf_snapshots: list[dict[str, float]] = []
        trades: list[dict[str, Any]] = []
        open_by_pair: dict[str, dict[str, float | str | int]] = {}
        last_price_by_pair: dict[str, float] = {}

        def capture_market_price(event: BaseEvent) -> list[BaseEvent]:
            payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
            pair_key = str(payload.get("pair", "")).upper()
            price = round(float(payload.get("price", payload.get("close", 0.0))), 8)
            if pair_key and price > 0:
                broker_engine._last_reference_prices[pair_key] = price
                last_price_by_pair[pair_key] = price
            return []

        def capture_equity(event: BaseEvent) -> list[BaseEvent]:
            payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
            equity_curve.append(round(float(payload.get("total_equity", 0.0)), 8))
            return []

        def capture_performance(event: BaseEvent) -> list[BaseEvent]:
            payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
            perf_snapshots.append(
                {
                    "total_equity": round(float(payload.get("total_equity", 0.0)), 8),
                    "drawdown_pct": round(float(payload.get("drawdown_pct", 0.0)), 8),
                    "rolling_return": round(float(payload.get("rolling_return", 0.0)), 8),
                }
            )
            return []

        def capture_trades(event: BaseEvent) -> list[BaseEvent]:
            payload = dict(event.payload) if isinstance(event.payload, Mapping) else {}
            pair_name = str(payload.get("pair", "")).upper()
            direction = str(payload.get("direction", "")).upper()
            size = round(float(payload.get("executed_size", 0.0)), 8)
            price = round(float(payload.get("fill_price", 0.0)), 8)
            fee = round(float(payload.get("fee_usd", 0.0)), 8)
            timestamp_index = int(event.timestamp)
            cluster = str(payload.get("cluster", "UNKNOWN")).upper()
            corr_id = str(payload.get("corr_id", ""))

            if pair_name and direction in {"LONG", "SHORT"} and size > 0:
                opened = open_by_pair.get(pair_name)
                if opened and str(opened.get("direction", "")) != direction:
                    signed = 1.0 if str(opened.get("direction", "")) == "LONG" else -1.0
                    pnl = round(((price - float(opened["entry_price"])) * signed * float(opened["size"])) - fee, 8)
                    trades.append(
                        {
                            "timestamp_index": timestamp_index,
                            "entry_price": float(opened["entry_price"]),
                            "exit_price": price,
                            "size": float(opened["size"]),
                            "pnl": pnl,
                            "fees": fee,
                            "corr_id": corr_id,
                            "cluster": cluster,
                        }
                    )
                open_by_pair[pair_name] = {
                    "entry_price": price,
                    "size": size,
                    "direction": direction,
                    "timestamp_index": timestamp_index,
                    "cluster": cluster,
                    "corr_id": corr_id,
                }

            if pair_name and direction == "FLAT" and size > 0 and pair_name in open_by_pair:
                opened = open_by_pair.pop(pair_name)
                signed = 1.0 if str(opened.get("direction", "")) == "LONG" else -1.0
                pnl = round(((price - float(opened["entry_price"])) * signed * float(opened["size"])) - fee, 8)
                trades.append(
                    {
                        "timestamp_index": timestamp_index,
                        "entry_price": float(opened["entry_price"]),
                        "exit_price": price,
                        "size": float(opened["size"]),
                        "pnl": pnl,
                        "fees": fee,
                        "corr_id": corr_id,
                        "cluster": cluster,
                    }
                )
            return []

        bus.register_handler(MARKET_EVENT, strategy_engine.handle_market_event)
        bus.register_handler(MARKET_EVENT, mtm_engine.handle_market_event)
        bus.register_handler(MARKET_EVENT, capture_market_price)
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
        bus.register_handler(EXECUTION_EVENT, capture_trades)
        bus.register_handler(PORTFOLIO_ACCOUNTED_EVENT, equity_engine.handle_portfolio_accounted_event)
        bus.register_handler(PORTFOLIO_ACCOUNTED_EVENT, exposure_engine.handle_portfolio_accounted_event)
        bus.register_handler(PORTFOLIO_ACCOUNTED_EVENT, reconciliation_engine.handle_portfolio_accounted_event)
        bus.register_handler(MTM_PRICE_EVENT, equity_engine.handle_mtm_price_event)
        bus.register_handler(EQUITY_METRICS_EVENT, performance_engine.handle_equity_metrics_event)
        bus.register_handler(EQUITY_METRICS_EVENT, exposure_engine.handle_equity_metrics_event)
        bus.register_handler(EQUITY_METRICS_EVENT, reconciliation_engine.handle_equity_metrics_event)
        bus.register_handler(EQUITY_METRICS_EVENT, capture_equity)
        bus.register_handler(PERFORMANCE_METRICS_EVENT, capital_engine.handle_performance_metrics_event)
        bus.register_handler(PERFORMANCE_METRICS_EVENT, risk_guard_engine.handle_performance_metrics_event)
        bus.register_handler(PERFORMANCE_METRICS_EVENT, reconciliation_engine.handle_performance_metrics_event)
        bus.register_handler(PERFORMANCE_METRICS_EVENT, global_state_engine.handle_performance_event)
        bus.register_handler(PERFORMANCE_METRICS_EVENT, capture_performance)
        bus.register_handler(RISK_STATE_EVENT, capital_engine.handle_risk_state_event)
        bus.register_handler(RISK_STATE_EVENT, risk_guard_engine.handle_risk_state_event)
        bus.register_handler(RISK_STATE_EVENT, global_state_engine.handle_risk_state_event)
        bus.register_handler(RECONCILIATION_STATE_EVENT, reconciliation_engine.handle_reconciliation_event)
        bus.register_handler(RECONCILIATION_STATE_EVENT, global_state_engine.handle_reconciliation_event)
        bus.register_handler(EXCHANGE_RECONCILIATION_EVENT, reconciliation_engine.handle_exchange_reconciliation_event)
        bus.register_handler(EXCHANGE_RECONCILIATION_EVENT, global_state_engine.handle_exchange_reconciliation_event)
        bus.register_handler(GLOBAL_TRADING_STATE_EVENT, global_state_engine.handle_global_state_event)

        feeder = HistoricalMarketFeeder(
            data_path=str(self._raw_config.require("BACKTEST_DATA_PATH")),
            pair=pair,
            start_index=int(self._raw_config.get("BACKTEST_START_INDEX", 0)),
            end_index=self._raw_config.get("BACKTEST_END_INDEX"),
        )

        for event in feeder.stream():
            bus.publish(event)
            bus.process_queue()

        for pair_name, opened in sorted(open_by_pair.items()):
            if pair_name not in last_price_by_pair:
                continue
            exit_price = round(float(last_price_by_pair[pair_name]), 8)
            signed = 1.0 if str(opened.get("direction", "")) == "LONG" else -1.0
            pnl = round(((exit_price - float(opened["entry_price"])) * signed * float(opened["size"])), 8)
            trades.append(
                {
                    "timestamp_index": int(opened.get("timestamp_index", 0)),
                    "entry_price": float(opened["entry_price"]),
                    "exit_price": exit_price,
                    "size": float(opened["size"]),
                    "pnl": pnl,
                    "fees": 0.0,
                    "corr_id": str(opened.get("corr_id", "")),
                    "cluster": str(opened.get("cluster", "UNKNOWN")),
                }
            )

        max_drawdown = compute_max_drawdown(equity_curve)
        profit_factor = compute_profit_factor(trades)
        winrate = compute_winrate(trades)
        expectancy = compute_expectancy(trades)
        metrics = {
            "max_drawdown": max_drawdown,
            "profit_factor": profit_factor,
            "winrate": winrate,
            "expectancy": expectancy,
            "perf_points": round(float(len(perf_snapshots)), 8),
            "result_hash": compute_snapshot_hash({"equity_curve": equity_curve, "trades": trades, "perf": perf_snapshots}),
        }

        analytics = self._compute_analytics(equity_curve=equity_curve, trades=trades, enabled=include_analytics)

        return BacktestResult(
            equity_curve=equity_curve,
            trades=trades,
            metrics=metrics,
            max_drawdown=max_drawdown,
            profit_factor=profit_factor,
            winrate=winrate,
            expectancy=expectancy,
            analytics=analytics,
        )

    def _compute_analytics(self, *, equity_curve: list[float], trades: list[dict[str, Any]], enabled: bool) -> dict[str, Any]:
        if not enabled:
            return {}
        initial_equity = float(self._config.get("INITIAL_CASH_USD", 0.0))
        core_metrics = {
            "expectancy": compute_expectancy(trades),
            "profit_factor": compute_profit_factor(trades),
            "winrate": compute_winrate(trades),
            "avg_win_loss": compute_avg_win_loss(trades),
            "max_drawdown": compute_max_drawdown(equity_curve),
            "sharpe_like_ratio": compute_sharpe_like_ratio(equity_curve),
            "trade_frequency": compute_trade_frequency(trades, len(equity_curve)),
        }
        regime = compute_regime_breakdown(trades)
        monte_carlo = run_monte_carlo(trades=trades, initial_equity=initial_equity, simulations=500, seed=42)
        walk_forward = run_walk_forward(trades=trades, window_size=20, step_size=10)
        stress = run_stress_test(trades=trades, fee_multiplier=1.25, slippage_multiplier=1.25)
        analytics = {
            "core_metrics": core_metrics,
            "regime_breakdown": regime,
            "monte_carlo_summary": monte_carlo,
            "walk_forward_summary": walk_forward,
            "stress_test_summary": stress,
        }
        analytics["analytics_hash"] = compute_snapshot_hash(analytics)
        return analytics

    def _resolve_pair(self) -> str:
        explicit = str(self._raw_config.get("TRADING_PAIR", "")).strip().upper()
        if explicit:
            return explicit
        core_pairs = list(self._raw_config.require("CORE_PAIRS"))
        if not core_pairs:
            raise ValueError("CORE_PAIRS must not be empty for backtest")
        return str(core_pairs[0]).upper()
