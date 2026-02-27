from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..events.base import BaseEvent
from ..events.types import PERSISTENCE_STATE_EVENT, RECONCILIATION_STATE_EVENT
from ..telemetry.logger import compute_snapshot_hash, log_event
from .models import RuntimeStateSnapshot


class PersistenceEngine:
    def __init__(self, config: Any, *, path: str | None = None, state_provider: Any | None = None) -> None:
        self._config = config
        self._enable = bool(config.get("PERSISTENCE_ENABLE", True))
        self._path = Path(path or str(config.get("PERSISTENCE_PATH", "data/runtime_state.json")))
        self._atomic_write = bool(config.get("PERSISTENCE_ATOMIC_WRITE", True))
        self._strict = bool(config.get("PERSISTENCE_STRICT", True))
        self._reconciliation_tolerance = round(float(config.get("RECONCILIATION_TOLERANCE", 0.00000001)), 8)
        self._saved_cycles: set[str] = set()
        self._state_provider = state_provider

    def load_state(self, *, cycle_id: str) -> RuntimeStateSnapshot | None:
        log_event("PERSISTENCE_LOAD_START", module="persistence", cycle_id=cycle_id, snapshot_hash="")
        if not self._enable:
            return None
        if not self._path.exists():
            log_event("PERSISTENCE_LOADED", module="persistence", cycle_id=cycle_id, snapshot_hash="", path=str(self._path), found=False)
            return None
        try:
            data = json.loads(self._path.read_text())
            snap = RuntimeStateSnapshot(**data)
        except Exception as exc:
            log_event("PERSISTENCE_CORRUPTED", level="ERROR" if self._strict else "WARNING", module="persistence", cycle_id=cycle_id, snapshot_hash="", path=str(self._path), error=str(exc))
            if self._strict:
                raise RuntimeError("PERSISTENCE_CORRUPTED") from exc
            return None
        log_event("PERSISTENCE_LOADED", module="persistence", cycle_id=cycle_id, snapshot_hash=snap.snapshot_hash, path=str(self._path), found=True)
        return snap

    def save_state(self, snapshot: RuntimeStateSnapshot, *, cycle_id: str) -> None:
        if not self._enable:
            return
        payload_text = json.dumps(snapshot.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        log_event("PERSISTENCE_SAVE_START", module="persistence", cycle_id=cycle_id, snapshot_hash=snapshot.snapshot_hash, path=str(self._path))
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._atomic_write:
            tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
            with tmp_path.open("w", encoding="utf-8") as fh:
                fh.write(payload_text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self._path)
        else:
            self._path.write_text(payload_text, encoding="utf-8")
        log_event("PERSISTENCE_SAVED", module="persistence", cycle_id=cycle_id, snapshot_hash=snapshot.snapshot_hash, path=str(self._path))

    def handle_reconciliation_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != RECONCILIATION_STATE_EVENT:
            return []
        payload = dict(event.payload) if isinstance(event.payload, dict) else dict(event.payload)
        cycle_id = event.cycle_id
        drift_abs = round(float(payload.get("drift_abs", 0.0)), 8)
        tolerance = round(float(payload.get("tolerance", self._reconciliation_tolerance)), 8)
        if cycle_id in self._saved_cycles:
            return []
        if drift_abs > tolerance:
            return []
        if callable(self._state_provider):
            snapshot = self._state_provider(cycle_id=cycle_id, source_snapshot_hash=str(payload.get("snapshot_hash", event.snapshot_hash or "")))
        else:
            snapshot_payload = payload.get("runtime_state")
            if not isinstance(snapshot_payload, dict):
                return []
            snapshot = RuntimeStateSnapshot(**snapshot_payload)
        self.save_state(snapshot, cycle_id=cycle_id)
        self._saved_cycles.add(cycle_id)
        out_payload = {"snapshot_hash": snapshot.snapshot_hash, "path": str(self._path)}
        out_event = BaseEvent(event_id="", event_type=PERSISTENCE_STATE_EVENT, timestamp=event.timestamp, cycle_id=cycle_id, snapshot_hash=compute_snapshot_hash(out_payload), payload=out_payload)
        log_event("PERSISTENCE_BATCH_COMPLETE", module="persistence", cycle_id=cycle_id, snapshot_hash=snapshot.snapshot_hash, path=str(self._path))
        return [out_event]

    def handle_persistence_state_event(self, event: BaseEvent) -> list[BaseEvent]:
        if event.event_type != PERSISTENCE_STATE_EVENT:
            return []
        return []
