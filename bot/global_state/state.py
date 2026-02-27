from __future__ import annotations

from dataclasses import dataclass


@dataclass
class GlobalTradingStateRef:
    trading_enabled: bool = True
    halt_reason: str = "NONE"
    snapshot_hash: str = ""

    def apply(self, *, trading_enabled: bool, halt_reason: str, snapshot_hash: str) -> None:
        self.trading_enabled = bool(trading_enabled)
        self.halt_reason = str(halt_reason)
        self.snapshot_hash = str(snapshot_hash)
