"""Contract tests for the dual-momentum symbol identity boundary."""

import importlib
import re
import sys
from pathlib import Path

import pytest
from joseph_api.symbol_utils import parse_internal_symbol

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "notebooks/dual-momentum"))


def admission():
    return importlib.import_module("symbol_admission")


def identity():
    return importlib.import_module("symbol_identity")


@pytest.mark.parametrize(
    "symbol",
    [
        "510050.SH",
        "SPY",
        "SSE.SSE.510050",
        "SSE.",
        " SSE.510050 ",
        "UNKNOWN.x",
        "FOO.510050",
        "SSE.51 0050",
        "SSE.5100\t50",
    ],
)
def test_invalid_symbols_are_rejected(symbol):
    with pytest.raises(ValueError, match=re.escape(symbol)):
        admission().validate_symbol(symbol)


def test_universe_rejects_absent_role_and_duplicate():
    with pytest.raises(ValueError, match="NYSE_ARCA.AGG"):
        admission().validate_universe(
            ["NYSE_ARCA.SPY"], {"bonds": "NYSE_ARCA.AGG"}, pool=identity().GEM_POOL
        )
    with pytest.raises(ValueError, match="SSE.510050"):
        admission().validate_universe(["SSE.510050", "SSE.510050"], pool=identity().CHINA_POOL)


def test_same_suffix_on_different_exchanges_is_distinct():
    admission().validate_universe(
        ["SSE.510050", "SZSE.510050"], pool={"SSE.510050": "a", "SZSE.510050": "b"}
    )


def test_parser_preserves_suffix_case():
    assert parse_internal_symbol("SHFE.rb2401")[1] == "rb2401"


@pytest.mark.parametrize(
    "symbol,vendor",
    [
        ("SSE.510050", "510050.SH"),
        ("SSE.510300", "510300.SH"),
        ("SSE.510500", "510500.SH"),
        ("SSE.512100", "512100.SH"),
        ("NYSE_ARCA.SPY", "SPY"),
        ("NASDAQ.ACWX", "ACWX"),
        ("NYSE_ARCA.BIL", "BIL"),
        ("NYSE_ARCA.AGG", "AGG"),
        ("NYSE_ARCA.VEU", "VEU"),
        ("NASDAQ.BND", "BND"),
    ],
)
def test_native_catalog_mapping(symbol, vendor):
    assert identity().native(symbol) == vendor
    assert identity().internal(vendor) == symbol


def test_gem_classic_pool_uses_internal_symbols_and_bare_tickers():
    from joseph_api.symbol_utils import Exchange, parse_internal_symbol

    ids = identity()
    assert ids.GEM_POOL == {
        "NYSE_ARCA.SPY": "SPY",
        "NASDAQ.ACWX": "ACWX",
        "NYSE_ARCA.BIL": "BIL",
        "NYSE_ARCA.AGG": "AGG",
    }
    expected = {
        "NYSE_ARCA.SPY": ("SPY", Exchange.NYSE_ARCA),
        "NYSE_ARCA.VEU": ("VEU", Exchange.NYSE_ARCA),
        "NASDAQ.ACWX": ("ACWX", Exchange.NASDAQ),
        "NYSE_ARCA.AGG": ("AGG", Exchange.NYSE_ARCA),
        "NYSE_ARCA.BIL": ("BIL", Exchange.NYSE_ARCA),
        "NASDAQ.BND": ("BND", Exchange.NASDAQ),
    }
    assert ids.GEM_CLASSIC_POOL == {symbol: ticker for symbol, (ticker, _) in expected.items()}
    for symbol, (ticker, exchange) in expected.items():
        assert admission().validate_symbol(symbol) == symbol
        assert parse_internal_symbol(symbol) == (exchange, ticker)
        assert ids.native(symbol) == ticker
        assert ids.internal(ticker) == symbol
        assert "." not in ticker
    assert "NYSE_ARCA.VGTSX" not in ids.GEM_CLASSIC_POOL
    admission().validate_universe(
        list(ids.GEM_CLASSIC_POOL),
        {"us": "NYSE_ARCA.SPY", "international": "NYSE_ARCA.VEU", "bonds": "NASDAQ.BND"},
        pool=ids.GEM_CLASSIC_POOL,
        complete=True,
    )


def test_native_rejects_unknown():
    with pytest.raises(KeyError):
        identity().native("SSE.999999")


def test_catalog_and_consumers_import_without_joseph():
    import subprocess

    folder = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum"
    script = """
import importlib, sys
sys.modules['joseph_api'] = None
sys.modules['joseph_api.symbol_utils'] = None
for name in ('symbol_identity', 'sample', 'reference'):
    importlib.reload(importlib.import_module(name))
"""
    subprocess.run([sys.executable, "-c", script], cwd=folder, check=True)


def test_china_notice_locations(tmp_path):
    from china_history import notice_location

    paths = set()
    for symbol, ticker in zip(
        identity().CHINA_POOL, ("510050", "510300", "510500", "512100"), strict=True
    ):
        url, path = notice_location(symbol, tmp_path)
        assert url.endswith(f"fhsp_{ticker}.html")
        assert path == tmp_path / f"{ticker}.html"
        paths.add(path)
    assert len(paths) == 4


def test_dataset_universe_admission():
    for symbols, pool, complete, offending in [
        (["NYSE_ARCA.SPY"], identity().CHINA_POOL, False, "NYSE_ARCA.SPY"),
        (["SSE.510050"], identity().GEM_POOL, True, "SSE.510050"),
        (list(identity().GEM_POOL)[:-1], identity().GEM_POOL, True, "NYSE_ARCA.AGG"),
    ]:
        with pytest.raises(ValueError, match=re.escape(offending)):
            admission().validate_universe(symbols, pool=pool, complete=complete)
    admission().validate_universe(list(identity().CHINA_POOL)[:2], pool=identity().CHINA_POOL)


def test_china_history_accepts_native_listing(monkeypatch, tmp_path):
    import china_history as cn
    import pandas as pd
    from symbol_identity import native

    day = pd.Timestamp("2020-01-02")

    class Calendar:
        sessions = pd.DatetimeIndex([day])

    monkeypatch.setattr(cn, "SYMBOLS", ["SSE.510050"])
    monkeypatch.setattr(cn, "HALTS", {})
    monkeypatch.setattr(cn, "CONVERSIONS", {})
    monkeypatch.setattr(cn, "distributions", lambda folder: [])
    import exchange_calendars

    monkeypatch.setattr(exchange_calendars, "get_calendar", lambda *args, **kwargs: Calendar())
    raw = pd.DataFrame([{"symbol": "510050.SH", "trade_date": day, "close": 1.0, "volume": 100}])
    result = cn.history(raw, tmp_path)
    assert result.index.get_level_values("symbol").tolist() == ["SSE.510050"]
    assert native("SSE.510050") == "510050.SH"
