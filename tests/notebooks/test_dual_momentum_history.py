"""Inspect trace-bearing teaching examples without issuing an audit result."""

import argparse
import json
from pathlib import Path

import pytest
import test_dual_momentum_outputs as course
import yaml


def inspect_history(output, config):
    settings = yaml.safe_load(config.read_text())
    batch = course._read_historical_result(output)
    course._verify_course_config(settings, batch.run)
    return _inspect_accounts(batch, settings)


def _inspect_accounts(batch, settings):
    require = course.require
    manifest, run = batch.manifest, batch.run
    version = manifest["format_version"]
    entries = manifest["instances"]
    rules = settings["strategies"]
    require(manifest["status"] == "complete", "incomplete history")
    require(
        run["effective_gateway_params"].get("fill_timing") == "next_close",
        "historical gateway differs",
    )
    for key in ("start", "end"):
        require(manifest[key] == run[key] == str(settings[key]), "historical window differs")
    names = course.INSTANCES
    require([r["id"] for r in rules] == names, "unexpected course strategies")
    ids = [f"strategy-{i}" for i in range(1, len(names) + 1)] if version == "v2" else names
    require(
        [e["instance_id"] for e in entries] == ids and set(batch.instances) == set(ids),
        "historical instances differ",
    )
    counts = {}
    for entry, record, rule in zip(entries, run["strategies"], rules, strict=True):
        key = entry["instance_id"]
        name = rule["id"]
        require(
            record["instance_id"] == key
            and record.get("account") == name
            and rule["accounts"] == [name]
            and entry.get("klass") == rule["klass"],
            f"{key}: historical account differs",
        )
        # The original reader has already checked the v3 composed null marker.
        timing = entry["decision_timing"]
        require(
            timing == "next_close"
            or (
                timing is None
                and version == "v3"
                and run["configuration"].get("decision_path") == "composed"
            ),
            f"{key}: incompatible course timing",
        )
        require(entry.get("decisions_recorded") is True, f"{key}: unrecorded decisions")
        tables = batch.instances[key].tables
        require(
            tables["daily"]["trading_date"].to_pylist() == course.SESSIONS,
            f"{key}: historical sessions differ",
        )
        require(
            tables["decisions"].num_rows and tables["orders"].num_rows,
            f"{key}: missing course activity",
        )
        require(
            tables["fills"].num_rows == batch.instances[key].summary["fill_count"],
            f"{key}: fill count differs",
        )
        course._verify_trade_timing(name, tables, course.HISTORY, course.SESSIONS)
        orders = tables["orders"]
        counts[key] = {
            "account": name,
            "decision_timing": timing,
            "orders": orders.num_rows,
            "fills": tables["fills"].num_rows,
            "cancellations": orders["status"].to_pylist().count("CANCELLED"),
        }
    require(any(row["fills"] for row in counts.values()), "no executed course trades")
    return {
        "scope": "historical teaching inspection only",
        "certified": False,
        "manifest": version,
        "run": run["format_version"],
        "accounts": counts,
    }


def _example(version, timing):
    settings = yaml.safe_load((course.CHINA / "batch.yaml").read_text())
    batch = course._unified(settings, {})
    batch.manifest["format_version"] = version
    batch.run.update(
        format_version=1,
        configuration={"decision_path": "composed"},
        effective_gateway_params={"fill_timing": "next_close"},
        start=batch.manifest["start"],
        end=batch.manifest["end"],
    )
    for i, (entry, rule, record) in enumerate(
        zip(
            batch.manifest["instances"],
            settings["strategies"],
            batch.run["strategies"],
            strict=True,
        ),
        1,
    ):
        name = entry["instance_id"]
        entry.update(klass=rule["klass"], decision_timing=timing)
        if version == "v2":
            key = f"strategy-{i}"
            entry["instance_id"] = record["instance_id"] = key
            batch.instances[key] = batch.instances.pop(name)
    return batch, settings


@pytest.mark.parametrize(
    "version,timing", [("v2", "next_close"), ("v3", "next_close"), ("v3", None)]
)
def test_teaching_history_keeps_original_identity(version, timing):
    batch, settings = _example(version, timing)
    original = json.dumps(batch.manifest)
    result = _inspect_accounts(batch, settings)
    assert not result["certified"] and len(result["accounts"]) == 8
    assert result["accounts"].keys() == batch.instances.keys()
    assert all(a["decision_timing"] == timing for a in result["accounts"].values())
    assert json.dumps(batch.manifest) == original


def test_history_labels_cannot_override_actual_trades():
    import pyarrow as pa

    batch, settings = _example("v3", None)
    batch.run["effective_gateway_params"]["fill_timing"] = "next_open"
    with pytest.raises(RuntimeError, match="gateway"):
        _inspect_accounts(batch, settings)
    batch.run["effective_gateway_params"]["fill_timing"] = "next_close"
    entry = batch.manifest["instances"][0]
    entry["decision_timing"] = "same_close"
    with pytest.raises(RuntimeError, match="incompatible"):
        _inspect_accounts(batch, settings)
    entry["decision_timing"] = None
    tables = batch.instances["Top1"].tables
    row = tables["fills"].to_pylist()[0]
    row.update(
        timestamp="2014-12-31T15:00:00", filled_at="2014-12-31T15:00:00", trading_date=course.FIRST
    )
    tables["fills"] = pa.Table.from_pylist([row])
    with pytest.raises(RuntimeError, match="fill before eligibility"):
        _inspect_accounts(batch, settings)


def test_zero_fill_history_needs_cancellation_evidence():
    import pyarrow as pa

    batch, settings = _example("v3", None)
    fund = batch.instances["SSE.512100"]
    tables = fund.tables
    course._cash_cancellation(tables, 117726.0)
    tables["fills"] = tables["fills"].slice(0, 0)
    tables["ledger"] = course._funded_ledger()
    tables["positions"] = tables["positions"].slice(0, 0)
    tables["daily"] = pa.table(course._daily(course.SESSIONS))
    fund.summary["fill_count"] = 0
    result = _inspect_accounts(batch, settings)["accounts"]["SSE.512100"]
    assert result["fills"] == 0 and result["cancellations"] == 1
    tables["actions"] = tables["actions"].slice(0, 0)
    with pytest.raises(RuntimeError, match="confirmation missing"):
        _inspect_accounts(batch, settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect_history(args.output, args.config)))
