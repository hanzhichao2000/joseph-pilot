"""Check what readers see without credentials or access to a local data lake."""

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2] / "notebooks"


def saved_example(path):
    cells = json.loads(path.read_text())["cells"]
    code = [c for c in cells if c["cell_type"] == "code"]
    assert [c["execution_count"] for c in code] == list(range(1, len(code) + 1)), path
    outputs = [o for c in code for o in c["outputs"]]
    assert all(o["output_type"] != "error" for o in outputs), path
    assert any("image/png" in o.get("data", {}) for o in outputs), path
    source = "\n".join("".join(c["source"]) for c in code)
    log = "".join("".join(o.get("text", [])) for o in outputs)
    tables = "\n".join("".join(o.get("data", {}).get("text/plain", [])) for o in outputs)
    assert not any(
        token in source + log + tables
        for token in (str(Path.home()) + "/", "/tmp/", "cash_daily.json", "CashBarGateway")
    )
    assert not any(field in str(outputs) for field in ("<th>shares</th>", "<th>close</th>"))
    return source, log, tables


@pytest.mark.parametrize(
    ("folder", "count", "plugin"),
    [("china-etf", 8, "joseph_dal_cnequity"), ("gem", 5, "joseph_dal_tiingo.batch")],
)
def test_dual_momentum_notebooks_save_executed_examples(folder, count, plugin):
    root = ROOT / "dual-momentum" / folder
    paths = sorted(root.glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04", "05"]
    _, native, dal, full, batch = map(saved_example, paths)
    assert "from joseph_" not in native[0]
    assert "from reference import run" in native[0] and "from reference import run" in dal[0]
    config = (root / "batch.yaml").read_text().strip()
    assert config in batch[1]
    settings = yaml.safe_load(config)
    assert settings["plugins"][0] == plugin
    assert settings["trading_gateway"] == {
        "klass": "NaiveBarGateway",
        "params": {"participation": 1.0, "commission_bp": 5, "slippage_bp": 0},
    }
    accounts = settings["accounts"]
    assert len({a["id"] for a in accounts}) == len(accounts) == count
    assert all(a["initial_capital"] == 100000 for a in accounts)
    assert [s["accounts"] for s in settings["strategies"]] == [[a["id"]] for a in accounts]
    for source, _, table in (full, batch):
        assert all(s in source for s in ("--path-config", "daily.parquet", "fills.parquet"))
        assert all(str(y) in table for y in range(2015, 2025))
        assert all(s in table for s in ("Equal weight", "Sharpe", "Calmar"))

    def returns(table):
        return [
            line.split()[3:] for line in table.splitlines() if line.startswith("Total return (%)")
        ]

    assert returns(native[2]) == returns(dal[2])
    assert len(returns(native[2])[-1]) == count
    # Pandas can wrap a wide report across multiple column groups.
    values = [v for row in returns(batch[2]) for v in row]
    assert len(values) == count
    assert values == returns(full[2])[-1]


def test_commodity_example_is_explicitly_synthetic():
    root = ROOT / "commodity-multifactor/china"
    source, log, _ = saved_example(root / "05_joseph_batch.ipynb")
    assert "--path-config" in source
    assert (root / "batch.yaml").read_text().strip() in log
    assert "Synthetic data" in log and "Long / short: 5 / 5" in log
