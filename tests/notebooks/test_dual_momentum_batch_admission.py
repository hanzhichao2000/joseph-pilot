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
            "fill_timing": "same_close",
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
