import importlib.util
import socket
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "examples/quickstart/run.py"


def load_script():
    spec = importlib.util.spec_from_file_location("quickstart", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_definition_change_is_rejected_by_independent_expectation(tmp_path, monkeypatch):
    import json
    import shutil

    module = load_script()
    fixture = tmp_path / "fixture"
    shutil.copytree(SCRIPT.parent, fixture)
    definition = fixture / "definition.json"
    contents = json.loads(definition.read_text())
    contents["rows"][0]["close"] = 123.0
    definition.write_text(json.dumps(contents))
    monkeypatch.setattr(module, "BASE", fixture)
    with pytest.raises(RuntimeError, match="frozen expectation"):
        module.run(tmp_path / "run")
    assert not (tmp_path / "run/manifest.json").exists()


def test_unsupported_writer_fails_before_creating_output(tmp_path, monkeypatch):
    module = load_script()
    monkeypatch.setattr(module.pa, "__version__", "17.0.0")
    with pytest.raises(
        RuntimeError, match=r"Unsupported PyArrow writer version 17\.0\.0.*26\.0\.1"
    ):
        module.run(tmp_path / "run")
    assert not (tmp_path / "run").exists()


def test_quickstart_reports_changes_and_verified_input(tmp_path):
    module = load_script()
    table, manifest = module.run(tmp_path / "run")
    assert list(table.columns) == ["date", "DEMO-A", "DEMO-B"]
    assert table.date.astype(str).tolist() == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert pd.isna(table["DEMO-A"].iloc[0])
    assert table["DEMO-A"].iloc[1:].tolist() == pytest.approx([0.1, -0.1])
    assert table["DEMO-B"].isna().all()
    assert list(manifest.inputs) == ["quickstart-closes"]
    assert manifest.inputs["quickstart-closes"].revision_id == "quickstart-closes@synthetic:1"
    assert manifest.inputs["quickstart-closes"].content_digest == (
        "4ac8c6b1f368d74283ced16aaec75f5ee821beeb096754e659400915fbee58da"
    )
    assert manifest.experiment_id == "pilot-dal-quickstart"
    assert manifest.window == "2024-01-02/2024-01-04"
    assert manifest.seed == 0 and manifest.vectorbt_version == "not-used"
    assert manifest.economic_conventions == {
        "return": "close / previous_close - 1",
        "missing_close": "no fill",
    }
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "+10.00%" in result.stdout and "-10.00%" in result.stdout and "—" in result.stdout


def test_offline_run_persists_verified_input_pin(tmp_path, monkeypatch):
    from joseph_pilot.manifest import Manifest, Pin

    module = load_script()
    original_load = module.load_revision
    verified = []
    network_attempts = []

    def load_verified(*args, **kwargs):
        data = original_load(*args, **kwargs)
        verified.append(data)
        return data

    def forbid_network(*args, **kwargs):
        network_attempts.append((args, kwargs))
        raise AssertionError("network access is forbidden")

    monkeypatch.setattr(module, "load_revision", load_verified)
    monkeypatch.setattr(socket.socket, "connect", forbid_network)
    monkeypatch.setattr(socket.socket, "connect_ex", forbid_network)
    monkeypatch.setattr(socket, "getaddrinfo", forbid_network)
    _, manifest = module.run(tmp_path / "run")
    disk_manifest = Manifest.model_validate_json((tmp_path / "run/manifest.json").read_text())
    expected_pin = Pin(
        revision_id="quickstart-closes@synthetic:1",
        window="2024-01-02..2024-01-04",
        calendar_unverified=None,
        content_digest="4ac8c6b1f368d74283ced16aaec75f5ee821beeb096754e659400915fbee58da",
    )
    assert not network_attempts
    assert len(verified) == 1
    assert verified[0].pin == expected_pin
    assert disk_manifest == manifest
    assert disk_manifest.inputs == {"quickstart-closes": verified[0].pin}


def test_two_runs_match_in_new_temporary_directories(tmp_path):
    module = load_script()
    first, m1 = module.run(tmp_path / "one")
    second, m2 = module.run(tmp_path / "two")
    pd.testing.assert_frame_equal(first, second)
    assert m1 == m2
    assert (tmp_path / "one/manifest.json").read_bytes() == (
        tmp_path / "two/manifest.json"
    ).read_bytes()
    with pytest.raises(FileExistsError):
        module.run(tmp_path / "one")


def test_self_consistent_replacement_is_rejected_before_output(tmp_path, monkeypatch, capsys):
    module = load_script()
    original = module.create_revision

    def replace(root):
        original(root)
        import hashlib

        from joseph_api import RevisionRecord

        path = root / "quickstart-closes/data.parquet"
        frame = pd.read_parquet(path)
        frame.loc[0, "close"] = 123.0
        frame.to_parquet(path, index=False)
        receipt = root / "quickstart-closes.revision.json"
        record = RevisionRecord.model_validate_json(receipt.read_text())
        entry = record.files[0].model_copy(
            update={
                "size": path.stat().st_size,
                "digest": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
        files = (entry,)
        record = record.model_copy(
            update={
                "files": files,
                "content_digest": RevisionRecord.compute_content_digest(
                    record.capability_id, record.schema_version, record.source, files
                ),
            }
        )
        receipt.write_text(record.to_json())

    monkeypatch.setattr(module, "create_revision", replace)
    with pytest.raises(RuntimeError, match="frozen expectation"):
        module.run(tmp_path / "run")
    assert capsys.readouterr().out == ""
    assert not (tmp_path / "run/manifest.json").exists()
