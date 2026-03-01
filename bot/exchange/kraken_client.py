from __future__ import annotations

import base64
import hashlib
import hmac
import json
import socket
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..telemetry.logger import log_event
from .rate_limiter import RateLimiter


@dataclass
class KrakenClient:
    max_rps: int = 2
    timeout_seconds: int = 10
    max_retries: int = 3
    base_url: str = "https://api.kraken.com/0/public"
    private_base_url: str = "https://api.kraken.com/0/private"
    api_key: str = field(default="", repr=False)
    api_secret: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        self._limiter = RateLimiter(max_rps=self.max_rps)

    def get_asset_pairs(self, cycle_id: str | None = None) -> dict[str, Any]:
        data = self._request("AssetPairs", {}, cycle_id=cycle_id)
        if not data:
            return {}
        result = data.get("result")
        if not isinstance(result, dict):
            return {}
        return filter_usd_spot_pairs(result)

    def get_ohlc(self, pair: str, interval: int, cycle_id: str | None = None) -> list[Any]:
        data = self._request("OHLC", {"pair": pair, "interval": interval}, cycle_id=cycle_id)
        if not data:
            return []
        result = data.get("result")
        if not isinstance(result, dict):
            return []
        keys = [k for k in result.keys() if k != "last"]
        if not keys:
            return []
        candles = result.get(keys[0], [])
        return candles if isinstance(candles, list) else []

    def get_ticker(self, pair: str, cycle_id: str | None = None) -> dict[str, Any]:
        data = self._request("Ticker", {"pair": pair}, cycle_id=cycle_id)
        if not data:
            return {}
        result = data.get("result")
        if not isinstance(result, dict) or not result:
            return {}
        first_key = next(iter(result))
        ticker = result.get(first_key)
        return ticker if isinstance(ticker, dict) else {}

    def request_private(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Make HMAC-signed POST request to Kraken private API.

        Returns the parsed JSON dict on success or an empty dict on hard failure.
        Kraken API errors (non-empty "error" list) are returned as-is for the
        caller to inspect; they are NOT treated as hard failures here.
        """
        nonce = str(int(time.time() * 1000))
        post_fields = {"nonce": nonce, **{str(k): str(v) for k, v in payload.items()}}
        post_data_str = urlencode(post_fields)
        post_data_bytes = post_data_str.encode("utf-8")
        path = f"/0/private/{method}"

        sha256_hash = hashlib.sha256((nonce + post_data_str).encode("utf-8")).digest()
        try:
            mac = hmac.new(
                base64.b64decode(self.api_secret),
                path.encode("utf-8") + sha256_hash,
                hashlib.sha512,
            )
            signature = base64.b64encode(mac.digest()).decode("utf-8")
        except Exception:
            # Invalid secret (empty, not base64, etc.) — surface as empty response;
            # the adapter will map this to BALANCE_RESULT_MISSING.
            return {}

        url = f"{self.private_base_url}/{method}"
        headers = {
            "API-Key": self.api_key,
            "API-Sign": signature,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            request = Request(url=url, method="POST", data=post_data_bytes, headers=headers)
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
            return json.loads(body)
        except Exception:
            return {}

    def _request(self, endpoint: str, params: dict[str, Any], cycle_id: str | None) -> dict[str, Any] | None:
        path = f"{self.base_url}/{endpoint}"
        query = urlencode(params)
        url = f"{path}?{query}" if query else path

        for attempt in range(1, self.max_retries + 1):
            self._limiter.acquire()
            started = time.monotonic()
            log_event(
                "EXCHANGE_CALL",
                module="exchange",
                cycle_id=cycle_id,
                endpoint=endpoint,
                params=params,
                attempt=attempt,
            )

            try:
                request = Request(url=url, method="GET")
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    status = getattr(response, "status", response.getcode())
                    body = response.read().decode("utf-8")
                latency_ms = int((time.monotonic() - started) * 1000)

                if status == 429:
                    if self._maybe_retry(endpoint, attempt, "429", cycle_id):
                        continue
                    return None

                parsed = json.loads(body)
                if not isinstance(parsed, dict) or "result" not in parsed:
                    raise ValueError("malformed response payload")

                log_event(
                    "EXCHANGE_RESPONSE",
                    module="exchange",
                    cycle_id=cycle_id,
                    endpoint=endpoint,
                    status=status,
                    latency_ms=latency_ms,
                )
                return parsed

            except HTTPError as exc:
                latency_ms = int((time.monotonic() - started) * 1000)
                code = getattr(exc, "code", "http_error")
                log_event(
                    "EXCHANGE_ERROR",
                    level="WARNING",
                    module="exchange",
                    cycle_id=cycle_id,
                    endpoint=endpoint,
                    error_type="HTTPError",
                    details=str(exc),
                    status=code,
                    latency_ms=latency_ms,
                )
                if code == 429 and self._maybe_retry(endpoint, attempt, "429", cycle_id):
                    continue
                return None
            except (URLError, socket.timeout, TimeoutError) as exc:
                latency_ms = int((time.monotonic() - started) * 1000)
                log_event(
                    "EXCHANGE_ERROR",
                    level="WARNING",
                    module="exchange",
                    cycle_id=cycle_id,
                    endpoint=endpoint,
                    error_type="Timeout",
                    details=str(exc),
                    latency_ms=latency_ms,
                )
                if self._maybe_retry(endpoint, attempt, "timeout", cycle_id):
                    continue
                return None
            except (json.JSONDecodeError, ValueError) as exc:
                latency_ms = int((time.monotonic() - started) * 1000)
                log_event(
                    "EXCHANGE_ERROR",
                    level="ERROR",
                    module="exchange",
                    cycle_id=cycle_id,
                    endpoint=endpoint,
                    error_type="MalformedResponse",
                    details=str(exc),
                    latency_ms=latency_ms,
                )
                return None

        return None

    def _maybe_retry(self, endpoint: str, attempt: int, reason: str, cycle_id: str | None) -> bool:
        if attempt >= self.max_retries:
            return False
        backoff_s = min(2.0, 0.25 * (2 ** (attempt - 1)))
        log_event(
            "EXCHANGE_RETRY",
            level="WARNING",
            module="exchange",
            cycle_id=cycle_id,
            endpoint=endpoint,
            attempt=attempt,
            reason=reason,
            backoff_ms=int(backoff_s * 1000),
        )
        time.sleep(backoff_s)
        return True


def filter_usd_spot_pairs(asset_pairs: dict[str, Any]) -> dict[str, Any]:
    filtered: dict[str, Any] = {}
    for pair_name, info in asset_pairs.items():
        if not isinstance(info, dict):
            continue

        altname = str(info.get("altname", pair_name)).upper()
        wsname = str(info.get("wsname", altname)).upper()
        status = str(info.get("status", "online")).lower()

        if status not in {"online", ""}:
            continue

        if ".D" in altname or ".D" in wsname or pair_name.lower().endswith(".d"):
            continue

        if "USDT" in altname or "USDT" in wsname:
            continue

        if not (altname.endswith("USD") or wsname.endswith("/USD")):
            continue

        filtered[pair_name] = info

    return filtered


def get_asset_pairs() -> dict[str, Any]:
    return KrakenClient().get_asset_pairs()


def get_ohlc(pair: str, interval: int) -> list[Any]:
    return KrakenClient().get_ohlc(pair=pair, interval=interval)


def get_ticker(pair: str) -> dict[str, Any]:
    return KrakenClient().get_ticker(pair=pair)
