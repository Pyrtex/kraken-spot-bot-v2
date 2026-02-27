from __future__ import annotations

CLUSTER_MAP: dict[str, str] = {
    "BTCUSD": "store_of_value",
    "ETHUSD": "smart_contract",
    "SOLUSD": "smart_contract",
    "ADAUSD": "smart_contract",
    "LINKUSD": "oracle",
    "XRPUSD": "payments",
    "DOTUSD": "smart_contract",
    "LTCUSD": "payments",
    "AVAXUSD": "smart_contract",
    "ATOMUSD": "infrastructure",
}


def cluster_for_symbol(symbol: str) -> str:
    return CLUSTER_MAP.get(symbol.upper(), "other")
