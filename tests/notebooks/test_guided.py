from pathlib import Path

import nbformat
import pandas as pd
import pytest

ROOT = Path("notebooks/guided")


@pytest.mark.parametrize("case", ["gem", "china"])
def test_lesson(case, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    from compare import compare
    from reference import run
    from sample import dal_sample, fixture, validate

    paths = sorted((ROOT / case).glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04"]
    for path in paths:
        nbformat.validate(nbformat.read(path, 4))
    source = (ROOT / case / "SOURCE.md").read_text()
    for field in ("Publication:", "Edition:", "Chapter:", "Published parameters:"):
        assert field in source
    raw = fixture(case)
    verified = dal_sample(case)
    compare(raw, verified, 1e-12)
    book = run(verified, case)
    assert book.signal.iloc[0] == pd.Timestamp("2020-12-31")
    assert book.symbol.iloc[0] == ("SPY" if case == "gem" else "512100.SH")
    assert book.cash.min() >= 0 and book.dividend.sum() > 0
    assert (book.sold.gt(0) & book.bought.gt(0) & book.fee.gt(0)).any()
    changed = book.copy()
    changed.loc[book.index[2], "cash"] += 1
    with pytest.raises(ValueError, match="First difference .* cash"):
        compare(book, changed)
    with pytest.raises(ValueError, match="gaps"):
        validate(raw.iloc[1:], case)
    with pytest.raises(ValueError, match="Duplicate"):
        validate(pd.concat([raw, raw]), case)
    raw.iloc[100, 0] *= 2
    with pytest.raises(ValueError, match="Conflicting"):
        validate(raw, case)
