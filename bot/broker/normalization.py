from __future__ import annotations

# Canonical mapping: Kraken proprietary code → standard code
_ASSET_NORM: dict[str, str] = {
    # X-prefixed crypto
    "XXBT": "XBT",  "XETH": "ETH",  "XLTC": "LTC",
    "XXRP": "XRP",  "XXLM": "XLM",  "XZEC": "ZEC",  "XDASH": "DASH",
    # Z-prefixed fiat
    "ZUSD": "USD",  "ZEUR": "EUR",  "ZGBP": "GBP",
    "ZCAD": "CAD",  "ZJPY": "JPY",
}

# Quote suffixes ordered longest-first to avoid partial-match ambiguity (ZUSD before USD).
_QUOTE_SUFFIXES: tuple[str, ...] = (
    "ZUSD", "ZEUR", "ZGBP", "ZCAD", "ZJPY",
    "USD",  "EUR",  "GBP",  "CAD",  "JPY",
)

# Canonical fiat asset codes (used by callers to identify fiat holdings).
FIAT_ASSETS: frozenset[str] = frozenset({"USD", "EUR", "GBP", "CAD", "JPY"})


def normalize_kraken_asset(code: str) -> str:
    """Return canonical asset code, stripping Kraken X/Z prefix where applicable.

    Examples: XXBT -> XBT, ZUSD -> USD, ETH -> ETH (pass-through).
    """
    upper = code.upper()
    return _ASSET_NORM.get(upper, upper)


def normalize_kraken_pair(pair: str) -> str:
    """Normalize a Kraken trading pair by parsing (base, quote) at boundary only.

    Deterministic: only normalizes recognized base/quote tokens, never by arbitrary
    substring replacement.

    Examples:
        XXBTZUSD -> XBTUSD
        XETHZEUR -> ETHEUR
        XBTUSD   -> XBTUSD   (already canonical, pass-through)
        XXBTUSD  -> XBTUSD
    """
    upper = pair.upper()
    for suffix in _QUOTE_SUFFIXES:
        if upper.endswith(suffix) and len(upper) > len(suffix):
            base = upper[: -len(suffix)]
            quote = suffix
            return normalize_kraken_asset(base) + normalize_kraken_asset(quote)
    # No recognized quote suffix — normalize as a single asset code
    return normalize_kraken_asset(upper)
