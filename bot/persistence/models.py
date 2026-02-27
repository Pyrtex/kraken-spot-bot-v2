from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any


def _normalize(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return round(value, 8)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    if isinstance(value, tuple):
        return [_normalize(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalize(value[k]) for k in sorted(value, key=lambda item: str(item))}
    raise TypeError(f"value is not JSON-serializable: {type(value)!r}")


@dataclass(frozen=True)
class RuntimeStateSnapshot:
    snapshot_hash: str

    portfolio_state: dict[str, Any]
    equity_state: dict[str, Any]
    performance_state: dict[str, Any]
    risk_state: dict[str, Any]
    global_state: dict[str, Any]
    capital_state: dict[str, Any]
    exposure_state: dict[str, Any]
    lifecycle_state: dict[str, Any]

    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot_hash", str(self.snapshot_hash))
        object.__setattr__(self, "portfolio_state", _normalize(copy.deepcopy(self.portfolio_state)))
        object.__setattr__(self, "equity_state", _normalize(copy.deepcopy(self.equity_state)))
        object.__setattr__(self, "performance_state", _normalize(copy.deepcopy(self.performance_state)))
        object.__setattr__(self, "risk_state", _normalize(copy.deepcopy(self.risk_state)))
        object.__setattr__(self, "global_state", _normalize(copy.deepcopy(self.global_state)))
        object.__setattr__(self, "capital_state", _normalize(copy.deepcopy(self.capital_state)))
        object.__setattr__(self, "exposure_state", _normalize(copy.deepcopy(self.exposure_state)))
        object.__setattr__(self, "lifecycle_state", _normalize(copy.deepcopy(self.lifecycle_state)))
        object.__setattr__(self, "metadata", _normalize(copy.deepcopy(self.metadata)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_hash": self.snapshot_hash,
            "portfolio_state": self.portfolio_state,
            "equity_state": self.equity_state,
            "performance_state": self.performance_state,
            "risk_state": self.risk_state,
            "global_state": self.global_state,
            "capital_state": self.capital_state,
            "exposure_state": self.exposure_state,
            "lifecycle_state": self.lifecycle_state,
            "metadata": self.metadata,
        }

    def __repr__(self) -> str:
        return f"RuntimeStateSnapshot({json.dumps(self.to_dict(), sort_keys=True, separators=(',', ':'), default=str)})"
