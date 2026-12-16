"""Readers should see a complete example without starting a kernel."""

import json
from pathlib import Path

import pytest


@pytest.mark.parametrize("market", ["china", "gem"])
def test_guided_notebooks_save_executed_examples(market):
    root = Path(__file__).resolve().parents[2] / "notebooks/guided" / market
    paths = sorted(root.glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04"]
    reconciliations = []
    returns = []
    for path in paths:
        cells = json.loads(path.read_text())["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        assert [cell["execution_count"] for cell in code] == list(range(1, len(code) + 1)), path
        outputs = [out for cell in code for out in cell["outputs"]]
        assert all(out["output_type"] != "error" for out in outputs), path
        assert any("image/png" in out.get("data", {}) for out in outputs), path
        headings = [
            line.strip()
            for cell in cells
            if cell["cell_type"] == "markdown"
            for line in cell["source"]
            if line.startswith(("## 1 ·", "## 2 ·", "## 3 ·"))
        ]
        stages = ("Factor signal", "Simplified trading", "End-to-end trading")
        assert len(headings) == 3 and all(
            stage in heading for stage, heading in zip(stages, headings, strict=True)
        ), path
        source = "".join("".join(cell["source"]) for cell in code)
        assert "copilot" not in source.lower(), path
        if market == "gem":
            assert "gem_history" in source and "fixture(" not in source
            assert "synthetic" not in source.lower()
            if path.name.startswith(("03", "04")):
                assert "provider.daily(" in source
        if path.name.startswith("04"):
            assert "from joseph_mini.experimental.analytics import" in source
            assert all(
                call in source
                for call in (
                    "evaluate_factor(",
                    "evaluate_portfolio(",
                    "run_cash_batch(",
                    "evaluate_nav(",
                )
            )
            assert not any(
                module in source for module in ("from reference", "from compare", "from metrics")
            )
            assert "Change in P&L" not in str(outputs)
        elif not path.name.startswith("01"):
            tables = ["".join(o.get("data", {}).get("text/plain", [])) for o in outputs]
            (reconciliation,) = [t for t in tables if "Change in P&L" in t]
            assert "Target weights" in reconciliation and "Account with fees" in reconciliation
            reconciliations.append(reconciliation.split())
        if not path.name.startswith("01"):
            text = "".join("".join(o.get("data", {}).get("text/plain", [])) for o in outputs)
            # Both gross and funded results must match the independent path.
            # The extra diagnostic portfolio, when present, sits between the two.
            rows = [
                line.split() for line in text.splitlines() if line.startswith("Total return (%)")
            ]
            assert len(rows) == 2, path
            returns.append([(float(row[3]), float(row[-1])) for row in rows])
            assert all(key in text for key in ("Sharpe", "Calmar", "Buy and hold")), path
            assert all(str(year) in text for year in range(2015, 2025)), path
            assert "synthetic" not in json.dumps(cells).lower(), path
            assert not any(
                key in str(outputs) for key in ("trade_date", "<th>shares</th>", "<th>close</th>")
            )
        elif market == "china":
            assert 'mode = "synthetic"' in "".join(code[0]["source"]), path
            assert "Synthetic weekdays only" in "".join(code[0]["outputs"][0]["text"]), path
    assert returns[0] == returns[1] == returns[2]
    assert all(table == reconciliations[0] for table in reconciliations[1:])
