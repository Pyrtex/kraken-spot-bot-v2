from __future__ import annotations

from collections import Counter
from typing import Any

from ..telemetry.logger import compute_snapshot_hash, log_event


def rotation_snapshot(
    universe: list[dict[str, str]],
    *,
    core_pairs: list[str],
    dynamic_rotation_size: int,
    dynamic_min: int,
    cluster_enabled: bool,
    cluster_max_per_cluster: int,
    cluster_strict_mode: bool,
    result: dict[str, list[str]],
) -> dict[str, Any]:
    universe_symbols = sorted({item["symbol"] for item in universe})
    symbol_to_cluster = {item["symbol"]: item.get("cluster", "other") for item in universe}
    return {
        "symbols": universe_symbols,
        "clusters": {k: symbol_to_cluster[k] for k in sorted(symbol_to_cluster)},
        "config": {
            "dynamic_rotation_size": dynamic_rotation_size,
            "dynamic_min": dynamic_min,
            "cluster_enabled": cluster_enabled,
            "cluster_max_per_cluster": cluster_max_per_cluster,
            "cluster_strict_mode": cluster_strict_mode,
            "core_pairs": [c.upper() for c in core_pairs],
        },
        "result": result,
    }


def build_rotation(
    universe: list[dict[str, str]],
    *,
    core_pairs: list[str],
    dynamic_rotation_size: int,
    dynamic_min: int,
    cluster_enabled: bool,
    cluster_max_per_cluster: int,
    cluster_strict_mode: bool,
    cycle_id: str | None = None,
) -> dict[str, list[str]]:
    universe_symbols = sorted({item["symbol"] for item in universe})
    symbol_to_cluster = {item["symbol"]: item.get("cluster", "other") for item in universe}

    core_unique = []
    seen: set[str] = set()
    for p in core_pairs:
        sym = p.upper()
        if sym in seen:
            continue
        if sym in universe_symbols:
            core_unique.append(sym)
            seen.add(sym)

    log_event(
        "ROTATION_CORE",
        module="universe",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash({"core": core_unique}),
        core=core_unique,
        cluster_counts=dict(Counter(symbol_to_cluster.get(s, "other") for s in core_unique)),
    )

    candidates = [s for s in universe_symbols if s not in seen]
    dynamic: list[str] = []
    cluster_counts: Counter[str] = Counter(symbol_to_cluster.get(s, "other") for s in core_unique)

    for sym in candidates:
        if len(dynamic) >= dynamic_rotation_size:
            break
        cluster = symbol_to_cluster.get(sym, "other")
        if cluster_enabled and cluster_counts[cluster] >= cluster_max_per_cluster:
            if cluster_strict_mode:
                continue
            # non-strict: allow overflow only if no other clusters can fill target deterministically
            remaining = [c for c in candidates if c not in dynamic and c != sym]
            has_alternative = any(cluster_counts[symbol_to_cluster.get(c, "other")] < cluster_max_per_cluster for c in remaining)
            if has_alternative:
                continue
        dynamic.append(sym)
        cluster_counts[cluster] += 1

    if len(dynamic) < dynamic_min:
        for sym in candidates:
            if sym in dynamic:
                continue
            if len(dynamic) >= dynamic_min:
                break
            dynamic.append(sym)
            cluster_counts[symbol_to_cluster.get(sym, "other")] += 1

    dynamic = dynamic[:dynamic_rotation_size]

    log_event(
        "ROTATION_DYNAMIC",
        module="universe",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash({"dynamic": dynamic}),
        dynamic=dynamic,
        cluster_counts=dict(cluster_counts),
    )

    active_pairs = core_unique + [s for s in dynamic if s not in core_unique]
    result = {
        "core": core_unique,
        "dynamic": dynamic,
        "active_pairs": active_pairs,
    }
    snap = rotation_snapshot(
        universe,
        core_pairs=core_pairs,
        dynamic_rotation_size=dynamic_rotation_size,
        dynamic_min=dynamic_min,
        cluster_enabled=cluster_enabled,
        cluster_max_per_cluster=cluster_max_per_cluster,
        cluster_strict_mode=cluster_strict_mode,
        result=result,
    )
    log_event(
        "ROTATION_RESULT",
        module="universe",
        cycle_id=cycle_id,
        snapshot_hash=compute_snapshot_hash(snap),
        **result,
        cluster_counts=dict(cluster_counts),
    )
    return result
