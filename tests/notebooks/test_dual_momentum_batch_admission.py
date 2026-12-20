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


@pytest.fixture
def config():
    # Preserve the retired, cash-shaped GEM declaration as the 04 builder's
    # legacy regression input; the 05 YAML now uses registered Mini roles.
    path = Path(__file__).parent / "fixtures/gem_legacy_04.yaml"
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
    from joseph_mini import batch, batch_cli

    def unexpected(*args, **kwargs):
        pytest.fail("retired configuration reached plugin loading or replay")

    loader = batch_cli if hasattr(batch_cli, "_load_plugins") else batch
    monkeypatch.setattr(loader, "_load_plugins", unexpected)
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


def test_gem_05_uses_registered_month_end_components_and_read_only_hurdle():
    path = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum/gem/batch.yaml"
    config = yaml.safe_load(path.read_text())
    assert config["decision_path"] == "composed" and config["mode"] == "event"
    assert config["timezone"] == "America/New_York"
    assert config["trading_gateway"]["klass"] == "joseph_trading_gw_bar.BarGateway"
    assert config["dal"]["sources"]["daily_bars"] == ["tiingo"]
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
    memory = config["dal"]["memory"]["providers"]
    assert memory["tiingo"]["calendar"] == memory["exchange_calendars"]["calendar"] == "XNYS"
    assert {item["symbol"] for item in memory["tiingo"]["mappings"]} == tradeable | {hurdle}
    assert all(str(item["start"]) == "2013-12-31" for item in memory["tiingo"]["mappings"])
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
