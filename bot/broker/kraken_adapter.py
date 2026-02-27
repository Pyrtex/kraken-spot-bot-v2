from __future__ import annotations

from dataclasses import asdict
from typing import Any

from ..exchange.kraken_client import KrakenClient
from ..telemetry.logger import compute_snapshot_hash
from .models import BrokerFill, BrokerOrder


class KrakenBrokerAdapter:
    def __init__(self, client: KrakenClient) -> None:
        self._client = client

    def place_market_order(self, *, order: BrokerOrder, cycle_id: str, snapshot_hash: str) -> dict[str, Any]:
        ticker = self._client.get_ticker(pair=order.pair, cycle_id=cycle_id)
        ask = _extract_float(ticker.get("a"), default=0.0)
        bid = _extract_float(ticker.get("b"), default=0.0)
        price = ask if order.side == "buy" else bid
        if price <= 0:
            return {
                "ok": False,
                "error_code": "live_price_unavailable",
                "error_message": "Ticker price unavailable for LIVE market order",
                "fills": [],
            }

        cost_usd = round(order.size * price, 8)
        fill = BrokerFill(
            pair=order.pair,
            side=order.side,
            size=order.size,
            price=price,
            fee_usd=0.0,
            cost_usd=cost_usd,
            txid=f"LIVE-{compute_snapshot_hash({'snapshot_hash': snapshot_hash, 'pair': order.pair, 'side': order.side})[:16]}",
            raw={"ticker": ticker},
        )
        return {
            "ok": True,
            "error_code": None,
            "error_message": None,
            "fills": [asdict(fill)],
        }


def _extract_float(value: Any, *, default: float) -> float:
    if isinstance(value, list) and value:
        value = value[0]
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
