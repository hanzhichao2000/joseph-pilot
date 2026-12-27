"""Exercise the distributed lessons on invented prices, with no historical input."""

import json
from pathlib import Path

import nbformat
import numpy as np
from nbclient import NotebookClient

ROOT = Path("notebooks/dual-momentum/gem-classic").resolve()
REPORT = """
import hashlib
bad = bounds.copy()
bad.loc[bad.index[-1], "entry"] += pd.Timedelta(days=1)
try:
    reference(bad, adjusted_open)
except ValueError as error:
    assert "Incorrect entry session" in str(error)
else:
    raise AssertionError("Accepted an incorrect final opening boundary")
import json
print(json.dumps({
    "sessions": sessions.strftime("%Y-%m-%d").tolist(),
    "prices": [hashlib.sha256(bars[k].to_numpy(dtype="<f8").tobytes()).hexdigest() for k in ("open", "close", "adj_close")],
    "decisions": signals.index.strftime("%Y-%m-%d").tolist(),
    "scores": signals[assets].values.tolist(),
    "targets": [s.split(".")[-1] for s in signals.target],
    "entries": bounds.entry.dt.strftime("%Y-%m-%d").tolist(),
    "legs": ledger.legs.tolist(),
    "returns": ledger.net.tolist(),
    "nav": wealth.net.tolist(),
}))
"""


def run_lesson(number):
    (path,) = ROOT.glob(f"{number}_*.ipynb")
    book = nbformat.read(path, as_version=4)
    nbformat.validate(book)
    assert all(not c.outputs for c in book.cells if c.cell_type == "code")
    book.cells.append(nbformat.v4.new_code_cell(REPORT))
    NotebookClient(
        book, kernel_name="python3", timeout=120, resources={"metadata": {"path": str(ROOT)}}
    ).execute()
    return json.loads(book.cells[-1].outputs[0].text)


def test_classic_dal_and_alpha_match_reference(monkeypatch):
    for name in ("SOURCE", "MANIFEST", "PARQUET", "CONTROL_MANIFEST"):
        monkeypatch.delenv(f"GEM_CLASSIC_{name}", raising=False)
    reference = run_lesson("02")
    assert len(reference["sessions"]) == 4298
    assert len(reference["targets"]) == 193
    assert len(reference["entries"]) == 192
    assert len(reference["returns"]) == 191
    for lesson in ("03", "04"):
        result = run_lesson(lesson)
        for key in ("prices", "sessions", "decisions", "targets", "entries", "legs"):
            assert result[key] == reference[key], (lesson, key)
        for key in ("scores", "returns", "nav"):
            np.testing.assert_allclose(result[key], reference[key], rtol=0, atol=1e-12)


def test_classic_batch_cash_and_timing(monkeypatch):
    for name in ("SOURCE", "MANIFEST", "PARQUET", "CONTROL_MANIFEST", "VOLATILE_DIR"):
        monkeypatch.delenv(f"GEM_CLASSIC_{name}", raising=False)
    book = nbformat.read(ROOT / "05_joseph_batch.ipynb", as_version=4)
    nbformat.validate(book)
    assert book.metadata.kernelspec.name == "batch"
    assert all(not c.outputs for c in book.cells if c.cell_type == "code")
    book.cells.append(
        nbformat.v4.new_code_cell("""
assert audit["reviews"] == 6 and audit["sessions"] == 124
assert audit["dividend_credits"] == 1 and audit["fills"] > 1
assert cfg["trading_gateway"]["params"]["fill_timing"] == "next_open"
assert "participation" not in cfg["trading_gateway"]["params"]
assert targets.weight.eq(0.97).all()
assert (daily.receivable > 0).any()

def reject(table, key, value, row=0):
    altered = tables[table].copy()
    altered.loc[altered.index[row], key] = value
    try:
        check_account({**tables, table: altered}, bars, scenario, cfg)
    except AssertionError:
        return
    raise AssertionError(f"Audit missed {table}.{key}")

reject("fills", "timestamp", fills.submitted_at.iloc[-1], -1)
reject("fills", "fill_price", fills.fill_price.iloc[0] + 0.01)
reject("daily", "cash", daily.cash.iloc[0] + 1)
reject("daily", "receivable", 0.0, int((daily.receivable > 0).argmax()))
reject("positions", "quantity", tables["positions"].quantity.iloc[0] + 1)

# A ledger can balance internally while charging the wrong trade amount.
wrong = {key: tables[key].copy() for key in ("ledger", "daily")}
book = wrong["ledger"]
day = fills.trading_date.iloc[-1]
first = book.index[book.trading_date == day][0]
book.loc[first, "amount"] += 1
book.loc[first:, "balance_after"] += 1
account = wrong["daily"]
account.loc[account.trading_date >= day, ["cash", "equity"]] += 1
try:
    check_account({**tables, **wrong}, bars, scenario, cfg)
except AssertionError:
    pass
else:
    raise AssertionError("Accepted incorrect trade cash flow")
""")
    )
    NotebookClient(
        book, kernel_name="python3", timeout=180, resources={"metadata": {"path": str(ROOT)}}
    ).execute()
