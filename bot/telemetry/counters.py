from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CycleCounters:
    enqueued_by_type: dict[str, int] = field(default_factory=dict)
    dispatched_by_type: dict[str, int] = field(default_factory=dict)
    executed_by_type: dict[str, int] = field(default_factory=dict)
    dropped_invalid: int = 0
    dropped_no_handler: int = 0
    snapshot_mismatch: int = 0

    def inc_enqueued(self, event_type: str) -> None:
        self.enqueued_by_type[event_type] = self.enqueued_by_type.get(event_type, 0) + 1

    def inc_dispatched(self, event_type: str) -> None:
        self.dispatched_by_type[event_type] = self.dispatched_by_type.get(event_type, 0) + 1

    def inc_executed(self, event_type: str) -> None:
        self.executed_by_type[event_type] = self.executed_by_type.get(event_type, 0) + 1

    def to_payload(self) -> dict:
        return {
            "enqueued_by_type": {k: self.enqueued_by_type[k] for k in sorted(self.enqueued_by_type)},
            "dispatched_by_type": {k: self.dispatched_by_type[k] for k in sorted(self.dispatched_by_type)},
            "executed_by_type": {k: self.executed_by_type[k] for k in sorted(self.executed_by_type)},
            "dropped_invalid": self.dropped_invalid,
            "dropped_no_handler": self.dropped_no_handler,
            "snapshot_mismatch": self.snapshot_mismatch,
        }

    def top_types(self, n: int = 5) -> list[dict[str, int | str]]:
        ranked = sorted(self.enqueued_by_type.items(), key=lambda item: (-item[1], item[0]))[:n]
        return [{"event_type": k, "count": v} for k, v in ranked]
