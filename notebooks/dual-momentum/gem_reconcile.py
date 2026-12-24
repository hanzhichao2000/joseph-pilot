"""Run the independent GEM and Batch lessons in memory and compare accounts."""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

GEM = Path(__file__).resolve().parent / "gem"
LESSON_02_CELLS = [1, 3, 5, 7, 9]
LESSON_05_CELLS = [2, 4, 6]


def _load_env(path):
    """Export KEY=VALUE lines from a private file; never return or print any value."""
    keys = []
    for line in Path(path).read_text().splitlines():
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if (
            match
            and match[1] in {"TIINGO_TOKEN", "JOSEPH_TIINGO_TOKEN"}
            and match[1] not in os.environ
        ):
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


def _comparison_failure(paths, results, comparison):
    import gem_check

    details = {}
    for name, facts in comparison.items():
        day = facts["first_difference"]
        if day is None:
            continue
        reference = next(key for key, value in gem_check.NAMES.items() if value == name)
        expected = next(
            value for stamp, value in paths[reference].items() if gem_check._iso(stamp) == day
        )
        actual = next(
            value
            for stamp, value in gem_check.daily_equity(results.instances[name])
            if gem_check._iso(stamp) == day
        )
        orders = results.instances[name].tables["orders"].to_pylist()
        first = orders[0] if orders else {}
        details[name] = {
            "date": day,
            "expected_equity": expected,
            "actual_equity": actual,
            "equity_difference": actual - expected,
            "max_abs_usd": facts["max_abs_usd"],
            "first_order_status": first.get("status"),
            "first_order_reason": first.get("reason"),
        }
    return details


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
        except Exception as exc:  # noqa: BLE001
            status["status"] = "blocked"
            status["error"] = type(exc).__name__
        else:
            try:
                status.update(gem_check.reconcile(lesson02["paths"], lesson05["results"]))
                status["status"] = "reconciled"
            except Exception as exc:  # noqa: BLE001
                status["status"] = "blocked"
                status["error"] = type(exc).__name__
                if isinstance(exc, AssertionError) and exc.args and isinstance(exc.args[0], dict):
                    status["comparison"] = exc.args[0]
                    try:
                        status["failure_details"] = _comparison_failure(
                            lesson02["paths"], lesson05["results"], exc.args[0]
                        )
                    except Exception as diagnostic:  # noqa: BLE001
                        status["diagnostic_error"] = type(diagnostic).__name__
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
