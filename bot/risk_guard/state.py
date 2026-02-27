from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RiskGuardState:
    trading_allowed: bool = True
    halt_reason: str = ""
    snapshot_hash: str = ""

    def apply(self, *, trading_allowed: bool, halt_reason: str, snapshot_hash: str) -> None:
        self.trading_allowed = bool(trading_allowed)
        self.halt_reason = str(halt_reason)
        self.snapshot_hash = str(snapshot_hash)
