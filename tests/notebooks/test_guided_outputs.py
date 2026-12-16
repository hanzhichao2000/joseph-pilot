"""Readers should see a complete generated example without starting a kernel."""

import json
from pathlib import Path

import pytest


@pytest.mark.parametrize("market", ["china", "gem"])
def test_guided_notebooks_save_executed_examples(market):
    root = Path(__file__).resolve().parents[2] / "notebooks/guided" / market
    paths = sorted(root.glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04"]
    for path in paths:
        cells = json.loads(path.read_text())["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        assert [cell["execution_count"] for cell in code] == list(range(1, len(code) + 1)), path
        outputs = [out for cell in code for out in cell["outputs"]]
        assert all(out["output_type"] != "error" for out in outputs), path
        assert any("image/png" in out.get("data", {}) for out in outputs), path
        if market == "china":
            assert 'mode = "synthetic"' in "".join(code[0]["source"]), path
            assert "Synthetic weekdays only" in "".join(code[0]["outputs"][0]["text"]), path
