from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from ..telemetry.logger import compute_snapshot_hash, log_event
from .clusters import cluster_for_symbol


def build_universe(
    asset_pairs: dict[str, Any],
    *,
    exclude_pairs: list[str],
    target_size: int,
    cycle_id: str | None = None,
    symbol_allowlist: list[str] | None = None,
    symbol_denylist: list[str] | None = None,
    allow_digit_prefix: bool = False,
    allowed_quotes: list[str] | None = None,
    core_pairs: list[str] | None = None,
) -> dict[str, list[dict[str, str]]]:
    excluded = {p.upper() for p in exclude_pairs}
    allowlist = {p.upper() for p in (symbol_allowlist or [])}
    denylist = {p.upper() for p in (symbol_denylist or [])}
    quotes = {q.upper() for q in (allowed_quotes or ["USD"])}
    cores = [c.upper() for c in (core_pairs or [])]

    symbols: list[str] = []
    removed_by_rule_counts: dict[str, int] = defaultdict(int)
    sample_removed: dict[str, list[str]] = defaultdict(list)

    for _, info in sorted(asset_pairs.items(), key=lambda item: str(item[0])):
        if not isinstance(info, dict):
            continue
        symbol = str(info.get("altname", "")).upper().strip()
        wsname = str(info.get("wsname", "")).upper().strip()
        if not symbol:
            continue

        keep, reason = _keep_symbol(
            symbol=symbol,
            wsname=wsname,
            info=info,
            excluded=excluded,
            allowlist=allowlist,
            denylist=denylist,
            allow_digit_prefix=allow_digit_prefix,
            allowed_quotes=quotes,
        )
        if keep:
            symbols.append(symbol)
        else:
            removed_by_rule_counts[reason] += 1
            if len(sample_removed[reason]) < 5:
                sample_removed[reason].append(symbol)

    symbols = sorted(set(symbols))[: max(0, target_size)]
    pairs = [{"symbol": s, "cluster": cluster_for_symbol(s)} for s in symbols]

    log_event(
        "UNIVERSE_FILTER_SUMMARY",
        module="universe",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash(
            {
                "input_pair_count": len(asset_pairs),
                "output_pair_count": len(pairs),
                "removed_by_rule_counts": dict(sorted(removed_by_rule_counts.items())),
                "sample_removed": {k: sorted(v) for k, v in sorted(sample_removed.items())},
                "allowed_quotes": sorted(quotes),
                "allowlist": sorted(allowlist),
                "denylist": sorted(denylist),
                "allow_digit_prefix": allow_digit_prefix,
            }
        ),
        input_pair_count=len(asset_pairs),
        output_pair_count=len(pairs),
        removed_by_rule_counts=dict(sorted(removed_by_rule_counts.items())),
        sample_removed={k: sorted(v) for k, v in sorted(sample_removed.items())},
        allowed_quotes=sorted(quotes),
        allowlist=sorted(allowlist),
        denylist=sorted(denylist),
        allow_digit_prefix=allow_digit_prefix,
    )

    for core in sorted(set(cores)):
        if core not in symbols:
            log_event(
                "UNIVERSE_CORE_MISSING",
                level="CRITICAL",
                module="universe",
                cycle_id=cycle_id,
                snapshot_hash=compute_snapshot_hash({"core": core, "reason": "missing_after_filter"}),
                core_pair=core,
                reason="missing_after_filter",
            )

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


def _keep_symbol(
    *,
    symbol: str,
    wsname: str,
    info: dict[str, Any],
    excluded: set[str],
    allowlist: set[str],
    denylist: set[str],
    allow_digit_prefix: bool,
    allowed_quotes: set[str],
) -> tuple[bool, str]:
    if symbol in denylist:
        return False, "denylist"
    if symbol in excluded:
        return False, "exclude_pairs"

    if re.match(r"^[0-9]", symbol):
        if (not allow_digit_prefix) or symbol not in allowlist:
            return False, "digit_prefix"

    if ".D" in symbol or ".D" in wsname:
        return False, "dark_pool"

    status = str(info.get("status", "online")).lower()
    if status not in {"online", ""}:
        return False, "status"

    alt = str(info.get("altname", symbol)).upper()
    quote = _extract_quote(info=info, symbol=alt, wsname=wsname)

    if quote not in allowed_quotes and symbol not in allowlist:
        return False, "quote"

    if (symbol.endswith("ZUSD") or quote == "ZUSD") and symbol not in allowlist:
        return False, "zusd_quote"

    if "USDT" in symbol or "USDT" in wsname:
        return False, "usdt"

    market_type = str(info.get("type", "spot")).lower()
    if market_type and market_type not in {"spot", ""}:
        return False, "market_type"

    ws = wsname.replace("/", "")
    if ws.startswith("."):
        return False, "invalid_symbol"

    return True, "accepted"


def _extract_quote(*, info: dict[str, Any], symbol: str, wsname: str) -> str:
    quote_raw = str(info.get("quote", "")).upper().strip()
    if quote_raw:
        return quote_raw
    if "/" in wsname:
        parts = wsname.split("/", 1)
        if len(parts) == 2:
            return parts[1].split(".", 1)[0].upper().strip()
    if symbol.endswith("USD"):
        return "USD"
    if symbol.endswith("ZUSD"):
        return "ZUSD"
    return ""
