"""Independent receipt and exact fee checks for the ETF course."""

import json
import math

import pyarrow as pa
import pytest
import test_dual_momentum_outputs as course
import yaml


def test_exact_daily_fees_reject_adjacent_float_and_wrong_posting():

    settings = yaml.safe_load((course.CHINA / "batch.yaml").read_text())
    tables = course._unified(settings, {}).instances["Top2_equal"].tables
    for key in ("orders", "fills"):
        row = tables[key].to_pylist()[0]
        second = dict(row, order_id="second")
        if key == "fills":
            row["fee"] = 0.1
            second.update(fill_id="second-fill", fee=0.2)
        tables[key] = pa.Table.from_pylist([row, second])
    daily = tables["daily"].to_pylist()
    daily[0].update(fill_count=2, fees=0.3)
    tables["daily"] = pa.Table.from_pylist(daily)
    tables["ledger"] = course._funded_ledger(
        (course.SESSIONS[0], "f1", "SSE.510050", -1000.0, 0.1),
        (course.SESSIONS[0], "second-fill", "SSE.510050", -1000.0, 0.2),
    )
    course._verify_trade_timing("Top2_equal", tables, course.HISTORY, course.SESSIONS)
    daily[0]["fees"] = math.nextafter(0.3, math.inf)
    with pytest.raises(RuntimeError, match="daily fees differ"):
        course._verify_trade_timing(
            "Top2_equal",
            dict(tables, daily=pa.Table.from_pylist(daily)),
            course.HISTORY,
            course.SESSIONS,
        )
    rows = tables["ledger"].to_pylist()
    fee = next(row for row in rows if row["entry_type"] == "COMMISSION")
    fee["amount"] = math.nextafter(fee["amount"], math.inf)
    tables["ledger"] = pa.Table.from_pylist(rows)
    with pytest.raises(RuntimeError, match="account ledger differs"):
        course._verify_trade_timing("Top2_equal", tables, course.HISTORY, course.SESSIONS)


def test_audited_result_still_requires_funding(tmp_path, monkeypatch):
    import joseph_mini.batch_results as results

    output = tmp_path / "output"
    output.mkdir()
    batch, config = course._formal_fixture(output, monkeypatch)
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps("independent"))
    calls = []

    def audit(path, *, run_id, owners):
        calls.append(path)
        assert owners == {name: name for name in course.INSTANCES}
        if run_id != "independent":
            raise ValueError("wrong run")
        return batch

    monkeypatch.setattr(results, "audit_results", audit, raising=False)
    with pytest.raises(RuntimeError, match="funding behavior awaits"):
        course._verify_real_result(output, config, receipt=receipt)
    assert calls == [output]
    receipt.write_text(json.dumps("other"))
    with pytest.raises(RuntimeError, match="reader rejected"):
        course._verify_real_result(output, config, receipt=receipt)
    assert calls == [output, output]


def test_independent_receipt_required(tmp_path, monkeypatch):
    import joseph_mini.batch_results as results

    output = tmp_path / "output"
    output.mkdir()
    receipt = output / "receipt.json"
    receipt.write_text(json.dumps("copied"))
    with pytest.raises(RuntimeError, match="external receipt"):
        course._read_audited(output, receipt)
    receipt = receipt.rename(tmp_path / "external.json")
    monkeypatch.delattr(results, "audit_results", raising=False)
    with pytest.raises(RuntimeError, match="lacks account audit"):
        course._read_audited(output, receipt)
    for invalid in (None, "", " ", True, {}, ["self"]):
        receipt.write_text(json.dumps(invalid))
        with pytest.raises(RuntimeError, match="invalid ownership receipt"):
            course._read_audited(output, receipt)


def test_reader_detects_substituted_owner(tmp_path, monkeypatch):
    import joseph_mini.batch_results as results

    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps("run"))
    output = tmp_path / "output"
    output.mkdir()
    _, config = course._formal_fixture(output, monkeypatch)
    reported = {key: key for key in course.INSTANCES}
    reported.update(Top1="Top2_equal", Top2_equal="Top1")

    def audit(path, *, run_id, owners):
        assert path == output and run_id == "run"
        if owners != reported:
            raise ValueError("substitution")
        pytest.fail("accepted owners from the results")

    monkeypatch.setattr(results, "audit_results", audit, raising=False)
    with pytest.raises(RuntimeError, match="reader rejected") as error:
        course._verify_real_result(output, config, receipt=receipt)
    assert str(error.value.__cause__) == "substitution"
