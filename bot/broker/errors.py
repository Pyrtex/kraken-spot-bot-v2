from __future__ import annotations


class BalanceUnavailable(Exception):
    """Raised when exchange balance cannot be fetched or is unusable."""

    REASON_AUTH      = "auth"        # auth/permission error from exchange
    REASON_TRANSPORT = "transport"   # network/timeout/unexpected exception

    def __init__(self, reason: str, details: str = "") -> None:
        self.reason = reason
        self.details = details
        super().__init__(f"Balance unavailable [{reason}]: {details}")
