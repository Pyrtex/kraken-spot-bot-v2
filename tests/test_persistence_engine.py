from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot.events import BaseEvent, PERSISTENCE_STATE_EVENT, RECONCILIATION_STATE_EVENT
from bot.persistence import PersistenceEngine, RuntimeStateSnapshot


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _snapshot() -> RuntimeStateSnapshot:
    payload = {
        "portfolio_state": {"cash": 100.123456789, "positions": {"BTCUSD": 1.0}},
        "equity_state": {"peak": 120.0},
        "performance_state": {"rolling": [1.0, 2.0]},
        "risk_state": {"halted": True},
        "global_state": {"halt_reason": "risk"},
        "capital_state": {"last_equity": 120.0},
        "exposure_state": {"total": 0.5},
        "lifecycle_state": {"orders": {"o-1": {"status": "NEW"}}},
        "metadata": {"cycle_id": "c-1"},
    }
    return RuntimeStateSnapshot(snapshot_hash="snap-1", **payload)


def _recon_event(*, cycle_id: str = "c-1", drift_abs: float = 0.0) -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=RECONCILIATION_STATE_EVENT,
        timestamp=1,
        cycle_id=cycle_id,
        snapshot_hash="recon-h",
        payload={"snapshot_hash": "recon-h", "drift_abs": drift_abs},
    )


def test_state_saved_after_reconciliation(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    engine = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path)}), state_provider=lambda **_: _snapshot())
    out = engine.handle_reconciliation_event(_recon_event())
    assert path.exists()
    assert [e.event_type for e in out] == [PERSISTENCE_STATE_EVENT]


def test_atomic_write_creates_single_file(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    engine = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path), "PERSISTENCE_ATOMIC_WRITE": True}))
    engine.save_state(_snapshot(), cycle_id="c-1")
    assert path.exists()
    assert not path.with_suffix(".json.tmp").exists()


def test_load_restores_state(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    original = _snapshot()
    PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path)})).save_state(original, cycle_id="c-1")
    loaded = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path)})).load_state(cycle_id="c-2")
    assert loaded is not None
    assert repr(loaded) == repr(original)


def test_missing_file_clean_boot(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    loaded = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path)})).load_state(cycle_id="c-1")
    assert loaded is None


def test_corrupted_file_strict_mode_raises(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    path.write_text("{broken")
    engine = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path), "PERSISTENCE_STRICT": True}))
    with pytest.raises(RuntimeError):
        engine.load_state(cycle_id="c-1")


def test_corrupted_file_non_strict_boots_clean(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    path.write_text("{broken")
    engine = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path), "PERSISTENCE_STRICT": False}))
    assert engine.load_state(cycle_id="c-1") is None


def test_deterministic_same_state_same_file_output(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    engine = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path)}))
    snap = _snapshot()
    engine.save_state(snap, cycle_id="c-1")
    first = path.read_text()
    engine.save_state(snap, cycle_id="c-2")
    second = path.read_text()
    assert first == second


def test_no_time_usage_in_persistence_module():
    src = Path("bot/persistence/engine.py").read_text() + Path("bot/persistence/models.py").read_text()
    assert "time(" not in src
    assert "random" not in src


def test_snapshot_hash_preserved(tmp_path: Path):
    path = tmp_path / "runtime_state.json"
    engine = PersistenceEngine(_Config({"PERSISTENCE_ENABLE": True, "PERSISTENCE_PATH": str(path)}))
    snap = _snapshot()
    engine.save_state(snap, cycle_id="c-1")
    raw = json.loads(path.read_text())
    assert raw["snapshot_hash"] == "snap-1"
