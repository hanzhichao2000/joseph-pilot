"""Offline admission checks for both guided Batch datasets."""

import ast
import importlib
import importlib.util
import json
import os
import sys
from copy import deepcopy
from pathlib import Path

import pandas as pd
import pytest
import yaml

for dependency in ("exchange_calendars", "joseph_alpha", "joseph_mini"):
    if os.environ.get("JOSEPH_GUIDED_TESTS") == "1":
        importlib.import_module(dependency)
    else:
        pytest.importorskip(dependency)


@pytest.fixture
def dual_momentum_batch(monkeypatch):
    root = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum"
    monkeypatch.syspath_prepend(str(root))
    spec = importlib.util.spec_from_file_location(
        "dual_momentum_batch_admission", root / "dual_momentum_batch.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=["china", "gem"])
def config(request):
    path = (
        Path(__file__).resolve().parents[2]
        / "notebooks/dual-momentum"
        / ("china-etf" if request.param == "china" else request.param)
        / "batch.yaml"
    )
    return yaml.safe_load(path.read_text())


def test_both_keys_share_builder_and_admit_full_configuration(config, dual_momentum_batch):
    assert (
        dual_momentum_batch.DAILY_INPUTS["cnequity"] is dual_momentum_batch.DAILY_INPUTS["tiingo"]
    )
    assert dual_momentum_batch.build.validate_cash_universe(config) is True


def test_unknown_mixed_or_malformed_inputs_are_rejected(config, dual_momentum_batch):
    invalid = deepcopy(config)
    invalid["universe"].append({"symbol": "NOT_IN_CATALOG"})
    with pytest.raises((ValueError, KeyError, TypeError)):
        dual_momentum_batch.build.validate_cash_universe(invalid)
    invalid = deepcopy(config)
    invalid["dal"]["sources"]["daily_bars"] = ["unknown"]
    with pytest.raises((ValueError, KeyError, TypeError)):
        dual_momentum_batch.build.validate_cash_universe(invalid)
    invalid = deepcopy(config)
    invalid["dal"]["sources"]["daily_bars"] = []
    with pytest.raises((ValueError, KeyError, TypeError)):
        dual_momentum_batch.build.validate_cash_universe(invalid)
    invalid = deepcopy(config)
    invalid["universe"][0]["role"] = "hurdle"
    with pytest.raises((ValueError, KeyError, TypeError)):
        dual_momentum_batch.build.validate_cash_universe(invalid)


def test_dataset_specific_rules(config, dual_momentum_batch):
    config["universe"].pop()
    if config["dal"]["sources"]["daily_bars"] == ["cnequity"]:
        assert dual_momentum_batch.build.validate_cash_universe(config) is True
    else:
        with pytest.raises(ValueError):
            dual_momentum_batch.build.validate_cash_universe(config)


@pytest.mark.parametrize("date_field,date_value", [("start", "2014-12-31"), ("end", "2025-01-01")])
def test_universe_admission_checks_date_bounds(config, dual_momentum_batch, date_field, date_value):
    assert dual_momentum_batch.validate_cash_universe(config) is True
    invalid = deepcopy(config)
    invalid[date_field] = date_value
    with pytest.raises(ValueError, match="evaluation period"):
        dual_momentum_batch.validate_cash_universe(invalid)


@pytest.mark.parametrize(
    "date_field,date_value",
    [("start", "2014-12-31"), ("end", "2025-01-01"), ("start", "2024-12-28")],
)
def test_rejects_dates_before_gateway_builder_and_data(
    config, dual_momentum_batch, monkeypatch, tmp_path, date_field, date_value
):
    import joseph_trading_gw
    from joseph_mini import cash_config
    from joseph_mini.batch_config import BatchConfig
    from joseph_mini.cash_cli import run_cash_cli

    admission_error = cash_config.CashUniverseAdmissionError

    calls = {"gateway": 0, "builder": 0, "data": 0}

    class ReachedData(Exception):
        pass

    class Gateway:
        def __init__(self, **params):
            calls["gateway"] += 1
            self.effective_params = params

        def quote(self, *args, **kwargs):
            raise AssertionError("unexpected quote")

    def load(provider):
        calls["data"] += 1
        raise ReachedData

    original = dual_momentum_batch.build

    def builder(*args):
        calls["builder"] += 1
        return original(*args)

    builder.validate_cash_universe = original.validate_cash_universe
    monkeypatch.setattr(
        dual_momentum_batch, "DAILY_INPUTS", dict.fromkeys(("cnequity", "tiingo"), builder)
    )
    monkeypatch.setattr(dual_momentum_batch, "load_inputs", load)
    monkeypatch.setitem(sys.modules, "dual_momentum_batch", dual_momentum_batch)
    monkeypatch.setattr(
        joseph_trading_gw, "discover_cash_gateways", lambda: {"CashBarGateway": Gateway}
    )
    with pytest.raises(ReachedData):
        run_cash_cli(BatchConfig.model_validate(config), tmp_path / "valid")
    assert calls["gateway"] == len(config["accounts"])
    assert calls["builder"] == calls["data"] == 1
    calls.update(gateway=0, builder=0, data=0)
    invalid = deepcopy(config)
    invalid[date_field] = date_value
    if date_value == "2024-12-28":
        invalid["end"] = "2024-12-29"
    with pytest.raises(admission_error):
        run_cash_cli(BatchConfig.model_validate(invalid), tmp_path / "invalid")
    assert calls == {"gateway": 0, "builder": 0, "data": 0}


def test_china_asset_selection_paths_match_with_ties_and_threshold(
    dual_momentum_batch, monkeypatch
):
    from joseph_alpha.components import EqualWeight, Momentum, TopK

    symbols = list(dual_momentum_batch.cn.SYMBOLS)
    dates = pd.date_range("2014-12-30", periods=4)
    levels = pd.DataFrame(
        [[100, 100, 100, 100], [110, 110, 100, 90], [110, 110, 100, 90], [110, 110, 100, 90]],
        index=dates,
        columns=symbols,
    )
    bars = type("Bars", (), {"total": levels.stack()})()
    config = yaml.safe_load(
        (
            Path(__file__).resolve().parents[2] / "notebooks/dual-momentum/china-etf/batch.yaml"
        ).read_text()
    )
    config["start"], config["end"] = "2015-01-01", "2015-01-05"
    rule = TopK(factor="trend", k=3, threshold=0.0, rebalance_interval=1)
    factors = {"trend": Momentum(lookback=1)}
    monkeypatch.setattr(dual_momentum_batch, "load_inputs", lambda provider: bars)
    monkeypatch.setattr(dual_momentum_batch, "decisions", lambda bars, dates, plans: plans)
    plans = dual_momentum_batch.build(config, factors, {"test": rule}, {"test": EqualWeight()})

    path = (
        Path(__file__).resolve().parents[2]
        / "notebooks/dual-momentum/china-etf/04_joseph_full.ipynb"
    )
    cells = json.loads(path.read_text())["cells"]
    source = next(
        "".join(c["source"]) for c in cells if "selected = rule.select(" in "".join(c["source"])
    )
    tree = ast.parse(source)
    loop = next(
        n for n in tree.body if isinstance(n, ast.For) and ast.unparse(n.target) == "(day, row)"
    )
    namespace = {
        "scores": levels.pct_change().iloc[1:2],
        "strategies": {"test": (rule, EqualWeight())},
        "levels": levels,
        "factors": factors,
        "plans": {"test": {}},
    }
    exec(compile(ast.Module(body=[loop], type_ignores=[]), str(path), "exec"), namespace)  # noqa: S102
    expected = {symbols[0]: 0.5, symbols[1]: 0.5}
    assert plans["test"][dates[1]] == expected
    assert namespace["plans"]["test"][dates[1]] == expected
