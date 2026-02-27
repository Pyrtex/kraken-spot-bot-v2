from __future__ import annotations

from typing import Any

from ..telemetry.logger import compute_snapshot_hash, log_event
from .clusters import cluster_for_symbol


def build_universe(
    asset_pairs: dict[str, Any],
    *,
    exclude_pairs: list[str],
    target_size: int,
    cycle_id: str | None = None,
) -> dict[str, list[dict[str, str]]]:
    excluded = {p.upper() for p in exclude_pairs}
    symbols: list[str] = []

    for _, info in asset_pairs.items():
        if not isinstance(info, dict):
            continue
        symbol = str(info.get("altname", "")).upper()
        wsname = str(info.get("wsname", "")).upper()
        status = str(info.get("status", "online")).lower()

        if not symbol:
            continue
        if not symbol.endswith("USD"):
            continue
        if "USDT" in symbol or "USDT" in wsname:
            continue
        if ".D" in symbol or ".D" in wsname:
            continue
        if status not in {"online", ""}:
            continue
        if symbol in excluded:
            continue

        symbols.append(symbol)

    symbols = sorted(set(symbols))[: max(0, target_size)]
    pairs = [{"symbol": s, "cluster": cluster_for_symbol(s)} for s in symbols]

    snapshot = {"pairs": pairs}
    log_event(
        "UNIVERSE_BUILT",
        module="universe",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash(snapshot),
        pair_count=len(pairs),
        pairs=pairs,
    )

    return {"pairs": pairs}
