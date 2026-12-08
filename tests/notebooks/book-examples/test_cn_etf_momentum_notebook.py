from pathlib import Path

import nbformat
from nbclient import NotebookClient

NOTEBOOK = Path(
    "notebooks/book-examples/antonacci-dual-momentum-investing/"
    "chapter-08-cn-etf-momentum-tutorial/cn-etf-momentum.ipynb"
)


def test_cn_etf_notebook_runs_offline_with_report(monkeypatch) -> None:
    for variable in (
        "PILOT_ETF_DATA_MODE",
        "PILOT_ETF_SOURCE_CONFIG",
        "PILOT_ETF_DAL_ROOT",
        "PILOT_ETF_DAL_REVISION_ID",
        "PILOT_ETF_SNAPSHOT",
    ):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("PILOT_ETF_DATA_MODE", "synthetic")
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells.append(
        nbformat.v4.new_code_cell(
            "assert 'synthetic demonstration' in dataset\n"
            "assert LOOKBACK == 120\n"
            "assert len(signals) > 0\n"
            "expected = [(before, after) for before, after in zip(snapshot['sessions'], "
            "snapshot['sessions'][1:]) if snapshot['start'] <= after <= snapshot['end'] "
            "and before[:7] != after[:7]]\n"
            "assert list(zip(signals.signal_date, signals.scheduled_fill)) == expected\n"
            "assert {'Sharpe', 'Calmar', 'Annualized turnover'} <= set(summary)\n"
            "assert base['Rotation'].trades.symbol.nunique() > 1\n"
            "assert len(annual) >= 2\n"
            "assert len(costs) == 8\n"
            "assert not drawdown_episodes(base['Rotation'].nav).empty"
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
