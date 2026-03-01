from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ..telemetry.logger import log_event
from .models import BrokerFill


class KrakenBrokerAdapter:
    def __init__(self, client: Any, *, config: Any, sleep_fn: Callable[[float], None] | None = None, monotonic_fn: Callable[[], float] | None = None) -> None:
        self._client = client
        self._sleep = sleep_fn if sleep_fn is not None else time.sleep
        self._monotonic = monotonic_fn if monotonic_fn is not None else time.monotonic
        self._retry_max_attempts = max(1, int(config.get("KRAKEN_RETRY_MAX_ATTEMPTS", 6)))
        self._retry_base_sleep_ms = max(1, int(config.get("KRAKEN_RETRY_BASE_SLEEP_MS", 250)))
        self._retry_max_sleep_ms = max(1, int(config.get("KRAKEN_RETRY_MAX_SLEEP_MS", 3000)))
        self._rate_limit_rps = max(0.000001, float(config.get("KRAKEN_RATE_LIMIT_RPS", 2.0)))
        self._rate_limit_burst = max(1, int(config.get("KRAKEN_RATE_LIMIT_BURST", 2)))
        self._tokens = float(self._rate_limit_burst)
        self._last_refill = self._monotonic()

        self._balance_inflight: bool = False
        self._balance_last_result: dict[str, Any] | None = None
        self._balance_last_call_ts: float = 0.0
        self._balance_min_interval_s: float = (
            max(0.0, float(config.get("PRIVATE_MIN_INTERVAL_MS", 250))) / 1000.0
        )

    def place_order_live(self, *, order_request: dict[str, Any], cycle_id: str, snapshot_hash: str, order_id: str) -> dict[str, Any]:
        pair = str(order_request.get("pair", "")).upper()
        side = str(order_request.get("side", "buy")).lower()
        payload = {
            "pair": self.normalize_pair(pair),
            "side": self.normalize_side(side),
            "ordertype": str(order_request.get("order_type", "market")),
            "volume": str(_norm8(order_request.get("requested_size", 0.0))),
            "cl_ord_id": order_id,
        }

        for attempt in range(1, self._retry_max_attempts + 1):
            self._wait_rate_limit(cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order_id, pair=pair, side=side, status="SUBMITTED")
            log_event("KRAKEN_LIVE_PLACEMENT_REQUEST", module="broker", cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order_id, pair=pair, side=side, status="SUBMITTED", attempt=attempt)
            response = self._safe_private_call("AddOrder", payload)
            normalized = self._normalize_place_response(response)
            log_event("KRAKEN_LIVE_PLACEMENT_RESPONSE", module="broker", cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order_id, pair=pair, side=side, status=normalized["status"], attempt=attempt)
            if normalized["status"] in {"SUBMITTED", "OPEN", "FILLED", "CANCELED"}:
                return normalized
            if (not normalized["retryable"]) or attempt >= self._retry_max_attempts:
                break
            sleep_ms = min(self._retry_max_sleep_ms, self._retry_base_sleep_ms * (2 ** (attempt - 1)))
            log_event("KRAKEN_LIVE_RETRY", module="broker", cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order_id, pair=pair, side=side, status="RETRY", attempt=attempt, sleep_ms=sleep_ms)
            self._sleep(sleep_ms / 1000.0)

        return {
            "ok": False,
            "status": "FAILED",
            "txids": [],
            "fills": [],
            "error_code": "live_retries_exhausted",
            "error_detail": "live_retries_exhausted",
            "metadata": {},
        }

    def get_order(self, *, txid: str, cycle_id: str, snapshot_hash: str, order_id: str, pair: str, side: str) -> dict[str, Any]:
        self._wait_rate_limit(cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order_id, pair=pair, side=side, status="OPEN")
        response = self._safe_private_call("QueryOrders", {"txid": txid})
        result = response.get("result", {}) if isinstance(response, dict) else {}
        if not isinstance(result, dict):
            return {"status": "OPEN", "metadata": {}}
        if txid in result and isinstance(result[txid], dict):
            status = str(result[txid].get("status", "open")).lower()
            mapped = "OPEN"
            if status in {"closed", "filled"}:
                mapped = "FILLED"
            elif status in {"canceled", "cancelled"}:
                mapped = "CANCELED"
            return {"status": mapped, "metadata": result[txid]}
        return {"status": "OPEN", "metadata": {}}

    def get_fills(self, *, txids: list[str], pair: str, side: str) -> list[BrokerFill]:
        fills: list[BrokerFill] = []
        if hasattr(self._client, "get_fills"):
            raw = self._client.get_fills(txids=txids)  # type: ignore[attr-defined]
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict):
                        fills.append(
                            BrokerFill(
                                pair=pair,
                                side=side,
                                size=_norm8(item.get("size", item.get("vol", 0.0))),
                                price=_norm8(item.get("price", 0.0)),
                                fee_usd=_norm8(item.get("fee_usd", item.get("fee", 0.0))),
                                cost_usd=_norm8(item.get("cost_usd", item.get("cost", 0.0))),
                                txid=str(item.get("txid", "")),
                                raw=item,
                            )
                        )
        return sorted(fills, key=lambda f: (str(f.raw.get("time", "")), f.price, f.size, f.fee_usd, f.txid))



    def get_balances_with_meta(self, *, cycle_id: str) -> dict[str, Any]:
        # ── Re-entrancy / single-flight guard ───────────────────────────────
        if self._balance_inflight:
            if self._balance_last_result is None:
                log_event("BALANCE_REENTRANCY", module="exchange",
                          cycle_id=cycle_id, error="inflight_no_last_result")
                return {
                    "balances": {}, "auth_ok": None, "last_auth_error": None,
                    "balance_call_attempted": True, "balance_call_ok": False,
                    "last_balance_error": "inflight_no_last_result",
                }
            log_event("BALANCE_SINGLEFLIGHT_HIT", module="exchange", cycle_id=cycle_id)
            return dict(self._balance_last_result)

        # ── Min-interval rate limiter ────────────────────────────────────────
        now = self._monotonic()
        since_last = now - self._balance_last_call_ts
        if self._balance_last_call_ts > 0.0 and since_last < self._balance_min_interval_s:
            wait_s = self._balance_min_interval_s - since_last
            log_event("BALANCE_RATE_LIMIT_WAIT", module="exchange", cycle_id=cycle_id,
                      wait_ms=int(wait_s * 1000))
            self._sleep(wait_s)

        # ── Stamp timestamp BEFORE HTTP call (prevents burst on fast failure/re-entry) ──
        self._balance_last_call_ts = self._monotonic()
        self._balance_inflight = True

        log_event("EXCHANGE_CALL", module="exchange", cycle_id=cycle_id,
                  endpoint="Balance", params={}, attempt=1)
        t0 = self._monotonic()
        try:
            response = self._safe_private_call("Balance", {})
            latency_ms = int((self._monotonic() - t0) * 1000)

            # ── Parse response structure ─────────────────────────────────────
            errors = (
                list(response.get("error", []))
                if isinstance(response, dict) and isinstance(response.get("error", []), list)
                else []
            )
            has_result_key = isinstance(response, dict) and "result" in response
            result_raw = response.get("result", None) if isinstance(response, dict) else None

            if errors:
                parse_reason = "API_ERROR"
            elif not has_result_key:
                parse_reason = "BALANCE_RESULT_MISSING"
            elif not isinstance(result_raw, dict):
                parse_reason = "BALANCE_RESULT_INVALID"
            elif not result_raw:
                parse_reason = "BALANCE_RESULT_EMPTY"
            else:
                parse_reason = "OK"

            balances = (
                {str(k).upper(): _norm8(v)
                 for k, v in sorted(result_raw.items(), key=lambda item: str(item[0]))}
                if isinstance(result_raw, dict) else {}
            )

            if parse_reason != "OK":
                last_balance_error = (
                    "|".join(str(e) for e in errors)[:160] if errors else parse_reason
                )
                log_event("EXCHANGE_RESPONSE", module="exchange", cycle_id=cycle_id,
                          endpoint="Balance", status="error", latency_ms=latency_ms,
                          attempt=1, parse_reason=parse_reason,
                          error=last_balance_error, keys_count=0)
                out: dict[str, Any] = {
                    "balances": {},
                    "auth_ok": False if errors else None,
                    "last_auth_error": last_balance_error,
                    "balance_call_attempted": True, "balance_call_ok": False,
                    "last_balance_error": last_balance_error,
                    "balance_result_empty": parse_reason in {
                        "BALANCE_RESULT_EMPTY", "BALANCE_RESULT_MISSING",
                    },
                }
            else:
                top_keys = sorted(balances.keys())[:3]
                log_event("EXCHANGE_RESPONSE", module="exchange", cycle_id=cycle_id,
                          endpoint="Balance", status="ok", latency_ms=latency_ms,
                          attempt=1, parse_reason="OK",
                          keys_count=len(balances), top_keys_sample=top_keys)
                out = {
                    "balances": balances,
                    "auth_ok": True,
                    "last_auth_error": None,
                    "balance_call_attempted": True, "balance_call_ok": True,
                    "last_balance_error": None,
                    "balance_result_empty": False,
                }
            self._balance_last_result = dict(out)
            return out
        except Exception as exc:
            latency_ms = int((self._monotonic() - t0) * 1000)
            last_balance_error = str(exc)[:160]
            log_event("EXCHANGE_ERROR", module="exchange", cycle_id=cycle_id,
                      endpoint="Balance", error=last_balance_error,
                      exc_type=type(exc).__name__, latency_ms=latency_ms, attempt=1)
            out = {
                "balances": {}, "auth_ok": None,
                "last_auth_error": last_balance_error,
                "balance_call_attempted": True, "balance_call_ok": False,
                "last_balance_error": last_balance_error,
            }
            self._balance_last_result = dict(out)
            return out
        finally:
            self._balance_inflight = False

    def get_balances(self, *, cycle_id: str) -> dict[str, float]:
        return dict(self.get_balances_with_meta(cycle_id=cycle_id).get("balances", {}))

    def get_open_orders(self, *, cycle_id: str) -> list[dict[str, Any]]:
        response = self._safe_private_call("OpenOrders", {})
        result = response.get("result", {}) if isinstance(response, dict) else {}
        if not isinstance(result, dict):
            return []
        open_raw = result.get("open", {})
        if not isinstance(open_raw, dict):
            return []
        out: list[dict[str, Any]] = []
        for txid, payload in sorted(open_raw.items(), key=lambda item: str(item[0])):
            if not isinstance(payload, dict):
                continue
            descr = payload.get("descr", {})
            descr_map = descr if isinstance(descr, dict) else {}
            out.append({
                "txid": str(txid),
                "pair": str(descr_map.get("pair", "")).upper(),
                "side": str(descr_map.get("type", "buy")).lower(),
                "size": _norm8(payload.get("vol", 0.0)),
            })
        return out

    def get_trades(self, *, cycle_id: str) -> list[dict[str, Any]]:
        response = self._safe_private_call("TradesHistory", {})
        result = response.get("result", {}) if isinstance(response, dict) else {}
        if not isinstance(result, dict):
            return []
        trades_raw = result.get("trades", {})
        if not isinstance(trades_raw, dict):
            return []
        out: list[dict[str, Any]] = []
        for txid, payload in sorted(trades_raw.items(), key=lambda item: str(item[0])):
            if not isinstance(payload, dict):
                continue
            out.append({str(k): payload[k] for k in sorted(payload)} | {"txid": str(txid)})
        return out

    def normalize_pair(self, pair: str) -> str:
        return str(pair).upper()

    def normalize_side(self, side: str) -> str:
        value = str(side).lower()
        return "buy" if value not in {"sell", "buy"} else value

    def _safe_private_call(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        if hasattr(self._client, "request_private"):
            out = self._client.request_private(method=method, payload=payload)  # type: ignore[attr-defined]
            return out if isinstance(out, dict) else {}
        return {}

    def _normalize_place_response(self, response: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(response, dict):
            return {"ok": False, "status": "FAILED", "txids": [], "fills": [], "error_code": "invalid_response", "error_detail": "invalid_response", "retryable": False, "metadata": {}}
        errors = list(response.get("error", [])) if isinstance(response.get("error", []), list) else []
        if errors:
            text = "|".join(str(item) for item in errors)
            retryable = ("rate" in text.lower()) or ("tempor" in text.lower()) or ("busy" in text.lower())
            return {"ok": False, "status": "FAILED", "txids": [], "fills": [], "error_code": "kraken_error", "error_detail": text, "retryable": retryable, "metadata": {"error": errors}}
        result = response.get("result", {}) if isinstance(response.get("result"), dict) else {}
        txids = sorted(str(item) for item in list(result.get("txid", []))) if isinstance(result.get("txid", []), list) else []
        return {"ok": True, "status": "SUBMITTED", "txids": txids, "fills": [], "error_code": None, "error_detail": None, "retryable": False, "metadata": {"primary_txid": txids[0] if txids else "", "all_txids": txids}}

    def _wait_rate_limit(self, *, cycle_id: str, snapshot_hash: str, order_id: str, pair: str, side: str, status: str) -> None:
        now = self._monotonic()
        elapsed = max(0.0, now - self._last_refill)
        self._tokens = min(float(self._rate_limit_burst), self._tokens + elapsed * self._rate_limit_rps)
        self._last_refill = now
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return
        needed = 1.0 - self._tokens
        wait_s = needed / self._rate_limit_rps
        wait_ms = int(round(wait_s * 1000.0))
        log_event("KRAKEN_LIVE_RATE_LIMIT_WAIT", module="broker", cycle_id=cycle_id, snapshot_hash=snapshot_hash, order_id=order_id, pair=pair, side=side, status=status, attempt=0, sleep_ms=wait_ms)
        self._sleep(wait_s)
        self._tokens = 0.0
        self._last_refill = self._monotonic()


def _norm8(value: Any) -> float:
    try:
        return round(float(value), 8)
    except (TypeError, ValueError):
        return 0.0
