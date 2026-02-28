from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class BaseEvent:
    event_id: str
    event_type: str
    timestamp: int
    cycle_id: str
    snapshot_hash: str
    payload: dict[str, Any]

    def __post_init__(self) -> None:
        payload_copy = copy.deepcopy(_thaw_payload(self.payload))
        immutable_payload = _freeze_payload(payload_copy)
        object.__setattr__(self, "payload", immutable_payload)

    def __repr__(self) -> str:
        payload_repr = json.dumps(_thaw_payload(self.payload), sort_keys=True, separators=(",", ":"), default=str)
        return (
            "BaseEvent("
            f"event_id={self.event_id!r},"
            f"event_type={self.event_type!r},"
            f"timestamp={self.timestamp!r},"
            f"cycle_id={self.cycle_id!r},"
            f"snapshot_hash={self.snapshot_hash!r},"
            f"payload={payload_repr}"
            ")"
        )


def _freeze_payload(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze_payload(v) for k, v in sorted(value.items(), key=lambda item: str(item[0]))})
    if isinstance(value, list):
        return tuple(_freeze_payload(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze_payload(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_payload(item) for item in value)
    return value


def _thaw_payload(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return {k: _thaw_payload(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_thaw_payload(item) for item in value]
    if isinstance(value, frozenset):
        return sorted(_thaw_payload(item) for item in value)
    return value
