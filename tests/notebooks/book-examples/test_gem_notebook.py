"""Offline structural checks; real Tiingo execution is a separate user action."""

import ast
from pathlib import Path

import nbformat
import pytest

NOTEBOOK = Path(
    "notebooks/book-examples/antonacci-dual-momentum-investing/"
    "chapter-08-global-equities-momentum/gem.ipynb"
)


def test_notebook_is_unexecuted_and_has_valid_python():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    nbformat.validate(notebook)
    for cell in notebook.cells:
        if cell.cell_type == "code":
            assert cell.execution_count is None and not cell.outputs
            ast.parse(cell.source)


def test_real_data_gate_and_existing_in_memory_reference():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    code = "\n".join(cell.source for cell in notebook.cells if cell.cell_type == "code")
    tree = ast.parse(code)
    imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert "gem_history" in imports and "reference" in imports
    assert not any(name and name.startswith("joseph_pilot") for name in imports)
    assert code.index('os.environ.get("TIINGO_TOKEN")') < code.index("daily(ticker)")
    assert "panel(native, native, sessions)" in code
    assert 'run(bars, "gem", months=12, bp=bp)' in code
    assert "synthetic" not in code.lower() and "fixture" not in code.lower()
    forbidden = {"to_csv", "to_parquet", "to_pickle", "to_json", "savefig", "write_text"}
    assert not any(
        isinstance(node, ast.Attribute) and node.attr in forbidden for node in ast.walk(tree)
    )
    displays = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"display", "print"}
    ]
    assert [ast.unparse(node) for node in displays] == [
        "display(comparison.round(2))",
        "display(cost_sensitivity.round(2))",
    ]


def test_missing_credentials_stops_before_network(monkeypatch):
    monkeypatch.delenv("TIINGO_TOKEN", raising=False)
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    import socket
    import urllib.request

    def forbidden(*args, **kwargs):
        pytest.fail("network attempted")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(urllib.request, "build_opener", forbidden)
    namespace = {}
    with pytest.raises(RuntimeError, match="data gate: authorized Tiingo access is required"):
        for cell in notebook.cells:
            if cell.cell_type == "code":
                exec(compile(cell.source, str(NOTEBOOK), "exec"), namespace)  # noqa: S102


@pytest.mark.parametrize("failure", ["missing_pin", "corrupt", "valid"])
def test_original_revision_pin_validation_directly(failure, make_revision, tmp_path, monkeypatch):
    import pyarrow.parquet as pq
    from joseph_dal import RevisionVerificationError

    from joseph_pilot.manifest import Manifest, Pin
    from joseph_pilot.runtime import Settings
    from joseph_pilot.strategies.gem.inputs import load_pinned_inputs

    # Reuse the existing non-market revision fixture from the historical input tests.
    record = make_revision(tmp_path, "prices", {"part.parquet": [{"value": 1.0}]})
    pin = Pin(
        revision_id=record.revision_id,
        content_digest=record.content_digest,
        window=f"{record.window.start}..{record.window.end}",
    )
    manifest = Manifest(
        inputs={"other" if failure == "missing_pin" else "prices": pin},
        economic_conventions={"timing": "idealized"},
        vectorbt_version="test",
        seed=0,
        window=None,
        experiment_id="test",
    )
    settings = Settings(mode="research", revision_root=tmp_path)
    if failure == "valid":
        assert load_pinned_inputs({"prices": record}, manifest=manifest, settings=settings)[
            "prices"
        ].rows["value"].tolist() == [1.0]
        return
    if failure == "corrupt":
        (tmp_path / "prices" / "part.parquet").write_bytes(b"corrupt")

    def forbidden(*args, **kwargs):
        pytest.fail("decoded before pin and integrity verification")

    monkeypatch.setattr(pq, "read_table", forbidden)
    error = ValueError if failure == "missing_pin" else RevisionVerificationError
    with pytest.raises(error):
        load_pinned_inputs({"prices": record}, manifest=manifest, settings=settings)
