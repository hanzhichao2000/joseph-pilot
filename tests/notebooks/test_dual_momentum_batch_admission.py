"""Offline checks of the installed Batch configuration."""

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml


def test_gem_05_uses_registered_month_end_components_and_read_only_hurdle():
    path = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum/gem/batch.yaml"
    config = yaml.safe_load(path.read_text())
    assert config["decision_path"] == "composed" and config["mode"] == "event"
    assert config["timezone"] == "America/New_York"
    assert config["trading_gateway"] == {
        "klass": "joseph_trading_gw_bar.BarGateway",
        "params": {
            "fill_timing": "next_close",
            "bar_class": "daily",
            "participation": 1.0,
            "commission_bp": 5,
            "round_fees": False,
        },
    }
    assert config["dal"]["sources"]["spot-bar"] == ["tiingo"]
    assert not (
        {"cache_dir", "revisions", "expected_records", "replay_manifests"} & config["dal"].keys()
    )
    (factor,) = config["factors"]
    assert factor["klass"] == "joseph_alpha.components.Momentum"
    assert factor["inputs"] == ["adj_close"] and factor["sampling"] == "month_end"
    assert factor["params"] == {"lookback": 12}
    (signal,) = config["signal_generators"]
    assert signal["klass"] == "joseph_alpha.signals.ReturnScore"
    assert signal["factors"] == [factor["id"]]
    tradeable = {"NYSE_ARCA.SPY", "NASDAQ.ACWX", "NYSE_ARCA.AGG"}
    hurdle = "NYSE_ARCA.BIL"
    assert {item["symbol"] for item in config["universe"]} == tradeable | {hurdle}
    assert "memory" not in config["dal"]
    providers = config["dal"]["providers"]
    assert all("cache" not in settings for settings in providers.values())
    assert providers["tiingo"]["calendar"] == providers["exchange_calendars"]["calendar"] == "XNYS"
    assert {item["symbol"] for item in providers["tiingo"]["mappings"]} == tradeable | {hurdle}
    assert all(str(item["start"]) == "2013-12-31" for item in providers["tiingo"]["mappings"])
    rotation, *benchmarks = config["strategies"]
    assert rotation["klass"] == "joseph_alpha.gem.GEM"
    assert rotation["params"]["gate"] == "us_gate"
    assert rotation["params"]["roles"] == {
        "us": "NYSE_ARCA.SPY",
        "international": "NASDAQ.ACWX",
        "bonds": "NYSE_ARCA.AGG",
        "hurdle": hurdle,
    }
    assert rotation["auxiliary_signals"] == {signal["id"]: [hurdle]}
    assert set(rotation["instruments"]) == tradeable
    assert all(rule["schedule"]["at"] == "month_last_close" for rule in config["strategies"])
    assert all("every_trading_days" not in rule["schedule"] for rule in config["strategies"])
    assert all(hurdle not in rule["instruments"] for rule in config["strategies"])
    assert all(rule["klass"] == "joseph_alpha.components.SelectAll" for rule in benchmarks)
    assert all(
        item["klass"] == "joseph_alpha.components.EqualWeight" for item in config["portfolios"]
    )


def test_gem_classic_uses_internal_symbols_dal_v2_and_reconciles_adj_open(monkeypatch):
    from joseph_api.symbol_utils import Exchange, parse_internal_symbol

    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "notebooks/dual-momentum"))
    import yaml
    from daily_inputs import gem_request
    from symbol_identity import GEM_CLASSIC_POOL, GEM_POOL

    path = root / "notebooks/dual-momentum/gem/batch_classic.yaml"
    config = yaml.safe_load(path.read_text())
    assert (str(config["start"]), str(config["end"])) == ("2010-01-01", "2025-12-31")
    assert config["dal"]["sources"] == {
        "spot-bar": ["tiingo"],
        "trading-calendar": ["exchange_calendars"],
    }
    assert not (
        {
            "cache_dir",
            "revisions",
            "replay_manifests",
            "expected_records",
            "futures_v2",
            "lake_snapshots",
        }
        & config["dal"].keys()
    )
    assert config["plugins"] == ["joseph_dal_tiingo"]
    providers = config["dal"]["providers"]
    assert all("cache" not in settings for settings in providers.values())
    assert providers["tiingo"]["calendar"] == providers["exchange_calendars"]["calendar"] == "XNYS"

    expected = {
        "NYSE_ARCA.SPY": ("SPY", Exchange.NYSE_ARCA),
        "NYSE_ARCA.VEU": ("VEU", Exchange.NYSE_ARCA),
        "NASDAQ.ACWX": ("ACWX", Exchange.NASDAQ),
        "NYSE_ARCA.AGG": ("AGG", Exchange.NYSE_ARCA),
        "NYSE_ARCA.BIL": ("BIL", Exchange.NYSE_ARCA),
        "NASDAQ.BND": ("BND", Exchange.NASDAQ),
    }
    assert set(GEM_CLASSIC_POOL) == set(expected) and GEM_POOL["NYSE_ARCA.SPY"] == "SPY"
    assert "NASDAQ.BND" not in GEM_POOL and "NYSE_ARCA.VEU" not in GEM_POOL
    universe = [item["symbol"] for item in config["universe"]]
    assert set(universe) == set(expected) and len(universe) == len(set(universe))
    mappings = {item["symbol"]: item for item in providers["tiingo"]["mappings"]}
    assert set(mappings) == set(universe)
    for symbol, (ticker, exchange) in expected.items():
        assert parse_internal_symbol(symbol) == (exchange, ticker)
        assert mappings[symbol]["ticker"] == ticker
        assert mappings[symbol]["ticker"] == GEM_CLASSIC_POOL[symbol]
        assert str(mappings[symbol]["start"]) == "2008-12-01"
        assert str(mappings[symbol]["end"]) == "2025-12-31"

    roles = {
        "us": "NYSE_ARCA.SPY",
        "international": "NYSE_ARCA.VEU",
        "bonds": "NASDAQ.BND",
        "hurdle": "NYSE_ARCA.BIL",
    }
    rotation, *benchmarks = config["strategies"]
    assert rotation["params"]["roles"] == roles
    assert rotation["auxiliary_signals"] == {"score": ["NYSE_ARCA.BIL"]}
    assert set(rotation["instruments"]) == {"NYSE_ARCA.SPY", "NYSE_ARCA.VEU", "NASDAQ.BND"}
    assert {rule["id"] for rule in benchmarks} == {
        "Equal_weight",
        "SPY",
        "VEU",
        "BND",
        "AGG",
        "ACWX",
    }
    for rule in config["strategies"]:
        assert set(rule["instruments"]) <= set(universe)
        assert "NYSE_ARCA.BIL" not in rule["instruments"]
        for symbol in rule["instruments"]:
            assert parse_internal_symbol(symbol)[0] in {Exchange.NYSE_ARCA, Exchange.NASDAQ}
    joseph_dal_tiingo = pytest.importorskip("joseph_dal_tiingo")
    assert joseph_dal_tiingo.TiingoProvider.validate_daily_universe(config) is True

    days = pd.date_range("2008-12-01", periods=3, freq="D")
    req_days, req_symbols = gem_request(days, pool=GEM_CLASSIC_POOL)
    assert req_days == set(days.date)
    assert {m.symbol: m.ticker for m in req_symbols} == GEM_CLASSIC_POOL


def test_adj_open_derivation_and_reconciliation(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "notebooks/dual-momentum"))
    import gem_history
    from symbol_identity import GEM_CLASSIC_POOL

    bars = pd.DataFrame(
        {
            "open": [50.0, 52.0, 49.0],
            "close": [100.0, 104.0, 98.0],
            "adj_close": [80.0, 83.2, 78.4],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
    )
    derived = gem_history.derive_adj_open(bars)
    assert derived.name == "adj_open"
    assert derived.tolist() == pytest.approx([40.0, 41.6, 39.2])
    native = (derived * 1.0000000001).rename("adjOpen")
    report = gem_history.reconcile_adj_open(derived, native)
    assert report["matched"] is True and report["rows"] == 3
    assert report["max_abs_diff"] < 1e-8
    with pytest.raises(ValueError, match="mismatch"):
        gem_history.reconcile_adj_open(derived, native + 0.5)
    with pytest.raises(ValueError, match="dates differ"):
        gem_history.reconcile_adj_open(derived, native.iloc[:2])
    with pytest.raises(ValueError, match="dates differ"):
        gem_history.reconcile_adj_open(derived.iloc[:2], native)
    with pytest.raises(ValueError, match="nonempty"):
        gem_history.reconcile_adj_open(derived.iloc[:0], native.iloc[:0])
    with pytest.raises(ValueError, match="unique"):
        gem_history.reconcile_adj_open(pd.concat([derived, derived.iloc[:1]]), native)
    with pytest.raises(ValueError, match="Missing open"):
        gem_history.derive_adj_open(bars.drop(columns="open"))
    bad = bars.copy()
    bad.loc[bad.index[0], "close"] = 0.0
    with pytest.raises(ValueError, match="Invalid derived"):
        gem_history.derive_adj_open(bad)
    bad_neg = bars.copy()
    bad_neg.loc[bad_neg.index[0], "open"] = -10.0
    with pytest.raises(ValueError, match="Invalid derived"):
        gem_history.derive_adj_open(bad_neg)
    with pytest.raises(ValueError, match="Invalid derived"):
        gem_history.derive_adj_open(bars.iloc[:0])

    captured = {}

    def fake_prices(ticker, start, end):
        captured["ticker"] = ticker
        return [
            {
                "date": f"{d:%Y-%m-%d}T00:00:00.000Z",
                "close": 100.0,
                "adjClose": 80.0,
                "divCash": 0.0,
                "splitFactor": 1.0,
                "adjOpen": 40.0,
            }
            for d in pd.to_datetime(["2024-01-02", "2024-01-03"])
        ]

    monkeypatch.setattr(gem_history, "_prices", fake_prices)
    native_open = gem_history.native_adj_open(
        "NASDAQ.BND", "2008-12-01", "2025-12-31", GEM_CLASSIC_POOL
    )
    assert captured["ticker"] == "BND" and native_open.tolist() == [40.0, 40.0]
    gem_history.daily("NYSE_ARCA.VEU", pool=GEM_CLASSIC_POOL)
    assert captured["ticker"] == "VEU"
    with pytest.raises(ValueError, match="Unexpected ticker"):
        gem_history.daily("VEU.O", pool=GEM_CLASSIC_POOL)
    with pytest.raises(ValueError, match="Unexpected ticker"):
        gem_history.native_adj_open("NYSE_ARCA.VGTSX", "2008-12-01", "2025-12-31", GEM_CLASSIC_POOL)
    monkeypatch.setattr(gem_history, "_prices", lambda *args: [])
    with pytest.raises(ValueError, match="Invalid native"):
        gem_history.native_adj_open("NASDAQ.BND", "2008-12-01", "2025-12-31", GEM_CLASSIC_POOL)


def test_china_teaching_selection_matches_independent_reference():
    """Check the actual lesson loop and components on ties, zero, and a changed target."""
    import ast
    import json

    import pandas as pd
    import pytest

    components = pytest.importorskip("joseph_alpha.components")
    path = (
        Path(__file__).resolve().parents[2]
        / "notebooks/dual-momentum/china-etf/04_joseph_full.ipynb"
    )
    cells = json.loads(path.read_text())["cells"]
    source = next(
        "".join(c["source"]) for c in cells if "selected = rule.select(" in "".join(c["source"])
    )
    loop = next(
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.For) and ast.unparse(node.target) == "(day, row)"
    )
    scores = pd.DataFrame(
        [[0.1, 0.1, 0.0, -0.1], [0.0, -0.1, 0.2, 0.1], [0.0, 0.0, -0.1, -0.2]],
        columns=["A", "B", "C", "D"],
        index=pd.date_range("2020-01-01", periods=3),
    )
    rule = components.TopK(factor="trend", k=2, threshold=0.0, rebalance_interval=1)
    namespace = {
        "scores": scores,
        "strategies": {"test": (rule, components.EqualWeight())},
        "plans": {"test": {}},
    }
    exec(compile(ast.Module(body=[loop], type_ignores=[]), str(path), "exec"), namespace)  # noqa: S102

    def reference(row):
        ranked = sorted(
            ((-score, i, symbol) for i, (symbol, score) in enumerate(row.items()) if score > 0)
        )[:2]
        return {symbol: 1 / len(ranked) for _, _, symbol in ranked}

    expected = {day: reference(row) for day, row in scores.iterrows()}
    actual = namespace["plans"]["test"]

    def check_targets(targets):
        assert targets == expected

    check_targets(actual)
    assert list(actual.values()) == [{"A": 0.5, "B": 0.5}, {"C": 0.5, "D": 0.5}, {}]
    wrong = dict(actual)
    wrong[scores.index[1]] = {"A": 0.5, "D": 0.5}
    with pytest.raises(AssertionError):
        check_targets(wrong)


@pytest.mark.parametrize("fail", [False, True])
def test_china_reader_consumes_and_closes_canonical_stream(monkeypatch, tmp_path, fail):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "notebooks/dual-momentum"))
    import china_history
    from joseph_api import RevisionRecord
    from joseph_dal import streaming, verify
    from joseph_dal_cnequity import legacy_adapter
    from joseph_mini import notebook as batch

    path = root / "notebooks/dual-momentum/china-etf/04_joseph_full.ipynb"
    cells = json.loads(path.read_text())["cells"]
    source = next(
        "".join(cell["source"])
        for cell in cells
        if "stream = open_stream(" in "".join(cell["source"])
    )
    expected = tmp_path / "expected.json"
    expected.write_text("{}")
    revision = SimpleNamespace()
    record = SimpleNamespace()
    config = SimpleNamespace(
        data={
            "dal": {
                "revisions": {"spot-bar": [str(tmp_path / "revision")]},
                "expected_records": {"spot-bar": str(expected)},
            }
        }
    )
    monkeypatch.setattr(batch, "load", lambda *args, **kwargs: config)
    monkeypatch.setattr(RevisionRecord, "model_validate_json", lambda text: record)
    monkeypatch.setattr(verify, "admit_receipt_file", lambda *args: revision)
    monkeypatch.setattr(china_history, "history", lambda raw, notices: raw)

    scope = frozenset({"canonical-cell"})
    provider = SimpleNamespace(coverage=lambda admitted: SimpleNamespace(cells=scope))
    monkeypatch.setattr(legacy_adapter, "daily_adapter", lambda: SimpleNamespace(provider=provider))
    event = {"day": "2020-01-02", "symbol": "SSE.510050", "close": 1.0, "volume": 2.0}

    class Stream:
        def __init__(self):
            self.pending = True
            self.closed = False

        def peek(self):
            if fail:
                raise RuntimeError("stream failed")
            return object() if self.pending else None

        def next(self):
            self.pending = False
            return event

        def close(self):
            self.closed = True

    stream = Stream()

    def open_stream(revisions, capability, *, single_revision):
        scoped = revisions[0]
        assert scoped.revision is revision
        assert scoped.scope == scope and scoped.provider is provider
        assert capability == "spot-bar" and single_revision is True
        return stream

    monkeypatch.setattr(streaming, "open_stream", open_stream)
    namespace = {"Path": Path, "pd": pd, "frozen": tmp_path}
    if fail:
        with pytest.raises(RuntimeError, match="stream failed"):
            exec(source, namespace)  # noqa: S102
    else:
        exec(source, namespace)  # noqa: S102
        assert namespace["events"] == [event]
        assert namespace["bars"].to_dict("records") == [
            {
                "trade_date": pd.Timestamp("2020-01-02"),
                "symbol": "SSE.510050",
                "close": 1.0,
                "volume": 2.0,
            }
        ]
    assert stream.closed
