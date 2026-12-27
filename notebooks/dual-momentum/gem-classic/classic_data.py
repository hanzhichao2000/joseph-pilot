"""Read a complete four-fund panel through installed DAL components."""

import json
from importlib.metadata import entry_points
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from joseph_dal import CoverageCell, discover_batch_providers, select_preflight
from joseph_dal.row_provider import RowProviderSpec
from joseph_dal.row_registration import register_row_provider
from joseph_dal.schemas import default_registry
from joseph_dal.streaming import open_stream

FIELDS = ("open", "high", "low", "close", "volume", "adj_close")


def _example(symbols, sessions):
    # Match the illustrative cycles in lesson 02. The synthetic panel stays in memory.
    t = np.arange(len(sessions))[:, None]
    change = 0.00015 + 0.001 * np.sin(t / 151 + np.arange(4))
    change[:, 3] = 0.00007
    close = 100 * np.exp(change.cumsum(axis=0))
    opening = close * (1 + 0.002 * np.cos(t))
    dates = dict(zip(sessions.date, range(len(sessions)), strict=True))

    def fetch(cells):
        for cell in cells:
            i, j = dates[cell.day], symbols.index(cell.symbol)
            price, first = float(close[i, j]), float(opening[i, j])
            yield {
                "day": cell.day,
                "symbol": cell.symbol,
                "availability_basis": "assumed",
                "open": first,
                "high": max(price, first),
                "low": min(price, first),
                "close": price,
                "adj_close": price,
                "volume": 1000,
            }

    spec = RowProviderSpec(
        provider_id="example_daily",
        capability_id="spot-bar",
        fields=FIELDS,
        pit_fields=(),
        cell_key=lambda row: CoverageCell("spot-bar", row["day"], row["symbol"]),
        fetch=fetch,
        cache_default=False,
        source_identity="example.daily.cycles.v1",
    )
    return spec.provider_id, register_row_provider(spec, registry=default_registry())


def _installed(source, symbols, sessions, directory):
    if source == "ifind":
        name = "ifind_spot_daily_bars"
        (entry,) = entry_points(group="joseph_dal.providers", name=name)
        from joseph_dal_ifind import spot_v2

        if entry.load() is not spot_v2.DAL_PROVIDERS[name]:
            raise ValueError("Unexpected iFinD registration")
        providers = discover_batch_providers(
            [spot_v2], provider_ids={name}, schemas=default_registry(), controlled=True
        )
        return name, providers[name]
    if source != "tiingo":
        raise ValueError("Expected ifind, tiingo or example")
    from joseph_api import resolve_auth
    from joseph_dal_tiingo import InstrumentMapping, TiingoProvider
    from joseph_dal_tiingo.cache import row_provider

    mappings = [
        InstrumentMapping(s, s.split(".")[-1], sessions[0].date(), sessions[-1].date())
        for s in symbols
    ]
    # The installed row reader requires a provider even for strict local replay.
    offline = resolve_auth(
        TiingoProvider.auth,
        explicit={"token": "offline"},
        environment={},
        home=directory,
        xdg_config_home=str(directory),
    )
    spec = row_provider(TiingoProvider(offline), mappings, enable_persistent_cache=True)
    return spec.provider_id, register_row_provider(spec, registry=default_registry())


def read_panel(symbols, sessions, source="example", manifest_path=None):
    """Replay one authorized revision, or run an isolated synthetic DAL example."""
    if (source == "example") != (manifest_path is None):
        raise ValueError("Supply both a historical source and its manifest, or neither")
    demand = {CoverageCell("spot-bar", d, s) for d in sessions.date for s in symbols}
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        if source == "example":
            name, registration = _example(symbols, sessions)
            options = {}
        else:
            name, registration = _installed(source, symbols, sessions, directory)
            document = json.loads(Path(manifest_path).read_text())
            options = {"manifest": document, "read_policy": "strict_local"}
            if source == "tiingo":
                options["provider_settings"] = {name: {"cache": True}}
        _, result = select_preflight(
            demand,
            [name],
            {name: registration},
            work_dir=directory / "work",
            persist_manifest=False,
            **options,
        )
        if source == "example":
            rows = [row for _, row in result.events()]
        else:
            stream = open_stream(result.revisions, "spot-bar", registration.provider)
            try:
                rows = list(iter(stream.next, None))
            finally:
                stream.close()
        receipt = result.manifest
    frame = pd.DataFrame(rows)
    if len(frame) != len(demand) or set(zip(frame.day, frame.symbol)) != {
        (c.day, c.symbol) for c in demand
    }:
        raise ValueError("Missing, unexpected or duplicate symbol/session")
    frame["day"] = pd.to_datetime(frame.day)
    panel = {
        f: frame.pivot(index="day", columns="symbol", values=f)[symbols].astype(float)
        for f in FIELDS
    }
    for field, values in panel.items():
        if (
            not np.isfinite(values).all().all()
            or (values < 0 if field == "volume" else values <= 0).any().any()
        ):
            raise ValueError(f"Invalid {field}")
    if not all(frame.index.equals(sessions) for frame in panel.values()):
        raise ValueError("Unexpected session index")
    for side in ("open", "close"):
        if ((panel[side] > panel["high"]) | (panel[side] < panel["low"])).any().any():
            raise ValueError("Price outside daily range")
    return panel, receipt
