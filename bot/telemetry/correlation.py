from __future__ import annotations

import hashlib


def compute_corr_id(cycle_id: str, pair: str, direction: str, order_id: str, snapshot_hash: str) -> str:
    raw = f"{cycle_id}|{pair}|{direction}|{order_id}|{snapshot_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
