import os
from pathlib import Path

import nbformat
import pytest
from nbclient import NotebookClient

NOTEBOOK = Path(
    "notebooks/book-examples/antonacci-dual-momentum-investing/"
    "chapter-08-cn-etf-momentum-tutorial/cn-etf-momentum.ipynb"
)


def test_cn_etf_notebook_stops_without_verified_inputs(monkeypatch) -> None:
    for variable in (
        "PILOT_ETF_DATA_MODE",
        "PILOT_ETF_SOURCE_CONFIG",
        "PILOT_ETF_DAL_ROOT",
        "PILOT_ETF_DAL_REVISION_ID",
        "PILOT_ETF_SNAPSHOT",
    ):
        monkeypatch.delenv(variable, raising=False)
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    nbformat.validate(notebook)
    code = [cell for cell in notebook.cells if cell.cell_type == "code"]
    assert all(not cell.outputs and cell.execution_count is None for cell in code)
    monkeypatch.syspath_prepend(str(NOTEBOOK.parent.resolve()))
    with pytest.raises(ValueError, match="Set PILOT_ETF_SOURCE_CONFIG"):
        exec(compile(code[0].source, str(NOTEBOOK), "exec"), {})  # noqa: S102


def test_cn_etf_notebook_runs_offline_with_report(monkeypatch) -> None:
    if not all(os.getenv(key) for key in ("PILOT_ETF_DAL_ROOT", "PILOT_ETF_DAL_REVISION_ID")):
        pytest.skip("Requires a local ETF export and its independent revision ID")
    monkeypatch.delenv("PILOT_ETF_SOURCE_CONFIG", raising=False)
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells.append(
        nbformat.v4.new_code_cell(
            "assert 'verified Joseph DAL revision' in dataset\n"
            "assert (LOOKBACK, REVIEW_EVERY, BENCHMARK_LOOKBACK) == (180, 5, 120)\n"
            "sessions = snapshot['sessions']\n"
            "start, end = (sessions.index(snapshot[k]) for k in ('start', 'end'))\n"
            "expected = [(sessions[i - 1], sessions[i]) for i in range(start, end + 1, 5)]\n"
            "assert list(zip(signals.signal_date, signals.scheduled_fill)) == expected\n"
            "assert {'Sharpe', 'Calmar', 'Annualized turnover'} <= set(summary)\n"
            "assert set(base['Rotation'].trades.symbol) <= set(INSTRUMENTS)\n"
            "assert len(annual) == len({day[:4] for day in sessions[start:end+1]})\n"
            "assert len(costs) == 8\n"
            "assert drawdown_episodes(base['Rotation'].nav).empty == (summary.loc['Rotation', 'Max drawdown'] == 0)"
        )
    )
    executed = NotebookClient(notebook, timeout=90, kernel_name="python3").execute()
    figures = [
        output
        for cell in executed.cells
        for output in cell.get("outputs", [])
        if "image/png" in output.get("data", {})
    ]
    assert len(figures) == 4
