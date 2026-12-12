import json
from pathlib import Path

import nbformat
import pytest
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError

NOTEBOOK = Path(
    "notebooks/book-examples/antonacci-dual-momentum-investing/"
    "chapter-08-global-equities-momentum/gem.ipynb"
)


def execute(monkeypatch, mode, assertion, config=None, before=""):
    monkeypatch.setenv("PILOT_GEM_MODE", mode)
    if config is None:
        monkeypatch.delenv("PILOT_GEM_CONFIG", raising=False)
    else:
        monkeypatch.setenv("PILOT_GEM_CONFIG", str(config))
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells.insert(
        0,
        nbformat.v4.new_code_cell(
            "import socket\n"
            "def blocked(*args, **kwargs): raise RuntimeError('network disabled')\n"
            "socket.create_connection = blocked\n"
            "socket.socket.connect = blocked\n" + before
        ),
    )
    notebook.cells.append(nbformat.v4.new_code_cell(assertion))
    return NotebookClient(notebook, timeout=120, kernel_name="python3").execute()


def test_synthetic_notebook_is_reproducible_offline(monkeypatch):
    assertion = (
        "import json\n"
        "print('RESULT=' + json.dumps({'signals': signals.to_json(date_format='iso'), "
        "'holdings': ledger['holding'].to_json(date_format='iso'), "
        "'nav': ledger['value'].to_json(date_format='iso'), 'manifest': manifest_output}, "
        "sort_keys=True))"
    )
    results = []
    for _ in range(2):
        result = execute(monkeypatch, "synthetic", assertion)
        results.append(result.cells[-1].outputs[0].text)
    assert results[0] == results[1]
    assert "synthetic" in results[0]


def test_synthetic_replay_ignores_later_revisions(monkeypatch):
    assertion = "print('NAV=' + ledger['value'].to_json(date_format='iso'))"
    baseline = execute(monkeypatch, "synthetic", assertion).cells[-1].outputs[0].text
    before = (
        "import pandas as pd\n"
        "import joseph_pilot.strategies.gem.inputs as inputs\n"
        "original_map = inputs.map_input_rows\n"
        "def revised_map(*args, **kwargs):\n"
        "    rows = original_map(*args, **kwargs)\n"
        "    revision = rows.iloc[[12]].copy()\n"
        "    revision['value'] *= 0.5\n"
        "    revision['available_at'] = rows['date'].max()\n"
        "    return pd.concat([rows, revision], ignore_index=True)\n"
        "inputs.map_input_rows = revised_map\n"
    )
    revised = execute(monkeypatch, "synthetic", assertion, before=before).cells[-1].outputs[0].text
    assert revised == baseline


def test_historical_without_pins_fails_closed(monkeypatch):
    with pytest.raises(CellExecutionError, match="data gate"):
        execute(monkeypatch, "historical", "raise AssertionError('fallback')")


@pytest.mark.parametrize("corrupt", [False, True])
def test_historical_invalid_pins_never_decode_or_fallback(
    monkeypatch, make_revision, tmp_path, corrupt
):
    record = make_revision(tmp_path, "prices", {"part.parquet": [{"value": 1.0}]})
    pin = {
        "revision_id": record.revision_id,
        "content_digest": record.content_digest,
        "window": f"{record.window.start}..{record.window.end}",
    }
    if corrupt:
        (tmp_path / "prices" / "part.parquet").write_bytes(b"corrupt")
    config = {
        "records": {"prices": record.model_dump(mode="json")},
        "manifest": {
            "inputs": {"prices" if corrupt else "other": pin},
            "economic_conventions": {"timing": "idealized"},
            "vectorbt_version": "test",
            "seed": 0,
            "window": None,
            "experiment_id": "test",
        },
        "revision_root": str(tmp_path),
        "mapping": {},
        "month_ends": [],
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    before = (
        "import pyarrow.parquet as pq\n"
        "def forbidden(*args, **kwargs): raise AssertionError('decoded before verification')\n"
        "pq.read_table = forbidden\n"
    )
    with pytest.raises(CellExecutionError) as exc:
        execute(monkeypatch, "historical", "raise AssertionError('fallback')", path, before)
    assert "decoded before verification" not in str(exc.value)
    assert "fallback" not in str(exc.value)
    assert "pin" in str(exc.value).lower() if not corrupt else "digest" in str(exc.value).lower()


def test_historical_reproducibility_record_keeps_safe_revision_metadata(
    monkeypatch, make_revision, tmp_path
):
    from datetime import date

    import pandas as pd

    dates = pd.date_range("2020-01-31", periods=15, freq="ME")
    records = {}
    mapping = dict(zip(["SPY", "ACWX", "BIL", "AGG"], ["us", "foreign", "bill", "bond"]))
    for role, name in mapping.items():
        rows = [
            {
                "date": d.to_pydatetime(),
                "available_at": d.to_pydatetime(),
                "value": 100.0 + i * (1 if role == "SPY" else 0.5),
            }
            for i, d in enumerate(dates)
        ]
        records[name] = make_revision(
            tmp_path, name, {"part.parquet": rows}, window=(date(2020, 1, 31), date(2021, 3, 31))
        )
    pins = {
        name: {
            "revision_id": r.revision_id,
            "content_digest": r.content_digest,
            "window": f"{r.window.start}..{r.window.end}",
            "calendar_unverified": {"start": "2020-01-31", "end": "2021-03-31"},
        }
        for name, r in records.items()
    }
    config = {
        "records": {name: r.model_dump(mode="json") for name, r in records.items()},
        "manifest": {
            "inputs": pins,
            "economic_conventions": {
                "SensitiveClient": "PrivateAccount42",
                "path": "/private/secret",
            },
            "vectorbt_version": "secretversion",
            "seed": 7,
            "window": "2020..2021",
            "experiment_id": "RestrictedProject42",
        },
        "revision_root": str(tmp_path),
        "mapping": mapping,
        "month_ends": [d.date().isoformat() for d in dates],
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    result = execute(
        monkeypatch, "historical", "print('RECORD=' + json.dumps(manifest_output))", path
    )
    record = json.loads(result.cells[-1].outputs[0].text.split("RECORD=", 1)[1])
    assert str(tmp_path) not in json.dumps(record)
    assert records["us"].revision_id not in json.dumps(record)
    for secret in (
        "SensitiveClient",
        "PrivateAccount42",
        "/private/secret",
        "secretversion",
        "RestrictedProject42",
    ):
        assert secret not in json.dumps(record)
    assert record["private_configuration_required_for_replay"] is True
    assert len(record["pins"]["SPY"]["window_sha256"]) == 64
    assert record["pins"]["SPY"]["calendar_unverified"] == pins["us"]["calendar_unverified"]
    assert record["reproducibility"]["sessions"] == config["month_ends"]
    assert record["reproducibility"]["reporting_start"] == "2021-01-31"


def test_synthetic_displayed_diagnostics_and_all_comparators(monkeypatch):
    assertion = """
print('DATA=' + json.dumps({
 'variants': {name: variants[name].tolist() for name in variants},
 'signals': signals[['SPY', 'ACWX', 'BIL']].iloc[:2].to_dict('records'),
 'strategy': ledger['value'].to_list(),
 'annual': annual_variants['us_equity'].reset_index().to_dict('records'),
 'differences': differences, 'record': manifest_output['reproducibility'],
 'display_html': [frame._repr_html_() for frame in [
     signals, ledger, costs, annual, episodes.sort_values('depth'),
     closes / closes.iloc[0] * 100,
     pd.DataFrame({'count': closes.count(),
                   'first': closes.apply(lambda x: x.first_valid_index()),
                   'last': closes.apply(lambda x: x.last_valid_index())}),
     variant_status, variants,
     pd.DataFrame(differences, columns=['comparator', 'year',
                  'strategy_minus_comparator_pp', 'partial'])]],
 'allocation': repr(ledger['holding'].value_counts(dropna=False)),
 'figure_png': get_ipython().display_formatter.format(fig)[0]['image/png'],
 'figure_titles': [ax.get_title() for ax in axes],
 'figure_lines': [[line.get_ydata().tolist() for line in ax.lines] for ax in axes],
 'benchmark': comparison['benchmark'].tolist()
}))
"""
    result = execute(monkeypatch, "synthetic", assertion)
    data = json.loads(result.cells[-1].outputs[0].text.split("DATA=", 1)[1])
    variants = data["variants"]
    assert set(variants) == {
        "us_equity",
        "non_us_equity",
        "global_equity",
        "global_60_40",
        "relative_momentum",
        "absolute_momentum",
    }

    def price(role, i):
        slope, wiggle = {
            "SPY": (0.5, -1.0),
            "ACWX": (0.4, 1.0),
            "BIL": (0.1, 0),
            "AGG": (0.2, -0.3),
        }[role]
        return 100 + i * slope + (i % 8) * wiggle

    returns = [
        {role: price(role, i + 1) / price(role, i) for role in ("SPY", "ACWX", "AGG")}
        for i in (12, 13)
    ]
    for name, weights in {
        "us_equity": {"SPY": 1},
        "non_us_equity": {"ACWX": 1},
        "global_equity": {"SPY": 0.5, "ACWX": 0.5},
        "global_60_40": {"SPY": 0.3, "ACWX": 0.3, "AGG": 0.4},
    }.items():
        factors = [sum(weights[k] * r[k] for k in weights) for r in returns]
        assert variants[name][:3] == pytest.approx(
            [10_000_000, 10_000_000 * factors[0], 10_000_000 * factors[0] * factors[1]]
        )
    for name in ("relative_momentum", "absolute_momentum"):
        holdings = [
            ("SPY" if row["SPY"] >= row["ACWX"] else "ACWX")
            if name == "relative_momentum"
            else ("SPY" if row["SPY"] > row["BIL"] else "AGG")
            for row in data["signals"]
        ]
        factors = [returns[i][holdings[i]] for i in range(2)]
        assert variants[name][:3] == pytest.approx(
            [10_000_000, 10_000_000 * factors[0], 10_000_000 * factors[0] * factors[1]]
        )
    import re

    import pandas as pd

    outputs = [o for cell in result.cells for o in cell.get("outputs", [])]
    html = [o.get("data", {}).get("text/html", "") for o in outputs]
    displayed_html = [item for item in html if item]
    assert len(displayed_html) == 10
    for actual_html, expected_html in zip(displayed_html, data["display_html"], strict=True):
        assert actual_html == expected_html
    allocation = next(
        o for o in outputs if o.get("data", {}).get("text/plain", "").startswith("holding\n")
    )
    assert allocation.data["text/plain"] == data["allocation"]
    figures = [o.data for o in outputs if "image/png" in o.get("data", {})]
    assert len(figures) == 2
    for figure in figures:
        assert figure["text/plain"] == "<Figure size 900x700 with 2 Axes>"
        assert figure["image/png"] == data["figure_png"]
    assert data["figure_titles"] == [
        "Diagnostic NAV: strategy and SPY benchmark",
        "Strategy drawdown",
    ]
    assert data["figure_lines"][0][0] == pytest.approx(data["strategy"])
    assert data["figure_lines"][0][1] == pytest.approx(data["benchmark"])
    running_peak = 0
    drawdown = []
    for value in data["strategy"]:
        running_peak = max(running_peak, value)
        drawdown.append(value / running_peak - 1)
    assert data["figure_lines"][1][0] == pytest.approx(drawdown)
    coverage = next(item for item in html if "<th>count</th>" in item and "<th>first</th>" in item)
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", coverage, flags=re.DOTALL)
    cells = [re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.DOTALL) for row in rows]
    assert cells[0] == ["", "count", "first", "last"]
    assert cells[1] == ["input", "", "", ""]
    assert cells[2:] == [
        [role, "49", "2018-01-31", "2022-01-31"] for role in ("SPY", "ACWX", "BIL", "AGG")
    ]
    rendered = "\n".join(str(o.get("data", {}).get("text/plain", "")) for o in outputs)
    assert "2018-01-31" in rendered and "2022-01-31" in rendered
    assert "49" in rendered and "100.0" in rendered
    record = data["record"]
    assert len(record["sessions"]) == 49
    assert record["warmup_start"] == "2018-01-31"
    assert record["reporting_start"] == "2019-01-31"
    assert record["first_return"] == "2019-02-28"
    assert set(record["source_mapping_sha256"]) == {"SPY", "ACWX", "BIL", "AGG"}
    assert "synthetic" in record["source_status"]

    dates = pd.date_range("2019-01-31", periods=37, freq="ME")
    expected = {}
    for name, values in variants.items():
        for year in (2019, 2020, 2021, 2022):
            positions = [i for i in range(1, len(dates)) if dates[i].year == year]
            if not positions:
                continue
            first, last = positions[0], positions[-1]
            gap = 100 * (
                data["strategy"][last] / data["strategy"][first - 1]
                - values[last] / values[first - 1]
            )
            if abs(gap) >= 5:
                expected[(name, year)] = (gap, len(positions) != 12)
    actual = {(row["comparator"], row["year"]): row for row in data["differences"]}
    assert actual.keys() == expected.keys()
    for key, (gap, partial) in expected.items():
        assert actual[key]["strategy_minus_comparator_pp"] == pytest.approx(gap)
        assert actual[key]["partial"] == partial
