import ast
from fractions import Fraction
from pathlib import Path

import nbformat
import pandas as pd
import pytest
from nbclient import NotebookClient

NOTEBOOK = Path(
    "notebooks/book-examples/antonacci-dual-momentum-investing/"
    "chapter-08-global-equities-momentum/dual-momentum.ipynb"
)
INDEXES = ["000016.SH", "000300.SH", "000905.SH", "000852.SH"]
ETFS = ["510050.SH", "510300.SH", "510500.SH", "512100.SH"]


@pytest.fixture
def functions():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    names = {
        "gc001_factors",
        "monthly_decisions",
        "account_ledger",
        "vectorbt_portfolio",
        "real_input_gaps",
        "load_real_inputs",
    }
    definitions = []
    for cell in notebook.cells:
        if cell.cell_type == "code":
            tree = ast.parse(cell.source)
            definitions.extend(
                node
                for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name in names
            )
    assert {node.name for node in definitions} == names
    namespace = {
        "pd": pd,
        "Path": Path,
        "INDEX_TO_ETF": dict(zip(INDEXES, ETFS, strict=True)),
        "CASH": "GC001",
    }
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(NOTEBOOK), "exec"), namespace)  # noqa: S102
    return namespace


@pytest.mark.parametrize(
    ("calendar", "settlement", "expected"),
    [
        (
            ["2017-05-23", "2017-05-24", "2017-05-25", "2017-05-26", "2017-05-31"],
            "2017-05-26",
            0.03 * 5 / 365,
        ),
        (
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"],
            "2024-01-05",
            0.03 * 3 / 365,
        ),
        (
            ["2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09"],
            "2024-01-08",
            0.03 / 365,
        ),
    ],
)
def test_gc001_uses_previous_visible_quote_and_settlement_days(
    functions, calendar, settlement, expected
):
    days = pd.to_datetime(calendar)
    quotes = pd.Series([9.0, 3.0, 30.0, 40.0, 50.0], index=days)
    factors = functions["gc001_factors"](quotes, days)
    assert factors.loc[settlement] == pytest.approx(expected)


def decision_inputs():
    days = pd.bdate_range("2022-11-01", "2024-03-05")
    prices = pd.DataFrame(100.0, index=days, columns=INDEXES)
    prices.loc["2024-01-31", INDEXES] = [110, 110, 105, 100]
    factors = pd.Series(0.0, index=days)
    return days, prices, factors


def test_monthly_tie_strict_comparison_and_execution(functions):
    days, prices, factors = decision_inputs()
    decide = functions["monthly_decisions"]
    result = decide(prices, factors, days, "2024-01-01", "2024-01-31")
    row = result.iloc[0]
    assert row.signal_date == pd.Timestamp("2024-01-31")
    assert row.winner == "000016.SH"
    assert row.target == "510050.SH"
    assert pd.isna(row.execution_date)
    result = decide(prices, factors, days, "2024-01-01", "2024-02-01")
    assert result.iloc[0].execution_date == pd.Timestamp("2024-02-01")
    prices.loc["2024-01-31", INDEXES] = 100
    for first in (100, 99):
        prices.loc["2024-01-31", "000016.SH"] = first
        row = decide(prices, factors, days, "2024-01-01", "2024-01-31").iloc[0]
        assert row.target == "GC001"


def test_calendar_uses_true_month_end_and_excludes_partial_months_and_warmup(functions):
    days = pd.bdate_range("2022-12-15", "2024-03-05").difference(pd.to_datetime(["2024-01-31"]))
    prices = pd.DataFrame(100.0, index=days, columns=INDEXES)
    factors = pd.Series(0.0, index=days)
    result = functions["monthly_decisions"](prices, factors, days, "2022-12-15", "2024-03-05")
    assert result.signal_date.tolist() == [pd.Timestamp("2024-01-30"), pd.Timestamp("2024-02-29")]


def test_ledger_old_position_single_capital_and_cash_entry_exit(functions):
    days = pd.bdate_range("2024-01-01", periods=6)
    prices = pd.DataFrame({"510050.SH": [100, 100, 110, 121, 121, 121]}, index=days)
    factors = pd.Series([0, 0, 0.01, 0.02, 0.03, 0.04], index=days)
    decisions = pd.DataFrame(
        {"execution_date": days[[1, 3, 4]], "target": ["510050.SH", "GC001", "510050.SH"]}
    )
    ledger = functions["account_ledger"](prices, factors, decisions, days, days[0], days[-1])
    assert ledger.old_position.tolist() == [
        "uninvested",
        "uninvested",
        "510050.SH",
        "510050.SH",
        "GC001",
        "510050.SH",
    ]
    assert ledger.value.tolist() == pytest.approx([1, 1, 1.1, 1.21, 1.2463, 1.2463])
    assert ledger.index.is_unique


def test_gc001_quotes_drive_cash_entry_holidays_exit_and_future_quote_timing(functions):
    days = pd.to_datetime(
        [
            "2017-05-18",
            "2017-05-19",
            "2017-05-22",
            "2017-05-23",
            "2017-05-24",
            "2017-05-25",
            "2017-05-26",
            "2017-05-31",
            "2017-06-01",
            "2017-06-02",
            "2017-06-05",
            "2017-06-06",
            "2017-06-07",
        ]
    )
    quotes = pd.Series(3.0, index=days)
    prices = pd.DataFrame(
        {"510050.SH": [100, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111]},
        index=days,
    )
    decisions = pd.DataFrame(
        {
            "execution_date": pd.to_datetime(["2017-05-19", "2017-05-22", "2017-06-05"]),
            "target": ["510050.SH", "GC001", "510050.SH"],
        }
    )
    factors = functions["gc001_factors"](quotes, days)
    ledger = functions["account_ledger"](prices, factors, decisions, days, days[0], days[-1])
    assert float(factors.loc["2017-05-26"]) == pytest.approx(15 / 36500)
    assert float(factors.loc["2017-06-02"]) == pytest.approx(9 / 36500)
    assert ledger.loc["2017-05-22", "old_position"] == "510050.SH"
    assert ledger.loc["2017-05-22", "position"] == "GC001"
    assert ledger.loc["2017-06-05", "old_position"] == "GC001"
    assert ledger.loc["2017-06-05", "position"] == "510050.SH"
    assert ledger.loc["2017-05-22", "value"] == pytest.approx(1.01)
    assert ledger.loc["2017-05-26", "value"] == pytest.approx(1.010664232412801, abs=1e-12)
    assert ledger.loc["2017-06-02", "value"] == pytest.approx(1.0110796216725764, abs=1e-12)
    assert ledger.loc["2017-06-05", "value"] == pytest.approx(1.0111627241072343, abs=1e-12)
    assert ledger.loc["2017-06-06", "value"] == pytest.approx(1.02043944634675, abs=1e-12)
    changed = quotes.copy()
    changed.loc["2017-05-24"] = 9.0
    revised_factors = functions["gc001_factors"](changed, days)
    revised = functions["account_ledger"](
        prices, revised_factors, decisions, days, days[0], days[-1]
    )
    pd.testing.assert_series_equal(
        ledger.loc[:"2017-05-25", "value"], revised.loc[:"2017-05-25", "value"]
    )
    assert float(revised_factors.loc["2017-05-26"]) == pytest.approx(45 / 36500)
    assert revised.loc["2017-05-26", "value"] == pytest.approx(1.0114945741072385, abs=1e-12)


def test_future_quote_changes_do_not_change_prior_factors_decisions_or_nav(functions):
    days, prices, _ = decision_inputs()
    quotes = pd.Series(3.0, index=days)
    changed = quotes.copy()
    changed.loc["2024-02-01":] = 30.0
    factors = functions["gc001_factors"](quotes, days)
    revised = functions["gc001_factors"](changed, days)
    pd.testing.assert_series_equal(factors.loc[:"2024-02-01"], revised.loc[:"2024-02-01"])
    decide = functions["monthly_decisions"]
    before = decide(prices, factors, days, "2024-01-01", "2024-02-01")
    after = decide(prices, revised, days, "2024-01-01", "2024-02-01")
    pd.testing.assert_frame_equal(before, after)
    etfs = pd.DataFrame(100.0, index=days, columns=ETFS)
    account = functions["account_ledger"]
    pd.testing.assert_frame_equal(
        account(etfs, factors, before, days, "2024-01-01", "2024-02-01"),
        account(etfs, revised, after, days, "2024-01-01", "2024-02-01"),
    )


def test_missing_real_input_identifies_family_and_required_fields(functions):
    manifest = {"inputs": {"index": {"required_fields": ["close", "date"]}}}
    gaps = functions["real_input_gaps"](manifest)
    assert any("index" in gap and "revision_id" in gap for gap in gaps)
    assert any("index" in gap and "close" in gap and "date" in gap for gap in gaps)


def test_notebook_runs_in_fresh_kernel_and_keeps_synthetic_separate():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells.append(
        nbformat.v4.new_code_cell("""
assert gaps
assert not decisions.empty
assert ledger.index.is_unique
assert len(ledger['value']) == len(ledger)
assert ledger['value'].notna().all()
assert portfolio.value().ndim == 1
assert all(abs(a - b) < 1e-10 for a, b in zip(portfolio.value(), ledger['value']))
d = pd.to_datetime(['2017-05-23', '2017-05-24', '2017-05-25', '2017-05-26', '2017-05-31'])
q = pd.Series([9., 3., 30., 40., 50.], index=d)
assert abs(gc001_factors(q, d).loc['2017-05-26'] - 0.03 * 5 / 365) < 1e-12
d = pd.bdate_range('2024-01-01', periods=4)
p = pd.DataFrame({'510050.SH': [100., 100., 110., 121.]}, index=d)
c = pd.Series(0., index=d)
s = pd.DataFrame({'execution_date': [d[1]], 'target': ['510050.SH']})
a = account_ledger(p, c, s, d, d[0], d[-1])
assert all(abs(x - y) < 1e-12 for x, y in zip(a['value'], [1., 1., 1.1, 1.21]))
print('ACCEPTANCE_SYNTHETIC_OK')
""")
    )
    NotebookClient(notebook, timeout=180, kernel_name="python3").execute()
    text = "".join(
        output.get("text", "")
        for cell in notebook.cells
        for output in cell.get("outputs", [])
        if output.output_type == "stream"
    )
    assert "blocked_gate" in text
    assert "no real historical NAV" in text
    assert "SYNTHETIC ONLY" in text
    assert "ACCEPTANCE_SYNTHETIC_OK" in text


@pytest.fixture
def default_real_input_output():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    NotebookClient(notebook, timeout=180, kernel_name="python3").execute()
    text = "".join(
        output.get("text", "")
        for cell in notebook.cells
        for output in cell.get("outputs", [])
        if output.output_type == "stream"
    )
    return text.split("SYNTHETIC ONLY", 1)[0]


def test_default_real_input_output_identifies_shanghai_exchange_calendar(default_real_input_output):
    output = default_real_input_output.lower()
    assert any(
        name in output for name in ("shanghai stock exchange", "sse", "上交所", "上海证券交易所")
    )


@pytest.mark.parametrize(
    "family", ["index_bars", "etf_adjusted_bars", "gc001_quotes", "trading_calendar"]
)
def test_default_real_input_output_describes_each_family_coverage(
    default_real_input_output, family
):
    lines = [line.lower() for line in default_real_input_output.splitlines() if family in line]
    assert any(
        "2022-11" in line
        and "2026-11-30" in line
        and "session" in line
        and "verified calendar" in line
        for line in lines
    )


def test_default_real_input_output_does_not_claim_unprovided_sources(default_real_input_output):
    output = default_real_input_output.lower()
    for family in ("index_bars", "etf_adjusted_bars", "gc001_quotes", "trading_calendar"):
        lines = [line for line in output.splitlines() if family in line and "source" in line]
        assert any("missing source" in line or "source: unknown" in line for line in lines)
        assert not any("source: " in line and "source: unknown" not in line for line in lines)


def test_default_real_input_output_distinguishes_unverified_from_confirmed_missing(
    default_real_input_output,
):
    output = default_real_input_output.lower()
    assert "unverified" in output or "not yet verified" in output
    assert "missing fields and dates" not in output


@pytest.mark.parametrize(
    "acceptance",
    [
        """
jan = decisions[decisions.signal_date.dt.to_period('M') == '2025-01']
assert len(jan) == 1
assert jan.iloc[0].signal_date == pd.Timestamp('2025-01-27')
assert jan.iloc[0].execution_date == pd.Timestamp('2025-02-05')
""",
        """
switches = ledger[(ledger.old_position != ledger.position) & (ledger.old_position != 'uninvested')]
into_cash = switches[(switches.old_position != 'GC001') & (switches.position == 'GC001')]
into_etf = switches[(switches.old_position == 'GC001') & (switches.position != 'GC001')]
assert not into_cash.empty, 'synthetic sample must switch from ETF to GC001'
assert not into_etf.empty, 'synthetic sample must switch from GC001 to ETF'
for day, row in pd.concat([into_cash, into_etf]).iterrows():
    previous = calendar[calendar.get_loc(day) - 1]
    expected = (cash_factors.loc[day] if row.old_position == 'GC001' else
                etf_prices.loc[day, row.old_position] / etf_prices.loc[previous, row.old_position] - 1)
    assert abs(row['return'] - expected) < 1e-14
    assert abs(row['value'] - ledger.loc[previous, 'value'] * (1 + expected)) < 1e-12
""",
    ],
    ids=["spring-festival-calendar", "switches-and-old-position-return"],
)
def test_default_synthetic_notebook_end_to_end(acceptance):
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells.append(nbformat.v4.new_code_cell(acceptance))
    NotebookClient(notebook, timeout=180, kernel_name="python3").execute()


@pytest.fixture
def revision_case(tmp_path, make_revision):
    dates = pd.date_range("2022-12-01", "2024-02-29")
    sessions = dates[dates.day_of_week < 5]
    frames = {
        "trading_calendar": [{"date": d.date(), "is_open": d.day_of_week < 5} for d in dates],
        "index_bars": [
            {"date": d.date(), "symbol": symbol, "close": 100.0}
            for d in sessions
            for symbol in INDEXES
        ],
        "etf_adjusted_bars": [
            {"date": d.date(), "symbol": symbol, "adjusted_close": 100.0}
            for d in sessions
            for symbol in ETFS
        ],
        "gc001_quotes": [{"date": d.date(), "annualized_percent": 3.0} for d in sessions],
    }

    def write():
        pins = {}
        for family, rows in frames.items():
            record = make_revision(
                tmp_path,
                family,
                {"data.parquet": rows},
                window=(pd.Timestamp("2022-12-01").date(), pd.Timestamp("2024-02-29").date()),
            )
            pins[family] = {
                "revision_id": record.revision_id,
                "window": "2022-12-01..2024-02-29",
                "content_digest": record.content_digest,
                "source": record.source,
                "source_validation": "fixture verified",
                "usage_permission": "fixture permitted",
                "source_methodology": "fixture methodology and reference",
                "evidence_reference": "fixture evidence record",
                "confirmation": {"reviewer": "fixture reviewer", "date": "2024-03-01"},
                "required_fields": [],
            }
        return {"inputs": pins}

    return tmp_path, frames, write


def test_load_real_inputs_complete_revision(functions, revision_case):
    root, _, write = revision_case
    data, gaps = functions["load_real_inputs"](write(), root, "2024-01-01", "2024-01-31")
    assert gaps == []
    assert data is not None
    assert data["index_prices"].loc["2024-01-31", "000016.SH"] == 100
    assert data["etf_prices"].loc["2024-01-31", "510050.SH"] == 100
    assert data["quotes"].loc["2024-01-31"] == 3


def test_load_real_inputs_rejects_modified_revision_file(functions, revision_case):
    root, _, write = revision_case
    manifest = write()
    path = root / "index_bars" / "data.parquet"
    path.write_bytes(path.read_bytes() + b"tampered")
    data, gaps = functions["load_real_inputs"](manifest, root, "2024-01-01", "2024-01-31")
    assert data is None
    assert any("index_bars" in gap and "verification" in gap for gap in gaps)


@pytest.mark.parametrize("defect", ["field", "symbol", "date", "calendar_date"])
def test_load_real_inputs_rejects_missing_coverage(functions, revision_case, defect):
    root, frames, write = revision_case
    if defect == "field":
        for row in frames["index_bars"]:
            del row["close"]
    elif defect == "symbol":
        frames["index_bars"] = [r for r in frames["index_bars"] if r["symbol"] != "000016.SH"]
    elif defect == "date":
        frames["gc001_quotes"] = [
            r for r in frames["gc001_quotes"] if str(r["date"]) != "2024-01-10"
        ]
    else:
        frames["trading_calendar"] = [
            r for r in frames["trading_calendar"] if str(r["date"]) != "2024-01-06"
        ]
    data, gaps = functions["load_real_inputs"](write(), root, "2024-01-01", "2024-01-31")
    assert data is None
    expected = {
        "field": "close",
        "symbol": "000016.SH",
        "date": "2024-01-10",
        "calendar_date": "2024-01-06",
    }
    assert any(expected[defect] in gap for gap in gaps)


@pytest.mark.parametrize("defect", ["source", "source_validation", "usage_permission"])
def test_load_real_inputs_rejects_missing_or_mismatched_source(functions, revision_case, defect):
    root, _, write = revision_case
    manifest = write()
    manifest["inputs"]["index_bars"][defect] = "wrong-source" if defect == "source" else ""
    data, gaps = functions["load_real_inputs"](manifest, root, "2024-01-01", "2024-01-31")
    assert data is None
    assert any("index_bars" in gap and defect in gap for gap in gaps)


def test_nonzero_exact_mathematical_tie_is_cash(functions):
    days, prices, factors = decision_inputs()
    prices = prices.astype(object)
    factors = factors.astype(object)
    prices.loc["2023-01-31", "000016.SH"] = 3
    prices.loc["2024-01-31", INDEXES] = [5, 100, 100, 100]
    factors.loc["2024-01-31"] = Fraction(2, 3)
    result = functions["monthly_decisions"](prices, factors, days, "2024-01-01", "2024-01-31")
    assert result.iloc[0].target == "GC001"


@pytest.mark.parametrize(("index", "etf"), [("000016.SH", "510050.SH"), ("000300.SH", "510300.SH")])
def test_smallest_representable_positive_advantage_selects_and_ranks_etf(functions, index, etf):
    days, prices, factors = decision_inputs()
    prices.loc["2023-01-31", INDEXES] = 1.0
    prices.loc["2024-01-31", INDEXES] = 1.0
    prices.loc["2024-01-31", index] = 1.0000000000000002
    result = functions["monthly_decisions"](prices, factors, days, "2024-01-01", "2024-01-31")
    assert result.iloc[0].winner == index
    assert result.iloc[0].target == etf


def test_positive_advantage_below_1e_12_selects_etf(functions):
    days, prices, factors = decision_inputs()
    prices.loc["2024-01-31", INDEXES] = [110, 100, 100, 100]
    factors.loc["2024-01-31"] = 0.0999999999995
    result = functions["monthly_decisions"](prices, factors, days, "2024-01-01", "2024-01-31")
    assert result.iloc[0].target == "510050.SH"


def test_load_real_inputs_rejects_missing_boundary_session(functions, revision_case):
    root, frames, write = revision_case
    for row in frames["trading_calendar"]:
        if str(row["date"]).startswith("2024-02"):
            row["is_open"] = False
    data, gaps = functions["load_real_inputs"](write(), root, "2024-01-01", "2024-01-31")
    assert data is None
    assert any("missing boundary sessions" in gap for gap in gaps)


def test_vectorbt_single_account_tracks_switches(functions):
    days = pd.bdate_range("2024-01-01", periods=6)
    prices = pd.DataFrame({"510050.SH": [100, 100, 110, 121, 121, 121]}, index=days)
    factors = pd.Series([0, 0, 0.01, 0.02, 0.03, 0.04], index=days)
    decisions = pd.DataFrame(
        {"execution_date": days[[1, 3, 4]], "target": ["510050.SH", "GC001", "510050.SH"]}
    )
    portfolio = functions["vectorbt_portfolio"](prices, factors, decisions, days, days[0], days[-1])
    assert portfolio.value().tolist() == pytest.approx([1, 1, 1.1, 1.21, 1.2463, 1.2463])
    assert portfolio.value().ndim == 1


@pytest.mark.parametrize(
    "family", ["index_bars", "etf_adjusted_bars", "gc001_quotes", "trading_calendar"]
)
def test_revision_window_must_cover_consumed_boundaries(
    functions, revision_case, make_revision, family
):
    root, frames, write = revision_case
    manifest = write()
    record = make_revision(root, family, {"data.parquet": frames[family]})
    pin = manifest["inputs"][family]
    pin.update(
        revision_id=record.revision_id,
        window="2024-01-02..2024-01-05",
        content_digest=record.content_digest,
    )
    data, gaps = functions["load_real_inputs"](manifest, root, "2024-01-01", "2024-01-31")
    assert data is None
    assert any(family in gap and "window" in gap for gap in gaps)


def test_source_evidence_requires_auditable_record_and_confirmation(functions, revision_case):
    root, _, write = revision_case
    manifest = write()
    del manifest["inputs"]["index_bars"]["confirmation"]
    data, gaps = functions["load_real_inputs"](manifest, root, "2024-01-01", "2024-01-31")
    assert data is None
    assert any("confirmation" in gap for gap in gaps)


@pytest.mark.parametrize(
    "manifest",
    [
        None,
        [],
        {},
        {"inputs": []},
        {"inputs": {"index_bars": None}},
        {"inputs": {"index_bars": {"required_fields": [1]}}},
    ],
)
def test_malformed_manifest_blocks_without_crashing(functions, manifest):
    data, gaps = functions["load_real_inputs"](manifest, None, "2024-01-01", "2024-01-31")
    assert data is None
    assert gaps


def test_notebook_malformed_json_keeps_synthetic_run(tmp_path):
    (tmp_path / "dual-momentum.manifest.json").write_text("{broken", encoding="utf-8")
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells.append(
        nbformat.v4.new_code_cell("assert gaps and real_inputs is None\nassert not ledger.empty")
    )
    NotebookClient(
        notebook,
        timeout=180,
        kernel_name="python3",
        resources={"metadata": {"path": str(tmp_path)}},
    ).execute()


def test_real_entry_reconciles_pandas_and_vectorbt(revision_case, tmp_path):
    import json

    root, _, write = revision_case
    manifest = write()
    (tmp_path / "dual-momentum.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    notebook.cells[
        1
    ].source += f"\nSTART = '2024-01-01'\nEND = '2024-01-31'\nREVISION_ROOT = {str(root)!r}\n"
    notebook.cells.append(
        nbformat.v4.new_code_cell(
            "assert not gaps\nassert real_nav.index.equals(real_ledger.index)\nassert len(real_nav) == 23\nassert all(abs(float(a) - float(b)) < 1e-10 for a, b in zip(real_nav, real_ledger['value']))"
        )
    )
    NotebookClient(
        notebook,
        timeout=180,
        kernel_name="python3",
        resources={"metadata": {"path": str(tmp_path)}},
    ).execute()
