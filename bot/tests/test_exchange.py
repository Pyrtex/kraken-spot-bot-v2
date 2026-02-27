import io
import json
import socket
from urllib.error import HTTPError

import pytest

from bot.exchange.kraken_client import KrakenClient, filter_usd_spot_pairs
from bot.exchange.rate_limiter import RateLimiter


class _FakeResponse:
    def __init__(self, status: int, body: dict):
        self.status = status
        self._raw = json.dumps(body).encode('utf-8')

    def read(self):
        return self._raw

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_usd_filter():
    asset_pairs = {
        'XXBTZUSD': {'altname': 'XBTUSD', 'wsname': 'XBT/USD', 'status': 'online'},
        'XETHZUSD': {'altname': 'ETHUSD', 'wsname': 'ETH/USD', 'status': 'online'},
        'XXBTZUSDT': {'altname': 'XBTUSDT', 'wsname': 'XBT/USDT', 'status': 'online'},
        'XXBTZUSD.d': {'altname': 'XBTUSD.D', 'wsname': 'XBT/USD.D', 'status': 'online'},
        'XFOOZUSD': {'altname': 'FOOUSD', 'status': 'cancel_only'},
    }

    filtered = filter_usd_spot_pairs(asset_pairs)

    assert set(filtered.keys()) == {'XXBTZUSD', 'XETHZUSD'}


def test_rate_limit_blocks_excess():
    times = [0.0, 0.0, 0.4, 0.4, 1.0]
    sleeps = []

    def fake_clock():
        return times.pop(0)

    def fake_sleep(seconds):
        sleeps.append(seconds)

    limiter = RateLimiter(max_rps=2, clock=fake_clock, sleeper=fake_sleep)
    limiter.acquire()
    limiter.acquire()

    assert sleeps and sleeps[0] > 0


def test_retry_on_429(monkeypatch):
    client = KrakenClient(max_rps=100, timeout_seconds=1, max_retries=2)

    calls = {'n': 0}

    def fake_urlopen(request, timeout):
        calls['n'] += 1
        if calls['n'] == 1:
            raise HTTPError(url=request.full_url, code=429, msg='too many', hdrs=None, fp=io.BytesIO(b''))
        return _FakeResponse(200, {'error': [], 'result': {'XXBTZUSD': {'a': ['1']}}})

    monkeypatch.setattr('bot.exchange.kraken_client.urlopen', fake_urlopen)
    monkeypatch.setattr('bot.exchange.kraken_client.time.sleep', lambda _: None)

    result = client.get_ticker('XBTUSD')

    assert result == {'a': ['1']}
    assert calls['n'] == 2


def test_timeout_handling(monkeypatch):
    client = KrakenClient(max_rps=100, timeout_seconds=1, max_retries=1)

    def fake_urlopen(request, timeout):
        raise socket.timeout('timed out')

    monkeypatch.setattr('bot.exchange.kraken_client.urlopen', fake_urlopen)

    result = client.get_ticker('XBTUSD')

    assert result == {}


def test_no_crash_on_malformed_response(monkeypatch):
    client = KrakenClient(max_rps=100, timeout_seconds=1, max_retries=1)

    def fake_urlopen(request, timeout):
        return _FakeResponse(200, {'not_result': {}})

    monkeypatch.setattr('bot.exchange.kraken_client.urlopen', fake_urlopen)

    pairs = client.get_asset_pairs()

    assert pairs == {}
