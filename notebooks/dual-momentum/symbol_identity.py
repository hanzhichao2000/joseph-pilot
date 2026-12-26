"""Native identifiers for the guided datasets."""

CHINA_POOL = {
    "SSE.510050": "510050.SH",
    "SSE.510300": "510300.SH",
    "SSE.510500": "510500.SH",
    "SSE.512100": "512100.SH",
}
GEM_POOL = {
    "NYSE_ARCA.SPY": "SPY",
    "NASDAQ.ACWX": "ACWX",
    "NYSE_ARCA.BIL": "BIL",
    "NYSE_ARCA.AGG": "AGG",
}
GEM_CLASSIC_POOL = {
    "NYSE_ARCA.SPY": "SPY",
    "NYSE_ARCA.VEU": "VEU",
    "NASDAQ.ACWX": "ACWX",
    "NYSE_ARCA.AGG": "AGG",
    "NYSE_ARCA.BIL": "BIL",
    "NASDAQ.BND": "BND",
}

_DATASET_POOLS = CHINA_POOL | GEM_POOL | GEM_CLASSIC_POOL
NATIVE_TO_INTERNAL = {vendor: symbol for symbol, vendor in _DATASET_POOLS.items()}


def native(symbol: str) -> str:
    return _DATASET_POOLS[symbol]


def internal(symbol: str) -> str:
    return NATIVE_TO_INTERNAL[symbol]
