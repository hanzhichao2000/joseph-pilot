"""Historical revision checks retained for compatibility with the monthly reader."""

import pytest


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
