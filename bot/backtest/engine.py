from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .data_feed import HistoricalMarketFeeder
from .metrics import compute_expectancy, compute_max_drawdown, compute_profit_factor, compute_winrate
from ..config import BotConfig
from ..events import EQUITY_METRICS_EVENT, EXECUTION_EVENT
from ..runtime_graph import build_runtime_graph


@dataclass(frozen=True)
class BacktestResult:
    equity_curve: list[float]
    trades: list[dict[str, Any]]
    metrics: dict[str, float]
    max_drawdown: float
    profit_factor: float
    winrate: float
    expectancy: float


class BacktestRunner:
    def __init__(self, config: BotConfig) -> None:
        self._config = config
        self._equity_curve: list[float] = []
        self._trades: list[dict[str, Any]] = []
        self._positions: dict[str, dict[str, float]] = {}

    def run(self) -> BacktestResult:
        pair = str(self._config.get("TRADING_PAIR", "") or (list(self._config.get("CORE_PAIRS", ["BTCUSD"]))[0]))
        initial_equity = round(float(self._config.get("BACKTEST_INITIAL_EQUITY", 1000.0)), 8)
        self._config._values["INITIAL_CASH_USD"] = initial_equity
        strict_events = bool(self._config.require("STRICT_CONFIG")) or bool(self._config.get("STRICT_EVENTS", False))
        runtime = build_runtime_graph(config=self._config, pairs=[pair], strict_events=strict_events, bootstrap_cycle_id="backtest-bootstrap")
        runtime.oms_engine.restore_state(
            {
                "portfolio_version": 0,
                "snapshot": {
                    "cash_usd": initial_equity,
                    "positions": {},
                    "last_trade_txid": None,
                    "portfolio_version": 0,
                    "snapshot_hash": runtime.oms_engine.snapshot.snapshot_hash,
                },
                "trade_ledger": [],
            }
        )

        runtime.bus.register_handler(EQUITY_METRICS_EVENT, self._capture_equity)
        runtime.bus.register_handler(EXECUTION_EVENT, self._capture_execution)

        feeder = HistoricalMarketFeeder(config=self._config)
        for event in feeder.stream():
            runtime.bus.publish(event)
            runtime.bus.process_queue()

        max_dd = compute_max_drawdown(self._equity_curve)
        pf = compute_profit_factor(self._trades)
        winrate = compute_winrate(self._trades)
        expectancy = compute_expectancy(self._trades)
        metrics = {
            "max_drawdown": max_dd,
            "profit_factor": pf,
            "winrate": winrate,
            "expectancy": expectancy,
        }
        return BacktestResult(
            equity_curve=list(self._equity_curve),
            trades=list(self._trades),
            metrics=metrics,
            max_drawdown=max_dd,
            profit_factor=pf,
            winrate=winrate,
            expectancy=expectancy,
        )

    def _capture_equity(self, event):
        payload = dict(event.payload)
        self._equity_curve.append(round(float(payload.get("total_equity", 0.0)), 8))
        return []

    def _capture_execution(self, event):
        payload = dict(event.payload)
        if not bool(payload.get("ok", False)):
            return []
        pair = str(payload.get("pair", "")).upper()
        direction = str(payload.get("direction", "FLAT")).upper()
        qty = round(float(payload.get("executed_size", 0.0)), 8)
        if qty <= 0:
            return []
        signed_qty = qty if direction == "LONG" else -qty
        price = round(float(payload.get("fill_price", 0.0)), 8)
        fees = round(float(payload.get("notional_usd", 0.0)) * 0.0, 8)

        pos = self._positions.get(pair, {"qty": 0.0, "entry_price": 0.0})
        existing_qty = float(pos["qty"])
        existing_entry = float(pos["entry_price"])

        if existing_qty == 0 or (existing_qty > 0 and signed_qty > 0) or (existing_qty < 0 and signed_qty < 0):
            new_qty = round(existing_qty + signed_qty, 8)
            weighted = (abs(existing_qty) * existing_entry) + (abs(signed_qty) * price)
            entry = round(weighted / abs(new_qty), 8) if new_qty != 0 else 0.0
            self._positions[pair] = {"qty": new_qty, "entry_price": entry}
            return []

        close_qty = min(abs(existing_qty), abs(signed_qty))
        pnl = round((price - existing_entry) * close_qty * (1 if existing_qty > 0 else -1), 8)
        self._trades.append(
            {
                "entry_price": existing_entry,
                "exit_price": price,
                "size": round(close_qty, 8),
                "pnl": pnl,
                "fees": fees,
                "corr_id": str(payload.get("corr_id", "")),
            }
        )

        new_qty = round(existing_qty + signed_qty, 8)
        if new_qty == 0:
            self._positions[pair] = {"qty": 0.0, "entry_price": 0.0}
        else:
            self._positions[pair] = {"qty": new_qty, "entry_price": price}
        return []
