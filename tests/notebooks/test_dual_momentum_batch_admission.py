"""Offline admission checks for the two Batch strategy configurations."""

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum"


@pytest.fixture(params=[("china-etf", "china_rotation"), ("gem", "gem_rotation")])
def course(request, monkeypatch):
    folder, module_name = request.param
    monkeypatch.syspath_prepend(str(ROOT))
    path = ROOT / folder
    spec = importlib.util.spec_from_file_location(module_name, path / f"{module_name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = yaml.safe_load((path / "batch.yaml").read_text())
    if folder == "china-etf":
        monkeypatch.setenv("ETF_EVENTS", "unused")
        monkeypatch.setattr(module, "security_events", lambda _: {})
    return folder, module, config


def test_configured_strategies_accept_their_pool(course):
    _, module, config = course
    symbols = [entry["symbol"] for entry in config["universe"]]
    for entry in config["strategies"]:
        strategy = module.STRATEGIES[entry["klass"]](**entry["params"])
        assert list(strategy.symbols) == symbols


def test_actual_strategies_reject_wrong_pool_before_events(course, monkeypatch):
    folder, module, config = course
    if folder == "china-etf":
        monkeypatch.setattr(module, "security_events", lambda _: pytest.fail("events accessed"))
        wrong = "NYSE_ARCA.SPY"
    else:
        wrong = "SSE.510050"
    for entry in config["strategies"]:
        params = dict(entry["params"])
        params["primary_instrument"] = wrong
        with pytest.raises(ValueError, match="outside dataset"):
            module.STRATEGIES[entry["klass"]](**params)


def test_actual_strategies_reject_duplicate_instrument(course):
    _, module, config = course
    entry = config["strategies"][0]
    params = dict(entry["params"])
    params["additional_instruments"] = [params["primary_instrument"]]
    with pytest.raises(ValueError, match="Duplicate"):
        module.STRATEGIES[entry["klass"]](**params)


def test_gem_requires_complete_pool(course):
    folder, module, config = course
    if folder != "gem":
        pytest.skip("GEM requires all four symbols; China permits subsets")
    params = dict(config["strategies"][0]["params"])
    params["additional_instruments"] = params["additional_instruments"][:-1]
    with pytest.raises(ValueError, match="Missing dataset symbols"):
        module.STRATEGIES["GEM"](**params)
