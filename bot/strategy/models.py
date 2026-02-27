from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Signal:
    pair: str
    direction: str  # LONG | SHORT | FLAT
    strength: float
    timeframe: int
    cluster: str
    metadata: dict[str, Any] = field(default_factory=dict)
