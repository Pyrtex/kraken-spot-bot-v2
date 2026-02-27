from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .models import BrokerFill, BrokerOrder


@dataclass(frozen=True)
class ExecSimConfig:
    enable: bool
    spread_bps: float
    slippage_bps: float
    partial_fills: bool
    partial_fill_count: int
    partial_fill_splits: str
    fee_mode: str
    taker_fee_rate: float
    maker_fee_rate: float
    min_tick: float
    min_size: float


@dataclass(frozen=True)
class ExecSimResult:
    ok: bool
    fills: list[BrokerFill]
    error_code: str | None
    error_message: str | None
    mid: float
    bid: float
    ask: float
    final_price: float
    executed_size: float
    executed_notional: float
    fee_usd: float
    txid: str


def _norm8(value: float) -> float:
    return round(float(value), 8)


def _quantize(value: float, quantum: float) -> float:
    q = quantum if quantum > 0 else 0.00000001
    return _norm8(round(value / q) * q)


def _parse_splits(text: str) -> list[float]:
    cleaned = str(text).strip()
    if not cleaned:
        return [1.0]
    parts = [item.strip() for item in cleaned.split("/") if item.strip()]
    if not parts:
        return [1.0]
    values: list[float] = []
    for item in parts:
        try:
            values.append(max(0.0, float(item)))
        except ValueError:
            values.append(0.0)
    total = sum(values)
    if total <= 0:
        return [1.0]
    return [_norm8(item / total) for item in values]


def _expand_splits(base: list[float], count: int) -> list[float]:
    n = max(1, int(count))
    if n <= len(base):
        trimmed = base[:n]
        total = sum(trimmed)
        if total <= 0:
            return [1.0]
        return [_norm8(item / total) for item in trimmed]

    result = list(base)
    allocated = sum(result)
    remain_parts = n - len(result)
    remain = max(0.0, 1.0 - allocated)
    each = _norm8(remain / remain_parts) if remain_parts > 0 else 0.0
    for _ in range(remain_parts):
        result.append(each)
    total = sum(result)
    if total <= 0:
        return [1.0]
    return [_norm8(item / total) for item in result]


def simulate_dry_run(*, cfg: ExecSimConfig, order: BrokerOrder, cycle_id: str, source_snapshot_hash: str, direction: str, mid_price: float, notional_usd: float, equity_reference: float) -> ExecSimResult:
    if (not cfg.enable) or mid_price <= 0:
        return ExecSimResult(
            ok=False,
            fills=[],
            error_code="missing_price",
            error_message="missing_price",
            mid=0.0,
            bid=0.0,
            ask=0.0,
            final_price=0.0,
            executed_size=0.0,
            executed_notional=0.0,
            fee_usd=0.0,
            txid="",
        )

    mid = _norm8(mid_price)
    spread = _norm8(mid * (cfg.spread_bps / 10000.0))
    bid = _quantize(mid - (spread / 2.0), cfg.min_tick)
    ask = _quantize(mid + (spread / 2.0), cfg.min_tick)
    base_price = ask if order.side == "buy" else bid

    slip = _norm8(base_price * (cfg.slippage_bps / 10000.0))
    denom = equity_reference if equity_reference > 0 else 0.000000000001
    impact_factor = max(0.0, min(1.0, _norm8(abs(notional_usd) / denom)))
    impact_slip = _norm8(base_price * (impact_factor * (cfg.slippage_bps / 10000.0)))

    if order.side == "buy":
        final_price = _quantize(max(cfg.min_tick, base_price + slip + impact_slip), cfg.min_tick)
    else:
        final_price = _quantize(max(cfg.min_tick, base_price - slip - impact_slip), cfg.min_tick)

    if order.size <= 0:
        return ExecSimResult(
            ok=True,
            fills=[],
            error_code=None,
            error_message=None,
            mid=mid,
            bid=bid,
            ask=ask,
            final_price=final_price,
            executed_size=0.0,
            executed_notional=0.0,
            fee_usd=0.0,
            txid="",
        )

    total_size = _quantize(order.size, cfg.min_size)
    if total_size <= 0:
        total_size = _quantize(cfg.min_size, cfg.min_size)

    if cfg.partial_fills:
        base_splits = _parse_splits(cfg.partial_fill_splits)
        splits = _expand_splits(base_splits, cfg.partial_fill_count)
    else:
        splits = [1.0]

    sizes: list[float] = []
    remaining = total_size
    for idx, ratio in enumerate(splits):
        if idx == len(splits) - 1:
            part = _quantize(remaining, cfg.min_size)
        else:
            part = _quantize(total_size * ratio, cfg.min_size)
            if part > remaining:
                part = remaining
            remaining = _norm8(remaining - part)
        sizes.append(part)
    fill_sizes = [size for size in sizes if size > 0]
    if not fill_sizes:
        fill_sizes = [total_size]

    executed_size = _norm8(sum(fill_sizes))
    executed_notional = _norm8(executed_size * final_price)
    fee_rate = cfg.taker_fee_rate if cfg.fee_mode == "TAKER" else cfg.maker_fee_rate
    total_fee = _norm8(abs(executed_notional) * fee_rate)

    txid_seed = f"{cycle_id}|{source_snapshot_hash}|{order.pair}|{direction}|{final_price}|{executed_size}"
    txid = "dry_" + hashlib.sha1(txid_seed.encode("utf-8")).hexdigest()[:16]

    fills: list[BrokerFill] = []
    remaining_fee = total_fee
    for index, size in enumerate(fill_sizes):
        cost = _norm8(size * final_price)
        if index == len(fill_sizes) - 1:
            fee = _norm8(remaining_fee)
        else:
            fee = _norm8(total_fee * (size / executed_size)) if executed_size > 0 else 0.0
            remaining_fee = _norm8(remaining_fee - fee)
        fills.append(
            BrokerFill(
                pair=order.pair,
                side=order.side,
                size=size,
                price=final_price,
                fee_usd=fee,
                cost_usd=cost,
                txid=f"{txid}_{index + 1}",
                raw={
                    "mode": "DRY_RUN",
                    "mid": mid,
                    "bid": bid,
                    "ask": ask,
                    "spread_bps": cfg.spread_bps,
                    "slippage_bps": cfg.slippage_bps,
                },
            )
        )

    return ExecSimResult(
        ok=True,
        fills=fills,
        error_code=None,
        error_message=None,
        mid=mid,
        bid=bid,
        ask=ask,
        final_price=final_price,
        executed_size=executed_size,
        executed_notional=executed_notional,
        fee_usd=total_fee,
        txid=txid,
    )
