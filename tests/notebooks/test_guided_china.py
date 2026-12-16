from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture
def inputs(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "notebooks/guided"))
    import china_inputs

    return china_inputs


def test_local_mode_never_substitutes_generated_prices(inputs, monkeypatch, tmp_path):
    monkeypatch.setenv("PILOT_ETF_DAL_ROOT", str(tmp_path))
    monkeypatch.delenv("ETF_RECEIPT_SHA256", raising=False)
    with pytest.raises(ValueError, match="three local"):
        inputs.lesson("local", dal=False)
    with pytest.raises(ValueError, match="clear local"):
        inputs.lesson("synthetic", dal=True)
    (tmp_path / "etf_daily_inputs.revision.json").write_text("{}")
    monkeypatch.setenv("ETF_RECEIPT_SHA256", "wrong")
    with pytest.raises(ValueError, match="digest"):
        inputs.independent(tmp_path)
    with pytest.raises(ValueError, match="digest"):
        inputs.verified(tmp_path)


def test_warmup_and_deferred_income(inputs):
    from reference import run

    dates = pd.bdate_range("2024-01-02", periods=184)
    symbols = inputs.POOLS["china"]
    index = pd.MultiIndex.from_product([dates, symbols], names=["date", "symbol"])
    frame = pd.DataFrame({"close": 10.0, "volume": 100}, index=index)
    frame.loc[(dates[0], symbols[0]), "close"] = 9
    frame.loc[(dates[-2], symbols[0]), "close"] = 9
    action = (symbols[0], dates[-2], dates[-3], dates[-1], 1)
    panel = inputs.panel(frame.copy(), dates, [action])
    book = run(panel, "china", bp=0)
    assert book.signal.iloc[0] == dates[180]
    assert book.cash.tolist() == [0, 0, 10000]
    assert book.receivable.tolist() == [0, 10000, 0]
    assert book.nav.tolist() == [100000, 100000, 110000]
    with pytest.raises(ValueError, match="gaps"):
        inputs.panel(frame.iloc[:-1].copy(), dates, [action])
    with pytest.raises(ValueError, match="warm-up"):
        inputs.panel(frame.copy(), dates[:181], [])


def test_native_read_requires_explicit_config_and_matching_universe(inputs, monkeypatch):
    import json

    monkeypatch.delenv("CNE_CONFIG", raising=False)
    with pytest.raises(ValueError, match="CNE_CONFIG"):
        inputs.check_mode("cne")
    request = {"symbols": inputs.POOLS["china"], "start": "2024-01-02", "end": "2025-01-02"}
    monkeypatch.setattr(
        inputs,
        "snapshot_reader",
        lambda root: lambda name: json.dumps({"source_receipt": {"request": request}}),
    )
    assert inputs.cne_window(None) == ("2024-01-02", "2025-01-02")
    request["symbols"] = request["symbols"][:-1]
    with pytest.raises(ValueError, match="universe"):
        inputs.cne_window(None)
