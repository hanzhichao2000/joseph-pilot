"""Offline admission checks for both guided Batch datasets."""

import ast
import importlib
import importlib.util
import json
import os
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


@pytest.fixture(params=["gem"])
def config(request):
    # China's batch.yaml follows the unified Batch contract; only GEM still runs
    # through the legacy cash admission checked here.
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
def test_gem_reference_checks_dates_before_data(
    config, dual_momentum_batch, monkeypatch, date_field, date_value
):
    from joseph_alpha.components import EqualWeight, Momentum

    class ReachedData(Exception):
        pass

    def load(provider):
        assert provider == "tiingo"
        raise ReachedData

    monkeypatch.setattr(dual_momentum_batch, "load_inputs", load)
    components = (
        {"trend": Momentum(lookback=12)},
        {"Rotation": dual_momentum_batch.GEM(**config["strategies"][0]["params"])},
        {"equal": EqualWeight()},
    )
    with pytest.raises(ReachedData):
        dual_momentum_batch.build(config, *components)
    invalid = deepcopy(config)
    invalid[date_field] = date_value
    if date_value == "2024-12-28":
        invalid["end"] = "2024-12-29"
    with pytest.raises(ValueError, match="evaluation period|No trading sessions"):
        dual_momentum_batch.build(invalid, *components)


def test_batch_refuses_retired_gem_configuration_before_loading_plugins(
    config, monkeypatch, tmp_path, capsys
):
    from joseph_mini import batch_cli

    def unexpected(*args, **kwargs):
        pytest.fail("retired configuration reached plugin loading or replay")

    monkeypatch.setattr(batch_cli, "_load_plugins", unexpected)
    monkeypatch.setattr(batch_cli, "run_batch", unexpected)
    path = tmp_path / "batch.yaml"
    path.write_text(yaml.safe_dump(config))
    output = tmp_path / "out"
    assert batch_cli.main(["batch", "--path-config", str(path), "--dir-output", str(output)]) == 1
    assert "joseph batch:" in capsys.readouterr().err
    assert not output.exists()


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
    # The China batch.yaml follows the unified Batch contract; the legacy
    # builder under comparison needs its own cash-shaped configuration.
    config = {
        "start": "2015-01-01",
        "end": "2015-01-05",
        "dal": {
            "sources": {
                "daily_bars": ["cnequity"],
                "trading_calendar": ["exchange_calendars"],
                "corporate_actions": ["archived_notices"],
            }
        },
        "universe": [{"symbol": s, "name": s} for s in symbols],
        "accounts": [{"id": "test", "initial_capital": 100000}],
    }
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
