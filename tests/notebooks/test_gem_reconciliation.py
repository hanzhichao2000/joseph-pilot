"""Offline checks for the GEM 02-vs-05 account reconciliation; the ``__main__`` block runs it live."""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "notebooks/dual-momentum"
GEM = SHARED / "gem"
ACCOUNTS = ["Rotation", "Equal_weight", "SPY", "ACWX", "AGG"]
LESSON_02_CELLS = [1, 3, 5, 7, 9]
LESSON_05_CELLS = [2, 4, 6]


@pytest.fixture
def gem_check(monkeypatch):
    monkeypatch.syspath_prepend(str(SHARED))
    import gem_check

    return gem_check


def test_check_reports_first_difference_beyond_tolerance(gem_check):
    a = [("d1", 1.0), ("d2", 2.0)]
    assert gem_check.check(a, a, 2)["first_difference"] is None
    assert gem_check.check(a, [a[0], ("d2", 2.0 + 5e-8)], 2)["first_difference"] is None
    assert gem_check.check(a, [a[0], ("d2", 3.0)], 2)["first_difference"] == "d2"
    dated = [(date(2015, 1, 2), 1.0), (datetime(2015, 1, 5), 2.0)]
    assert gem_check.check(dated, [("2015-01-02", 1.0), ("2015-01-05", 2.0)], 2)["max_abs_usd"] == 0
    for broken in (
        a[::-1],
        [a[0]],
        [a[0], a[0]],
        [a[0], ("d2", float("nan"))],
        [a[0], ("d2", None)],
        [a[0], ("d3", 2.0)],
    ):
        with pytest.raises(ValueError):
            gem_check.check(a, broken, 2)


def test_mapping_and_constants_match_the_lessons(gem_check):
    assert list(gem_check.NAMES.values()) == ACCOUNTS
    assert set(gem_check.NAMES) == {
        "Rotation",
        "Equal weight",
        "NYSE_ARCA.SPY",
        "NASDAQ.ACWX",
        "NYSE_ARCA.AGG",
    }
    assert gem_check.HURDLE == "NYSE_ARCA.BIL" and gem_check.HURDLE not in gem_check.NAMES.values()
    assert gem_check.SESSIONS == 2516 and gem_check.TOLERANCE == 1e-7
    assert gem_check.CAPITAL == 100_000


def test_self_test_passes_and_detects_tampering(gem_check):
    gem_check.self_test()
    paths, results = gem_check.synthetic()
    with pytest.raises(ValueError, match="account set differs"):
        gem_check.compare({**paths, "Extra": paths["Rotation"]}, results, sessions=8)
    with pytest.raises(ValueError, match="account set differs"):
        gem_check.compare(paths, SimpleNamespace(instances={}), sessions=8)


def test_reconcile_reads_pyarrow_tables_like_the_published_results(gem_check):
    pa = pytest.importorskip("pyarrow")
    paths, results = gem_check.synthetic()
    for instance in results.instances.values():
        for name, table in instance.tables.items():
            rows = [
                {
                    key: date.fromisoformat(value) if key.endswith("date") and value else value
                    for key, value in row.items()
                }
                for row in table.to_pylist()
            ]
            instance.tables[name] = pa.Table.from_pylist(rows)
    report = gem_check.reconcile(paths, results, sessions=len(gem_check.SESSION_DAYS))
    assert list(report["accounts"]) == ACCOUNTS
    assert all(facts["days"] == 8 for facts in report["accounts"].values())
    assert report["accounts"]["SPY"]["max_abs_usd"] == pytest.approx(1e-9, rel=0.01)
    assert report["accounts"]["SPY"]["first_difference"] is None
    assert report["audit"]["Rotation"]["first_signal_date"] == "2014-12-31"
    assert report["audit"]["SPY"]["signal_dates"] == 1


def test_audit_labels_signal_dates_and_fill_dates_separately(gem_check):
    _, results = gem_check.synthetic()
    facts = gem_check.audit(results)
    rotation, single = facts["Rotation"], facts["AGG"]
    assert rotation["signal_dates"] == 4 and rotation["fill_dates"] == 4
    assert rotation["first_signal_date"] == "2014-12-31"  # warm-up month-end close
    assert rotation["first_fill_date"] == "2015-01-02"  # next session
    assert (
        rotation["last_signal_date"] == "2015-03-31" and rotation["last_fill_date"] == "2015-04-01"
    )
    assert rotation["first_fill_is_next_session"] and rotation["orders_off_next_session"] == []
    assert rotation["last_signal_has_forward_session"] is True
    assert single["signal_dates"] == 1 and single["first_fill_date"] == "2015-01-02"
    assert single["dividend_accruals"] == 1 and single["fees_usd"] == 5.0
    assert json.dumps(facts)  # the report stays serializable


def test_last_signal_without_a_forward_session_may_not_fill(gem_check):
    paths, results = gem_check.synthetic()
    rows = results.instances["AGG"].tables["decisions"].to_pylist()
    rows[0]["trading_date"] = gem_check.SESSION_DAYS[-1]
    rows[0]["execution_date"] = None
    results.instances["AGG"].tables["decisions"] = gem_check._Table(gem_check._rows(rows))
    facts = gem_check.audit(results)["AGG"]
    assert facts["last_signal_has_forward_session"] is False
    with pytest.raises(ValueError, match="first fill does not follow"):
        gem_check.reconcile(paths, results, sessions=len(gem_check.SESSION_DAYS))


def test_summary_table_names_days_difference_and_first_date(gem_check):
    paths, results = gem_check.synthetic()
    summary = gem_check.compare(paths, results, sessions=8)
    text = gem_check.format_summary(summary)
    assert "days" in text and "max abs USD" in text and "first difference" in text
    assert all(name in text for name in ACCOUNTS)


def _load_env(path):
    """Export KEY=VALUE lines from a private file; never return or print any value."""
    keys = []
    for line in Path(path).read_text().splitlines():
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if match and match[1] not in os.environ:
            os.environ[match[1]] = match[2].strip("\"'")
            keys.append(match[1])
    return keys


class _Requests:
    """Count urllib requests (the native reader and the Tiingo plugin) and stop on 429.

    The wrapper spaces consecutive calls, records status codes and captures Retry-After.
    It never retries and never inspects headers beyond that.
    """

    def __init__(self, interval=1.5):
        self.interval = interval
        self.log = []
        self.retry_after = None
        self._last = 0.0
        self._original = None

    def __enter__(self):
        recorder = self
        original = urllib.request.OpenerDirector.open
        self._original = original

        def open_(opener, fullurl, *args, **kwargs):
            url = fullurl.full_url if isinstance(fullurl, urllib.request.Request) else fullurl
            entry = {
                "path": urllib.parse.urlparse(url).path,
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            pause = recorder.interval - (time.monotonic() - recorder._last)
            if pause > 0:
                time.sleep(pause)
            recorder._last = time.monotonic()
            try:
                response = original(opener, fullurl, *args, **kwargs)
            except urllib.error.HTTPError as exc:
                entry["status"] = exc.code
                if exc.code == 429 and exc.headers is not None:
                    recorder.retry_after = exc.headers.get("Retry-After")
                recorder.log.append(entry)
                raise
            entry["status"] = response.status
            recorder.log.append(entry)
            return response

        urllib.request.OpenerDirector.open = open_
        return self

    def __exit__(self, *exc_info):
        urllib.request.OpenerDirector.open = self._original


def _execute(notebook, indices, namespace):
    """Run the given code cells of a lesson in one namespace, as a fresh kernel would."""
    cells = json.loads(Path(notebook).read_text())["cells"]
    for index in indices:
        cell = cells[index]
        if cell["cell_type"] != "code":
            raise ValueError(f"{notebook.name}: cell {index} is not code")
        exec(  # noqa: S102
            compile("".join(cell["source"]), f"{notebook.name}:cell{index}", "exec"), namespace
        )
    return namespace


def reconcile_live(folder, env_file=None, requests=None):
    """Run 02 and 05 in one process, then compare five accounts. Memory only; no retries."""
    started = time.monotonic()
    folder = Path(folder).resolve()
    status = {
        "status": "running",
        "folder": folder.name,
        "cells": {"02": LESSON_02_CELLS, "05": LESSON_05_CELLS},
        "env_keys": _load_env(env_file) if env_file else [],
    }
    if "JOSEPH_TIINGO_TOKEN" in os.environ:
        os.environ.setdefault("TIINGO_TOKEN", os.environ["JOSEPH_TIINGO_TOKEN"])
    os.chdir(folder)
    sys.path.insert(0, str(folder.parent))
    import gem_check

    with requests or _Requests() as log:
        try:
            lesson02 = _execute(
                folder / "02_independent_replication.ipynb",
                LESSON_02_CELLS,
                {"display": lambda *args, **kwargs: None},
            )
            lesson05 = _execute(
                folder / "05_joseph_batch.ipynb", LESSON_05_CELLS, {"display": lambda *a, **k: None}
            )
            status.update(gem_check.reconcile(lesson02["paths"], lesson05["results"]))
            status["status"] = "reconciled"
        except Exception as exc:  # noqa: BLE001
            status["status"] = "blocked"
            status["error"] = f"{type(exc).__name__}: {exc}"
        status["requests"] = log.log
        status["retry_after"] = log.retry_after
    status["request_count"] = len(status["requests"])
    status["elapsed_seconds"] = round(time.monotonic() - started, 1)
    return status


def _print(status):
    print(f"status {status['status']} · {status['request_count']} Tiingo requests", end="")
    if status.get("retry_after"):
        print(f" · HTTP 429 Retry-After {status['retry_after']}", end="")
    print(f" · {status['elapsed_seconds']} s")
    if status["status"] != "reconciled":
        print(status.get("error", ""))
        return
    import gem_check

    print(gem_check.format_summary(status["accounts"]))
    print("signal date = month-end close · fill date = next session")
    for name, facts in status["audit"].items():
        print(
            f"{name:<12} signals {facts['signal_dates']:>3} ({facts['first_signal_date']} .. "
            f"{facts['last_signal_date']}) · fills {facts['fill_dates']:>3} "
            f"({facts['first_fill_date']} .. {facts['last_fill_date']}) · accruals "
            f"{facts['dividend_accruals']:>3} · fees {facts['fees_usd']:.2f} · "
            f"hurdle traded {facts['hurdle_traded']} · unfilled {len(facts['unfilled_orders'])} · "
            f"off-session {len(facts['orders_off_next_session'])} · last signal forward "
            f"{facts['last_signal_has_forward_session']}"
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Reconcile GEM 02 with 05 in one process (live Tiingo, memory only)"
    )
    parser.add_argument("--folder", type=Path, default=GEM)
    parser.add_argument("--env-file", type=Path, help="private KEY=VALUE file; values never print")
    parser.add_argument("--output", type=Path, help="write the JSON report here")
    arguments = parser.parse_args()
    report = reconcile_live(arguments.folder, arguments.env_file)
    _print(report)
    if arguments.output:
        arguments.output.write_text(json.dumps(report, indent=1, default=str) + "\n")
        print("wrote", arguments.output.name)
    raise SystemExit(0 if report["status"] == "reconciled" else 2)
