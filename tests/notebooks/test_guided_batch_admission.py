"""Offline admission checks for both guided Batch datasets."""

import importlib.util
import sys
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

pytest.importorskip("exchange_calendars")
pytest.importorskip("joseph_alpha")
pytest.importorskip("joseph_mini")


@pytest.fixture
def guided_batch(monkeypatch):
    root = Path(__file__).resolve().parents[2] / "notebooks/guided"
    monkeypatch.syspath_prepend(str(root))
    spec = importlib.util.spec_from_file_location(
        "guided_batch_admission", root / "guided_batch.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=["china", "gem"])
def config(request):
    path = Path(__file__).resolve().parents[2] / "notebooks/guided" / request.param / "batch.yaml"
    return yaml.safe_load(path.read_text())


def test_both_keys_share_builder_and_admit_full_configuration(config, guided_batch):
    assert guided_batch.DAILY_INPUTS["cnequity"] is guided_batch.DAILY_INPUTS["tiingo"]
    assert guided_batch.build.validate_cash_universe(config) is True


def test_unknown_mixed_or_malformed_inputs_are_rejected(config, guided_batch):
    invalid = deepcopy(config)
    invalid["universe"].append({"symbol": "NOT_IN_CATALOG"})
    with pytest.raises((ValueError, KeyError, TypeError)):
        guided_batch.build.validate_cash_universe(invalid)
    invalid = deepcopy(config)
    invalid["dal"]["sources"]["daily_bars"] = ["unknown"]
    with pytest.raises((ValueError, KeyError, TypeError)):
        guided_batch.build.validate_cash_universe(invalid)
    invalid = deepcopy(config)
    invalid["dal"]["sources"]["daily_bars"] = []
    with pytest.raises((ValueError, KeyError, TypeError)):
        guided_batch.build.validate_cash_universe(invalid)
    invalid = deepcopy(config)
    invalid["universe"][0]["role"] = "hurdle"
    with pytest.raises((ValueError, KeyError, TypeError)):
        guided_batch.build.validate_cash_universe(invalid)


def test_dataset_specific_rules(config, guided_batch):
    config["universe"].pop()
    if config["dal"]["sources"]["daily_bars"] == ["cnequity"]:
        assert guided_batch.build.validate_cash_universe(config) is True
    else:
        with pytest.raises(ValueError):
            guided_batch.build.validate_cash_universe(config)


@pytest.mark.parametrize("date_field,date_value", [("start", "2014-12-31"), ("end", "2025-01-01")])
def test_universe_admission_checks_date_bounds(config, guided_batch, date_field, date_value):
    assert guided_batch.validate_cash_universe(config) is True
    invalid = deepcopy(config)
    invalid[date_field] = date_value
    with pytest.raises(ValueError, match="evaluation period"):
        guided_batch.validate_cash_universe(invalid)


@pytest.mark.parametrize("date_field,date_value", [("start", "2014-12-31"), ("end", "2025-01-01")])
def test_rejects_dates_before_gateway_builder_and_data(
    config, guided_batch, monkeypatch, tmp_path, date_field, date_value
):
    import joseph_trading_gw
    from joseph_mini import cash_config
    from joseph_mini.batch_config import BatchConfig
    from joseph_mini.cash_cli import run_cash_cli

    admission_error = getattr(cash_config, "CashUniverseAdmissionError", None)
    if admission_error is None:
        pytest.skip("Mini does not support cash universe admission")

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

    original = guided_batch.build

    def builder(*args):
        calls["builder"] += 1
        return original(*args)

    builder.validate_cash_universe = original.validate_cash_universe
    monkeypatch.setattr(
        guided_batch, "DAILY_INPUTS", dict.fromkeys(("cnequity", "tiingo"), builder)
    )
    monkeypatch.setattr(guided_batch, "load_inputs", load)
    monkeypatch.setitem(sys.modules, "guided_batch", guided_batch)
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
    with pytest.raises(admission_error):
        run_cash_cli(BatchConfig.model_validate(invalid), tmp_path / "invalid")
    assert calls == {"gateway": 0, "builder": 0, "data": 0}
