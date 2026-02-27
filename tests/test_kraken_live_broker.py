from __future__ import annotations

from pathlib import Path

import pytest

from bot.broker import BrokerEngine
from bot.broker.kraken_adapter import KrakenBrokerAdapter
from bot.events import BaseEvent, EXPOSURE_VALIDATED_EVENT, ORDER_LIFECYCLE_EVENT
from bot.order_lifecycle import OrderLifecycleEngine


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _live_config(**overrides):
    base = {
        "BROKER_MODE": "LIVE",
        "KRAKEN_LIVE_ENABLE": True,
        "BROKER_LIVE_CONFIRMATION_TOKEN": "I_UNDERSTAND_LIVE_TRADING",
        "BROKER_ORDER_TYPE": "market",
        "BROKER_PAIR_ALLOWLIST": ["BTCUSD"],
        "BROKER_REQUIRE_ALLOWLIST": False,
        "MIN_NOTIONAL_USD": 20.0,
        "KRAKEN_IDEMPOTENCY_ENABLE": True,
        "KRAKEN_ORDER_POLL_ENABLE": False,
        "KRAKEN_RATE_LIMIT_RPS": 2.0,
        "KRAKEN_RATE_LIMIT_BURST": 1,
        "KRAKEN_RETRY_MAX_ATTEMPTS": 4,
        "KRAKEN_RETRY_BASE_SLEEP_MS": 10,
        "KRAKEN_RETRY_MAX_SLEEP_MS": 40,
    }
    base.update(overrides)
    return _Config(base)


def _intent(snapshot_hash: str = "h-1") -> BaseEvent:
    return BaseEvent(
        event_id="",
        event_type=EXPOSURE_VALIDATED_EVENT,
        timestamp=1,
        cycle_id="c-1",
        snapshot_hash=snapshot_hash,
        payload={
            "pair": "BTCUSD",
            "direction": "LONG",
            "target_size": 1.0,
            "approved_notional": 20.0,
            "risk_allowed": True,
            "cluster": "other",
            "snapshot_hash": snapshot_hash,
        },
    )


def test_live_requires_confirmation_token():
    broker = BrokerEngine(_live_config(BROKER_LIVE_CONFIRMATION_TOKEN=""), allowed_pairs=["BTCUSD"])
    with pytest.raises(RuntimeError):
        broker.validate_startup()


def test_live_requires_enable_flag():
    broker = BrokerEngine(_live_config(KRAKEN_LIVE_ENABLE=False), allowed_pairs=["BTCUSD"])
    with pytest.raises(RuntimeError):
        broker.validate_startup()


def test_idempotency_suppresses_duplicates_same_order_id():
    broker = BrokerEngine(_live_config(), allowed_pairs=["BTCUSD"])

    class _Adapter:
        def place_order_live(self, **_kwargs):
            return {"status": "SUBMITTED", "txids": ["t-1"], "fills": [], "error_code": None, "error_detail": None}

        def get_order(self, **_kwargs):
            return {"status": "OPEN", "metadata": {}}

        def get_fills(self, **_kwargs):
            return []

        _sleep = staticmethod(lambda _x: None)

    broker._adapter = _Adapter()  # type: ignore[attr-defined]
    first = broker.handle_exposure_validated_event(_intent("same"))[0]
    second = broker.handle_exposure_validated_event(_intent("same"))[0]
    assert first.payload["status"] == "SUBMITTED"
    assert second.payload["status"] == "DUPLICATE_SUPPRESSED"


def test_retry_backoff_is_deterministic_and_bounded():
    sleeps: list[float] = []

    class _Client:
        def __init__(self):
            self.calls = 0

        def request_private(self, method, payload):
            self.calls += 1
            if self.calls < 3:
                return {"error": ["EGeneral:Temporary lockout"]}
            return {"error": [], "result": {"txid": ["b", "a"]}}

    adapter = KrakenBrokerAdapter(_Client(), config=_live_config(KRAKEN_RETRY_MAX_ATTEMPTS=4, KRAKEN_RETRY_BASE_SLEEP_MS=10, KRAKEN_RETRY_MAX_SLEEP_MS=20, KRAKEN_RATE_LIMIT_RPS=1000.0, KRAKEN_RATE_LIMIT_BURST=1000), sleep_fn=lambda s: sleeps.append(s), monotonic_fn=lambda: 0.0)
    out = adapter.place_order_live(order_request={"pair": "BTCUSD", "side": "buy", "order_type": "market", "requested_size": 1.0}, cycle_id="c", snapshot_hash="h", order_id="o")
    assert out["status"] == "SUBMITTED"
    assert sleeps == [0.01, 0.02]


def test_rate_limiter_blocks_and_logs_waits_deterministically():
    timeline = iter([0.0, 0.0, 0.0, 0.0])
    sleeps: list[float] = []

    class _Client:
        def request_private(self, method, payload):
            return {"error": [], "result": {"txid": ["a"]}}

    adapter = KrakenBrokerAdapter(_Client(), config=_live_config(KRAKEN_RATE_LIMIT_RPS=1.0, KRAKEN_RATE_LIMIT_BURST=1), sleep_fn=lambda s: sleeps.append(s), monotonic_fn=lambda: next(timeline))
    adapter.place_order_live(order_request={"pair": "BTCUSD", "side": "buy", "order_type": "market", "requested_size": 1.0}, cycle_id="c", snapshot_hash="h", order_id="o1")
    adapter.place_order_live(order_request={"pair": "BTCUSD", "side": "buy", "order_type": "market", "requested_size": 1.0}, cycle_id="c", snapshot_hash="h", order_id="o2")
    assert len(sleeps) == 1
    assert abs(sleeps[0] - 1.0) <= 1e-8


def test_broker_emits_broker_order_event_submitted():
    broker = BrokerEngine(_live_config(), allowed_pairs=["BTCUSD"])

    class _Adapter:
        def place_order_live(self, **_kwargs):
            return {"status": "SUBMITTED", "txids": ["tx-1"], "fills": [], "error_code": None, "error_detail": None}

        def get_order(self, **_kwargs):
            return {"status": "OPEN", "metadata": {}}

        def get_fills(self, **_kwargs):
            return []

        _sleep = staticmethod(lambda _x: None)

    broker._adapter = _Adapter()  # type: ignore[attr-defined]
    out = broker.handle_exposure_validated_event(_intent())[0]
    assert out.payload["status"] == "SUBMITTED"
    assert list(out.payload["txids"]) == ["tx-1"]


def test_polling_emits_open_or_terminal_status():
    broker = BrokerEngine(_live_config(KRAKEN_ORDER_POLL_ENABLE=True, KRAKEN_ORDER_POLL_MAX_ROUNDS=2, KRAKEN_ORDER_POLL_SLEEP_MS=1), allowed_pairs=["BTCUSD"])

    class _Adapter:
        def __init__(self):
            self.round = 0

        def place_order_live(self, **_kwargs):
            return {"status": "SUBMITTED", "txids": ["tx-1"], "fills": [], "error_code": None, "error_detail": None}

        def get_order(self, **_kwargs):
            self.round += 1
            return {"status": "FILLED" if self.round >= 1 else "OPEN", "metadata": {}}

        def get_fills(self, **_kwargs):
            return []

        _sleep = staticmethod(lambda _x: None)

    broker._adapter = _Adapter()  # type: ignore[attr-defined]
    out = broker.handle_exposure_validated_event(_intent())[0]
    assert out.payload["status"] in {"FILLED", "OPEN", "SUBMITTED"}


def test_normalization_sorts_fills_deterministically():
    class _Client:
        def get_fills(self, txids):
            return [
                {"txid": "b", "time": 2, "price": 100.0, "size": 0.4, "fee_usd": 0.2, "cost_usd": 40.0},
                {"txid": "a", "time": 1, "price": 99.0, "size": 0.6, "fee_usd": 0.1, "cost_usd": 59.4},
            ]

    adapter = KrakenBrokerAdapter(_Client(), config=_live_config())
    fills = adapter.get_fills(txids=["b", "a"], pair="BTCUSD", side="buy")
    assert [f.txid for f in fills] == ["a", "b"]


def test_no_random_usage_in_kraken_adapter():
    src = Path("bot/broker/kraken_adapter.py").read_text()
    assert "random" not in src


def test_snapshot_hash_propagation():
    broker = BrokerEngine(_live_config(), allowed_pairs=["BTCUSD"])

    class _Adapter:
        def place_order_live(self, **_kwargs):
            return {"status": "SUBMITTED", "txids": ["tx-1"], "fills": [], "error_code": None, "error_detail": None}

        def get_order(self, **_kwargs):
            return {"status": "OPEN", "metadata": {}}

        def get_fills(self, **_kwargs):
            return []

        _sleep = staticmethod(lambda _x: None)

    broker._adapter = _Adapter()  # type: ignore[attr-defined]
    out = broker.handle_exposure_validated_event(_intent("snap-123"))[0]
    assert out.payload["snapshot_hash"] == out.snapshot_hash


def test_lifecycle_terminal_execution_emitted_once_per_order_id():
    engine = OrderLifecycleEngine(_Config())
    e1 = BaseEvent("id-1", "BROKER_ORDER_EVENT", 1, "c", "s", {"order_id": "o1", "pair": "BTCUSD", "direction": "LONG", "status": "FILLED", "mode": "LIVE", "cluster": "other", "original_size": 1.0, "fills": [{"size": 1.0, "price": 100.0, "fee_usd": 0.1}], "snapshot_hash": "s"})
    e2 = BaseEvent("id-2", "BROKER_ORDER_EVENT", 2, "c", "s", {"order_id": "o1", "pair": "BTCUSD", "direction": "LONG", "status": "FILLED", "mode": "LIVE", "cluster": "other", "original_size": 1.0, "fills": [{"size": 0.0, "price": 100.0, "fee_usd": 0.0}], "snapshot_hash": "s"})
    out1 = engine.handle_broker_event(e1)
    out2 = engine.handle_broker_event(e2)
    exec1 = [x for x in out1 if x.event_type == "EXECUTION_EVENT"]
    exec2 = [x for x in out2 if x.event_type == "EXECUTION_EVENT"]
    assert len(exec1) == 1
    assert len(exec2) == 0
